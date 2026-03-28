"""
Aegis-WAN — Main Polling Engine
=================================
The runtime loop that ties everything together:

    Poll vManage APIs
        → Build 24-D state tensor (StateBuilder)
        → Classify network health (Perception Model)
        → Select action (CMAB UCB Agent)
        → Push policy to router (vManage API)
        → Collect vQoE reward
        → Update CMAB
        → Repeat

Also serves the live dashboard on http://localhost:8006

Run:
    python main.py
"""

import json
import time
import threading
import requests
from flask import Flask, jsonify, render_template_string

from inference import classify
from cmab_agent import CMABAgent

# ── Configuration ─────────────────────────────────────────────────────────────

API_BASE        = "http://127.0.0.1:8000"
POLL_INTERVAL   = 3          # Seconds between decisions (demo-friendly speed)
REQUEST_TIMEOUT = (5, 10)
DASHBOARD_PORT  = 8006

# vManage policy IDs — must match the policyId values in vessels.json.
# BUG-1 FIX: VSMART_POLICY_ID was "vsmart-001" but the simulator's POLICY_LIST
# (loaded from vessels.json) uses "policy-001" for both the approute definition
# and the vsmart activation target. Mismatched ID caused the simulator's
# activate_policy() to find no matching policy and return 404 on every call,
# setting hardware_ok=False and clamping every reward to -100 permanently.
APPROUTE_POLICY_ID = "policy-001"
VSMART_POLICY_ID   = "policy-001"

# Preferred colour mapping (§3 / §6)
LINK_TO_COLOR = {
    "Satellite": "biz-internet",
    "5G":        "cellular",
}

# ── Shared state (written by polling thread, read by dashboard) ───────────────

_state_lock = threading.Lock()
_shared = {
    "system_ip"         : None,
    "last_tensor"       : None,
    "perception_class"  : None,
    "perception_label"  : "Initialising...",
    "perception_conf"   : 0.0,
    "current_action"    : None,
    "last_vqoe"         : 0.0,
    "last_reward"       : 0.0,
    "hardware_ok"       : True,
    "error"             : None,
    "agent_status"      : {},
    "poll_count"        : 0,
    "last_poll_ts"      : None,
}

# ── vManage API helpers ───────────────────────────────────────────────────────

def _get(path: str, params: dict = None) -> dict:
    resp = requests.get(
        f"{API_BASE}{path}", params=params, timeout=REQUEST_TIMEOUT
    )
    resp.raise_for_status()
    return resp.json()

def _post(path: str, payload: dict = None) -> dict:
    resp = requests.post(
        f"{API_BASE}{path}", json=payload or {}, timeout=REQUEST_TIMEOUT
    )
    resp.raise_for_status()
    return resp.json()

def _put(path: str, payload: dict = None) -> dict:
    resp = requests.put(
        f"{API_BASE}{path}", json=payload or {}, timeout=REQUEST_TIMEOUT
    )
    resp.raise_for_status()
    return resp.json()


def resolve_system_ip() -> str:
    """GET /dataservice/device → system_ip of first device (§7)."""
    data = _get("/dataservice/device").get("data", [])
    if not data:
        raise RuntimeError("No devices found. Is the simulation running?")
    return data[0]["system_ip"]


def build_state_tensor(system_ip: str):
    """
    Poll all four telemetry sources and build the 24-D state tensor.
    Uses StateBuilder for 100% parity with the chaos harvester.
    Falls back to zero-tensor on any failure so the loop never crashes.
    """
    try:
        from statebuilder import StateBuilder
        builder = StateBuilder()

        approute = _post("/dataservice/statistics/approute",         {"deviceId": system_ip})
        tloc     = _get("/dataservice/device/tloc",                  {"deviceId": system_ip})
        qos      = _post("/dataservice/statistics/qos/aggregation",  {"deviceId": system_ip})
        vsmart   = _get("/dataservice/template/policy/vsmart")

        tensor = builder.construct_tensor(
            json.dumps(approute),
            json.dumps(tloc),
            json.dumps(qos),
            json.dumps(vsmart),
        )
        return tensor.flatten().tolist()

    except Exception as e:
        print(f"[WARN] StateBuilder failed ({e}) — using zero tensor fallback.")
        return [0.0] * 24


def push_policy(action: str) -> bool:
    """
    Push routing policy to vManage (§4 action mapping).
    Returns True if closed-loop verification confirmed hardware applied it.
    """
    color = LINK_TO_COLOR[action]
    try:
        # Update preferred link
        _put(
            f"/dataservice/template/policy/definition/approute/{APPROUTE_POLICY_ID}",
            {"preferredColor": color},
        )
        # Activate on vSmart
        activate_resp = _post(
            f"/dataservice/template/policy/vsmart/activate/{VSMART_POLICY_ID}",
            {"preferredColor": color},
        )
        # Closed-loop verification
        task_id = activate_resp.get("id", "")
        if task_id:
            status_resp = _get(f"/dataservice/device/action/status/{task_id}")
            # BUG-2 FIX (two sub-issues):
            #   (a) Response shape: simulator wraps status inside {"data": [...]},
            #       not at the top level. status_resp.get("status") always returned
            #       None, so hardware_ok was always False.
            #   (b) Case mismatch: simulator stores "Success" (capital S) but the
            #       original check compared against "success" (lowercase), which
            #       would never match even if the shape were correct.
            task_data = status_resp.get("data", [{}])
            return task_data[0].get("status", "") == "Success"
        return True   # No task ID → assume success (sim may not return one)

    except Exception as e:
        print(f"[WARN] Policy push failed: {e}")
        return False


def get_vqoe(system_ip: str, active_action: str = None) -> float:
    """
    POST /dataservice/statistics/approute → extract vqoe_score for the
    currently active link (§4 reward).

    BUG-3 FIX: the original code always read entries[0], which is always the
    Satellite row (first transport in vessels.json insertion order). When the
    CMAB selected 5G, the reward was still computed from Satellite's vQoE —
    making both links appear equally good regardless of actual conditions.
    The reward was therefore constant (0.7×100 - 0.3×1.0 = 69.7 at health=100,
    or 62.7 when slightly degraded) and the CMAB had no gradient to learn from.

    Fix: filter approute rows by the active link's SD-WAN color so the reward
    always reflects the link that was actually selected. Falls back to entries[0]
    if the active link row cannot be found (e.g. during startup).

    Returns 0.0 on any failure.
    """
    try:
        data    = _post("/dataservice/statistics/approute", {"deviceId": system_ip})
        entries = data.get("data", [])
        if not entries:
            return 0.0

        # If we know which link is active, find its row by SD-WAN color
        if active_action and active_action in LINK_TO_COLOR:
            active_color = LINK_TO_COLOR[active_action]   # e.g. "biz-internet" or "cellular"
            for entry in entries:
                if entry.get("local-color") == active_color:
                    return float(entry.get("vqoe_score", 0.0))
            # Color not matched — fall through to index 0 as safe default

        return float(entries[0].get("vqoe_score", 0.0))

    except Exception as e:
        print(f"[WARN] vQoE fetch failed: {e}")
        return 0.0


# ── Polling thread ────────────────────────────────────────────────────────────

def polling_loop():
    """Main decision loop — runs in a background thread."""
    agent = CMABAgent()

    print("[SYSTEM] Resolving target device...")
    try:
        system_ip = resolve_system_ip()
        print(f"[SYSTEM] Locked onto device: {system_ip}")
    except Exception as e:
        with _state_lock:
            _shared["error"] = str(e)
        print(f"[FATAL] {e}")
        return

    with _state_lock:
        _shared["system_ip"] = system_ip

    print("[SYSTEM] Polling loop started. Press Ctrl+C to stop.")

    while True:
        loop_start = time.time()

        try:
            # 1. Build 24-D state tensor
            tensor = build_state_tensor(system_ip)

            # 2. Classify network health
            class_id, label, conf = classify(tensor)

            # 3. CMAB selects action
            action = agent.select_action()

            # 4. Push policy to router
            hardware_ok = push_policy(action)

            # 5. Collect reward — use active action so vQoE reflects the selected link
            vqoe = get_vqoe(system_ip, active_action=action)

            # 6. Update CMAB
            reward = agent.update(
                action            = action,
                vqoe_score        = vqoe,
                perception_class  = class_id,
                perception_label  = label,
                perception_conf   = conf,
                hardware_ok       = hardware_ok,
            )

            # 7. Update shared state for dashboard
            with _state_lock:
                _shared.update({
                    "last_tensor"       : tensor,
                    "perception_class"  : class_id,
                    "perception_label"  : label,
                    "perception_conf"   : conf,
                    "current_action"    : action,
                    "last_vqoe"         : vqoe,
                    "last_reward"       : reward,
                    "hardware_ok"       : hardware_ok,
                    "error"             : None,
                    "agent_status"      : agent.status(),
                    "poll_count"        : _shared["poll_count"] + 1,
                    "last_poll_ts"      : time.time(),
                })

            status_icon = "✓" if hardware_ok else "✗"
            print(
                f"[{_shared['poll_count']:>4}] "
                f"Perception={label:10s}({conf:.0%})  "
                f"Action={action:10s}  "
                f"vQoE={vqoe:.2f}  "
                f"R={reward:+.2f}  "
                f"HW={status_icon}"
            )

        except (requests.HTTPError, requests.ConnectionError, requests.Timeout) as e:
            print(f"[WARN] API error: {e}")
            with _state_lock:
                _shared["error"] = str(e)

        except Exception as e:
            print(f"[ERROR] Unexpected: {e}")
            with _state_lock:
                _shared["error"] = str(e)

        # Sleep for remainder of poll interval
        elapsed = time.time() - loop_start
        sleep_for = max(0, POLL_INTERVAL - elapsed)
        time.sleep(sleep_for)


# ── Flask dashboard ───────────────────────────────────────────────────────────

app = Flask(__name__)

DASHBOARD_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>AEGIS-WAN Control</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Share+Tech+Mono&family=Exo+2:wght@300;600;900&display=swap');

  :root {
    --bg:       #080c10;
    --panel:    #0d1520;
    --border:   #1a2d45;
    --accent:   #00d4ff;
    --green:    #00ff88;
    --amber:    #ffaa00;
    --red:      #ff3355;
    --text:     #c8dff0;
    --dim:      #4a6a8a;
    --font-hud: 'Share Tech Mono', monospace;
    --font-ui:  'Exo 2', sans-serif;
  }

  * { margin: 0; padding: 0; box-sizing: border-box; }

  body {
    background: var(--bg);
    color: var(--text);
    font-family: var(--font-ui);
    min-height: 100vh;
    padding: 24px;
    background-image:
      radial-gradient(ellipse at 20% 0%, rgba(0,212,255,0.04) 0%, transparent 60%),
      radial-gradient(ellipse at 80% 100%, rgba(0,255,136,0.03) 0%, transparent 60%);
  }

  /* ── Header ── */
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-bottom: 1px solid var(--border);
    padding-bottom: 16px;
    margin-bottom: 24px;
  }
  .logo {
    font-family: var(--font-hud);
    font-size: 1.1rem;
    color: var(--accent);
    letter-spacing: 0.3em;
    text-transform: uppercase;
  }
  .logo span { color: var(--dim); }
  #poll-ticker {
    font-family: var(--font-hud);
    font-size: 0.75rem;
    color: var(--dim);
  }
  #poll-ticker b { color: var(--accent); }

  /* ── Grid ── */
  .grid {
    display: grid;
    grid-template-columns: 1fr 1fr 1fr;
    grid-template-rows: auto auto auto;
    gap: 16px;
  }

  /* ── Panel ── */
  .panel {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 20px 24px;
    position: relative;
    overflow: hidden;
  }
  .panel::before {
    content: '';
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 2px;
    background: linear-gradient(90deg, var(--accent), transparent);
    opacity: 0.4;
  }
  .panel-label {
    font-family: var(--font-hud);
    font-size: 0.65rem;
    letter-spacing: 0.2em;
    color: var(--dim);
    text-transform: uppercase;
    margin-bottom: 10px;
  }

  /* ── Big status ── */
  #perception-value {
    font-family: var(--font-hud);
    font-size: 2.8rem;
    font-weight: 900;
    letter-spacing: 0.05em;
    transition: color 0.4s;
  }
  #perception-conf {
    font-family: var(--font-hud);
    font-size: 0.8rem;
    color: var(--dim);
    margin-top: 4px;
  }

  #active-link-value {
    font-family: var(--font-hud);
    font-size: 2.2rem;
    color: var(--accent);
    letter-spacing: 0.08em;
  }
  #hw-status {
    font-family: var(--font-hud);
    font-size: 0.75rem;
    margin-top: 6px;
  }

  #reward-value {
    font-family: var(--font-hud);
    font-size: 2.2rem;
    letter-spacing: 0.05em;
    transition: color 0.4s;
  }
  #vqoe-value {
    font-family: var(--font-hud);
    font-size: 0.85rem;
    color: var(--dim);
    margin-top: 4px;
  }

  /* ── Q-values ── */
  .q-row {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 10px;
  }
  .q-label {
    font-family: var(--font-hud);
    font-size: 0.75rem;
    color: var(--dim);
    width: 80px;
  }
  .q-bar-track {
    flex: 1;
    height: 8px;
    background: var(--border);
    border-radius: 4px;
    overflow: hidden;
  }
  .q-bar-fill {
    height: 100%;
    border-radius: 4px;
    transition: width 0.5s ease;
  }
  .q-bar-fill.sat { background: var(--accent); }
  .q-bar-fill.cell { background: var(--green); }
  .q-num {
    font-family: var(--font-hud);
    font-size: 0.75rem;
    width: 52px;
    text-align: right;
    color: var(--text);
  }

  /* ── History table ── */
  .span-3 { grid-column: span 3; }
  .span-2 { grid-column: span 2; }

  #history-table {
    width: 100%;
    border-collapse: collapse;
    font-family: var(--font-hud);
    font-size: 0.72rem;
  }
  #history-table th {
    color: var(--dim);
    text-align: left;
    padding: 4px 8px;
    border-bottom: 1px solid var(--border);
    letter-spacing: 0.1em;
    font-weight: normal;
  }
  #history-table td {
    padding: 5px 8px;
    border-bottom: 1px solid rgba(26,45,69,0.5);
  }
  #history-table tr:first-child td { color: var(--accent); }

  /* ── Chaos controls ── */
  .chaos-row {
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
    align-items: center;
    margin-top: 6px;
  }
  .chaos-row label {
    font-family: var(--font-hud);
    font-size: 0.72rem;
    color: var(--dim);
  }
  input[type=range] {
    accent-color: var(--accent);
    width: 120px;
  }
  button {
    font-family: var(--font-hud);
    font-size: 0.72rem;
    letter-spacing: 0.1em;
    padding: 6px 14px;
    border: 1px solid var(--accent);
    background: transparent;
    color: var(--accent);
    border-radius: 4px;
    cursor: pointer;
    transition: background 0.2s, color 0.2s;
  }
  button:hover { background: var(--accent); color: var(--bg); }
  button.danger { border-color: var(--red); color: var(--red); }
  button.danger:hover { background: var(--red); color: var(--bg); }
  #chaos-feedback {
    font-family: var(--font-hud);
    font-size: 0.7rem;
    color: var(--amber);
    margin-top: 6px;
    min-height: 16px;
  }

  /* ── Mini spark chart ── */
  canvas { width: 100%; height: 80px; display: block; }

  /* ── Error banner ── */
  #error-banner {
    display: none;
    background: rgba(255,51,85,0.1);
    border: 1px solid var(--red);
    border-radius: 6px;
    padding: 10px 16px;
    font-family: var(--font-hud);
    font-size: 0.75rem;
    color: var(--red);
    margin-bottom: 16px;
  }

  /* ── Pulse animation for active state ── */
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:0.5} }
  .pulsing { animation: pulse 2s infinite; }
</style>
</head>
<body>

<div id="error-banner"></div>

<header>
  <div class="logo">AEGIS<span>-</span>WAN <span>// EDGE AI ROUTING</span></div>
  <div id="poll-ticker">ROUND <b id="round-num">—</b> &nbsp;|&nbsp; LAST POLL <b id="last-poll">—</b></div>
</header>

<div class="grid">

  <!-- Perception -->
  <div class="panel">
    <div class="panel-label">// Perception Layer</div>
    <div id="perception-value">—</div>
    <div id="perception-conf">CONFIDENCE: —</div>
  </div>

  <!-- Active Link -->
  <div class="panel">
    <div class="panel-label">// Active WAN Link</div>
    <div id="active-link-value">—</div>
    <div id="hw-status">HW VERIFY: —</div>
  </div>

  <!-- Reward -->
  <div class="panel">
    <div class="panel-label">// Last Reward (R)</div>
    <div id="reward-value">—</div>
    <div id="vqoe-value">vQoE SCORE: —</div>
  </div>

  <!-- Q-Values -->
  <div class="panel">
    <div class="panel-label">// CMAB Q-Values</div>
    <div class="q-row">
      <div class="q-label">SATELLITE</div>
      <div class="q-bar-track"><div class="q-bar-fill sat" id="q-sat-bar" style="width:0%"></div></div>
      <div class="q-num" id="q-sat-num">—</div>
    </div>
    <div class="q-row">
      <div class="q-label">5G</div>
      <div class="q-bar-track"><div class="q-bar-fill cell" id="q-5g-bar" style="width:0%"></div></div>
      <div class="q-num" id="q-5g-num">—</div>
    </div>
    <div style="font-family:var(--font-hud);font-size:0.65rem;color:var(--dim);margin-top:8px;">
      PULLS: SAT=<span id="n-sat">0</span> &nbsp; 5G=<span id="n-5g">0</span>
    </div>
  </div>

  <!-- Reward Sparkline -->
  <div class="panel span-2">
    <div class="panel-label">// Reward History</div>
    <canvas id="reward-chart"></canvas>
  </div>

  <!-- Chaos Engineering -->
  <div class="panel span-3">
    <div class="panel-label">// Chaos Engineering Sandbox</div>
    <div class="chaos-row">
      <label>SAT HEALTH</label>
      <input type="range" id="sat-health" min="0" max="100" value="90">
      <span id="sat-health-val" style="font-family:var(--font-hud);font-size:0.72rem;width:30px">90</span>

      <label>5G HEALTH</label>
      <input type="range" id="fg-health" min="0" max="100" value="90">
      <span id="fg-health-val" style="font-family:var(--font-hud);font-size:0.72rem;width:30px">90</span>

      <button onclick="injectChaos('Satellite')">⚡ DEGRADE SAT</button>
      <button onclick="injectChaos('5G')">⚡ DEGRADE 5G</button>
      <button class="danger" onclick="injectChaos('both')">☠ KILL BOTH</button>
      <button onclick="restoreAll()">↺ RESTORE</button>
    </div>
    <div id="chaos-feedback"></div>
  </div>

  <!-- Decision History -->
  <div class="panel span-3">
    <div class="panel-label">// Decision Log (last 10)</div>
    <table id="history-table">
      <thead>
        <tr>
          <th>ROUND</th><th>PERCEPTION</th><th>CONF</th>
          <th>ACTION</th><th>SWITCHED</th><th>vQoE</th>
          <th>REWARD</th><th>HW</th>
        </tr>
      </thead>
      <tbody id="history-body"></tbody>
    </table>
  </div>

</div><!-- /grid -->

<script>
const POLL_MS = 2000;
let rewardHistory = [];

// ── Slider labels ─────────────────────────────────────────────────────────────
// BUG-1 FIX (slider IDs): HTML/CSS IDs cannot start with a digit — '5g-health'
// caused getElementById to return null in all browsers, silently breaking the
// 5G slider label update and sending health:NaN to the chaos injection API.
// Renamed the element to 'fg-health' / 'fg-health-val' to fix.
document.getElementById('sat-health').addEventListener('input', e => {
  document.getElementById('sat-health-val').textContent = e.target.value;
});
document.getElementById('fg-health').addEventListener('input', e => {
  document.getElementById('fg-health-val').textContent = e.target.value;
});

// ── Chaos injection ───────────────────────────────────────────────────────────
async function injectChaos(target) {
  const satH = parseInt(document.getElementById('sat-health').value);
  const fgH  = parseInt(document.getElementById('fg-health').value);  // BUG-1 FIX: was '5g-health' (invalid ID, starts with digit → always null → NaN)
  const fb   = document.getElementById('chaos-feedback');
  const ip   = window._systemIp || '10.0.0.1';

  const calls = [];
  if (target === 'Satellite' || target === 'both') {
    calls.push(fetch(`/api/chaos/${ip}/Satellite`, {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({health: target === 'both' ? 5 : satH})
    }));
  }
  if (target === '5G' || target === 'both') {
    calls.push(fetch(`/api/chaos/${ip}/5G`, {
      method: 'POST',
      headers: {'Content-Type':'application/json'},
      body: JSON.stringify({health: target === 'both' ? 5 : fgH})
    }));
  }
  try {
    await Promise.all(calls);
    fb.textContent = `⚡ Injected chaos → ${target} at ${new Date().toLocaleTimeString()}`;
  } catch(e) {
    fb.textContent = `ERROR: ${e.message}`;
  }
}

async function restoreAll() {
  const ip = window._systemIp || '10.0.0.1';
  await Promise.all([
    fetch(`/api/chaos/${ip}/Satellite`, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({health:95})}),
    fetch(`/api/chaos/${ip}/5G`,        {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({health:95})}),
  ]);
  document.getElementById('chaos-feedback').textContent = '↺ Restored both links to health=95';
}

// ── Perception colour ─────────────────────────────────────────────────────────
function perceptionColor(label) {
  if (label === 'Stable')    return 'var(--green)';
  if (label === 'Degrading') return 'var(--amber)';
  if (label === 'Failing')   return 'var(--red)';
  return 'var(--dim)';
}

// ── Mini spark chart ──────────────────────────────────────────────────────────
function drawSparkline() {
  const canvas = document.getElementById('reward-chart');
  const ctx    = canvas.getContext('2d');
  canvas.width  = canvas.offsetWidth;
  canvas.height = 80;
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  if (rewardHistory.length < 2) return;

  const vals = rewardHistory.slice(-60);
  const mn   = Math.min(...vals);
  const mx   = Math.max(...vals);
  const range= mx - mn || 1;
  const toY  = v => H - ((v - mn) / range) * (H - 8) - 4;
  const toX  = i => (i / (vals.length - 1)) * W;

  // Zero line
  const zy = toY(0);
  ctx.strokeStyle = 'rgba(74,106,138,0.4)';
  ctx.lineWidth = 1;
  ctx.setLineDash([4, 4]);
  ctx.beginPath(); ctx.moveTo(0, zy); ctx.lineTo(W, zy); ctx.stroke();
  ctx.setLineDash([]);

  // Gradient fill
  const grad = ctx.createLinearGradient(0, 0, 0, H);
  grad.addColorStop(0,   'rgba(0,212,255,0.3)');
  grad.addColorStop(1,   'rgba(0,212,255,0.0)');

  ctx.beginPath();
  vals.forEach((v, i) => i === 0 ? ctx.moveTo(toX(i), toY(v)) : ctx.lineTo(toX(i), toY(v)));
  ctx.strokeStyle = 'var(--accent)';
  ctx.lineWidth   = 2;
  ctx.stroke();

  ctx.lineTo(toX(vals.length-1), H);
  ctx.lineTo(toX(0), H);
  ctx.closePath();
  ctx.fillStyle = grad;
  ctx.fill();
}

// ── Main poll ─────────────────────────────────────────────────────────────────
async function poll() {
  try {
    const resp = await fetch('/api/state');
    const d    = await resp.json();

    // Error banner
    const eb = document.getElementById('error-banner');
    if (d.error) { eb.style.display = 'block'; eb.textContent = '⚠ ' + d.error; }
    else           eb.style.display = 'none';

    window._systemIp = d.system_ip;

    // Header
    document.getElementById('round-num').textContent  = d.poll_count || '—';
    document.getElementById('last-poll').textContent  =
      d.last_poll_ts ? new Date(d.last_poll_ts * 1000).toLocaleTimeString() : '—';

    // Perception
    const pEl = document.getElementById('perception-value');
    pEl.textContent  = d.perception_label || '—';
    pEl.style.color  = perceptionColor(d.perception_label);
    document.getElementById('perception-conf').textContent =
      d.perception_conf != null ? `CONFIDENCE: ${(d.perception_conf*100).toFixed(1)}%` : '';

    // Active link
    document.getElementById('active-link-value').textContent = d.current_action || '—';
    const hwEl = document.getElementById('hw-status');
    if (d.current_action) {
      hwEl.textContent  = d.hardware_ok ? 'HW VERIFY: ✓ APPLIED' : 'HW VERIFY: ✗ FAILED';
      hwEl.style.color  = d.hardware_ok ? 'var(--green)' : 'var(--red)';
    }

    // Reward
    const rEl = document.getElementById('reward-value');
    const r   = d.last_reward;
    rEl.textContent = r != null ? (r >= 0 ? '+' : '') + r.toFixed(2) : '—';
    rEl.style.color = r > 0 ? 'var(--green)' : r < 0 ? 'var(--red)' : 'var(--text)';
    document.getElementById('vqoe-value').textContent =
      d.last_vqoe != null ? `vQoE SCORE: ${d.last_vqoe.toFixed(2)}` : '';

    if (r != null) { rewardHistory.push(r); if (rewardHistory.length > 200) rewardHistory.shift(); }
    drawSparkline();

    // Q-values
    const as = d.agent_status || {};
    const qv = as.q_values || {};
    const qSat = qv['Satellite'] || 0;
    const q5g  = qv['5G']  || 0;
    const qMax = Math.max(Math.abs(qSat), Math.abs(q5g), 1);
    document.getElementById('q-sat-num').textContent = qSat.toFixed(2);
    document.getElementById('q-5g-num').textContent  = q5g.toFixed(2);
    document.getElementById('q-sat-bar').style.width = Math.max(0,(qSat/qMax)*100) + '%';
    document.getElementById('q-5g-bar').style.width  = Math.max(0,(q5g/qMax)*100) + '%';
    const nc = as.n_counts || {};
    document.getElementById('n-sat').textContent = nc['Satellite'] || 0;
    document.getElementById('n-5g').textContent  = nc['5G']  || 0;

    // History table
    const hist = (as.history || []).slice().reverse().slice(0, 10);
    const tbody = document.getElementById('history-body');
    tbody.innerHTML = hist.map(h => `
      <tr>
        <td>${h.t}</td>
        <td style="color:${perceptionColor(h.perception_label)}">${h.perception_label}</td>
        <td>${(h.perception_conf*100).toFixed(0)}%</td>
        <td style="color:var(--accent)">${h.action}</td>
        <td style="color:${h.switched ? 'var(--amber)' : 'var(--dim)'}">${h.switched ? 'YES' : 'no'}</td>
        <td>${h.vqoe_raw.toFixed(2)}</td>
        <td style="color:${h.reward>=0 ? 'var(--green)':'var(--red)'}">${h.reward >= 0 ? '+' : ''}${h.reward.toFixed(2)}</td>
        <td style="color:${h.hardware_ok ? 'var(--green)':'var(--red)'}">${h.hardware_ok ? '✓' : '✗'}</td>
      </tr>
    `).join('');

  } catch(e) {
    console.warn('Poll error:', e);
  }
}

poll();
setInterval(poll, POLL_MS);
window.addEventListener('resize', drawSparkline);
</script>
</body>
</html>
"""

@app.route("/")
def dashboard():
    return render_template_string(DASHBOARD_HTML)

@app.route("/api/state")
def api_state():
    with _state_lock:
        return jsonify(dict(_shared))

@app.route("/api/chaos/<system_ip>/<link_type>", methods=["POST"])
def api_chaos(system_ip, link_type):
    """Proxy chaos injection to the simulation — called by the dashboard buttons."""
    import flask
    payload = flask.request.get_json(silent=True) or {"health": 10}
    try:
        resp = requests.post(
            f"{API_BASE}/sim/control/health/{system_ip}/{link_type}",
            json=payload,
            timeout=REQUEST_TIMEOUT,
        )
        return jsonify({"status": "ok", "sim_response": resp.json()}), 200
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("  AEGIS-WAN — Main Engine Starting")
    print("=" * 60)
    print(f"  Simulation API : {API_BASE}")
    print(f"  Dashboard      : http://localhost:{DASHBOARD_PORT}")
    print(f"  Poll interval  : {POLL_INTERVAL}s")
    print("=" * 60)

    # Start polling loop in background thread
    t = threading.Thread(target=polling_loop, daemon=True)
    t.start()

    # Serve dashboard (blocking)
    app.run(host="0.0.0.0", port=DASHBOARD_PORT, debug=False)
