Here are the example JSON outputs for each of the endpoints defined in the Aegis-WAN OpenAPI specification. These examples are formatted optimally for testing your Flask simulation API server.

They are based on the standard Cisco vManage data structures and the specific scenarios discussed for the Aegis-WAN path selection engine.

### 1. Device & Inventory Monitoring

#### `GET /dataservice/device`
Returns the inventory of devices. Use this to discover the `system-ip` (deviceId) of your Vessel routers.
```json
{
  "data": [
    {
      "deviceId": "172.16.255.11",
      "system-ip": "10.10.1.13",
      "host-name": "Aegis-Vessel-Alpha",
      "reachability": "reachable",
      "status": "normal"
    },
    {
      "deviceId": "172.16.255.12",
      "system-ip": "10.10.2.14",
      "host-name": "Aegis-Vessel-Beta",
      "reachability": "reachable",
      "status": "normal"
    },
    {
      "deviceId": "172.16.255.13",
      "system-ip": "10.10.3.15",
      "host-name": "Aegis-Vessel-Gamma",
      "reachability": "unreachable",
      "status": "down"
    }
  ]
}
```

#### `GET /dataservice/device/tloc?deviceId=10.10.1.13`
Returns the Transport Locators (Colors) available on the target device.
```json
{
  "header": {
    "generatedOn": 1774619645268,
    "title": "tlocStatus"
  },
  "data": [
    {
      "color": "mpls",
      "system-ip": "10.10.1.13",
      "bfdSessionsDown": 0,
      "controlConnectionsUp": 1,
      "bfdSessionsUp": 6,
      "state": "up"
    },
    {
      "color": "public-internet",
      "system-ip": "10.10.1.13",
      "bfdSessionsDown": 0,
      "controlConnectionsUp": 2,
      "bfdSessionsUp": 6,
      "state": "up"
    }
  ]
}
```

#### `GET /dataservice/device/interface?deviceId=10.10.1.13`
Returns the real-time operational status and MTU values for the physical interfaces.
```json
{
  "data": [
    {
      "if-name": "Cellular0/1/0",
      "oper-status": "up",
      "admin-status": "up",
      "rx-kbps": "4500",
      "tx-kbps": "120",
      "mtu": "1500",
      "ip-address": "10.1.1.5"
    },
    {
      "if-name": "GigabitEthernet0/1",
      "oper-status": "up",
      "admin-status": "up",
      "rx-kbps": "800",
      "tx-kbps": "50",
      "mtu": "1420",
      "ip-address": "192.168.100.2"
    }
  ]
}
```

---

### 2. High-Frequency Observability (The "Eyes")

#### `POST /dataservice/statistics/approute`
Returns the real-time BFD statistics used by Aegis-WAN to predict outages before they happen.
```json
{
  "data": [
    {
      "vdevice-name": "172.16.255.11",
      "local-color": "public-internet",
      "latency": 45,
      "loss_percentage": 0,
      "jitter": 4,
      "vqoe_score": 9
    },
    {
      "vdevice-name": "172.16.255.11",
      "local-color": "mpls",
      "latency": 650,
      "loss_percentage": 0,
      "jitter": 25,
      "vqoe_score": 6
    }
  ]
}
```

#### `POST /dataservice/statistics/interface/aggregation`
Used to monitor historical drops and throughput to avoid the "MTU Black Hole."
```json
{
  "data": [
    {
      "interface": "Cellular0/1/0",
      "rx_drops": 0,
      "tx_drops": 150, 
      "rx_kbps": 4000,
      "tx_kbps": 1200
    }
  ]
}
```

#### `POST /dataservice/statistics/qos/aggregation`
Identifies specific traffic types suffering from congestion (e.g., separating VoIP from Bulk data).
```json
{
  "data": [
    {
      "interface": "Cellular0/1/0",
      "queue_name": "Queue0",
      "drop_in_kbps": 12,
      "tx_pkts": 5400,
      "queued_pkts": 300
    },
    {
      "interface": "Cellular0/1/0",
      "queue_name": "Queue3",
      "drop_in_kbps": 0,
      "tx_pkts": 12000,
      "queued_pkts": 0
    }
  ]
}
```

---

### 3. Control & Policy Execution (The "Hands")

#### `GET /dataservice/template/policy/definition/approute/{id}`
Returns the current application-aware routing logic.
```json
{
  "policyDefinition": {
    "name": "Aegis-Vessel-Routing",
    "description": "Dynamic Voice and Telemetry Steering",
    "sequences": [
      {
        "sequenceType": "app-route",
        "sequenceId": 1,
        "match": {
          "dscp": 46
        },
        "action": {
          "preferredColor": "public-internet",
          "strict": false
        }
      }
    ]
  }
}
```

#### `PUT /dataservice/template/policy/definition/approute/{id}`
*(Request Body Example for updating the preferred color to Satellite/mpls)*
```json
{
  "policyDefinition": {
    "name": "Aegis-Vessel-Routing",
    "sequences": [
      {
        "sequenceType": "app-route",
        "sequenceId": 1,
        "match": {
          "dscp": 46
        },
        "action": {
          "preferredColor": "mpls",
          "strict": true
        }
      }
    ]
  }
}
```
**Response:**
```json
{
  "masterTemplatesAffected": ["vessel-master-template-1"]
}
```

#### `POST /dataservice/template/policy/vsmart/activate/{policyId}`
Executes the network-wide switch. Returns the async `taskId`.
```json
{
  "id": "push_action_987654321"
}
```

---

### 4. Verification & Logging

#### `GET /dataservice/device/action/status/{taskId}`
Monitors the async task to verify the policy push was successful.
```json
{
  "data": [
    {
      "statusId": "push_action_987654321",
      "status": "Success",
      "activity": [
        "Validating Policy",
        "Pushing to vSmart Controllers",
        "Completed"
      ]
    }
  ]
}
```

#### `GET /dataservice/auditlog`
Returns the permanent administrative record of the policy change.
```json
{
  "data": [
    {
      "entry_time": 1774619900000,
      "user": "aegis-sidecar-service",
      "action": "Activate Centralized Policy",
      "details": "Aegis-WAN initiated preemptive switch to mpls due to 5G degradation on Cellular0/1/0",
      "status": "Success",
      "userSessionIP": "10.10.20.50"
    }
  ]
}
```
