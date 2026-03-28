"""
Aegis-WAN — Contextual Multi-Armed Bandit (CMAB) Agent
========================================================
Implements the UCB decision-making brain described in AEGIS_WAN_Context.md §2.

Reward function:
    R = (W_perf × P) - (W_cost × C) - η

    P  = vqoe_score  (0–100, from POST /dataservice/statistics/approute)
    C  = link cost   (static map: Satellite=1.0, 5G=0.6)
    η  = switching penalty (applied when action differs from last action)

The agent maintains per-action UCB statistics and selects the link that
maximises the upper confidence bound — balancing exploitation of the
known-good link with exploration of the alternative.

The perception model output (Stable/Degrading/Failing) is logged alongside
every decision as context — it does not gate actions but informs the reward
weighting and is surfaced in the dashboard.
"""

import math
import time
from collections import deque
from typing import Optional

# ── Constants (tunable) ───────────────────────────────────────────────────────

ACTIONS = ["Satellite", "5G"]

# Reward function weights (§2)
# FIX: W_COST raised from 0.3 → 3.0 so the cost delta between Satellite and 5G
# is meaningful relative to the switching penalty.
# With W_COST=0.3: cost delta = 0.3 × (1.0-0.6) = 0.12 — far below η=5.0, so
# the agent could never justify switching even when 5G is cheaper.
# With W_COST=3.0: cost delta = 3.0 × 0.4 = 1.20, which exceeds the
# cheap-direction penalty (SWITCH_PENALTY_TO_CHEAP=1.0), making 5G strictly
# preferred at equal performance once the first switch has been absorbed.
W_PERF = 0.7     # Performance weight
W_COST = 3.0     # Cost weight (raised from 0.3 — see note above)

# Static cost map — Satellite costs more (bandwidth billing on remote sites)
LINK_COST = {
    "Satellite": 1.0,
    "5G":        0.6,
}

# Asymmetric switching penalties (§2 — replaces flat SWITCH_PENALTY=5.0)
# FIX: A flat 5.0 penalty for any switch completely overpowered the 0.12 cost
# delta, locking the agent on whichever link it started on indefinitely.
# Asymmetric penalties apply directional friction:
#   • Expensive → Cheap (Satellite → 5G): low penalty (1.0) — easy to escape
#     the costly link; friction should be low to encourage cost-saving moves.
#   • Cheap → Expensive (5G → Satellite): high penalty (5.0) — resist moving
#     back to the expensive link unless performance genuinely demands it.
# This means the penalty now works WITH the cost signal rather than against it.
SWITCH_PENALTY_TO_CHEAP     = 1.0   # η when switching to a lower-cost link
SWITCH_PENALTY_TO_EXPENSIVE = 5.0   # η when switching to a higher-cost link

# UCB exploration constant — higher = more exploration
UCB_C = 2.0

# vQoE normalisation — scores arrive as 0–10 from vManage, scale to 0–100
VQOE_SCALE = 10.0


# ── CMAB Agent ────────────────────────────────────────────────────────────────

class CMABAgent:
    """
    Upper Confidence Bound (UCB1) agent for dual-WAN link selection.

    State is contextual (24-D tensor + perception label) but the UCB
    statistics are maintained globally across states — appropriate for
    a two-action problem where the context already conditions the reward
    signal via the perception model output.
    """

    def __init__(
        self,
        w_perf: float        = W_PERF,
        w_cost: float        = W_COST,
        switch_penalty_to_cheap: float     = SWITCH_PENALTY_TO_CHEAP,
        switch_penalty_to_expensive: float = SWITCH_PENALTY_TO_EXPENSIVE,
        ucb_c: float         = UCB_C,
        history_maxlen: int  = 200,
    ):
        self.w_perf                     = w_perf
        self.w_cost                     = w_cost
        self.switch_penalty_to_cheap    = switch_penalty_to_cheap
        self.switch_penalty_to_expensive= switch_penalty_to_expensive
        self.ucb_c                      = ucb_c

        # UCB statistics — one entry per action
        self.q_values  = {a: 0.0 for a in ACTIONS}   # Average reward
        self.n_counts  = {a: 0   for a in ACTIONS}   # Pull count
        self.t         = 0                            # Total rounds

        # FIX: Seed last_action to "5G" (the cheaper link) so the high
        # SWITCH_PENALTY_TO_EXPENSIVE (5.0) immediately discourages moving to
        # Satellite on round 1. This anchors the agent on the cost-optimal
        # default rather than whichever arm happens to be tried first.
        self.last_action: Optional[str] = "5G"

        # Rolling history for dashboard display
        self.history = deque(maxlen=history_maxlen)

    # ── Core UCB logic ────────────────────────────────────────────────────────

    def _ucb_score(self, action: str) -> float:
        """UCB1 score = exploitation term + exploration bonus."""
        n = self.n_counts[action]
        if n == 0:
            return float("inf")  # Force-try every action at least once
        exploitation = self.q_values[action]
        exploration  = self.ucb_c * math.sqrt(math.log(self.t) / n)
        return exploitation + exploration

    def select_action(self) -> str:
        """
        Choose the link with the highest UCB score.
        On the very first two rounds (n=0 for each), actions are tried
        in order: Satellite first, then 5G.
        """
        self.t += 1
        scores = {a: self._ucb_score(a) for a in ACTIONS}
        action = max(scores, key=lambda a: scores[a])
        return action

    def compute_reward(
        self,
        action: str,
        vqoe_score: float,
        perception_label: str,
    ) -> float:
        """
        Compute R = (W_perf × P) - (W_cost × C) - η

        vqoe_score  : raw score from vManage (0–10 scale → normalised to 0–100)

        η is now asymmetric:
          • Switching to a cheaper link  → η = SWITCH_PENALTY_TO_CHEAP    (1.0)
          • Switching to a costlier link → η = SWITCH_PENALTY_TO_EXPENSIVE (5.0)
          • No switch                    → η = 0.0
        This ensures the penalty works WITH the cost signal: escaping an expensive
        link is easy, returning to it is hard.
        """
        P = min(vqoe_score * VQOE_SCALE, 100.0)   # Normalise to 0-100
        C = LINK_COST[action]

        # Asymmetric switching penalty
        if self.last_action is not None and action != self.last_action:
            switching_to_cheaper = LINK_COST[action] < LINK_COST[self.last_action]
            eta = self.switch_penalty_to_cheap if switching_to_cheaper \
                  else self.switch_penalty_to_expensive
        else:
            eta = 0.0

        reward = (self.w_perf * P) - (self.w_cost * C) - eta
        return reward

    def update(
        self,
        action: str,
        vqoe_score: float,
        perception_class: int,
        perception_label: str,
        perception_conf: float,
        hardware_ok: bool = True,
    ) -> float:
        """
        Update Q-value for the taken action using incremental mean.
        Apply a severe penalty if closed-loop hardware verification failed (§4).

        Returns the reward that was applied.
        """
        reward = self.compute_reward(action, vqoe_score, perception_label)

        # Closed-loop verification failure → severe penalty (§4)
        if not hardware_ok:
            reward = -100.0

        # Incremental mean update: Q(a) ← Q(a) + (1/n) × (R - Q(a))
        self.n_counts[action] += 1
        n = self.n_counts[action]
        self.q_values[action] += (reward - self.q_values[action]) / n

        # Record to history
        self.history.append({
            "t"                 : self.t,
            "timestamp"         : time.time(),
            "action"            : action,
            "prev_action"       : self.last_action,
            "switched"          : self.last_action is not None and action != self.last_action,
            "vqoe_raw"          : vqoe_score,
            "reward"            : reward,
            "q_satellite"       : self.q_values["Satellite"],
            "q_5g"              : self.q_values["5G"],
            "n_satellite"       : self.n_counts["Satellite"],
            "n_5g"              : self.n_counts["5G"],
            "perception_class"  : perception_class,
            "perception_label"  : perception_label,
            "perception_conf"   : perception_conf,
            "hardware_ok"       : hardware_ok,
        })

        self.last_action = action
        return reward

    # ── Status snapshot (for dashboard / logging) ─────────────────────────────

    def status(self) -> dict:
        """Returns a JSON-serialisable snapshot of the agent's current state."""
        ucb_scores = {a: self._ucb_score(a) for a in ACTIONS}
        return {
            "total_rounds"  : self.t,
            "last_action"   : self.last_action,
            "q_values"      : dict(self.q_values),
            "n_counts"      : dict(self.n_counts),
            "ucb_scores"    : ucb_scores,
            "preferred_link": max(self.q_values, key=lambda a: self.q_values[a])
                              if self.t > 0 else "Unknown",
            "history"       : list(self.history),
        }

    def recent_history(self, n: int = 50) -> list:
        """Last N decision records — used by the dashboard for live charts."""
        return list(self.history)[-n:]


# ── Smoke test ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("Running CMAB agent smoke test...")
    agent = CMABAgent()

    # Confirm asymmetric penalty math before live run:
    # At equal performance (P=100), staying on 5G vs switching to Satellite:
    #   R(5G, no switch)  = 0.7×100 - 3.0×0.6 - 0.0  = 68.2
    #   R(Sat, switch)    = 0.7×100 - 3.0×1.0 - 5.0   = 62.0  ← high penalty blocks it
    # Switching from Sat → 5G:
    #   R(5G, switch)     = 0.7×100 - 3.0×0.6 - 1.0   = 67.2  ← low penalty allows it
    print("\n  [MATH CHECK] Reward at P=100, no prior action:")
    r_5g  = 0.7*100 - 3.0*0.6 - 0.0
    r_sat = 0.7*100 - 3.0*1.0 - 0.0
    print(f"    R(5G,  no switch) = {r_5g:.1f}")
    print(f"    R(Sat, no switch) = {r_sat:.1f}")
    print(f"    5G advantage      = {r_5g - r_sat:.1f} points")
    print(f"    Switch Sat→5G penalty = {SWITCH_PENALTY_TO_CHEAP:.1f}  (delta still +{r_5g - r_sat - SWITCH_PENALTY_TO_CHEAP:.1f} after penalty)")
    print(f"    Switch 5G→Sat penalty = {SWITCH_PENALTY_TO_EXPENSIVE:.1f} (delta      {r_sat - r_5g - SWITCH_PENALTY_TO_EXPENSIVE:.1f} after penalty)")

    # Simulate 10 rounds: Satellite degrading, 5G healthy
    import random
    print("\n  [SIMULATION] 10 rounds: Satellite degrading, 5G healthy")
    for i in range(10):
        action = agent.select_action()
        if action == "Satellite":
            vqoe = random.uniform(1.0, 4.0)   # Poor
        else:
            vqoe = random.uniform(7.0, 9.5)   # Good

        reward = agent.update(
            action           = action,
            vqoe_score       = vqoe,
            perception_class = 1,
            perception_label = "Degrading",
            perception_conf  = 0.85,
            hardware_ok      = True,
        )
        print(
            f"  Round {i+1:>2}: action={action:10s}  vqoe={vqoe:.2f}  "
            f"reward={reward:+.2f}  "
            f"Q(Sat)={agent.q_values['Satellite']:+.2f}  "
            f"Q(5G)={agent.q_values['5G']:+.2f}"
        )

    status = agent.status()
    print(f"\n  Preferred link after 10 rounds: {status['preferred_link']}")
    print(f"  Total rounds: {status['total_rounds']}")