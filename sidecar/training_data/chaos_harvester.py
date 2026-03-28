import requests
import time
import json
import csv
import random

# Configuration
API_BASE = "http://localhost:8000"
DATASET_FILE = "aegis_training_data.csv"
SAMPLES_TO_GENERATE = 1500

class StateBuilder24D:
    """Updated to strictly 24 Dimensions (No Ethernet, No ThousandEyes)."""
    def _normalize(self, value, min_val, max_val):
        if max_val == min_val: return 0.0 
        value = max(min_val, min(value, max_val))
        return (value - min_val) / (max_val - min_val)

    def _encode_queue(self, queue_name):
        if queue_name == "Voice": return [1.0, 0.0, 0.0, 0.0]
        elif queue_name == "Video": return [0.0, 1.0, 0.0, 0.0]
        elif queue_name == "Data": return [0.0, 0.0, 1.0, 0.0]
        else: return [0.0, 0.0, 0.0, 1.0]

    def _encode_color(self, color_name):
        if color_name == "biz-internet": return [1.0, 0.0, 0.0]
        elif color_name == "cellular": return [0.0, 1.0, 0.0]
        else: return [0.0, 0.0, 1.0]

    def construct_tensor_list(self, approute_data, tloc_data, qos_data, vsmart_active):
        """Returns a flat Python list of 24 floats to be saved to CSV."""
        state_vector = []

        # Pad to ensure exactly 2 links are processed (Satellite, 5G)
        approute_data = (approute_data + [{}, {}])[:2]
        tloc_data = (tloc_data + [{}, {}])[:2]
        qos_data = (qos_data + [{}, {}])[:2]

        # 1-6: App-Route
        for link in approute_data: 
            state_vector.append(self._normalize(link.get("latency", 0), 0, 1000))
            state_vector.append(self._normalize(link.get("loss_percentage", 0.0), 0, 100))
            state_vector.append(self._normalize(link.get("jitter", 0), 0, 500))

        # 7-8: TLOC Status
        for link in tloc_data:
            state_vector.append(1.0 if link.get("state", "").lower() == "up" else 0.0)

        # 9-20: QoS Telemetry & Queue One-Hot
        for link in qos_data:
            state_vector.append(self._normalize(link.get("drop_in_kbps", 0), 0, 10000))
            state_vector.append(self._normalize(link.get("queued_pkts", 0), 0, 5000))
            state_vector.extend(self._encode_queue(link.get("queue_name", "Default")))

        # 21-24: Policy Context
        state_vector.append(1.0 if vsmart_active.get("isPolicyActivated", False) else 0.0)
        state_vector.extend(self._encode_color(vsmart_active.get("preferredColor", "default").lower()))

        return state_vector

def run_chaos_harvest():
    print("[SYSTEM] Initializing Chaos Engineering Sandbox...")
    
    # 1. Resolve Target Device IP
    resp = requests.get(f"{API_BASE}/dataservice/device")
    devices = resp.json().get("data", [])
    if not devices:
        print("ERROR: No devices found in simulation.")
        return
    system_ip = devices[0]
    print(f"[SYSTEM] Locked onto target device: {system_ip}")
    
    builder = StateBuilder24D()
    links = ["Satellite", "5G"] # Strictly Dual-WAN
    
    # Prepare CSV
    with open(DATASET_FILE, mode='w', newline='') as f:
        writer = csv.writer(f)
        # 24 features + 1 label
        headers = [f"f_{i}" for i in range(24)] + ["label"]
        writer.writerow(headers)
        
        print(f"[SYSTEM] Harvesting {SAMPLES_TO_GENERATE} records...")
        for i in range(SAMPLES_TO_GENERATE):
            # A. The Chaos Monkey: Randomly alter network health
            target_link = random.choice(links)
            health_val = random.choice([
                random.randint(85, 100), # Stable
                random.randint(45, 80),  # Degrading
                random.randint(0, 40)    # Failing
            ])
            
            # Inject failure
            requests.post(f"{API_BASE}/sim/control/health/{system_ip}/{target_link}", json={"health": health_val})
            
            # Ground Truth Labeling Strategy
            if health_val > 80: label = 0
            elif health_val > 40: label = 1
            else: label = 2

            # B. The Observer: Poll the resulting telemetry
            tloc = requests.get(f"{API_BASE}/dataservice/device/tloc?deviceId={system_ip}").json().get("data", [])
            approute = requests.post(f"{API_BASE}/dataservice/statistics/approute").json().get("data", [])
            qos = requests.post(f"{API_BASE}/dataservice/statistics/qos/aggregation").json().get("data", [])
            vsmart = requests.get(f"{API_BASE}/dataservice/template/policy/vsmart").json().get("data", [])
            vsmart_active = vsmart[0] if vsmart else {}

            # C. Build Tensor List and Save
            vector = builder.construct_tensor_list(approute, tloc, qos, vsmart_active)
            writer.writerow(vector + [label])
            
            if (i + 1) % 100 == 0:
                print(f"Harvested {i + 1} / {SAMPLES_TO_GENERATE} records...")

    print(f"[SYSTEM] Dataset saved to {DATASET_FILE}")

if __name__ == "__main__":
    run_chaos_harvest()