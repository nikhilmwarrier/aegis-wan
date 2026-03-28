from flask import Flask, request, jsonify
import random
import time
import uuid
import json
import os

app = Flask(__name__)

# ==========================================
# DIGITAL TWIN DATABASE (STATEFUL MOCK DATA)
# ==========================================

VESSEL_DB = {}
POLICY_LIST = []

def load_data():
    """Loads the initial fleet state and policies from the local JSON file."""
    global VESSEL_DB, POLICY_LIST
    file_path = 'vessels.json'
    if os.path.exists(file_path):
        with open(file_path, 'r') as f:
            data = json.load(f)
            VESSEL_DB = data.get("vessels", {})
            POLICY_LIST = data.get("policies", [])
        print(f"Loaded {len(VESSEL_DB)} vessels and {len(POLICY_LIST)} policies into the simulation.")
    else:
        print(f"ERROR: {file_path} not found. Please create it.")
        VESSEL_DB = {}
        POLICY_LIST = []

# Load on startup
load_data()

# Global Control Plane DB
POLICY_DB = {} 
TASKS = {}
AUDIT_LOGS = []

# ==========================================
# REALISTIC TELEMETRY GENERATOR
# ==========================================

def _read_live_metrics(transport):
    """
    Pure read: computes and returns current metrics from transport baselines
    without mutating any state. Safe to call multiple times per polling cycle
    without inflating accumulated drop counters.
    Returns: (lat, loss, jit, rx, tx, new_drops, vqoe)
    """
    health = transport["health_percentage"]
    bases = transport["baselines"]

    deg = (100 - health) / 100.0

    lat = int(bases["base_latency_ms"] + (bases["base_latency_ms"] * 5 * deg) + random.randint(-2, 2))
    jit = int(bases["base_jitter_ms"] + (deg * 100) + random.randint(-1, 1))
    loss = round(min(100.0, bases["base_loss_percent"] + (deg * 40.0) + (random.random() if deg > 0 else 0)), 1)

    rx = int(bases["max_rx_kbps"] * (health / 100.0) * random.uniform(0.95, 1.0))
    tx = int(bases["max_tx_kbps"] * (health / 100.0) * random.uniform(0.95, 1.0))

    new_drops = int(deg * random.randint(50, 200))

    vqoe = max(1, int(10 - (deg * 9)))

    return max(1, lat), max(0, loss), max(1, jit), rx, tx, new_drops, vqoe


def get_live_metrics(transport):
    """
    Accumulating wrapper: calls _read_live_metrics() then applies the drop
    accumulation side-effect. Must be called exactly ONCE per polling cycle
    (only from post_approute) so that accumulated_stats reflects one tick
    of real elapsed time, not one tick per endpoint polled.
    All other endpoints call _read_live_metrics() directly.
    """
    lat, loss, jit, rx, tx, new_drops, vqoe = _read_live_metrics(transport)

    transport["accumulated_stats"]["total_tx_drops"] += new_drops
    transport["accumulated_stats"]["total_rx_drops"] += int(new_drops * 0.3)

    return lat, loss, jit, rx, tx, new_drops, vqoe

# ==========================================
# CISCO vMANAGE SIMULATION ENDPOINTS
# ==========================================

@app.route('/dataservice/device', methods=['GET'])
def get_device():
    data = [v["identity"] for v in VESSEL_DB.values()]
    return jsonify({"data": data})

@app.route('/dataservice/device/tloc', methods=['GET'])
def get_tloc():
    device_id = request.args.get('deviceId')
    if not device_id: return jsonify({"error": {"message": "Missing deviceId"}}), 400
    if device_id not in VESSEL_DB: return jsonify({"data": []}), 200

    vessel = VESSEL_DB[device_id]
    data = []
    for link_name, t in vessel["transports"].items():
        data.append({
            "color": t["sdwan_color"],
            "system-ip": vessel["identity"]["system_ip"],
            "bfdSessionsUp": 6 if t["oper_status"] == "up" else 0,
            "state": t["oper_status"]
        })
    return jsonify({"header": {"generatedOn": int(time.time() * 1000)}, "data": data})

@app.route('/dataservice/device/interface', methods=['GET'])
def get_interface():
    device_id = request.args.get('deviceId')
    if not device_id: return jsonify({"error": {"message": "Missing deviceId"}}), 400
    if device_id not in VESSEL_DB: return jsonify({"data": []}), 200

    vessel = VESSEL_DB[device_id]
    data = []
    for link_name, t in vessel["transports"].items():
        _, _, _, rx, tx, _, _ = _read_live_metrics(t)  # BUG-2: read-only, no drop accumulation
        data.append({
            "if-name": t["physical_interface"],
            "oper-status": t["oper_status"],
            "admin-status": "up",
            "rx-kbps": str(rx),
            "tx-kbps": str(tx),
            "mtu": str(t["mtu"]),
            "ip-address": t["public_ip"]
        })
    return jsonify({"data": data})

@app.route('/dataservice/statistics/approute', methods=['POST'])
def post_approute():
    data = []
    for sys_ip, vessel in VESSEL_DB.items():
        for link_name, t in vessel["transports"].items():
            if t["oper_status"] == "down":
                # BUG-4: Dead link — emit zeroed telemetry so the model learns
                # that a down link produces no signal, matching real deployment.
                # Accumulation is also skipped — a down link generates no drops.
                data.append({
                    "vdevice-name": vessel["identity"]["device_id"],
                    "local-color": t["sdwan_color"],
                    "latency": 0,
                    "loss_percentage": 0.0,
                    "jitter": 0,
                    "vqoe_score": 0
                })
            else:
                lat, loss, jit, _, _, _, vqoe = get_live_metrics(t)
                data.append({
                    "vdevice-name": vessel["identity"]["device_id"],
                    "local-color": t["sdwan_color"],
                    "latency": lat,
                    "loss_percentage": loss,
                    "jitter": jit,
                    "vqoe_score": vqoe
                })
    return jsonify({"data": data})

@app.route('/dataservice/statistics/interface/aggregation', methods=['POST'])
def post_interface_aggregation():
    data = []
    for sys_ip, vessel in VESSEL_DB.items():
        for link_name, t in vessel["transports"].items():
            _, _, _, rx, tx, _, _ = _read_live_metrics(t)  # BUG-2: read-only, no drop accumulation
            data.append({
                "vdevice-name": vessel["identity"]["device_id"],
                "interface": t["physical_interface"],
                "rx_drops": t["accumulated_stats"]["total_rx_drops"], 
                "tx_drops": t["accumulated_stats"]["total_tx_drops"],
                "rx_kbps": rx,
                "tx_kbps": tx
            })
    return jsonify({"data": data})

@app.route('/dataservice/statistics/qos/aggregation', methods=['POST'])
def post_qos_aggregation():
    data = []
    for sys_ip, vessel in VESSEL_DB.items():
        for link_name, t in vessel["transports"].items():
            if t["oper_status"] == "down":
                # BUG-4: Dead link — all QoS metrics are zero. Emit two zeroed
                # queue rows so StateBuilder receives the expected row structure.
                for queue in ("Queue0", "Queue3"):
                    data.append({
                        "vdevice-name": vessel["identity"]["device_id"],
                        "interface": t["physical_interface"],
                        "queue_name": queue,
                        "drop_in_kbps": 0,
                        "tx_pkts": 0,
                        "queued_pkts": 0
                    })
                continue

            # FIX (dead call removed): The previous `_, _, _, _, _, _, _ = _read_live_metrics(t)`
            # call here was a vestige of the BUG-2 accumulator refactor. _read_live_metrics()
            # is now a pure function, so this call did nothing except silently consume
            # 5–6 draws from Python's global Mersenne Twister state per transport per poll.
            # With 2 transports that's 10–12 wasted random draws per sample (30,000–36,000
            # over a full 3,000-sample run), shifting the RNG position for every subsequent
            # call in this block (base_noise_q0, base_noise_q3, etc.) to positions that
            # will never occur during live inference. Removed to eliminate train/inference
            # distribution mismatch on features 9–20.

            health = t["health_percentage"]
            deg_factor = (100 - health) / 100.0
            
            base_noise_q0 = random.randint(0, 1)
            base_noise_q3 = random.randint(1, 5)
            
            q0_drops = base_noise_q0
            q3_drops = base_noise_q3
            
            if health < 100:
                q3_drops += int(deg_factor * 800) + random.randint(10, 50)
                
            if health < 40:
                q0_drops += int(deg_factor * 150) + random.randint(5, 20)

            q0_tx = int((5000 if health > 20 else 500) * random.uniform(0.9, 1.1))
            q3_tx = int((15000 if health > 20 else 2000) * random.uniform(0.9, 1.1))

            data.append({
                "vdevice-name": vessel["identity"]["device_id"],
                "interface": t["physical_interface"],
                "queue_name": "Queue0",
                "drop_in_kbps": q0_drops,
                "tx_pkts": q0_tx,
                "queued_pkts": int(deg_factor * 10) + random.randint(0, 2)
            })
            
            data.append({
                "vdevice-name": vessel["identity"]["device_id"],
                "interface": t["physical_interface"],
                "queue_name": "Queue3",
                "drop_in_kbps": q3_drops,
                "tx_pkts": q3_tx,
                "queued_pkts": int(deg_factor * 1200) + random.randint(20, 100)
            })
            
    return jsonify({"data": data})

# ----------------------------------------------------
# NEW ENDPOINT: Get list of vSmart (Centralized) Policies
# ----------------------------------------------------
@app.route('/dataservice/template/policy/vsmart', methods=['GET'])
def get_vsmart_policies():
    """Returns all available policies and their activation status."""
    return jsonify({"data": POLICY_LIST})

@app.route('/dataservice/template/policy/definition/approute/<policy_id>', methods=['GET', 'PUT'])
def policy_definition(policy_id):
    if policy_id not in POLICY_DB:
        POLICY_DB[policy_id] = {
            "name": policy_id,
            "sequences": [{
                "sequenceType": "app-route",
                "sequenceId": 1,
                "match": {"dscp": 46},
                "action": {"preferredColor": "public-internet", "strict": False}
            }]
        }
    
    if request.method == 'GET':
        return jsonify({"policyDefinition": POLICY_DB[policy_id]})
    
    elif request.method == 'PUT':
        new_def = request.json.get("policyDefinition", {})
        POLICY_DB[policy_id] = new_def
        
        # --- NEW LOGGING CODE ---
        new_color = new_def.get("sequences", [{}])[0].get("action", {}).get("preferredColor", "unknown")
        AUDIT_LOGS.append({
            "entry_time": int(time.time() * 1000),
            "user": "aegis-agent",
            "action": "Edit Policy Definition",
            "details": f"Policy {policy_id} updated. Preferred color set to {new_color}.",
            "status": "Success"
        })
        # ------------------------

        return jsonify({"masterTemplatesAffected": ["vessel-master-template-1"]})

@app.route('/dataservice/template/policy/vsmart/activate/<policy_id>', methods=['POST'])
def activate_policy(policy_id):
    # Find the policy being activated
    target_policy = next((p for p in POLICY_LIST if p["policyId"] == policy_id), None)
    
    if not target_policy:
        return jsonify({"error": {"message": "Policy not found"}}), 404
        
    new_color = target_policy.get("preferredColor", "mpls")
    
    # 1. Update global policy states (Set target to true, all others to false)
    for p in POLICY_LIST:
        p["isPolicyActivated"] = (p["policyId"] == policy_id)
            
    # 2. Push the new policy/color down to all vessel control planes
    for vessel in VESSEL_DB.values():
        vessel["control_plane"]["preferred_color"] = new_color
        vessel["control_plane"]["active_policy_name"] = target_policy["policyName"]
        
    task_id = f"push_action_{uuid.uuid4().hex[:8]}"
    TASKS[task_id] = "Success"
    
    AUDIT_LOGS.append({
        "entry_time": int(time.time() * 1000),
        "user": "aegis-agent",
        "action": "Activate Centralized Policy",
        "details": f"Policy {policy_id} applied. Preferred color switched to {new_color}",
        "status": "Success"
    })
    
    return jsonify({"id": task_id})

@app.route('/dataservice/device/action/status/<task_id>', methods=['GET'])
def get_task_status(task_id):
    status = TASKS.get(task_id, "Failure")
    return jsonify({
        "data": [{
            "statusId": task_id,
            "status": status,
            "activity": ["Validating Policy", "Pushing to vSmart Controllers", "Completed"]
        }]
    })

@app.route('/dataservice/auditlog', methods=['GET'])
def get_audit_log():
    return jsonify({"data": AUDIT_LOGS})

# ==========================================
# AEGIS-WAN CONTROL & INJECTION ENDPOINTS
# ==========================================

@app.route('/sim/control/health/<system_ip>/<link_type>', methods=['POST'])
def set_link_health(system_ip, link_type):
    if system_ip not in VESSEL_DB:
        return jsonify({"error": "Vessel not found"}), 404
        
    vessel = VESSEL_DB[system_ip]
    if link_type not in vessel["transports"]:
        return jsonify({"error": "Link type not found on this vessel"}), 404
        
    new_health = max(0, min(100, int(request.json.get('health', 100))))
    vessel["transports"][link_type]["health_percentage"] = new_health
    vessel["transports"][link_type]["oper_status"] = "up" if new_health > 0 else "down"
    
    return jsonify({"message": f"{link_type} health on {system_ip} updated to {new_health}%"})

@app.route('/sim/overview', methods=['GET'])
def get_sim_overview():
    dashboard = {}
    for sys_ip, vessel in VESSEL_DB.items():
        dashboard[vessel["identity"]["host_name"]] = {
            "active_color": vessel["control_plane"]["preferred_color"],
            "active_policy": vessel["control_plane"]["active_policy_name"],
            "links": {}
        }
        for link_name, t in vessel["transports"].items():
            lat, loss, jit, _, _, _, _ = _read_live_metrics(t)  # BUG-2: read-only, no drop accumulation
            dashboard[vessel["identity"]["host_name"]]["links"][link_name] = {
                "health": f"{t['health_percentage']}%",
                "accumulated_tx_drops": t["accumulated_stats"]["total_tx_drops"],
                "live_metrics": f"Lat: {lat}ms | Loss: {loss}% | Jit: {jit}ms"
            }
    return jsonify(dashboard)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8000, debug=True)