import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader, WeightedRandomSampler

# ==========================================
# STEP 2.1: The Dataset Pipeline
# ==========================================
class AegisDataset(Dataset):
    def __init__(self, historical_states, labels):
        # Store labels as a Long tensor immediately so all downstream methods
        # (bincount, fancy-indexing in get_balanced_sampler) work without conversion.
        self.states = historical_states
        self.labels = torch.tensor(labels, dtype=torch.long)

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, idx):
        # self.labels is already a tensor, so no wrapping needed here.
        return self.states[idx], self.labels[idx]

    def get_balanced_sampler(self):
        """
        Calculates inverse-frequency class weights to prevent the model from
        defaulting to predicting 'Stable' on imbalanced real-world telemetry.
        Returns a WeightedRandomSampler to be passed to the DataLoader.

        Fix (v2.1): self.labels is now stored as a Long tensor in __init__,
        so torch.bincount and tensor fancy-indexing both work correctly.
        Previously self.labels was a plain Python list, causing a TypeError
        on both bincount and the indexing step.
        """
        # Count how many times each class appears (e.g., [8000 Stable, 1500 Degrading, 500 Failing])
        class_counts = torch.bincount(self.labels)

        # Invert the counts so rare classes get a massive weight boost
        class_weights = 1.0 / class_counts.float()

        # Assign the correct weight to every individual sample using tensor indexing
        sample_weights = class_weights[self.labels]

        return WeightedRandomSampler(
            weights=sample_weights,
            num_samples=len(self.labels),
            replacement=True
        )

# ==========================================
# STEP 2.2: The Neural Network Architecture
# ==========================================
class AegisPerceptionNet(nn.Module):
    def __init__(self):
        super(AegisPerceptionNet, self).__init__()

        self.network = nn.Sequential(
            # Input Layer (24) -> Hidden Layer 1 (64)
            # Expanded first hidden layer to 64 units (2.67× input width).
            # With Dropout(0.3) the effective width stays well above the input
            # dimension, giving the layer room to learn independent feature
            # combinations. Weight cost: ~1600 params — trivially small for
            # Raspberry Pi C inference.
            nn.Linear(24, 64),
            nn.ReLU(),
            nn.Dropout(0.3),  # Randomly disables 30% of neurons during training only

            # Hidden Layer 1 (64) -> Hidden Layer 2 (16)
            nn.Linear(64, 16),
            nn.ReLU(),
            nn.Dropout(0.3),

            # Hidden Layer 2 (16) -> Output Layer (3 Classes: Stable, Degrading, Failing)
            nn.Linear(16, 3)
        )

    def forward(self, x):
        return self.network(x)

# ==========================================
# ARCHITECTURE TEST LAB
# ==========================================
if __name__ == "__main__":
    print("Initializing Aegis Perception Network...")
    model = AegisPerceptionNet()

    # Fix (v2.1): model.eval() called immediately after instantiation so the
    # printed architecture summary reflects inference mode (Dropout inactive),
    # which is what this test block is simulating.
    model.eval()

    print(model)

    # Simulate a batch of 5 records with 24 features each
    mock_batch = torch.rand((5, 24))

    print("\nPushing 5 mock telemetry vectors through the network...")
    with torch.no_grad():
        predictions = model(mock_batch)

    print(f"Output Shape: {predictions.shape} (Records, Classes)")
    print(f"Raw Output Tensor:\n{predictions}")