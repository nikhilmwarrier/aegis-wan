# Aegis-WAN: Intelligent Edge-AI Routing Architecture
**System Context & Technical Blueprint**

## 1. Project Overview
* **Objective:** Develop an autonomous networking solution for remote edge sites (vessels, trucks, field hospitals) to dynamically steer traffic across multiple WAN links (Satellite, 5G Cellular, Ethernet).
* **Control Architecture:** "Sidecar" control model. The Data Plane is managed by an enterprise SD-WAN router. The Control Plane (the AI brain) runs on an adjacent edge compute device.
* **Hardware Target:** Raspberry Pi 4B (2GB RAM).

## 2. Mathematical Framework: Contextual Multi-Armed Bandit (CMAB)
The system eschews static routing rules in favor of a Reinforcement Learning (RL) agent operating as a Contextual Multi-Armed Bandit.
* **Goal:** Maximize the Reward ($R$) for every routing decision.
* **Reward Function:** $R = (W_{perf} \cdot P) - (W_{cost} \cdot C) - \eta$
  * $P$: Application Performance (measured via App-Route QOE).
  * $C$: Operational Cost (statically mapped; e.g., Satellite = High, 5G = Medium).
  * $\eta$: Switching Penalty (prevents route flapping).

## 3. Edge-Optimized Feature Engineering (The 15-Feature Tensor)
Due to the strict 2GB memory constraint of the Raspberry Pi, the AI ingests a highly optimized, high-density 15-dimensional vector. Raw GPS data has been replaced with Cisco ThousandEyes geopolitical macro-scores to maintain predictive awareness while offloading spatial compute to the cloud.

**The State Vector ($S_t$) - Input Features:**
1-3. **Latency (ms):** Satellite, 5G, Ethernet (Source: `/sim/overview`)
4-6. **Packet Loss (%):** Satellite, 5G, Ethernet (Source: `/sim/overview`)
7-9. **App-Route Jitter (ms):** Satellite, 5G, Ethernet (Source: `POST /dataservice/statistics/approute`)
10-12. **TLOC Status (Binary 1/0):** Satellite, 5G, Ethernet (Source: `GET /dataservice/device/tloc`)
13-15. **ThousandEyes Score (0.00-1.00):** Satellite, 5G, Ethernet (External Geopolitical/Health mapped context)

## 4. API & Action Mapping (Cisco vManage Simulation)
The CMAB interacts with the physical network via RESTful Northbound APIs.

* **The Action ($A_t$):** * `PUT /dataservice/template/policy/definition/approute/{policy_id}` (Update preferred color/link).
  * `POST /dataservice/template/policy/vsmart/activate/{policy_id}` (Push policy to hardware).
* **The Reward Feedback ($R_t$):**
  * `GET /sim/overview` (Extract `video_qoe_score` for Performance $P$).
  * `GET /dataservice/device/action/status/{task_id}` (Closed-Loop Verification. Hardware application failure results in a severe mathematical penalty).

## 5. Deployment Strategy
1. **Perception Layer:** Build a Supervised Neural Network Classifier in PyTorch to process the 15-feature tensor and predict link health.
2. **RL Integration:** Attach the perception layer to the CMAB reward loop.
3. **Offline Training:** Train the PyTorch model on a high-compute workstation using simulated telemetry (Docker/Mininet/Containernet).
4. **Edge Inference:** Export the trained mathematical weights. Write a lightweight inference engine in C/C++ to execute the matrix multiplications on the Raspberry Pi. This guarantees microsecond execution without overflowing the 2GB RAM limit.

## 6. Current Development Stage
* Phase 1 (Mathematical/Architectural Theory) is complete.
* Feature boundaries and API mappings are locked.
* **Next Immediate Step:** Write the Python/PyTorch `Dataset` and `DataLoader` classes to ingest the 15-feature JSON payloads and structure them for the Neural Network.
