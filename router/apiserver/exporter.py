import time
import requests
from prometheus_client import start_http_server, Gauge

# ==========================================
# 1. DEFINE PROMETHEUS METRICS
# ==========================================

# App-Route Metrics (The original block)
LATENCY = Gauge('sdwan_latency_ms', 'Link latency in ms', ['vdevice', 'color'])
LOSS = Gauge('sdwan_loss_percent', 'Link packet loss percentage', ['vdevice', 'color'])
JITTER = Gauge('sdwan_jitter_ms', 'Link jitter in ms', ['vdevice', 'color'])
VQOE = Gauge('sdwan_vqoe_score', 'Video Quality of Experience score', ['vdevice', 'color'])

# NEW: QoS Aggregation Metrics
QOS_DROPS = Gauge('sdwan_qos_drop_kbps', 'Drops in kbps per queue', ['vdevice', 'interface', 'queue_name'])
QOS_QUEUED = Gauge('sdwan_qos_queued_pkts', 'Number of packets queued', ['vdevice', 'interface', 'queue_name'])


# ==========================================
# 2. DEFINE API URLS
# ==========================================
APPROUTE_API_URL = "http://127.0.0.1:8000/dataservice/statistics/approute" 
QOS_API_URL = "http://127.0.0.1:8000/dataservice/statistics/qos/aggregation"


# ==========================================
# 3. FETCH AND TRANSLATE LOGIC
# ==========================================
def fetch_and_update_metrics():
    # --- Block A: App-Route (Layer 3) Telemetry ---
    try:
        response = requests.post(APPROUTE_API_URL, timeout=5)
        data = response.json().get("data", [])
        
        for item in data:
            device = item["vdevice-name"]
            color = item["local-color"]
            
            LATENCY.labels(vdevice=device, color=color).set(item["latency"])
            LOSS.labels(vdevice=device, color=color).set(item["loss_percentage"])
            JITTER.labels(vdevice=device, color=color).set(item["jitter"])
            VQOE.labels(vdevice=device, color=color).set(item["vqoe_score"])
            
    except Exception as e:
        print(f"Failed to fetch App-Route metrics: {e}")

    # --- Block B: NEW QoS Aggregation Telemetry ---
    try:
        qos_response = requests.post(QOS_API_URL, timeout=5)
        qos_data = qos_response.json().get("data", [])
        
        for item in qos_data:
            device = item["vdevice-name"]
            interface = item["interface"]
            queue = item["queue_name"]
            
            # Set the values using the new labels so Prometheus can differentiate Queue0 from Queue3
            QOS_DROPS.labels(vdevice=device, interface=interface, queue_name=queue).set(item["drop_in_kbps"])
            QOS_QUEUED.labels(vdevice=device, interface=interface, queue_name=queue).set(item["queued_pkts"])
            
    except Exception as e:
        print(f"Failed to fetch QoS metrics: {e}")


# ==========================================
# 4. MAIN RUNNER
# ==========================================
if __name__ == '__main__':
    # Start the translator on port 9877
    start_http_server(9877)
    print("Prometheus Exporter running on http://127.0.0.1:9877/metrics ...")
    
    # Loop and update every 5 seconds
    while True:
        fetch_and_update_metrics()
        time.sleep(5)