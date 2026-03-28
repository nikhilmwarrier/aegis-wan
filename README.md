# los-jalapenos
Intelligent Multi-WAN Routing — Los Jalapeños | Code Recet powered by Armada

## Service Port Mappings

| Service | Port | Description |
| :--- | :--- | :--- |
| **API Server** | `8000` | The main Flask backend API (simulated Cisco vManage). |
| **Vessel GPS** | `8001` | FastAPI service for streaming vessel GPS coordinates. |
| **Prometheus Exporter** | `8002` | Exports metrics from the API Server for Prometheus. |
| **Prometheus** | `8003` | Monitoring and time-series database. |
| **Grafana** | `8004` | Data visualization and dashboarding for Prometheus data. |
| **Frontend (Dev)** | `8005` | Vite development server for the Svelte frontend. |
