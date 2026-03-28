import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader

# ==========================================
# STEP 2.1: The Dataset Pipeline
# ==========================================
class AegisDataset(Dataset):
    def __init__(self, historical_states, labels):
        """
        historical_states: A list or array of 18-D PyTorch tensors.
        labels: A list of integers (0: Stable, 1: Degrading, 2: Failing).
        """
        self.states = historical_states
        self.labels = labels

    def __len__(self):
        # Tells PyTorch exactly how many historical records we have
        return len(self.labels)

    def __getitem__(self, idx):
        # Grabs a single vector and its correct answer from memory
        state = self.states[idx]
        label = torch.tensor(self.labels[idx], dtype=torch.long)
        return state, label

# ==========================================
# STEP 2.2: The Neural Network Architecture
# ==========================================
class AegisPerceptionNet(nn.Module):
    def __init__(self):
        super(AegisPerceptionNet, self).__init__()
        
        # We define the physical layers of the brain here.
        # nn.Linear represents a standard fully-connected math matrix.
        
        self.network = nn.Sequential(
            # Input Layer (18) -> Hidden Layer 1 (32)
            nn.Linear(18, 32),
            nn.ReLU(), # The activation function (adds non-linear logic)
            
            # Hidden Layer 1 (32) -> Hidden Layer 2 (16)
            nn.Linear(32, 16),
            nn.ReLU(),
            
            # Hidden Layer 2 (16) -> Output Layer (3 Classes)
            nn.Linear(16, 3)
        )

    def forward(self, x):
        """
        This defines the forward pass. 
        When you feed an 18-D vector 'x' into the model, this runs the math.
        """
        return self.network(x)

# ==========================================
# ARCHITECTURE TEST LAB
# ==========================================
if __name__ == "__main__":
    # 1. Initialize the Brain
    print("Initializing Aegis Perception Network...")
    model = AegisPerceptionNet()
    print(model)

    # 2. Simulate a dummy batch of data (e.g., 5 network snapshots)
    # Shape: (5 records, 18 features each)
    mock_batch = torch.rand((5, 18)) 
    
    # 3. Pass the data through the brain
    print("\nPushing 5 mock telemetry vectors through the network...")
    predictions = model(mock_batch)
    
    # The output will be 5 rows of 3 numbers. 
    # The highest number in each row dictates the AI's classification (0, 1, or 2).
    print(f"Output Shape: {predictions.shape} (Records, Classes)")
    print(f"Raw Output Tensor:\n{predictions}")

    print(model.network[0].weight)