from flask import Flask, request, jsonify
import random
import time
import uuid

app = Flask(__name__)

# ==========================================
# SIMULATOR STATE & CONFIGURATION
# ==========================================

# Current policy state (What the router is actually doing)
CURRENT_PREFERRED_COLOR = "public-internet"

# The 3 Links requested, mapped to Cisco SD-WAN properties
LINKS = {
    "5G": {
        "color": "public-internet",
        "interface": "Cellular0/1/0",
        "mtu": 1500,
        "base_latency": 45,
        "health": 100  # 0 to 100%
    },
    "Satellite": {
        "color": "mpls",
        "interface": "GigabitEthernet0/1",
        "mtu": 1420,
        "base_latency": 600,
        "health": 100
    },
    "Ethernet": {
        "color": "biz-internet",
        "interface": "GigabitEthernet0/2",
        "mtu": 1500,
        "base_latency": 15,
        "health": 100
    }
}

# Mock Database for Audit Logs and Async Tasks
AUDIT_LOGS = []
TASKS = {}

# Mock Policy Database
POLICY_DB = {
    "Aegis-Vessel-Routing": {
        "name": "Aegis-Vessel-Routing",
        "description": "Dynamic Voice and Telemetry Steering",
        "sequences": [
            {
                "sequenceType": "app-route",
                "sequenceId": 1,
                "match": {"dscp": 46},
                "action": {
                    "preferredColor": CURRENT_PREFERRED_COLOR,
                    "strict": False
                }
            }
        ]
    }
}

# ==========================================
# HELPER: PLAUSIBLE DATA GENERATOR
# ==========================================
def calculate_metrics(link_type, health):
    """Generates realistic network metrics based on the health percentage."""
    base_latency = LINKS[link_type]["base_latency"]
    
    # If health is 100%, metrics are perfect. If 0%, metrics are catastrophic.
    degradation_factor = (100 - health) / 100.0  # 0.0 (perfect) to 1.0 (dead)
    
    latency = int(base_latency + (base_latency * 5 * degradation_factor) + random.randint(-5, 5))
    loss = round(min(100.0, (degradation_factor * 30.0) + (random.random() * 2)), 1)
    jitter = int((degradation_factor * 100) + random.randint(1, 10))
    
    # Throughput and Drops
    rx_kbps = max(0, int(5000 * (health / 100.0)))
    tx_kbps = max(0, int(1500 * (health / 100.0)))
    drops = int(degradation_factor * 500)
    vqoe = max(1, int(10 - (degradation_factor * 9))) # Scale 1 to 10
    
    return latency, loss, jitter, rx_kbps, tx_kbps, drops, vqoe

# ==========================================
# CISCO vMANAGE SIMULATION ENDPOINTS
# ==========================================

@app.route('/dataservice/device', methods=['GET'])
def get_device():
    return jsonify({
        "data": [{
            "deviceId": "172.16.255.11",
            "system-ip": "10.10.1.13",
            "host-name": "Aegis-Vessel-Alpha",
            "reachability": "reachable",
            "status": "normal"
        }]
    })

@app.route('/dataservice/device/tloc', methods=['GET'])
def get_tloc():
    data = []
    for link_type, props in LINKS.items():
        state = "up" if props["health"] > 0 else "down"
        data.append({
            "color": props["color"],
            "system-ip": "10.10.1.13",
            "bfdSessionsUp": 6 if state == "up" else 0,
            "state": state
        })
    return jsonify({"data": data})

@app.route('/dataservice/device/interface', methods=['GET'])
def get_interface():
    data = []
    for link_type, props in LINKS.items():
        _, _, _, rx, tx, _, _ = calculate_metrics(link_type, props["health"])
        data.append({
            "if-name": props["interface"],
            "oper-status": "up" if props["health"] > 0 else "down",
            "admin-status": "up",
            "rx-kbps": str(rx),
            "tx-kbps": str(tx),
            "mtu": str(props["mtu"]),
            "ip-address": f"10.1.1.{random.randint(2, 254)}"
        })
    return jsonify({"data": data})

@app.route('/dataservice/statistics/approute', methods=['POST'])
def post_approute():
    data = []
    for link_type, props in LINKS.items():
        lat, loss, jit, _, _, _, vqoe = calculate_metrics(link_type, props["health"])
        data.append({
            "vdevice-name": "172.16.255.11",
            "local-color": props["color"],
            "latency": lat,
            "loss_percentage": loss,
            "jitter": jit,
            "vqoe_score": vqoe
        })
    return jsonify({"data": data})

@app.route('/dataservice/statistics/interface/aggregation', methods=['POST'])
def post_interface_aggregation():
    data = []
    for link_type, props in LINKS.items():
        _, _, _, rx, tx, drops, _ = calculate_metrics(link_type, props["health"])
        data.append({
            "interface": props["interface"],
            "rx_drops": int(drops * 0.2), # Simulated fraction of total drops
            "tx_drops": drops,
            "rx_kbps": rx,
            "tx_kbps": tx
        })
    return jsonify({"data": data})

@app.route('/dataservice/statistics/qos/aggregation', methods=['POST'])
def post_qos_aggregation():
    data = []
    for link_type, props in LINKS.items():
        _, _, _, _, _, drops, _ = calculate_metrics(link_type, props["health"])
        # Simulate Queue0 (Voice) and Queue3 (Bulk)
        data.append({
            "interface": props["interface"],
            "queue_name": "Queue0",
            "drop_in_kbps": int(drops * 0.8), # Voice suffers more when degraded
            "tx_pkts": 5000 if props["health"] > 20 else 500,
            "queued_pkts": int((100 - props["health"]) * 5)
        })
        data.append({
            "interface": props["interface"],
            "queue_name": "Queue3",
            "drop_in_kbps": int(drops * 0.2),
            "tx_pkts": 15000 if props["health"] > 20 else 2000,
            "queued_pkts": int((100 - props["health"]) * 10)
        })
    return jsonify({"data": data})

@app.route('/dataservice/template/policy/definition/approute/<policy_id>', methods=['GET', 'PUT'])
def policy_definition(policy_id):
    if policy_id not in POLICY_DB:
        policy_id = "Aegis-Vessel-Routing" # Fallback for simulation
    
    if request.method == 'GET':
        return jsonify({"policyDefinition": POLICY_DB[policy_id]})
    
    elif request.method == 'PUT':
        new_def = request.json.get("policyDefinition", {})
        POLICY_DB[policy_id] = new_def
        return jsonify({"masterTemplatesAffected": ["vessel-master-template-1"]})

@app.route('/dataservice/template/policy/vsmart/activate/<policy_id>', methods=['POST'])
def activate_policy(policy_id):
    global CURRENT_PREFERRED_COLOR
    
    # Extract the new preferred color from the staging DB to simulate the switch
    try:
        new_color = POLICY_DB["Aegis-Vessel-Routing"]["sequences"][0]["action"]["preferredColor"]
        CURRENT_PREFERRED_COLOR = new_color
    except KeyError:
        pass
    
    task_id = f"push_action_{uuid.uuid4().hex[:8]}"
    TASKS[task_id] = "Success" # Instant success for simulation purposes
    
    # Log the action
    AUDIT_LOGS.insert(0, {
        "entry_time": int(time.time() * 1000),
        "user": "aegis-rl-agent",
        "action": "Activate Centralized Policy",
        "details": f"Policy updated. Traffic routed to {CURRENT_PREFERRED_COLOR}",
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
# Use these endpoints to manipulate the simulation state externally

@app.route('/sim/control/health/<link_type>', methods=['POST'])
def set_link_health(link_type):
    """
    Example Payload: {"health": 35}
    link_type must be: '5G', 'Satellite', or 'Ethernet'
    """
    if link_type not in LINKS:
        return jsonify({"error": f"Invalid link type. Choose from {list(LINKS.keys())}"}), 400
        
    data = request.json
    if not data or 'health' not in data:
        return jsonify({"error": "Missing 'health' integer (0-100) in JSON body"}), 400
        
    new_health = max(0, min(100, int(data['health'])))
    LINKS[link_type]["health"] = new_health
    
    return jsonify({
        "message": f"{link_type} health updated to {new_health}%",
        "current_state": LINKS[link_type]
    })

@app.route('/sim/control/state', methods=['GET'])
def get_sim_state():
    """Returns the internal state of the simulator for debugging."""
    return jsonify({
        "active_preferred_color": CURRENT_PREFERRED_COLOR,
        "links": LINKS
    })

@app.route('/sim/overview', methods=['GET'])
def get_sim_overview():
    """Provides a human-friendly, bird's-eye view of the simulation state."""
    overview = {
        "system_status": "Aegis-WAN Active",
        "active_routing": {
            "preferred_color": CURRENT_PREFERRED_COLOR,
            "link_name": "Unknown"
        },
        "link_diagnostics": {}
    }

    for link_name, props in LINKS.items():
        # Identify if this is the currently active preferred link
        if props["color"] == CURRENT_PREFERRED_COLOR:
            overview["active_routing"]["link_name"] = link_name
            
        # Calculate real-time metrics based on current health
        lat, loss, jit, rx, tx, drops, vqoe = calculate_metrics(link_name, props["health"])
        
        # Determine human-friendly status
        health = props["health"]
        if health >= 80:
            status = "Optimal"
        elif health >= 40:
            status = "Degraded"
        elif health > 0:
            status = "Critical (Jamming/Interference Likely)"
        else:
            status = "Offline (Blackout)"
            
        overview["link_diagnostics"][link_name] = {
            "health_percentage": f"{health}%",
            "status": status,
            "sdwan_color": props["color"],
            "real_time_snapshot": {
                "latency_ms": lat,
                "packet_loss_percent": loss,
                "video_qoe_score": f"{vqoe}/10"
            }
        }

    return jsonify(overview)

if __name__ == '__main__':
    # Run on all interfaces so your Aegis Sidecar (or local scripts) can hit it.
    app.run(host='0.0.0.0', port=5000, debug=True)
