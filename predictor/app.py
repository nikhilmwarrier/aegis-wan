import asyncio
import httpx
from fastapi import FastAPI, Query, HTTPException
from contextlib import asynccontextmanager
from typing import Dict

from predictor import StreamPredictor

# -------------------------------------------------------------------
# Core Routing Logic
# -------------------------------------------------------------------
class HysteresisEngine:
    def __init__(self, delta_threshold=1.5, sustained_ticks=3):
        self.active_link = None 
        self.delta_threshold = delta_threshold 
        self.sustained_ticks = sustained_ticks 
        self.candidate_link = None
        self.consecutive_ticks = 0

    def evaluate(self, current_predictions: Dict[str, float]) -> str:
        if not current_predictions:
            return None

        # Cold start: adopt the best available link as the initial active link
        if self.active_link is None or self.active_link not in current_predictions:
            self.active_link = max(current_predictions, key=current_predictions.get)
            return None

        best_link = max(current_predictions, key=current_predictions.get)
        best_score = current_predictions[best_link]
        active_score = current_predictions[self.active_link]

        if best_link == self.active_link:
            self.consecutive_ticks = 0
            self.candidate_link = None
            return None 

        if (best_score - active_score) >= self.delta_threshold:
            self.consecutive_ticks = self.consecutive_ticks + 1 if self.candidate_link == best_link else 1
            self.candidate_link = best_link

            if self.consecutive_ticks >= self.sustained_ticks:
                self.active_link = best_link
                self.consecutive_ticks = 0
                self.candidate_link = None
                return best_link 
        else:
            self.consecutive_ticks = 0
            self.candidate_link = None

        return None

# -------------------------------------------------------------------
# State Management
# -------------------------------------------------------------------
VMANAGE_BASE_URL = "http://localhost:8000"
POLL_INTERVAL_SECONDS = 2.0
MAX_LOG_HISTORY = 100 

class DeviceState:
    def __init__(self, system_ip: str):
        self.system_ip = system_ip
        self.models = {
            "5G": StreamPredictor(learning_rate=0.05),
            "Satellite": StreamPredictor(learning_rate=0.05)
        }
        self.routing_engine = HysteresisEngine()
        self.logs = []
        self.pending_task_id = None # Locks the ML loop during policy compilation

    def add_log(self, entry: dict):
        self.logs.append(entry)
        if len(self.logs) > MAX_LOG_HISTORY:
            self.logs.pop(0)

managed_devices: Dict[str, DeviceState] = {}
policy_map: Dict[str, str] = {} # Maps "5G" and "Satellite" to their vSmart policy UUIDs

# -------------------------------------------------------------------
# Background Polling Task
# -------------------------------------------------------------------
async def poll_vmanage():
    async with httpx.AsyncClient() as client:
        
        # --- PHASE 0: Fetch and map vSmart Policies on startup ---
        try:
            pol_res = await client.get(f"{VMANAGE_BASE_URL}/dataservice/template/policy/vsmart")
            pol_res.raise_for_status()
            for p in pol_res.json().get("data", []):
                name = str(p.get("policyName", "")).lower()
                if "5g" in name or "cellular" in name:
                    policy_map["5G"] = p.get("policyId")
                elif "satellite" in name or "ethernet" in name:
                    policy_map["Satellite"] = p.get("policyId")
            print(f"[*] Initialized vSmart Policy Map: {policy_map}")
        except Exception as e:
            print(f"[!] Warning: Failed to fetch vSmart policies. Route switching will fail. Error: {e}")

        step = 0
        while True:
            step += 1
            try:
                # --- PHASE 1: Device Discovery & Mapping ---
                dev_res = await client.get(f"{VMANAGE_BASE_URL}/dataservice/device")
                dev_res.raise_for_status()
                
                device_id_to_ip = {}
                known_ips = set()
                for d in dev_res.json().get("data", []):
                    d_id = str(d.get("device_id", "")).lower()
                    s_ip = d.get("system_ip")
                    if d_id and s_ip:
                        device_id_to_ip[d_id] = s_ip
                        known_ips.add(s_ip)

                # --- PHASE 2: Ingest AppRoute Telemetry ---
                app_res = await client.post(f"{VMANAGE_BASE_URL}/dataservice/statistics/approute")
                app_res.raise_for_status()
                telemetry_data = app_res.json().get("data", [])

                # Group telemetry strictly by system_ip
                ip_payloads = {}
                for link_data in telemetry_data:
                    raw_device_id = str(link_data.get("vdevice-name", ""))
                    system_ip = device_id_to_ip.get(raw_device_id.lower())
                    
                    if not system_ip and raw_device_id in known_ips:
                        system_ip = raw_device_id

                    if not system_ip:
                        continue

                    if system_ip not in ip_payloads:
                        ip_payloads[system_ip] = []
                    ip_payloads[system_ip].append(link_data)

                # --- PHASE 3: Process Telemetry per Device ---
                for system_ip, links_data in ip_payloads.items():
                    if system_ip not in managed_devices:
                        print(f"[*] Discovered new device: {system_ip}")
                        managed_devices[system_ip] = DeviceState(system_ip)

                    state = managed_devices[system_ip]
                    
                    # -> TASK LOCK CHECK (Prevent Route Flapping Bomb)
                    if state.pending_task_id:
                        try:
                            status_res = await client.get(f"{VMANAGE_BASE_URL}/dataservice/device/action/status/{state.pending_task_id}")
                            status_res.raise_for_status()
                            task_data = status_res.json().get("data", [])
                            
                            # If task is still pushing, pause ML inference for this specific router
                            if task_data and str(task_data[0].get("status", "")).lower() in ["in_progress", "processing"]:
                                continue 
                            else:
                                print(f"[*] {system_ip}: Policy activation {state.pending_task_id} resolved. Resuming ML loop.")
                                state.pending_task_id = None 
                        except Exception as e:
                            print(f"[!] Warning: Failed to check task status for {system_ip}: {e}. Releasing lock.")
                            state.pending_task_id = None

                    # -> LOGICAL INTERFACE AGGREGATION (Physical rx/tx -> Logical Buckets)
                    iface_res = await client.get(
                        f"{VMANAGE_BASE_URL}/dataservice/device/interface", 
                        params={"deviceId": system_ip}
                    )
                    
                    logical_iface_stats = {"5G": {"rx": 0.0, "tx": 0.0}, "Satellite": {"rx": 0.0, "tx": 0.0}}
                    
                    if iface_res.status_code == 200:
                        for i in iface_res.json().get("data", []):
                            if_name_safe = str(i.get("if-name", "")).lower()
                            rx = float(i.get("rx-kbps", 0) or 0)
                            tx = float(i.get("tx-kbps", 0) or 0)
                            
                            if "cellular" in if_name_safe or "lte" in if_name_safe:
                                logical_iface_stats["5G"] = {"rx": rx, "tx": tx}
                            elif "gigabitethernet" in if_name_safe or "ethernet" in if_name_safe:
                                logical_iface_stats["Satellite"] = {"rx": rx, "tx": tx}

                    # -> ML INFERENCE EXECUTION
                    current_predictions = {}
                    log_entry = {"step": step, "links": {}, "routing_update": None}

                    for link_data in links_data:
                        safe_color = str(link_data.get("local-color", "")).lower()

                        # Forgiving case-insensitive mapping
                        if safe_color.startswith("cellular") or "lte" in safe_color or "5g" in safe_color:
                            logical_link = "5G"
                        elif safe_color.startswith("gigabitethernet") or "ethernet" in safe_color or "biz-internet" in safe_color:
                            logical_link = "Satellite"
                        else:
                            continue

                        # Pull rx/tx from the logical bucket we aggregated above
                        link_iface = logical_iface_stats[logical_link]

                        features = {
                            "latency": float(link_data.get("latency") or 0.0),
                            "jitter": float(link_data.get("jitter") or 0.0),
                            "loss": float(link_data.get("loss_percentage") or 0.0),
                            "rx_kbps": link_iface["rx"],
                            "tx_kbps": link_iface["tx"]
                        }
                        
                        actual_vqoe = float(link_data.get("vqoe_score") or 0.0)
                        
                        # Process ML
                        predicted_vqoe = state.models[logical_link].process_telemetry(features, actual_vqoe)
                        current_predictions[logical_link] = predicted_vqoe

                        log_entry["links"][logical_link] = {
                            "actual_vqoe": actual_vqoe,
                            "predicted_vqoe": round(predicted_vqoe, 2),
                            "rx_kbps": features["rx_kbps"],
                            "tx_kbps": features["tx_kbps"]
                        }

                    # -> HYSTERESIS EVALUATION & ROUTE ACTUATION
                    if step > 1:
                        switch = state.routing_engine.evaluate(current_predictions)
                        if switch:
                            log_entry["routing_update"] = f"Triggered switch to {switch}"
                            print(f"[!] {system_ip}: Hysteresis triggered path switch to {switch}")
                            
                            target_policy_id = policy_map.get(switch)
                            if target_policy_id:
                                try:
                                    # Execute the vSmart activation
                                    act_res = await client.post(
                                        f"{VMANAGE_BASE_URL}/dataservice/template/policy/vsmart/activate/{target_policy_id}",
                                        json={} 
                                    )
                                    act_res.raise_for_status()
                                    task_id = act_res.json().get("id")
                                    print(f"  -> Successfully activated {switch} policy (Task ID: {task_id})")
                                    
                                    # Acquire the lock to prevent API spam while network converges
                                    state.pending_task_id = task_id
                                except Exception as e:
                                    print(f"  -> [!] Failed to activate policy for {switch}: {e}")
                            else:
                                print(f"  -> [!] Cannot actuate switch: No vSmart policy mapped for '{switch}'.")

                    log_entry["active_link"] = state.routing_engine.active_link
                    state.add_log(log_entry)

            except Exception as e:
                print(f"[!] Polling error: {e}")

            await asyncio.sleep(POLL_INTERVAL_SECONDS)

# -------------------------------------------------------------------
# FastAPI Endpoints
# -------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(poll_vmanage())
    yield
    task.cancel()

app = FastAPI(lifespan=lifespan, title="Aegis ML Sidecar")

@app.get("/logs")
def get_logs(system_ip: str = Query(..., description="Filter logs by system_ip")):
    if system_ip not in managed_devices:
        raise HTTPException(status_code=404, detail="Device not tracked.")
    
    return {
        "system_ip": system_ip,
        "active_link": managed_devices[system_ip].routing_engine.active_link,
        "logs": managed_devices[system_ip].logs
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8080)
