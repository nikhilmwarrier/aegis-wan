---
mainfont: 'CMU Serif'
---

# Presentation: Aegis Intelligent WAN Routing

---

## 1. Implementation Plan Summary

Our implementation follows a microservices architecture, ensuring modularity and scalability.

-   **Data Simulation (`vessel-gps`):** A Python service (`main.py`) simulates GPS data for vessels, providing a realistic data source for our system.
-   **Core Logic (`router` & `predictor`):** Two Python services form the brain. The `predictor` forecasts WAN performance, while the `router` API server makes intelligent path decisions based on these predictions and real-time data.
-   **Monitoring (`prometheus`):** A Prometheus instance scrapes metrics from all services, providing a comprehensive, real-time view of system health and performance.
-   **Visualization (`frontend` & Grafana):**
    *   A custom Svelte/TypeScript frontend provides the primary user interface for interaction and control.
    *   A pre-configured Grafana dashboard (`aegis-wan-dashboard.json`) offers deep insights into network metrics for expert analysis.
-   **Orchestration:** The entire stack is managed via a `justfile` for simple, one-command startup (`just up`) within a `tmux` session.

---

## 2. The Hook: Problem and Novelty

**The Problem:** For mission-critical operations, especially in mobile environments like maritime shipping, unreliable WAN connectivity is not just an inconvenience—it's a significant business risk. Dropped connections and poor quality of service on satellite or cellular links can disrupt operations, impact safety, and cause financial loss.

**Our Novelty (The "Aegis" Approach):** Instead of reacting to network failures, we proactively prevent them. Our solution, codenamed "Aegis," uses a machine learning `predictor` to forecast the health of WAN links (like Starlink, 4G, 5G) *before* issues occur. It intelligently and automatically routes traffic to the most optimal path, ensuring uninterrupted, high-quality connectivity. This is not just failover; it's predictive network assurance.

---

## 3. The Solution: Demo and Experience

We offer a dual-faceted view into our system, catering to both operational and analytical needs.

**The Demo (Live Dashboard):**
Our primary interface is a clean, intuitive Svelte-based web application. Users can:
-   Visualize the real-time status of all network vessels and their WAN links.
-   See the predictor's health forecasts for each link.
-   Observe the intelligent routing decisions being made automatically.
-   The flow is smooth, providing immediate clarity on the state of the entire network at a glance.

**The Experience (Grafana):**
For deeper analysis, we provide a rich Grafana dashboard. This allows network engineers to:
-   Dive into historical performance data collected by Prometheus.
-   Correlate events and diagnose complex issues with powerful and clear visualizations.
-   The user journey is designed for ease of use, moving from high-level operational oversight in the main app to deep-dive analytics in Grafana.

---

## 4. Tech Stack

Our technology choices prioritize performance, scalability, and modern development practices.

-   **Frontend:** Svelte, TypeScript, Vite
-   **Backend APIs:** Python ( leveraging modern libraries for high performance, likely FastAPI/Starlette)
-   **Machine Learning:** Python with a custom prediction model (`predictor.py`).
-   **Monitoring & Metrics:** Prometheus
-   **Dashboarding:** Grafana
-   **Package Management:** `pnpm` (frontend), `uv` (backend)
-   **Development & Orchestration:** `just`, Docker, `tmux`

This stack is robust, widely adopted, and allows for rapid development and deployment.

---

## 5. Feasibility and Scalability

**Feasibility:** Our solution is not theoretical; it's grounded in real-world systems. **The core routing API was designed based on the actual APIs from Cisco's vManage SD-WAN solution, validated against their official DevNet Sandbox.** This proves that our `router` can integrate with industry-standard enterprise hardware, making real-world deployment highly practical. The use of standard technologies like Python and Docker further ensures deployability.

**Scalability:** The microservices architecture is inherently scalable.
-   Each component (`predictor`, `router`, `frontend`) can be scaled independently.
-   Prometheus is built for high-volume metrics collection, capable of handling thousands of endpoints.
-   The stateless nature of the API servers allows for simple horizontal scaling behind a load balancer.

---

## 6. Evaluation Rigour

Our solution is built on a foundation of continuous validation and measurement.

-   **Predictive Model:** The `predictor` includes a `simulation.py` and `pretrain.py`, demonstrating a rigorous process for training and evaluating the ML model's accuracy against baseline data.
-   **Live Metrics:** Prometheus provides the core infrastructure for evaluation. We track key performance indicators (KPIs) like latency, jitter, packet loss, and application-specific quality scores across all WAN links.
-   **Benchmarking:** The system is designed to be benchmarked. We can run simulations with and without the `predictor` enabled to quantitatively measure the improvement in network quality of experience and the reduction in connectivity disruptions.

---

## 7. Vision and Impact

**Vision:** To create a future of "zero-downtime" networking for critical mobile and edge applications. We envision Aegis as an essential layer of intelligence for any organization that cannot afford to be disconnected, turning their network from a liability into a resilient, self-healing asset.

**Impact:**
-   **For Operations:** Drastically reduces manual intervention and firefighting.
-   **For Business:** Increases uptime, ensures reliability for critical applications, and protects revenue.
-   **For Users:** Provides a seamless, uninterrupted, high-quality experience, whether on a vessel at sea or in a remote branch office.

Aegis shifts the paradigm from reactive network management to proactive network assurance.
