import torch
import json

class StateBuilder:
    def _normalize(self, value, min_val, max_val):
        """Min-Max Scaling to maintain mathematical balance."""
        if max_val == min_val: return 0.0 
        value = max(min_val, min(value, max_val))
        return (value - min_val) / (max_val - min_val)

    def _encode_queue(self, queue_name):
        """One-Hot Encoding for QoS Queues to prevent ordinal feature leakage."""
        if queue_name == "Voice": return [1.0, 0.0, 0.0, 0.0]
        elif queue_name == "Video": return [0.0, 1.0, 0.0, 0.0]
        elif queue_name == "Data": return [0.0, 0.0, 1.0, 0.0]
        else: return [0.0, 0.0, 0.0, 1.0] # Default

    def _encode_color(self, color_name):
        """One-Hot Encoding for SD-WAN Link Colors."""
        if color_name == "biz-internet": return [1.0, 0.0, 0.0]
        elif color_name == "cellular": return [0.0, 1.0, 0.0]
        else: return [0.0, 0.0, 1.0] # Default/Fallback

    def construct_tensor(self, approute_json, tloc_json, qos_json, vsmart_json, external_te_scores):
        """Builds the strictly 26-Dimensional State Vector with Edge-Safe parsing."""
        state_vector = []

        # --- Input Validation Guard ---
        try:
            approute_data = json.loads(approute_json).get("data", [])
            tloc_data = json.loads(tloc_json).get("data", [])
            qos_data = json.loads(qos_json).get("data", [])
            vsmart_data = json.loads(vsmart_json).get("data", [])
        except (json.JSONDecodeError, AttributeError, TypeError):
            print("[WARN] Malformed API JSON payload detected. Resorting to safe defaults.")
            approute_data, tloc_data, qos_data, vsmart_data = [], [], [], []

        # Ensure we always process exactly 2 links (Sat, 5G), padding with empty dicts if failing
        approute_data = (approute_data + [{}, {}])[:2]
        tloc_data = (tloc_data + [{}, {}])[:2]
        qos_data = (qos_data + [{}, {}])[:2]
        vsmart_active = vsmart_data[0] if vsmart_data else {}

        # Features 1-6: App-Route Telemetry
        for link in approute_data: 
            state_vector.append(self._normalize(link.get("latency", 0), 0, 1000))
            state_vector.append(self._normalize(link.get("loss_percentage", 0.0), 0, 100))
            state_vector.append(self._normalize(link.get("jitter", 0), 0, 500))

        # Features 7-8: Physical Hardware Status
        for link in tloc_data:
            state_vector.append(1.0 if link.get("state", "").lower() == "up" else 0.0)

        # Features 9-10: ThousandEyes Context (Strict Padding Guard)
        te_padded = (list(external_te_scores) + [0.0, 0.0])[:2]
        state_vector.extend(te_padded)

        # Features 11-22: Deep QoS Telemetry & Queue One-Hot
        for link in qos_data:
            state_vector.append(self._normalize(link.get("drop_in_kbps", 0), 0, 10000))
            state_vector.append(self._normalize(link.get("queued_pkts", 0), 0, 5000))
            state_vector.extend(self._encode_queue(link.get("queue_name", "Default")))

        # Features 23-26: Active Policy Context & Color One-Hot
        state_vector.append(1.0 if vsmart_active.get("isPolicyActivated", False) else 0.0)
        state_vector.extend(self._encode_color(vsmart_active.get("preferredColor", "default").lower()))

        return torch.tensor(state_vector, dtype=torch.float32)

# ==========================================
# EXECUTION LAB
# ==========================================
if __name__ == "__main__":
    mock_approute = '{"data": [{"latency": 45, "loss_percentage": 0.5, "jitter": 12}, {"latency": 150, "loss_percentage": 2.1, "jitter": 30}]}'
    mock_tloc = '{"data": [{"state": "up"}, {"state": "up"}]}'
    mock_qos = '{"data": [{"drop_in_kbps": 0, "queued_pkts": 12, "queue_name": "Video"}, {"drop_in_kbps": 500, "queued_pkts": 450, "queue_name": "Data"}]}'
    mock_vsmart = '{"data": [{"isPolicyActivated": true, "preferredColor": "biz-internet"}]}'
    mock_thousandeyes = [0.95] # Intentionally short array to test the padding guard

    builder = StateBuilder()
    final_tensor = builder.construct_tensor(mock_approute, mock_tloc, mock_qos, mock_vsmart, mock_thousandeyes)
    
    print("\n--- Phase 1 Output: The 26-D Brain Perception ---")
    print(f"Tensor Shape: {final_tensor.shape}")
    print(f"Vector Data:\n{final_tensor}")