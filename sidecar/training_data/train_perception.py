"""
Aegis-WAN Perception Model — Training Script (v2.2)
====================================================
Trains the MLP perception layer to classify 24-D network state tensors into:
    0 → Stable  |  1 → Degrading  |  2 → Failing

Architecture exactly mirrors the v2.2 spec (AEGIS_WAN_Context.md §5):
    Linear(24,64) → ReLU → Dropout(0.3) → Linear(64,16) → ReLU → Dropout(0.3) → Linear(16,3)

Outputs
-------
    aegis_brain_v2.pth     PyTorch state_dict  → hand off to C/C++ edge inference engine
    training_report.txt    Full per-epoch log + final classification report

Usage
-----
    pip install torch scikit-learn
    python train_perception.py
    python train_perception.py --csv my_data.csv --epochs 60
"""

import argparse
import csv
import time
from collections import Counter
from pathlib import Path

import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader, WeightedRandomSampler, random_split

try:
    from sklearn.metrics import classification_report, confusion_matrix
    SKLEARN_AVAILABLE = True
except ImportError:
    SKLEARN_AVAILABLE = False

# ──────────────────────────────────────────────────────────────────────────────
# CONFIGURATION  (overridable via CLI — see argparse block at bottom)
# ──────────────────────────────────────────────────────────────────────────────

DEFAULTS = dict(
    csv_file        = "aegis_training_data.csv",
    model_out       = "aegis_brain_v2.pth",
    report_out      = "training_report.txt",
    epochs          = 50,      # 50 > 20: real data benefits from more passes
    batch_size      = 32,
    learning_rate   = 1e-3,
    weight_decay    = 1e-4,    # L2 regularisation — guards against overfit on 3k rows
    val_split       = 0.15,    # 15 % held-out validation (~450 rows)
    early_stop_pat  = 10,      # Stop if val-loss stalls for N consecutive epochs
    seed            = 42,
)

CLASS_NAMES = ["Stable", "Degrading", "Failing"]


# ──────────────────────────────────────────────────────────────────────────────
# 1. DATASET
# ──────────────────────────────────────────────────────────────────────────────

class AegisDataset(Dataset):
    """
    Loads the CSV produced by chaos_harvester.py.
    Expected format: 24 float feature columns + 1 int label column (0/1/2).
    """

    EXPECTED_FEATURES = 24

    def __init__(self, csv_file: str):
        self.states = []
        self.labels = []

        path = Path(csv_file)
        if not path.exists():
            raise FileNotFoundError(
                f"Dataset not found: {csv_file}\n"
                "Run chaos_harvester.py first to generate it."
            )

        with open(path, "r") as f:
            reader = csv.reader(f)
            next(reader)  # skip header
            for line_num, row in enumerate(reader, start=2):
                if len(row) < self.EXPECTED_FEATURES + 1:
                    print(f"[WARN] Line {line_num}: only {len(row)} columns — skipping.")
                    continue
                try:
                    features = [float(x) for x in row[:self.EXPECTED_FEATURES]]
                    label    = int(row[self.EXPECTED_FEATURES])
                except ValueError as e:
                    print(f"[WARN] Line {line_num}: parse error ({e}) — skipping.")
                    continue
                self.states.append(features)
                self.labels.append(label)

        if not self.states:
            raise ValueError("Dataset is empty after parsing. Check the CSV file.")

        self.states         = torch.tensor(self.states, dtype=torch.float32)
        self.labels_tensor  = torch.tensor(self.labels, dtype=torch.long)

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, idx):
        return self.states[idx], self.labels_tensor[idx]

    def class_distribution(self) -> Counter:
        return Counter(self.labels)

    def get_balanced_sampler(self) -> WeightedRandomSampler:
        """
        WeightedRandomSampler ensures each mini-batch sees an equal mix of
        Stable / Degrading / Failing even when the raw dataset is imbalanced.
        The chaos harvester produces a perfectly balanced 0,1,2 cycle, but
        future harvests may not maintain that property — sampler costs nothing.
        """
        class_counts   = torch.bincount(self.labels_tensor)
        class_weights  = 1.0 / class_counts.float()
        sample_weights = class_weights[self.labels_tensor]
        return WeightedRandomSampler(
            weights     = sample_weights,
            num_samples = len(self.labels),
            replacement = True,
        )

    def audit_constant_features(self) -> list:
        """
        Returns indices of features with near-zero variance across the dataset.
        These are FLAGGED not dropped: they are simulation artefacts (fixed
        policy one-hot, single active-link colour). The live edge agent will
        produce real variance in production — dropping them now would break
        parity with the 24-D inference tensor required by the C engine.
        """
        stds = self.states.std(dim=0)
        return [i for i, s in enumerate(stds.tolist()) if s < 1e-6]


# ──────────────────────────────────────────────────────────────────────────────
# 2. MODEL ARCHITECTURE  (v2.2 spec — do not alter without updating C arrays)
# ──────────────────────────────────────────────────────────────────────────────

class AegisPerceptionNet(nn.Module):
    """
    MLP early-warning radar. Exact architecture per AEGIS_WAN_Context.md §5.

    WARNING: Changing layer sizes requires regenerating the C weight arrays
    in the Phase 3 edge inference engine. Keep in sync.
    """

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


# ──────────────────────────────────────────────────────────────────────────────
# 3. TRAINING ENGINE
# ──────────────────────────────────────────────────────────────────────────────

def _run_epoch(model, loader, criterion, optimizer, device, training: bool):
    """One forward (+ optional backward) pass over a DataLoader."""
    model.train(training)
    total_loss = 0.0
    correct    = 0
    total      = 0

    with torch.set_grad_enabled(training):
        for states, labels in loader:
            states, labels = states.to(device), labels.to(device)
            if training:
                optimizer.zero_grad()
            logits = model(states)
            loss   = criterion(logits, labels)
            if training:
                loss.backward()
                optimizer.step()
            total_loss += loss.item()
            predicted   = logits.argmax(dim=1)
            correct    += (predicted == labels).sum().item()
            total      += labels.size(0)

    return total_loss / len(loader), (correct / total) * 100.0


def train_model(cfg: dict):
    torch.manual_seed(cfg["seed"])
    device    = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    log_lines = []

    def log(msg: str = ""):
        print(msg)
        log_lines.append(msg)

    # ── Header ────────────────────────────────────────────────────────────────
    log("=" * 65)
    log("  Aegis-WAN Perception Model — Training Run (v2.2)")
    log("=" * 65)
    log(f"  Device  : {device}")
    log(f"  Dataset : {cfg['csv_file']}")
    log(f"  Seed    : {cfg['seed']}")
    log()

    # ── Load & audit dataset ──────────────────────────────────────────────────
    log("[PHASE 1] Loading dataset...")
    dataset = AegisDataset(cfg["csv_file"])
    dist    = dataset.class_distribution()
    log(f"  Total rows : {len(dataset):,}")
    for cls_id, name in enumerate(CLASS_NAMES):
        log(f"  Class {cls_id} ({name:10s}) : {dist[cls_id]:,} rows")

    constant_feats = dataset.audit_constant_features()
    if constant_feats:
        log()
        log(f"  [AUDIT] {len(constant_feats)} near-zero-variance features detected:")
        log(f"          Indices: {constant_feats}")
        log("          These are simulation artefacts (e.g. fixed policy one-hot,")
        log("          single active-link colour in the chaos sandbox).")
        log("          NOT dropped — the live edge agent produces real variance here.")
    log()

    # ── Train / validation split ──────────────────────────────────────────────
    val_size   = int(len(dataset) * cfg["val_split"])
    train_size = len(dataset) - val_size
    train_ds, val_ds = random_split(
        dataset,
        [train_size, val_size],
        generator=torch.Generator().manual_seed(cfg["seed"]),
    )
    log(f"[PHASE 2] Split → {train_size} train  |  {val_size} validation")

    # Build a balanced sampler scoped to the training indices only
    full_sampler  = dataset.get_balanced_sampler()
    train_weights = torch.tensor(
        [full_sampler.weights[i] for i in train_ds.indices], dtype=torch.double
    )
    train_sampler = WeightedRandomSampler(
        weights     = train_weights,
        num_samples = train_size,
        replacement = True,
    )

    train_loader = DataLoader(train_ds, batch_size=cfg["batch_size"], sampler=train_sampler)
    val_loader   = DataLoader(val_ds,   batch_size=cfg["batch_size"], shuffle=False)
    log()

    # ── Model, loss, optimiser, scheduler ────────────────────────────────────
    model     = AegisPerceptionNet().to(device)
    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(
        model.parameters(),
        lr           = cfg["learning_rate"],
        weight_decay = cfg["weight_decay"],
    )
    # Halve LR when val-loss plateaus for 5 consecutive epochs
    scheduler = optim.lr_scheduler.ReduceLROnPlateau(
        optimizer, mode="min", factor=0.5, patience=5,
    )

    log("[PHASE 3] Training...")
    log(f"  Epochs      : {cfg['epochs']}  (early-stop patience: {cfg['early_stop_pat']})")
    log(f"  Batch size  : {cfg['batch_size']}")
    log(f"  LR          : {cfg['learning_rate']}  (ReduceLROnPlateau factor=0.5, patience=5)")
    log(f"  Weight decay: {cfg['weight_decay']}")
    log()
    log(f"  {'Epoch':>6}  {'Train Loss':>10}  {'Train Acc':>9}  {'Val Loss':>8}  {'Val Acc':>8}  {'LR':>8}")
    log(f"  {'-'*6}  {'-'*10}  {'-'*9}  {'-'*8}  {'-'*8}  {'-'*8}")

    best_val_loss    = float("inf")
    epochs_no_improv = 0
    best_state_dict  = None
    t0               = time.time()

    for epoch in range(1, cfg["epochs"] + 1):
        tr_loss, tr_acc = _run_epoch(model, train_loader, criterion, optimizer, device, training=True)
        va_loss, va_acc = _run_epoch(model, val_loader,   criterion, optimizer, device, training=False)

        current_lr = optimizer.param_groups[0]["lr"]
        scheduler.step(va_loss)

        log(
            f"  {epoch:>6}  {tr_loss:>10.4f}  {tr_acc:>8.2f}%  "
            f"{va_loss:>8.4f}  {va_acc:>8.2f}%  {current_lr:>8.2e}"
        )

        if va_loss < best_val_loss - 1e-4:
            best_val_loss    = va_loss
            epochs_no_improv = 0
            best_state_dict  = {k: v.cpu().clone() for k, v in model.state_dict().items()}
        else:
            epochs_no_improv += 1
            if epochs_no_improv >= cfg["early_stop_pat"]:
                log()
                log(f"  [EARLY STOP] No improvement for {cfg['early_stop_pat']} epochs.")
                log(f"               Restoring best weights (val-loss={best_val_loss:.4f}).")
                break

    log()
    log(f"  Training wall-time: {time.time() - t0:.1f}s")
    log()

    if best_state_dict is not None:
        model.load_state_dict(best_state_dict)

    # ── Final evaluation ──────────────────────────────────────────────────────
    log("[PHASE 4] Final evaluation on held-out validation set...")
    model.eval()
    all_preds, all_labels = [], []
    with torch.no_grad():
        for states, labels in val_loader:
            preds = model(states.to(device)).argmax(dim=1).cpu().tolist()
            all_preds.extend(preds)
            all_labels.extend(labels.tolist())

    if SKLEARN_AVAILABLE:
        report = classification_report(
            all_labels, all_preds, target_names=CLASS_NAMES, digits=4,
        )
        cm = confusion_matrix(all_labels, all_preds)
        log()
        log("  Classification Report:")
        for line in report.splitlines():
            log("    " + line)
        log()
        log("  Confusion Matrix (rows=actual, cols=predicted):")
        log(f"    {'':12}" + "  ".join(f"{n:>10}" for n in CLASS_NAMES))
        for i, row_vals in enumerate(cm):
            log(f"    {CLASS_NAMES[i]:12}" + "  ".join(f"{v:>10}" for v in row_vals))
    else:
        correct = sum(p == l for p, l in zip(all_preds, all_labels))
        log(f"  Val accuracy: {correct / len(all_labels) * 100:.2f}%")
        log("  (pip install scikit-learn for a full per-class report)")

    log()

    # ── Save weights ──────────────────────────────────────────────────────────
    torch.save(model.state_dict(), cfg["model_out"])
    log(f"[SYSTEM] Weights saved  → {cfg['model_out']}")
    log(f"         Pass this file to the Phase 3 C/C++ edge inference engine.")
    log()

    # ── Write report ──────────────────────────────────────────────────────────
    with open(cfg["report_out"], "w") as f:
        f.write("\n".join(log_lines) + "\n")
    log(f"[SYSTEM] Training report → {cfg['report_out']}")
    log("=" * 65)


# ──────────────────────────────────────────────────────────────────────────────
# 4. ENTRY POINT
# ──────────────────────────────────────────────────────────────────────────────

def _parse_args() -> dict:
    parser = argparse.ArgumentParser(
        description="Train the Aegis-WAN v2.2 Perception MLP."
    )
    parser.add_argument("--csv",        default=DEFAULTS["csv_file"],       help="Path to training CSV")
    parser.add_argument("--model-out",  default=DEFAULTS["model_out"],      help="Output .pth path")
    parser.add_argument("--report-out", default=DEFAULTS["report_out"],     help="Output report path")
    parser.add_argument("--epochs",     default=DEFAULTS["epochs"],         type=int)
    parser.add_argument("--batch-size", default=DEFAULTS["batch_size"],     type=int)
    parser.add_argument("--lr",         default=DEFAULTS["learning_rate"],  type=float)
    parser.add_argument("--wd",         default=DEFAULTS["weight_decay"],   type=float)
    parser.add_argument("--val-split",  default=DEFAULTS["val_split"],      type=float)
    parser.add_argument("--patience",   default=DEFAULTS["early_stop_pat"], type=int)
    parser.add_argument("--seed",       default=DEFAULTS["seed"],           type=int)
    args = parser.parse_args()
    return {
        "csv_file"       : args.csv,
        "model_out"      : args.model_out,
        "report_out"     : args.report_out,
        "epochs"         : args.epochs,
        "batch_size"     : args.batch_size,
        "learning_rate"  : args.lr,
        "weight_decay"   : args.wd,
        "val_split"      : args.val_split,
        "early_stop_pat" : args.patience,
        "seed"           : args.seed,
    }


if __name__ == "__main__":
    train_model(_parse_args())
