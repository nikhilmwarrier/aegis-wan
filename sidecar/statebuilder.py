import torch
import json

class StateBuilder:
    def __init__(self):
        # --- CATEGORICAL ENCODING DICTIONARIES ---
        self.tloc_map = {"up": 1.0, "down": 0.0}
        self.queue_map = {"Voice": 0.0, "Video": 1.0, "Data": 2.0, "Default": 3.0}
        
        # SD-WAN Link Colors (Reduced to Dual-WAN)
        self.color_map = {
            "biz-internet": 0.0,   # Starlink
            "cellular": 1.0,       # 5G
            "default": 2.0         # Fallback
        }

    def _normalize(self, value, min_val, max_val):
        """Min-Max Scaling to maintain mathematical balance."""
        if max_val == min_val: return 0.0 
        value = max(min_val, min(value, max_val))
        return (value - min_val) / (max_val - min_val)

    def construct_tensor(self, approute_json, tloc_json, qos_json, vsmart_json, external_te_scores):
        """Builds the strictly 18-Dimensional State Vector."""
        approute_data = json.loads(approute_json)["data"]
        tloc_data = json.loads(tloc_json)["data"]
        qos_data = json.loads(qos_json)["data"]
        vsmart_data = json.loads(vsmart_json)["data"][0] 
        
        state_vector = []

        # Assuming Data Index 0 is Starlink, Index 1 is 5G
        
        # Features 1-6: App-Route Telemetry
        for link in approute_data[:2]: 
            state_vector.append(self._normalize(link["latency"], 0, 1000))
            state_vector.append(self._normalize(link["loss_percentage"], 0, 100))
            state_vector.append(self._normalize(link["jitter"], 0, 500))

        # Features 7-8: Physical Hardware Status
        for link in tloc_data[:2]:
            state_vector.append(self.tloc_map.get(link["state"].lower(), 0.0))

        # Features 9-10: ThousandEyes Context
        state_vector.extend(external_te_scores[:2])

        # Features 11-16: Deep QoS Telemetry
        for link in qos_data[:2]:
            state_vector.append(self._normalize(link["drop_in_kbps"], 0, 10000))
            state_vector.append(self._normalize(link["queued_pkts"], 0, 5000))
            state_vector.append(self.queue_map.get(link["queue_name"], 3.0))

        # Features 17-18: Active Policy Context
        state_vector.append(1.0 if vsmart_data["isPolicyActivated"] else 0.0)
        state_vector.append(self.color_map.get(vsmart_data["preferredColor"].lower(), 2.0))

        return torch.tensor(state_vector, dtype=torch.float32)

# ==========================================
# EXECUTION LAB
# ==========================================
if __name__ == "__main__":
    # Mock JSON Payloads - strictly 2 links (Sat, 5G)
    mock_approute = '{"data": [{"latency": 45, "loss_percentage": 0.5, "jitter": 12}, {"latency": 150, "loss_percentage": 2.1, "jitter": 30}]}'
    mock_tloc = '{"data": [{"state": "up"}, {"state": "up"}]}'
    mock_qos = '{"data": [{"drop_in_kbps": 0, "queued_pkts": 12, "queue_name": "Video"}, {"drop_in_kbps": 500, "queued_pkts": 450, "queue_name": "Data"}]}'
    mock_vsmart = '{"data": [{"isPolicyActivated": true, "preferredColor": "biz-internet"}]}'
    
    mock_thousandeyes = [0.95, 0.60] 

    print("Initializing StateBuilder...")
    builder = StateBuilder()
    
    print("Ingesting API telemetry and constructing tensor...")
    final_tensor = builder.construct_tensor(mock_approute, mock_tloc, mock_qos, mock_vsmart, mock_thousandeyes)
    
    print("\n--- Phase 1 Output: The 18-D Brain Perception ---")
    print(f"Tensor Shape: {final_tensor.shape}")
    print(f"Vector Data:\n{final_tensor}")