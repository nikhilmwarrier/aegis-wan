import requests
import csv
import random
import time
import json

# Import the exact StateBuilder used in the Edge Agent (Guarantees 100% Parity)
from statebuilder import StateBuilder

# ==========================================
# CONFIGURATION
# ==========================================

API_BASE = "http://127.0.0.1:8000"
DATASET_FILE = "aegis_training_data.csv"
SAMPLES_TO_GENERATE = 3000  # Increased for better PyTorch convergence

# GAP-1 FIX: Upper bound on total loop iterations.
# 10× headroom is generous even with frequent transient errors. If this ceiling
# is hit, Flask has almost certainly gone down permanently — abort rather than
# spin forever. Does not affect any normal run.
MAX_ATTEMPTS = SAMPLES_TO_GENERATE * 10

# GAP-2 FIX: Flush the CSV write buffer to disk every N rows.
# Python's file I/O buffers writes in-process; the OS only guarantees a flush
# on a clean `with` block exit. A KeyboardInterrupt mid-run silently discards
# whatever rows are in the buffer. Flushing every FLUSH_INTERVAL rows bounds
# worst-case data loss to at most FLUSH_INTERVAL rows.
FLUSH_INTERVAL = 300

# GAP-3 FIX: Brief sleep before retrying after any transient error.
# Prevents a tight spin-loop hammering a recovering Flask process.
RETRY_BACKOFF_SECONDS = 0.5

# GAP-5 FIX: Request-level timeout on every HTTP call.
# Without a timeout, a silently hung Flask process blocks the harvester
# indefinitely — the MAX_ATTEMPTS guard can never fire because `i` never
# increments past the one stuck request. (connect_timeout=5s, read_timeout=10s)
# These are conservative values; a healthy local Flask responds in <1ms.
REQUEST_TIMEOUT = (5, 10)

# ==========================================
# HELPERS
# ==========================================

# Architectural note: get_active_link_name() was removed entirely.
# It polled the deprecated /sim/overview endpoint (demoted to diagnostics-only
# per §7). Active link is now derived directly from the vsmart JSON that is
# already polled as part of the 24-D state pipeline, keeping chaos harvesting
# 100% consistent with live inference. The mapping logic
# (biz-internet → Satellite, cellular → 5G) is preserved exactly.

def _resolve_active_link_from_vsmart(vsmart_data: list):
    """
    Derives the active physical link name from the already-polled vsmart
    policy list. Mirrors features 22-24 (active color one-hot) of the
    24-D state vector — single source of truth, no extra API calls.

    Expects the bare data list (i.e. the value of response["data"]),
    NOT the full {"data": [...]} response dict.

    Returns "Satellite", "5G", or None.
    None signals the caller to skip the row entirely rather than guess —
    a random fallback would silently inject chaos into the wrong link and
    produce a mislabelled training row (label based on active_health but
    features reflecting backup_health instead).
    """
    active_policy = next((p for p in vsmart_data if p.get("isPolicyActivated")), None)
    if active_policy:
        color = active_policy.get("preferredColor", "default")
        if color == "biz-internet":
            return "Satellite"
        elif color == "cellular":
            return "5G"
    return None  # Unresolvable — caller must skip row, not guess


# ==========================================
# HARVESTER
# ==========================================

def run_chaos_harvest():
    print("[SYSTEM] Initializing Chaos Engineering Sandbox...")

    # 1. Resolve Target Device IP
    resp = requests.get(f"{API_BASE}/dataservice/device", timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    devices = resp.json().get("data", [])

    if not devices:
        print("[ERROR] No devices found in simulation. Is Flask running?")
        return

    system_ip = devices[0]["system_ip"]
    print(f"[SYSTEM] Locked onto target device: {system_ip}")

    builder = StateBuilder()

    with open(DATASET_FILE, mode='w', newline='') as f:
        writer = csv.writer(f)
        headers = [f"f_{i}" for i in range(24)] + ["label"]
        writer.writerow(headers)

        print(f"[SYSTEM] Harvesting {SAMPLES_TO_GENERATE} balanced records...")

        written_count = 0  # Tracks rows actually written, not iterations attempted
        i = 0

        while written_count < SAMPLES_TO_GENERATE:
            # GAP-1 FIX: Abort if total attempts exceed the safety ceiling.
            if i >= MAX_ATTEMPTS:
                print(
                    f"[FATAL] Reached MAX_ATTEMPTS ({MAX_ATTEMPTS}) with only "
                    f"{written_count}/{SAMPLES_TO_GENERATE} rows written. "
                    f"Flask may be permanently unavailable. Aborting."
                )
                break

            i += 1

            # A. Determine target class from written_count so skipped rows don't
            #    punch holes in the 0,1,2,0,1,2... sequence.
            target_class = written_count % 3
            if target_class == 0:    # STABLE
                active_health = random.randint(81, 100)
            elif target_class == 1:  # DEGRADING
                active_health = random.randint(41, 80)
            else:                    # FAILING
                active_health = random.randint(0, 40)

            backup_health = random.randint(0, 100)  # Backup link health is random noise

            try:
                # B. Poll vsmart PRE-injection to derive the currently active link.
                #    This result is used ONLY for routing the chaos injection target —
                #    it is NOT passed to construct_tensor().
                pre_vsmart_resp = requests.get(
                    f"{API_BASE}/dataservice/template/policy/vsmart",
                    timeout=REQUEST_TIMEOUT
                )
                pre_vsmart_resp.raise_for_status()
                pre_vsmart_data = pre_vsmart_resp.json().get("data", [])

                active_link = _resolve_active_link_from_vsmart(pre_vsmart_data)
                if active_link is None:
                    print(f"[WARN] Could not resolve active link at attempt {i} — no activated policy with known color. Skipping row.")
                    continue  # written_count NOT incremented — class balance preserved
                backup_link = "5G" if active_link == "Satellite" else "Satellite"

                # C. Inject Chaos into the Router
                r1 = requests.post(
                    f"{API_BASE}/sim/control/health/{system_ip}/{active_link}",
                    json={"health": active_health},
                    timeout=REQUEST_TIMEOUT
                )
                r1.raise_for_status()

                r2 = requests.post(
                    f"{API_BASE}/sim/control/health/{system_ip}/{backup_link}",
                    json={"health": backup_health},
                    timeout=REQUEST_TIMEOUT
                )
                r2.raise_for_status()

                # D. Poll ALL telemetry POST-injection so the entire feature space
                #    reflects the same injected network state.
                tloc_resp = requests.get(
                    f"{API_BASE}/dataservice/device/tloc?deviceId={system_ip}",
                    timeout=REQUEST_TIMEOUT
                )
                tloc_resp.raise_for_status()

                approute_resp = requests.post(
                    f"{API_BASE}/dataservice/statistics/approute",
                    json={"deviceId": system_ip},
                    timeout=REQUEST_TIMEOUT
                )
                approute_resp.raise_for_status()

                qos_resp = requests.post(
                    f"{API_BASE}/dataservice/statistics/qos/aggregation",
                    json={"deviceId": system_ip},
                    timeout=REQUEST_TIMEOUT
                )
                qos_resp.raise_for_status()

                # vsmart polled POST-injection so features 21-24 match the
                # injected world, not the pre-injection policy snapshot.
                vsmart_resp = requests.get(
                    f"{API_BASE}/dataservice/template/policy/vsmart",
                    timeout=REQUEST_TIMEOUT
                )
                vsmart_resp.raise_for_status()

                # E. Serialise to JSON strings before passing to StateBuilder.
                #
                # BUG-E FIX (CRITICAL): StateBuilder.construct_tensor() calls
                # json.loads() on all four arguments, expecting raw JSON strings.
                # The previous code passed resp.json() directly — a Python dict.
                # json.loads() raises TypeError when given a dict, which the
                # except block catches and handles by zeroing out ALL four data
                # sources. Every tensor in the entire 3,000-row dataset was
                # therefore built from default sentinel values only:
                #   f1-6:  0.5  (midpoint "unknown" — no live approute data)
                #   f7-8:  0.0  ("down" — no live TLOC data)
                #   f9-12: 0.0  (no QoS scalars)
                #   f13-20:[0,0,0,1, 0,0,0,1]  (constant Default one-hot)
                #   f21:   0.0  (no policy active)
                #   f22-24:[0,0,1]  (default color)
                # Labels were correctly assigned (0/1/2) but features were
                # constant noise. The MLP could not have learned anything from
                # this data regardless of architecture or training duration.
                #
                # Fix: wrap each resp.json() in json.dumps() to produce the
                # JSON string that StateBuilder's json.loads() call expects.
                # This is a one-line change per argument with zero runtime cost.
                state_tensor = builder.construct_tensor(
                    json.dumps(approute_resp.json()),
                    json.dumps(tloc_resp.json()),
                    json.dumps(qos_resp.json()),
                    json.dumps(vsmart_resp.json()),
                )
                vector_list = state_tensor.flatten().tolist()

                if len(vector_list) != 24:
                    print(f"[WARN] Unexpected tensor length {len(vector_list)} at attempt {i} — skipping row.")
                    continue  # written_count NOT incremented — class balance preserved

                writer.writerow(vector_list + [target_class])
                written_count += 1  # Only increment on a confirmed clean write

                # GAP-2 FIX: Flush write buffer at every progress milestone.
                if written_count % FLUSH_INTERVAL == 0:
                    f.flush()
                    print(f"Harvested {written_count} / {SAMPLES_TO_GENERATE} records...")

            # GAP-4 FIX: Catch all three request failure modes.
            # HTTPError   — 4xx/5xx HTTP response
            # ConnectionError — Flask crashed / port refused
            # Timeout     — Flask hung, request exceeded REQUEST_TIMEOUT
            # All three: log, backoff, skip row, let MAX_ATTEMPTS decide when to abort.
            except (requests.HTTPError, requests.ConnectionError, requests.Timeout) as e:
                error_type = type(e).__name__
                print(f"[WARN] {error_type} at attempt {i}: {e} — skipping row.")
                time.sleep(RETRY_BACKOFF_SECONDS)
                continue  # written_count NOT incremented

        # Final flush: commit any rows written since the last FLUSH_INTERVAL boundary.
        f.flush()

    if written_count == SAMPLES_TO_GENERATE:
        print(f"\n[SYSTEM] Success. High-variance dataset saved to {DATASET_FILE}")
    else:
        print(
            f"\n[SYSTEM] Partial dataset saved to {DATASET_FILE} "
            f"({written_count}/{SAMPLES_TO_GENERATE} rows). "
            f"Re-run or investigate Flask availability before training."
        )


if __name__ == "__main__":
    run_chaos_harvest()