import requests
import json
import csv
import random
import time

# Import the exact StateBuilder used in the Edge Agent (Guarantees 100% Parity)
from statebuilder import StateBuilder

# Configuration
API_BASE = "http://127.0.0.1:8000"
DATASET_FILE = "aegis_training_data.csv"
SAMPLES_TO_GENERATE = 3000  # Increased for better PyTorch convergence

def get_active_link_name(system_ip):
    """Maps the active SD-WAN color to the physical link name."""
    resp = requests.get(f"{API_BASE}/sim/overview")
    resp.raise_for_status()
    
    # Extract the host name for our system_ip (Usually the only one in the mock)
    dashboard = resp.json()
    host_data = list(dashboard.values())[0] 
    active_color = host_data.get("active_color", "default")
    
    if active_color == "biz-internet":
        return "Satellite"
    elif active_color == "cellular":
        return "5G"
    else:
        return random.choice(["Satellite", "5G"]) # Fallback

def run_chaos_harvest():
    print("[SYSTEM] Initializing Chaos Engineering Sandbox...")
    
    # 1. Resolve Target Device IP (Fixed API Black Hole Bug)
    resp = requests.get(f"{API_BASE}/dataservice/device")
    resp.raise_for_status()
    devices = resp.json().get("data", [])
    
    if not devices:
        print("[ERROR] No devices found in simulation. Is Flask running?")
        return
        
    system_ip = devices[0]["system_ip"] # FIXED: Safely extracting the string
    print(f"[SYSTEM] Locked onto target device: {system_ip}")
    
    builder = StateBuilder()
    
    with open(DATASET_FILE, mode='w', newline='') as f:
        writer = csv.writer(f)
        headers = [f"f_{i}" for i in range(24)] + ["label"]
        writer.writerow(headers)
        
        print(f"[SYSTEM] Harvesting {SAMPLES_TO_GENERATE} balanced records...")
        
        for i in range(SAMPLES_TO_GENERATE):
            # A. Determine Active Link to target for our label
            active_link = get_active_link_name(system_ip)
            backup_link = "5G" if active_link == "Satellite" else "Satellite"
            
            # B. Force a perfectly balanced dataset (33% Stable, 33% Degrading, 33% Failing)
            target_class = i % 3 
            if target_class == 0:   # STABLE
                active_health = random.randint(81, 100)
            elif target_class == 1: # DEGRADING
                active_health = random.randint(41, 80)
            else:                   # FAILING
                active_health = random.randint(0, 40)
                
            backup_health = random.randint(0, 100) # Backup link health is completely random noise
            
            # C. Inject Chaos into the Router (Fixed Silent 404 Bug)
            r1 = requests.post(f"{API_BASE}/sim/control/health/{system_ip}/{active_link}", json={"health": active_health})
            r1.raise_for_status() 
            
            r2 = requests.post(f"{API_BASE}/sim/control/health/{system_ip}/{backup_link}", json={"health": backup_health})
            r2.raise_for_status()

            # D. The Observer: Poll the resulting corrupted telemetry
            tloc = requests.get(f"{API_BASE}/dataservice/device/tloc?deviceId={system_ip}").text
            approute = requests.post(f"{API_BASE}/dataservice/statistics/approute").text
            qos = requests.post(f"{API_BASE}/dataservice/statistics/qos/aggregation").text
            vsmart = requests.get(f"{API_BASE}/dataservice/template/policy/vsmart").text

            # E. Build Tensor via the Official Pipeline and Save
            # .tolist() instantly converts the PyTorch tensor to a flat Python array
            state_tensor = builder.construct_tensor(approute, tloc, qos, vsmart)
            vector_list = state_tensor.tolist() 
            
            writer.writerow(vector_list + [target_class])
            
            if (i + 1) % 300 == 0:
                print(f"Harvested {i + 1} / {SAMPLES_TO_GENERATE} records...")

    print(f"\n[SYSTEM] Success. High-variance dataset saved to {DATASET_FILE}")

if __name__ == "__main__":
    run_chaos_harvest()