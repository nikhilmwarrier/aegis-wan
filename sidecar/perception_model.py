import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader, WeightedRandomSampler

# ==========================================
# STEP 2.1: The Dataset Pipeline
# ==========================================
class AegisDataset(Dataset):
    def __init__(self, historical_states, labels):
        self.states = historical_states
        self.labels = labels

    def __len__(self):
        return len(self.labels)

    def __getitem__(self, idx):
        state = self.states[idx]
        label = torch.tensor(self.labels[idx], dtype=torch.long)
        return state, label

    def get_balanced_sampler(self):
        """
        Calculates class weights to prevent the model from defaulting to 'Stable'.
        Generates a sampler to be passed to the DataLoader during training.
        """
        # Count how many times each class appears (e.g., [8000 Stable, 1500 Degrading, 500 Failing])
        class_counts = torch.bincount(torch.tensor(self.labels))
        
        # Invert the counts so rare classes get a massive weight boost
        class_weights = 1.0 / class_counts.float()
        
        # Assign the weight to every individual sample in the dataset
        sample_weights = class_weights[self.labels]
        
        # Create the PyTorch Sampler
        return WeightedRandomSampler(weights=sample_weights, num_samples=len(self.labels), replacement=True)

# ==========================================
# STEP 2.2: The Neural Network Architecture
# ==========================================
class AegisPerceptionNet(nn.Module):
    def __init__(self):
        super(AegisPerceptionNet, self).__init__()
        
        self.network = nn.Sequential(
            # Input Layer (26) -> Hidden Layer 1 (32)
            nn.Linear(26, 32),
            nn.ReLU(),
            nn.Dropout(0.3), # Regularization: randomly disables 30% of neurons during training
            
            # Hidden Layer 1 (32) -> Hidden Layer 2 (16)
            nn.Linear(32, 16),
            nn.ReLU(),
            nn.Dropout(0.3),
            
            # Hidden Layer 2 (16) -> Output Layer (3 Classes)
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
    
    # Simulating a batch of 5 records, now with 26 features
    mock_batch = torch.rand((5, 26)) 
    
    # To test edge inference without dropout randomly turning off nodes, set to eval mode
    model.eval()
    
    print("\nPushing 5 mock telemetry vectors through the network...")
    with torch.no_grad():
        predictions = model(mock_batch)
    
    print(f"Output Shape: {predictions.shape} (Records, Classes)")
    print(f"Raw Output Tensor:\n{predictions}")