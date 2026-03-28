import requests
import csv
import random
import time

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

def _resolve_active_link_from_vsmart(vsmart_data: list) -> str:
    """
    Derives the active physical link name from the already-polled vsmart
    policy list. Mirrors features 22-24 (active color one-hot) of the
    24-D state vector — single source of truth, no extra API calls.

    Expects the bare data list (i.e. the value of response["data"]),
    NOT the full {"data": [...]} response dict.
    """
    active_policy = next((p for p in vsmart_data if p.get("isPolicyActivated")), None)
    if active_policy:
        color = active_policy.get("preferredColor", "default")
        if color == "biz-internet":
            return "Satellite"
        elif color == "cellular":
            return "5G"
    return random.choice(["Satellite", "5G"])  # Fallback for edge cases only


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
            # This only triggers if Flask is permanently unavailable — a healthy
            # run with 3,000 samples and occasional transient errors will never
            # approach MAX_ATTEMPTS (30,000).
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
                    timeout=REQUEST_TIMEOUT  # GAP-5 FIX
                )
                pre_vsmart_resp.raise_for_status()
                pre_vsmart_data = pre_vsmart_resp.json().get("data", [])

                active_link = _resolve_active_link_from_vsmart(pre_vsmart_data)
                backup_link = "5G" if active_link == "Satellite" else "Satellite"

                # C. Inject Chaos into the Router
                r1 = requests.post(
                    f"{API_BASE}/sim/control/health/{system_ip}/{active_link}",
                    json={"health": active_health},
                    timeout=REQUEST_TIMEOUT  # GAP-5 FIX
                )
                r1.raise_for_status()

                r2 = requests.post(
                    f"{API_BASE}/sim/control/health/{system_ip}/{backup_link}",
                    json={"health": backup_health},
                    timeout=REQUEST_TIMEOUT  # GAP-5 FIX
                )
                r2.raise_for_status()

                # D. Poll ALL telemetry POST-injection so the entire feature space
                #    reflects the same injected network state.
                #
                #    Argument shape contract for construct_tensor():
                #      approute_json  — full {"data": [...]} response dict
                #      tloc_json      — full {"header":..., "data": [...]} response dict
                #      qos_json       — full {"data": [...]} response dict
                #      vsmart_json    — full {"data": [...]} response dict
                #    All four are passed as the complete .json() object so
                #    StateBuilder receives a consistent, uniformly-wrapped input.
                tloc_resp = requests.get(
                    f"{API_BASE}/dataservice/device/tloc?deviceId={system_ip}",
                    timeout=REQUEST_TIMEOUT  # GAP-5 FIX
                )
                tloc_resp.raise_for_status()
                tloc_json = tloc_resp.json()

                approute_resp = requests.post(
                    f"{API_BASE}/dataservice/statistics/approute",
                    timeout=REQUEST_TIMEOUT  # GAP-5 FIX
                )
                approute_resp.raise_for_status()
                approute_json = approute_resp.json()

                qos_resp = requests.post(
                    f"{API_BASE}/dataservice/statistics/qos/aggregation",
                    timeout=REQUEST_TIMEOUT  # GAP-5 FIX
                )
                qos_resp.raise_for_status()
                qos_json = qos_resp.json()

                # vsmart polled POST-injection so features 21-24 match the
                # injected world, not the pre-injection policy snapshot.
                vsmart_resp = requests.get(
                    f"{API_BASE}/dataservice/template/policy/vsmart",
                    timeout=REQUEST_TIMEOUT  # GAP-5 FIX
                )
                vsmart_resp.raise_for_status()
                vsmart_json = vsmart_resp.json()  # Full dict, NOT .get("data", [])

                # E. Build Tensor via the Official Pipeline and Save
                state_tensor = builder.construct_tensor(
                    approute_json, tloc_json, qos_json, vsmart_json
                )
                vector_list = state_tensor.flatten().tolist()

                if len(vector_list) != 24:
                    print(f"[WARN] Unexpected tensor length {len(vector_list)} at attempt {i} — skipping row.")
                    continue  # written_count NOT incremented — class balance preserved

                writer.writerow(vector_list + [target_class])
                written_count += 1  # Only increment on a confirmed clean write

                # GAP-2 FIX: Flush write buffer at every progress milestone.
                # Bounds KeyboardInterrupt data loss to at most FLUSH_INTERVAL rows.
                if written_count % FLUSH_INTERVAL == 0:
                    f.flush()
                    print(f"Harvested {written_count} / {SAMPLES_TO_GENERATE} records...")

            # GAP-4 FIX: Broaden the exception catch beyond HTTPError.
            #
            # Previous code only caught requests.HTTPError (4xx/5xx responses).
            # If Flask crashes mid-run, requests raises ConnectionError (port
            # refused), not HTTPError — this was an uncaught exception that
            # terminated the entire process with no [FATAL] diagnostic and
            # bypassed the MAX_ATTEMPTS safety machinery entirely.
            #
            # requests.Timeout is now also caught explicitly: without timeout=
            # arguments on every call (GAP-5), a hung Flask would block forever
            # on a single request; with timeouts set, Timeout becomes the error
            # class raised and must be handled here to enable graceful retry.
            #
            # All three exception types receive the same treatment: log, backoff,
            # skip the row (written_count NOT incremented, class balance preserved),
            # and let MAX_ATTEMPTS decide when to give up.
            except (requests.HTTPError, requests.ConnectionError, requests.Timeout) as e:
                error_type = type(e).__name__
                print(f"[WARN] {error_type} at attempt {i}: {e} — skipping row.")
                # GAP-3 FIX: Brief backoff to avoid hammering a recovering Flask.
                time.sleep(RETRY_BACKOFF_SECONDS)
                continue  # written_count NOT incremented

        # Final flush: guarantees the last partial batch is committed to disk
        # even if written_count never hit a FLUSH_INTERVAL boundary on exit.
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