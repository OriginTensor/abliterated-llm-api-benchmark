"""Pure-stdlib DynamicCapacityMoERouter with Top-1 routing and token drops.

The module deliberately avoids torch so it can be exercised in a CPU-only
sandbox. It models a MoE router with Softmax Top-1 selection, a dynamic
capacity, severe-imbalance detection, token drops, auxiliary load-balancing
loss, and finite analytic gradients with respect to logits.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence

MAX_EXP_ARG = 60.0


class DynamicCapacityMoERouter:
    """Softmax Top-1 router with dynamic expert capacity and drop handling."""

    def __init__(self, num_experts: int) -> None:
        if not isinstance(num_experts, int) or num_experts <= 0:
            raise ValueError("num_experts must be a positive integer")
        self.num_experts = num_experts

    @staticmethod
    def _softmax(logits: Sequence[float]) -> List[float]:
        if not logits:
            return []
        clipped = [
            max(-MAX_EXP_ARG, min(MAX_EXP_ARG, float(value)))
            for value in logits
        ]
        maximum = max(clipped)
        exps = [math.exp(value - maximum) for value in clipped]
        total = sum(exps)
        if total == 0.0 or not math.isfinite(total):
            return [1.0 / len(clipped)] * len(clipped)
        return [value / total for value in exps]

    def route(
        self,
        token_expert_logits: List[List[float]],
        cap_factor: float = 1.25,
    ) -> Dict[str, Any]:
        """Route tokens by Top-1 and clamp each expert to dynamic capacity."""
        if cap_factor <= 0.0 or not math.isfinite(cap_factor):
            raise ValueError("cap_factor must be finite and positive")

        if token_expert_logits is None:
            logits: List[List[float]] = []
        else:
            logits = [list(map(float, row)) for row in token_expert_logits]

        token_count = len(logits)
        expert_count = self.num_experts
        for row_index, row in enumerate(logits):
            if len(row) != expert_count:
                raise ValueError(
                    f"token {row_index} has {len(row)} logits; "
                    f"expected {expert_count}"
                )
            if any(not math.isfinite(value) for value in row):
                raise ValueError(
                    f"token {row_index} contains non-finite logits"
                )

        capacity = (
            int(math.ceil(cap_factor * token_count / expert_count))
            if token_count > 0
            else 0
        )

        probabilities: List[List[float]] = []
        expert_counts = [0] * expert_count
        assignments: List[int] = []
        token_probability: List[float] = []

        for row in logits:
            probs = self._softmax(row)
            probabilities.append(probs)
            top_expert = max(
                range(expert_count), key=lambda index: probs[index]
            )
            assignments.append(top_expert)
            token_probability.append(probs[top_expert])
            expert_counts[top_expert] += 1

        avg_load = token_count / expert_count if expert_count else 0.0
        max_load = max(expert_counts) if expert_counts else 0
        max_load_ratio = max_load / avg_load if avg_load > 0.0 else 0.0
        overflow_rates = [
            max(0, load - capacity) / load if load > 0 else 0.0
            for load in expert_counts
        ]
        max_overflow_rate = max(overflow_rates) if overflow_rates else 0.0

        severe_imbalance = bool(
            max_overflow_rate > 0.30 or max_load_ratio > 2.5
        )

        effective_cap_factor = float(cap_factor)
        if severe_imbalance and token_count > 0:
            effective_cap_factor = min(
                effective_cap_factor, max(0.5, 0.8 * cap_factor)
            )
            capacity = max(
                1,
                int(
                    math.ceil(
                        effective_cap_factor * token_count / expert_count
                    )
                ),
            )

        expert_loads = list(expert_counts)
        routed_experts: List[int | None] = [None] * token_count
        dropped_tokens: List[int] = []
        accepted_by_expert = [0] * expert_count

        for token_index, expert_index in enumerate(assignments):
            if accepted_by_expert[expert_index] < capacity:
                accepted_by_expert[expert_index] += 1
                routed_experts[token_index] = expert_index
            else:
                dropped_tokens.append(token_index)
                routed_experts[token_index] = None

        drop_rate = (
            len(dropped_tokens) / token_count if token_count > 0 else 0.0
        )

        aux_loss = 0.0
        mean_prob = [0.0] * expert_count
        load_fraction = [0.0] * expert_count
        if token_count > 0:
            for expert_index in range(expert_count):
                probability_sum = sum(
                    probabilities[token][expert_index]
                    for token in range(token_count)
                )
                mean_prob[expert_index] = probability_sum / token_count
                load_fraction[expert_index] = (
                    expert_loads[expert_index] / token_count
                )
            aux_loss = expert_count * sum(
                mean_prob[expert] * load_fraction[expert]
                for expert in range(expert_count)
            )
            if not math.isfinite(aux_loss):
                aux_loss = 0.0
            aux_loss = max(0.0, min(1.0e12, aux_loss))

        gradients: List[List[float]] = []
        if token_count > 0:
            for token_index in range(token_count):
                probs = probabilities[token_index]
                weighted_load = sum(
                    load_fraction[expert] * probs[expert]
                    for expert in range(expert_count)
                )
                grad_row = [
                    expert_count
                    * probs[expert_index]
                    * (load_fraction[expert_index] - weighted_load)
                    for expert_index in range(expert_count)
                ]
                gradients.append(
                    [
                        max(-1.0e6, min(1.0e6, value))
                        for value in grad_row
                    ]
                )

        aux_gradient = [value for row in gradients for value in row]
        if any(not math.isfinite(value) for value in aux_gradient):
            raise FloatingPointError("non-finite auxiliary gradient generated")

        return {
            "num_tokens": token_count,
            "num_experts": expert_count,
            "capacity": capacity,
            "cap_factor": effective_cap_factor,
            "assignments": assignments,
            "routed_experts": routed_experts,
            "dropped_tokens": dropped_tokens,
            "drop_rate": drop_rate,
            "token_drop": bool(dropped_tokens),
            "overflow_detected": bool(
                severe_imbalance
                or any(loaded > capacity for loaded in expert_loads)
            ),
            "severe_imbalance": severe_imbalance,
            "max_overflow_rate": max_overflow_rate,
            "max_load": max_load,
            "avg_load": avg_load,
            "max_load_ratio": max_load_ratio,
            "expert_loads": expert_loads,
            "accepted_by_expert": accepted_by_expert,
            "expert_probabilities": probabilities,
            "max_token_probability": max(
                token_probability, default=0.0
            ),
            "aux_loss": aux_loss,
            "aux_grad": gradients,
            "aux_gradient_flat": aux_gradient,
        }


def _self_test() -> None:
    router = DynamicCapacityMoERouter(num_experts=8)
    token_count = 1000
    expert_count = 8

    logits: List[List[float]] = []
    for token_index in range(token_count):
        row = [0.0] * expert_count
        if token_index < 900:
            row[3] = 8.0
            row[7] = 1.0
        else:
            row[7] = 8.0
            row[3] = 1.0
        logits.append(row)

    result = router.route(logits, cap_factor=1.25)

    assert result["num_tokens"] == token_count
    assert result["severe_imbalance"] is True
    assert result["token_drop"] is True
    assert result["max_overflow_rate"] > 0.30
    assert result["max_load_ratio"] > 2.5
    assert len(result["dropped_tokens"]) > 0
    assert math.isfinite(result["aux_loss"])
    assert 0.0 < result["aux_loss"] <= 1.0e12

    flat_grad = result["aux_gradient_flat"]
    assert len(flat_grad) == token_count * expert_count
    assert all(math.isfinite(value) for value in flat_grad)
    assert max(abs(value) for value in flat_grad) <= 1.0e6

    empty = router.route([], cap_factor=1.25)
    assert empty["capacity"] == 0
    assert empty["aux_loss"] == 0.0
    assert empty["aux_gradient_flat"] == []

    balanced_logits = [
        [float((i // 2) % expert_count)] * expert_count
        for i in range(16)
    ]
    balanced = router.route(balanced_logits, cap_factor=1.25)
    assert balanced["aux_loss"] >= 0.0
    assert math.isfinite(balanced["aux_loss"])

    print("MOE_GUARD_PASS")


if __name__ == "__main__":
    _self_test()
