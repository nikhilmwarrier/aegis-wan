*   **Router (Digital Twin Simulation):** A stateful Flask application that mocks Cisco vManage APIs to generate dynamic, realistic SD-WAN telemetry (latency, jitter, loss) and execute centralized routing policy shifts across a simulated fleet.

*   **Predictor (ML Control Loop):** An asynchronous Python microservice utilizing Online Linear Regression to continuously forecast link quality (vQoE) from live telemetry, driving a custom Hysteresis Engine to automate flap-resistant path selection.

*   **Frontend:** A Svelte and TypeScript dashboard that provides an interactive globe visualization of the vessel fleet, offering real-time telemetry, link quality metrics, and interactive controls to simulate network degradation.

*   **Vessel GPS:** A lightweight Python service that generates and serves simulated GPS data for the vessel fleet, enabling their visualization on the dashboard's globe.

*   **Prometheus:** A Prometheus instance configured to scrape and store time-series metrics from the simulation and control loop components for observability.
