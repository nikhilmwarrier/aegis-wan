"""
Aegis-WAN — Perception Inference Engine
========================================
Loads aegis_brain_v2.pth and exposes a single function:

    classify(tensor_24d) → (class_id, label, confidence)

This is the only file that touches PyTorch at inference time.
The CMAB agent and main loop import from here — they never touch the model directly.
"""

import torch
import torch.nn as nn
import numpy as np
from typing import Tuple

# ── Architecture (must match train_perception.py exactly) ────────────────────

class AegisPerceptionNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.network = nn.Sequential(
            nn.Linear(24, 64),
            nn.ReLU(),
            nn.Dropout(0.3),
            nn.Linear(64, 16),
            nn.ReLU(),
            nn.Dropout(0.3),
            nn.Linear(16, 3),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.network(x)


# ── Labels ────────────────────────────────────────────────────────────────────

CLASS_LABELS = {
    0: "Stable",
    1: "Degrading",
    2: "Failing",
}

# ── Singleton model loader ────────────────────────────────────────────────────

_model = None  # Loaded once, reused for every inference call

def _load_model(weights_path: str = "aegis_brain_v2.pth") -> AegisPerceptionNet:
    global _model
    if _model is None:
        model = AegisPerceptionNet()
        model.load_state_dict(
            torch.load(weights_path, map_location=torch.device("cpu"))
        )
        model.eval()   # Disables Dropout — critical for deterministic inference
        _model = model
        print(f"[INFERENCE] Perception model loaded from '{weights_path}'")
    return _model


# ── Public API ────────────────────────────────────────────────────────────────

def classify(
    tensor_24d,
    weights_path: str = "aegis_brain_v2.pth",
) -> Tuple[int, str, float]:
    """
    Classify a 24-D network state tensor.

    Parameters
    ----------
    tensor_24d : list, np.ndarray, or torch.Tensor of shape (24,)
        The state vector produced by StateBuilder.construct_tensor().
    weights_path : str
        Path to the trained .pth file. Only used on first call.

    Returns
    -------
    class_id    : int    — 0=Stable, 1=Degrading, 2=Failing
    label       : str    — Human-readable class name
    confidence  : float  — Softmax probability of the winning class (0–1)
    """
    model = _load_model(weights_path)

    # Accept list, numpy array, or tensor — normalise to float32 tensor
    if not isinstance(tensor_24d, torch.Tensor):
        tensor_24d = torch.tensor(tensor_24d, dtype=torch.float32)
    tensor_24d = tensor_24d.float().view(1, 24)  # Add batch dimension

    with torch.no_grad():
        logits      = model(tensor_24d)               # shape: (1, 3)
        probs       = torch.softmax(logits, dim=1)    # shape: (1, 3)
        class_id    = int(probs.argmax(dim=1).item())
        confidence  = float(probs[0, class_id].item())

    return class_id, CLASS_LABELS[class_id], confidence


def classify_batch(
    tensors,
    weights_path: str = "aegis_brain_v2.pth",
):
    """
    Classify a batch of tensors. Returns list of (class_id, label, confidence).
    Useful for bulk validation — not used in the real-time polling loop.
    """
    model = _load_model(weights_path)
    t = torch.tensor(tensors, dtype=torch.float32)  # (N, 24)
    with torch.no_grad():
        logits = model(t)
        probs  = torch.softmax(logits, dim=1)
        ids    = probs.argmax(dim=1).tolist()
        confs  = [float(probs[i, c]) for i, c in enumerate(ids)]
    return [(c, CLASS_LABELS[c], conf) for c, conf in zip(ids, confs)]


# ── Smoke test ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("Running inference smoke test...")
    # Simulate a clearly-failing state: high latency/loss/jitter, TLOC up, Default queue
    failing_state = [
        0.25, 0.35, 0.18,        # f0-2:  Sat latency/loss/jitter (high)
        1.0,  0.05, 0.04,        # f3-5:  5G latency/loss/jitter (backup, noise)
        1.0,  1.0,               # f6-7:  TLOC both up
        0.08, 0.19, 0.01, 0.06, # f8-11: QoS scalars
        0.0, 1.0, 0.0, 0.0,     # f12-15: Sat queue one-hot (Video)
        0.0, 1.0, 0.0, 0.0,     # f16-19: 5G queue one-hot (Video)
        1.0,                     # f20:  policy active
        0.0, 1.0, 0.0,           # f21-23: active color one-hot (biz-internet=Satellite)
    ]
    class_id, label, conf = classify(failing_state)
    print(f"  Input : simulated failing state")
    print(f"  Output: class={class_id} ({label})  confidence={conf:.2%}")
