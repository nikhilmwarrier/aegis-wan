
# Aegis WAN Grafana Dashboard

This file contains the JSON model for a Grafana dashboard that visualizes key metrics from the Aegis WAN project.

## How to use it

1.  **Run the entire stack**: Before you start, ensure that all the services, including Prometheus and Grafana, are running. You can usually start everything with a command like `docker-compose up` or a `just` command if one is configured.
    *   Prometheus should be available at `http://localhost:8003`.
    *   Grafana should be available at `http://localhost:8004`.

2.  **Log in to Grafana**: Open your web browser and navigate to `http://localhost:8004`. The `prometheus/compose.yml` file has configured Grafana for anonymous access, so you should be able to see the UI without logging in.

3.  **Add Prometheus as a Data Source**:
    *   In the Grafana UI, go to **Configuration > Data Sources**.
    *   Click **Add data source** and select **Prometheus**.
    *   Set the **URL** to `http://prometheus:9090`. Since Grafana and Prometheus are in the same Docker network, Grafana can reach Prometheus using the service name `prometheus`.
    *   Click **Save & test**. You should see a message indicating that the data source is working.

4.  **Import the Dashboard**:
    *   Go to **Dashboards**.
    *   Click **New** and select **Import**.
    *   Copy the contents of the `aegis-wan-dashboard.json` file provided below and paste it into the **Import via panel json** text area.
    *   Click **Load**.
    *   On the next screen, you can change the name of the dashboard if you wish.
    *   Select the Prometheus data source you created in the previous step.
    *   Click **Import**.

5.  **View the Dashboard**: You should now see the "Aegis WAN Overview" dashboard with several panels visualizing the metrics from the `predictor` and `router` services.

## Dashboard Panels

The dashboard includes the following panels:

### ML Predictor Insights

*   **Active Link**: Shows which link (`5G` or `Satellite`) is currently active for each device.
*   **Predicted vs. Actual vQoE**: Compares the ML-predicted vQoE score with the actual score from the network. This is a key indicator of the model's accuracy.
*   **Link Throughput (Predictor)**: Shows the receive and transmit throughput for each link as seen by the predictor.
*   **Route Switches**: A bar chart showing the total number of route switches for each device and link.

### SD-WAN Network Health

*   **Link Latency**: A time-series graph of the latency for each link.
*   **Link Packet Loss**: A time-series graph of the packet loss for each link.
*   **Link Jitter**: A time-series graph of the jitter for each link.
*   **Interface Throughput (Router)**: Shows the receive and transmit throughput for each interface on the router.
*   **Interface Drops**: Shows the number of dropped packets on each interface.
*   **TLOC State**: Shows the operational state (up/down) of the TLOCs.

This dashboard provides a comprehensive overview of the Aegis WAN system, from the high-level ML-driven decisions to the low-level network performance metrics.
