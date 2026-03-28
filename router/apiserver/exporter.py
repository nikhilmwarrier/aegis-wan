import time
import requests
from prometheus_client import start_http_server, Gauge

# 1. Define the Prometheus metrics
LATENCY = Gauge('sdwan_latency_ms', 'Link latency in ms', ['vdevice', 'color'])
LOSS = Gauge('sdwan_loss_percent', 'Link packet loss percentage', ['vdevice', 'color'])
JITTER = Gauge('sdwan_jitter_ms', 'Link jitter in ms', ['vdevice', 'color'])
VQOE = Gauge('sdwan_vqoe_score', 'Video Quality of Experience score', ['vdevice', 'color'])

# Your Flask API URL (Running on port 8000 based on your main.py)
API_URL = "http://127.0.0.1:8000/dataservice/statistics/approute" 

def fetch_and_update_metrics():
    try:
        # Fetch the JSON from your Flask API
        response = requests.post(API_URL, timeout=5)
        data = response.json().get("data", [])
        
        # Translate JSON fields into Prometheus Metrics
        for item in data:
            device = item["vdevice-name"]
            color = item["local-color"]
            
            LATENCY.labels(vdevice=device, color=color).set(item["latency"])
            LOSS.labels(vdevice=device, color=color).set(item["loss_percentage"])
            JITTER.labels(vdevice=device, color=color).set(item["jitter"])
            VQOE.labels(vdevice=device, color=color).set(item["vqoe_score"])
            
    except Exception as e:
        print(f"Failed to fetch metrics from API: {e}")

if __name__ == '__main__':
    # Start the translator on port 9877 (so it doesn't conflict with Flask on 8000)
    start_http_server(9877)
    print("Prometheus Exporter running on http://127.0.0.1:9877/metrics ...")
    
    # Loop and update every 5 seconds
    while True:
        fetch_and_update_metrics()
        time.sleep(5)
