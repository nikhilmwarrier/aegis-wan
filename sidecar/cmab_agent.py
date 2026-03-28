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
W_PERF = 0.7     # Performance weight
W_COST = 0.3     # Cost weight

# Static cost map — Satellite costs more (bandwidth billing on remote sites)
LINK_COST = {
    "Satellite": 1.0,
    "5G":        0.6,
}

# Switching penalty — discourages flapping between links
SWITCH_PENALTY = 5.0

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
        switch_penalty: float= SWITCH_PENALTY,
        ucb_c: float         = UCB_C,
        history_maxlen: int  = 200,
    ):
        self.w_perf         = w_perf
        self.w_cost         = w_cost
        self.switch_penalty = switch_penalty
        self.ucb_c          = ucb_c

        # UCB statistics — one entry per action
        self.q_values  = {a: 0.0 for a in ACTIONS}   # Average reward
        self.n_counts  = {a: 0   for a in ACTIONS}   # Pull count
        self.t         = 0                            # Total rounds

        self.last_action: Optional[str] = None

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
        """
        P   = min(vqoe_score * VQOE_SCALE, 100.0)   # Normalise to 0-100
        C   = LINK_COST[action]
        eta = self.switch_penalty if (
            self.last_action is not None and action != self.last_action
        ) else 0.0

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

    # Simulate 10 rounds: Satellite degrading, 5G healthy
    import random
    for i in range(10):
        action = agent.select_action()
        # Simulate: Satellite gives poor QoE when degrading, 5G gives good QoE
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
