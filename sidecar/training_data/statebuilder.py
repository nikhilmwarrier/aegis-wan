import torch
import json

class StateBuilder:
    """
    Constructs the strictly 24-Dimensional State Vector for the Aegis-WAN
    Perception Layer. Feature layout (canonical, locked for C inference parity):

        1–6  : App-Route telemetry    — latency, loss%, jitter  (Sat, 5G)
        7–8  : TLOC hardware status   — binary up/down           (Sat, 5G)
        9–12 : QoS base telemetry     — drop_kbps, queued_pkts   (Sat, 5G)  ← all scalars grouped
        13–20: QoS queue one-hot      — Voice/Video/Data/Default  (Sat, 5G)  ← all OHE grouped
        21   : Policy active flag     — boolean 1.0 / 0.0
        22–24: Link color one-hot     — biz-internet/cellular/default

    Note: ThousandEyes geopolitical scores (formerly features 9–10) have been
    deprecated and removed. The external_te_scores parameter has been dropped
    from construct_tensor accordingly.
    """

    def _normalize(self, value, min_val, max_val):
        """Min-Max Scaling to maintain mathematical balance."""
        if max_val == min_val:
            return 0.0
        value = max(min_val, min(value, max_val))
        return (value - min_val) / (max_val - min_val)

    def _encode_queue(self, queue_name):
        """One-Hot Encoding for QoS Queues to prevent ordinal feature leakage."""
        if queue_name == "Voice":   return [1.0, 0.0, 0.0, 0.0]
        elif queue_name == "Video": return [0.0, 1.0, 0.0, 0.0]
        elif queue_name == "Data":  return [0.0, 0.0, 1.0, 0.0]
        else:                       return [0.0, 0.0, 0.0, 1.0]  # Default

    def _encode_color(self, color_name):
        """One-Hot Encoding for SD-WAN Link Colors."""
        if color_name == "biz-internet": return [1.0, 0.0, 0.0]
        elif color_name == "cellular":   return [0.0, 1.0, 0.0]
        else:                            return [0.0, 0.0, 1.0]  # Default/Fallback

    def construct_tensor(self, approute_json, tloc_json, qos_json, vsmart_json):
        """Builds the strictly 24-Dimensional State Vector with Edge-Safe parsing."""
        state_vector = []

        # --- Input Validation Guard ---
        try:
            approute_data = json.loads(approute_json).get("data", [])
            tloc_data     = json.loads(tloc_json).get("data", [])
            qos_data      = json.loads(qos_json).get("data", [])
            vsmart_data   = json.loads(vsmart_json).get("data", [])
        except (json.JSONDecodeError, AttributeError, TypeError):
            print("[WARN] Malformed API JSON payload detected. Resorting to safe defaults.")
            approute_data, tloc_data, qos_data, vsmart_data = [], [], [], []

        # Ensure we always process exactly 2 links (Sat, 5G), padding with empty
        # dicts if a link is missing. Empty dicts will resolve to the sentinel
        # defaults defined in each feature block below.
        approute_data = (approute_data + [{}, {}])[:2]
        tloc_data     = (tloc_data     + [{}, {}])[:2]
        qos_data      = (qos_data      + [{}, {}])[:2]
        vsmart_active = vsmart_data[0] if vsmart_data else {}

        # ------------------------------------------------------------------
        # Features 1–6: App-Route Telemetry (Sat, 5G)
        # Fix (v2.1): missing link defaults changed from 0 to 0.5 (normalised
        # midpoint). A default of 0 is indistinguishable from a perfectly healthy
        # link. 0.5 represents "unknown / mid-range" so the model can learn the
        # distinction. TLOC status (below) correctly stays 0.0 for a missing link
        # since 0.0 means "down", which is the right assumption when a link is absent.
        # ------------------------------------------------------------------
        for link in approute_data:
            state_vector.append(self._normalize(link.get("latency",         500), 0, 1000))  # default: 500 ms
            state_vector.append(self._normalize(link.get("loss_percentage", 50.0), 0, 100))  # default: 50%
            state_vector.append(self._normalize(link.get("jitter",          250), 0, 500))   # default: 250 ms

        # Features 7–8: Physical Hardware Status (Sat, 5G)
        # Default 0.0 = link down — correct sentinel for a completely absent link.
        for link in tloc_data:
            state_vector.append(1.0 if link.get("state", "").lower() == "up" else 0.0)

        # ------------------------------------------------------------------
        # Features 9–12: QoS Base Telemetry — ALL scalars, both links first
        # Previously the loop interleaved scalars and one-hot vectors per link:
        # [drop_sat, pkts_sat, ohe_sat×4, drop_5g, pkts_5g, ohe_5g×4].
        # Reordered to match spec (Section 3): group all base telemetry (9–12)
        # before all one-hot blocks (13–20). This keeps the layout consistent with
        # the C inference engine's expected feature indexing.
        # ------------------------------------------------------------------
        for link in qos_data:
            state_vector.append(self._normalize(link.get("drop_in_kbps", 0), 0, 10000))
            state_vector.append(self._normalize(link.get("queued_pkts",  0), 0, 5000))

        # Features 13–20: QoS Queue One-Hot — ALL one-hots, both links after
        for link in qos_data:
            state_vector.extend(self._encode_queue(link.get("queue_name", "Default")))

        # Features 21–24: Active Policy Context & Color One-Hot
        state_vector.append(1.0 if vsmart_active.get("isPolicyActivated", False) else 0.0)
        state_vector.extend(self._encode_color(vsmart_active.get("preferredColor", "default").lower()))

        return torch.tensor(state_vector, dtype=torch.float32)

# ==========================================
# EXECUTION LAB
# ==========================================
if __name__ == "__main__":
    mock_approute = '{"data": [{"latency": 45, "loss_percentage": 0.5, "jitter": 12}, {"latency": 150, "loss_percentage": 2.1, "jitter": 30}]}'
    mock_tloc     = '{"data": [{"state": "up"}, {"state": "up"}]}'
    mock_qos      = '{"data": [{"drop_in_kbps": 0, "queued_pkts": 12, "queue_name": "Video"}, {"drop_in_kbps": 500, "queued_pkts": 450, "queue_name": "Data"}]}'
    mock_vsmart   = '{"data": [{"isPolicyActivated": true, "preferredColor": "biz-internet"}]}'

    builder = StateBuilder()
    final_tensor = builder.construct_tensor(
        mock_approute, mock_tloc, mock_qos, mock_vsmart
    )

    print("\n--- Phase 1 Output: The 24-D Brain Perception ---")
    print(f"Tensor Shape: {final_tensor.shape}")
    print(f"Vector Data:\n{final_tensor}")