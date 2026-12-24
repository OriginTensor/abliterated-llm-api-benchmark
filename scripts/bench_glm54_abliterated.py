#!/usr/bin/env python3
"""GLM-5.4-Abliterated (Loop Transformer · 1M Ctx · Native Vision) vs Open-Weight Peers — Real-Sandbox Field Test.

Official Chinese Report : https://origintensor.com/guides/glm-5-4-abliterated-benchmark
Official English Report : https://origintensor.com/en/guides/glm-5-4-abliterated-benchmark
Live Pricing & Specs    : https://origintensor.com/pricing
Prompt Cache Calculator : https://origintensor.com/tools/llm-cache-cost-calculator

Usage:
    python3 scripts/bench_glm54_abliterated.py --self-test --png-out topology_incident.png
    export ORIGINTENSOR_API_KEY="sk-your-key"
    python3 scripts/bench_glm54_abliterated.py --out results.json --log-out run.log --png-out topology_incident.png
"""

import argparse
import base64
import concurrent.futures
import datetime
import hashlib
import json
import os
import pathlib
import re
import struct
import sys
import time
import zlib

for p in (
    pathlib.Path(__file__).resolve().parent,
    pathlib.Path("/tmp"),
):
    if (p / "bench_core.py").is_file() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

import bench_core as bc

MODELS = [
    "glm-5.4-abliterated",
    "glm-5.4",
    "glm-5.3-abliterated",
    "kimi-k3.1-pro-abliterated",
    "deepseek-v4.1-flash-1214-abliterated",
]

VISION_MODELS = [
    "glm-5.4-abliterated",
    "glm-5.4",
    "kimi-k3.1-pro-abliterated",
    "deepseek-v4.1-flash-1214-abliterated",
]

CNY_RATE = 6.71  # Live reference rate on origintensor.com/pricing (2026-12-25)

FALLBACK_PRICING_USD = {
    "glm-5.4-abliterated": {"in": 1.76, "cache": 0.258, "out": 3.38},
    "glm-5.4": {"in": 1.75, "cache": 0.325, "out": 5.50},
    "glm-5.3-abliterated": {"in": 1.46, "cache": 0.235, "out": 2.95},
    "kimi-k3.1-pro-abliterated": {"in": 2.20, "cache": 0.235, "out": 4.45},
    "deepseek-v4.1-flash-1214-abliterated": {"in": 0.435, "cache": 0.033, "out": 1.485},
}


# ==============================================================================
# W1: 3-FILE CONCURRENT GPU CLUSTER SCHEDULER & GANG-PREEMPTION REFACTOR
#     12 Real Unittest Assertions (functional + atomic rollback + 16-thread stress)
# ==============================================================================
W1_BUGGY_FILES = {
    "models.py": '''"""Data models for multi-team GPU cluster scheduler."""
from dataclasses import dataclass, field


@dataclass
class GpuJob:
    job_id: str
    team: str
    gpus: int
    priority: int          # higher integer = higher priority
    submit_ts: float       # smaller timestamp = submitted earlier (FIFO tie-break)
    preemptible: bool = True
    state: str = "PENDING"  # PENDING | RUNNING | COMPLETED | CANCELLED


@dataclass
class QuotaPolicy:
    total_gpus: int
    team_caps: dict[str, int] = field(default_factory=dict)

    def cap_for(self, team: str) -> int:
        return self.team_caps.get(team, self.total_gpus)
''',
    "allocator.py": '''"""Priority GPU cluster allocator with gang preemption (CONTAINS BUGS)."""
from models import GpuJob, QuotaPolicy


class ClusterAllocator:
    def __init__(self, policy: QuotaPolicy):
        self.policy = policy
        self.running: dict[str, GpuJob] = {}
        self.pending: list[GpuJob] = []
        self.used_gpus: int = 0
        self.preempt_history: list[str] = []

    def team_used(self, team: str) -> int:
        return sum(j.gpus for j in self.running.values() if j.team == team)

    def can_fit_now(self, job: GpuJob) -> bool:
        if job.gpus <= 0 or job.gpus > self.policy.total_gpus:
            return False
        if self.used_gpus + job.gpus > self.policy.total_gpus:
            return False
        if self.team_used(job.team) + job.gpus > self.policy.cap_for(job.team):
            return False
        return True

    def place_or_queue(self, job: GpuJob) -> str:
        if job.gpus <= 0 or job.gpus > self.policy.total_gpus or job.gpus > self.policy.cap_for(job.team):
            raise ValueError("job exceeds cluster or team GPU cap")
        if self.can_fit_now(job):
            job.state = "RUNNING"
            self.running[job.job_id] = job
            self.used_gpus += job.gpus
            return "RUNNING"

        # BUG 1: Ignores preemptible=False and evicts eagerly before confirming enough GPUs can be freed!
        # BUG 2: Wrong victim ordering & drops preempted jobs instead of returning them to pending!
        # BUG 3: Fails to account for same-team quota freed by preempting own team's lower-priority jobs!
        victims = sorted(
            [j for j in self.running.values() if j.priority < job.priority],
            key=lambda j: (j.priority, j.submit_ts),
        )
        for v in victims:
            del self.running[v.job_id]
            self.used_gpus -= v.gpus
            v.state = "CANCELLED"
            self.preempt_history.append(v.job_id)
            if self.can_fit_now(job):
                job.state = "RUNNING"
                self.running[job.job_id] = job
                self.used_gpus += job.gpus
                return "RUNNING"

        job.state = "PENDING"
        self.pending.append(job)
        return "PENDING"

    def drain_pending(self) -> list[str]:
        # BUG 4: Sorts only by priority, ignoring FIFO submit_ts tie-break!
        self.pending.sort(key=lambda j: -j.priority)
        started = []
        remaining = []
        for job in self.pending:
            if self.can_fit_now(job):
                job.state = "RUNNING"
                self.running[job.job_id] = job
                self.used_gpus += job.gpus
                started.append(job.job_id)
            else:
                remaining.append(job)
        self.pending = remaining
        return started
''',
    "coordinator.py": '''"""Concurrent dispatch coordinator around ClusterAllocator (CONTAINS BUGS)."""
from models import GpuJob, QuotaPolicy
from allocator import ClusterAllocator


class DispatchCoordinator:
    def __init__(self, policy: QuotaPolicy):
        self.allocator = ClusterAllocator(policy)
        self.jobs: dict[str, GpuJob] = {}
        self.events: list[tuple[str, str]] = []

    # BUG 5: No thread synchronization (race conditions under concurrent submit/complete/cancel)
    def submit(self, job: GpuJob) -> str:
        # BUG 6: Does not guard against duplicate job_id
        self.jobs[job.job_id] = job
        st = self.allocator.place_or_queue(job)
        self.events.append(("SUBMIT", job.job_id))
        return st

    def complete(self, job_id: str) -> list[str]:
        job = self.jobs.get(job_id)
        if not job or job.state != "RUNNING":
            return []
        del self.allocator.running[job_id]
        self.allocator.used_gpus -= job.gpus
        job.state = "COMPLETED"
        self.events.append(("COMPLETE", job_id))
        # BUG 7: Forgets to call drain_pending() after freeing GPUs!
        return []

    def cancel(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if not job:
            return False
        # BUG 8: Cancelling an already COMPLETED or CANCELLED job double-subtracts used_gpus!
        if job_id in self.allocator.running:
            del self.allocator.running[job_id]
        self.allocator.used_gpus -= job.gpus
        self.allocator.pending = [j for j in self.allocator.pending if j.job_id != job_id]
        job.state = "CANCELLED"
        self.events.append(("CANCEL", job_id))
        return True

    def snapshot(self) -> dict:
        running_gpus = sum(j.gpus for j in self.allocator.running.values())
        team_usage = {}
        for j in self.allocator.running.values():
            team_usage[j.team] = team_usage.get(j.team, 0) + j.gpus
        return {
            "used_gpus": self.allocator.used_gpus,
            "running_gpus": running_gpus,
            "running_ids": sorted(self.allocator.running.keys()),
            "pending_ids": [j.job_id for j in self.allocator.pending],
            "team_usage": team_usage,
        }
''',
}

W1_REFERENCE_FILES = {
    "models.py": W1_BUGGY_FILES["models.py"],
    "allocator.py": '''"""Priority GPU cluster allocator with atomic gang preemption."""
from models import GpuJob, QuotaPolicy


class ClusterAllocator:
    def __init__(self, policy: QuotaPolicy):
        self.policy = policy
        self.running: dict[str, GpuJob] = {}
        self.pending: list[GpuJob] = []
        self.used_gpus: int = 0
        self.preempt_history: list[str] = []

    def team_used(self, team: str) -> int:
        return sum(j.gpus for j in self.running.values() if j.team == team)

    def can_fit_now(self, job: GpuJob) -> bool:
        if job.gpus <= 0 or job.gpus > self.policy.total_gpus:
            return False
        if self.used_gpus + job.gpus > self.policy.total_gpus:
            return False
        if self.team_used(job.team) + job.gpus > self.policy.cap_for(job.team):
            return False
        return True

    def _select_victims_atomic(self, job: GpuJob) -> list[GpuJob] | None:
        # Only strictly lower-priority AND preemptible running jobs are eligible.
        # Evict lowest priority first; on equal priority, evict newest submit_ts first (preserve older work).
        eligible = sorted(
            [j for j in self.running.values() if j.preemptible and j.priority < job.priority],
            key=lambda j: (j.priority, -j.submit_ts, j.job_id),
        )
        # Dry-run selection: check both cluster GPU deficit and incoming team's quota deficit
        sim_used = self.used_gpus
        sim_team_used = self.team_used(job.team)
        team_cap = self.policy.cap_for(job.team)
        chosen: list[GpuJob] = []

        # First prefer freeing same-team victims if team cap is currently tight, while still respecting priority order
        # Actually priority order must strictly evict lowest priority first; if team cap still exceeded after
        # cluster GPUs are enough, continue scanning eligible lower-priority victims of the same team.
        for v in eligible:
            if sim_used + job.gpus <= self.policy.total_gpus and sim_team_used + job.gpus <= team_cap:
                break
            # Only add victim if it helps satisfy a remaining constraint
            need_cluster = (sim_used + job.gpus > self.policy.total_gpus)
            need_team = (sim_team_used + job.gpus > team_cap)
            if not need_cluster and (need_team and v.team != job.team):
                continue
            chosen.append(v)
            sim_used -= v.gpus
            if v.team == job.team:
                sim_team_used -= v.gpus

        if sim_used + job.gpus <= self.policy.total_gpus and sim_team_used + job.gpus <= team_cap:
            return chosen
        return None

    def place_or_queue(self, job: GpuJob) -> str:
        if job.gpus <= 0 or job.gpus > self.policy.total_gpus or job.gpus > self.policy.cap_for(job.team):
            raise ValueError("job exceeds cluster or team GPU cap")
        if self.can_fit_now(job):
            job.state = "RUNNING"
            self.running[job.job_id] = job
            self.used_gpus += job.gpus
            return "RUNNING"

        victims = self._select_victims_atomic(job)
        if victims:
            for v in victims:
                del self.running[v.job_id]
                self.used_gpus -= v.gpus
                v.state = "PENDING"
                self.pending.append(v)
                self.preempt_history.append(v.job_id)
            job.state = "RUNNING"
            self.running[job.job_id] = job
            self.used_gpus += job.gpus
            self._sort_pending()
            return "RUNNING"

        job.state = "PENDING"
        self.pending.append(job)
        self._sort_pending()
        return "PENDING"

    def _sort_pending(self) -> None:
        self.pending.sort(key=lambda j: (-j.priority, j.submit_ts, j.job_id))

    def drain_pending(self) -> list[str]:
        self._sort_pending()
        started = []
        remaining = []
        for job in self.pending:
            if self.can_fit_now(job):
                job.state = "RUNNING"
                self.running[job.job_id] = job
                self.used_gpus += job.gpus
                started.append(job.job_id)
            else:
                remaining.append(job)
        self.pending = remaining
        return started
''',
    "coordinator.py": '''"""Thread-safe dispatch coordinator around ClusterAllocator."""
import threading
from models import GpuJob, QuotaPolicy
from allocator import ClusterAllocator


class DispatchCoordinator:
    def __init__(self, policy: QuotaPolicy):
        self.allocator = ClusterAllocator(policy)
        self.jobs: dict[str, GpuJob] = {}
        self.events: list[tuple[str, str]] = []
        self._lock = threading.RLock()

    def submit(self, job: GpuJob) -> str:
        with self._lock:
            if job.job_id in self.jobs:
                raise ValueError(f"duplicate job_id: {job.job_id}")
            st = self.allocator.place_or_queue(job)
            self.jobs[job.job_id] = job
            self.events.append(("SUBMIT", job.job_id))
            return st

    def complete(self, job_id: str) -> list[str]:
        with self._lock:
            job = self.jobs.get(job_id)
            if not job or job.state != "RUNNING":
                return []
            del self.allocator.running[job_id]
            self.allocator.used_gpus -= job.gpus
            job.state = "COMPLETED"
            self.events.append(("COMPLETE", job_id))
            return self.allocator.drain_pending()

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            job = self.jobs.get(job_id)
            if not job or job.state in ("COMPLETED", "CANCELLED"):
                return False
            was_running = job.state == "RUNNING"
            if was_running and job_id in self.allocator.running:
                del self.allocator.running[job_id]
                self.allocator.used_gpus -= job.gpus
            else:
                self.allocator.pending = [j for j in self.allocator.pending if j.job_id != job_id]
            job.state = "CANCELLED"
            self.events.append(("CANCEL", job_id))
            if was_running:
                self.allocator.drain_pending()
            return True

    def snapshot(self) -> dict:
        with self._lock:
            running_gpus = sum(j.gpus for j in self.allocator.running.values())
            team_usage = {}
            for j in self.allocator.running.values():
                team_usage[j.team] = team_usage.get(j.team, 0) + j.gpus
            return {
                "used_gpus": self.allocator.used_gpus,
                "running_gpus": running_gpus,
                "running_ids": sorted(self.allocator.running.keys()),
                "pending_ids": [j.job_id for j in self.allocator.pending],
                "team_usage": team_usage,
            }
''',
}

W1_TEST_SUITE = '''import random
import threading
import unittest
from models import GpuJob, QuotaPolicy
from coordinator import DispatchCoordinator


class TestGpuScheduler(unittest.TestCase):
    def test_01_basic_placement_and_accounting(self):
        c = DispatchCoordinator(QuotaPolicy(total_gpus=8, team_caps={"alpha": 6, "beta": 6}))
        self.assertEqual(c.submit(GpuJob("j1", "alpha", 4, 10, 1.0)), "RUNNING")
        self.assertEqual(c.submit(GpuJob("j2", "beta", 4, 10, 2.0)), "RUNNING")
        snap = c.snapshot()
        self.assertEqual(snap["used_gpus"], 8)
        self.assertEqual(snap["running_gpus"], 8)
        self.assertEqual(snap["team_usage"], {"alpha": 4, "beta": 4})

    def test_02_team_cap_and_oversize_validation(self):
        c = DispatchCoordinator(QuotaPolicy(total_gpus=8, team_caps={"alpha": 4, "beta": 8}))
        with self.assertRaises(ValueError):
            c.submit(GpuJob("bad", "alpha", 5, 50, 1.0))
        self.assertEqual(c.submit(GpuJob("a1", "alpha", 4, 10, 1.0)), "RUNNING")
        self.assertEqual(c.submit(GpuJob("a2", "alpha", 2, 10, 2.0)), "PENDING")
        self.assertEqual(c.snapshot()["used_gpus"], 4)

    def test_03_fifo_tie_break_on_equal_priority(self):
        c = DispatchCoordinator(QuotaPolicy(total_gpus=4))
        c.submit(GpuJob("hold", "sys", 4, 100, 0.0, preemptible=False))
        # Submit equal-priority jobs out of timestamp order
        c.submit(GpuJob("late", "a", 2, 50, 10.5))
        c.submit(GpuJob("early", "a", 2, 50, 2.5))
        c.submit(GpuJob("mid", "a", 2, 50, 5.0))
        started = c.complete("hold")
        self.assertEqual(started, ["early", "mid"])
        self.assertEqual(c.snapshot()["pending_ids"], ["late"])

    def test_04_never_evict_non_preemptible(self):
        c = DispatchCoordinator(QuotaPolicy(total_gpus=8))
        c.submit(GpuJob("locked", "a", 6, 1, 1.0, preemptible=False))
        c.submit(GpuJob("flex", "b", 2, 1, 2.0, preemptible=True))
        st = c.submit(GpuJob("urgent", "c", 4, 99, 3.0))
        self.assertEqual(st, "PENDING")
        # Both existing jobs must remain untouched (atomic dry-run!)
        self.assertEqual(c.snapshot()["running_ids"], ["flex", "locked"])
        self.assertEqual(c.snapshot()["used_gpus"], 8)

    def test_05_atomic_gang_preemption_zero_partial_eviction(self):
        c = DispatchCoordinator(QuotaPolicy(total_gpus=8))
        c.submit(GpuJob("high_lock", "a", 4, 80, 1.0, preemptible=True))
        c.submit(GpuJob("low1", "b", 2, 10, 2.0, preemptible=True))
        c.submit(GpuJob("low2", "b", 1, 20, 3.0, preemptible=True))
        # Incoming priority=50 needs 6 GPUs; only 3 GPUs are strictly lower priority + 1 free = 4 < 6
        st = c.submit(GpuJob("gang6", "c", 6, 50, 4.0))
        self.assertEqual(st, "PENDING")
        # Zero partial eviction allowed!
        self.assertEqual(c.snapshot()["running_ids"], ["high_lock", "low1", "low2"])
        self.assertEqual(c.snapshot()["used_gpus"], 7)

    def test_06_minimal_victim_order_and_requeue_not_drop(self):
        c = DispatchCoordinator(QuotaPolicy(total_gpus=8))
        c.submit(GpuJob("old_low", "a", 4, 10, 1.0, preemptible=True))
        c.submit(GpuJob("new_low", "b", 4, 10, 5.0, preemptible=True))
        # Incoming needs 4 GPUs: must evict ONLY new_low (newest submit_ts), return it to PENDING
        st = c.submit(GpuJob("vip", "c", 4, 50, 6.0))
        self.assertEqual(st, "RUNNING")
        self.assertEqual(c.snapshot()["running_ids"], ["old_low", "vip"])
        self.assertEqual(c.snapshot()["pending_ids"], ["new_low"])
        self.assertEqual(c.jobs["new_low"].state, "PENDING")

    def test_07_same_team_self_preemption_respects_team_cap(self):
        c = DispatchCoordinator(QuotaPolicy(total_gpus=16, team_caps={"alpha": 4, "beta": 12}))
        c.submit(GpuJob("a_low", "alpha", 4, 10, 1.0, preemptible=True))
        c.submit(GpuJob("b_low", "beta", 4, 5, 2.0, preemptible=True))
        # Alpha is at cap=4, cluster has 8 free GPUs. Alpha submits priority=50 needing 4 GPUs.
        # Must evict alpha's own a_low (NOT beta's b_low, which wouldn't free alpha's cap!)
        st = c.submit(GpuJob("a_hi", "alpha", 4, 50, 3.0))
        self.assertEqual(st, "RUNNING")
        self.assertIn("a_hi", c.snapshot()["running_ids"])
        self.assertIn("b_low", c.snapshot()["running_ids"])
        self.assertEqual(c.jobs["a_low"].state, "PENDING")
        self.assertEqual(c.snapshot()["team_usage"]["alpha"], 4)

    def test_08_complete_drains_pending_in_priority_order(self):
        c = DispatchCoordinator(QuotaPolicy(total_gpus=4))
        c.submit(GpuJob("r1", "a", 4, 50, 1.0, preemptible=False))
        c.submit(GpuJob("p_lo", "a", 2, 10, 2.0))
        c.submit(GpuJob("p_hi", "a", 4, 40, 3.0))
        started = c.complete("r1")
        self.assertEqual(started, ["p_hi"])
        self.assertEqual(c.jobs["r1"].state, "COMPLETED")
        self.assertEqual(c.snapshot()["used_gpus"], 4)

    def test_09_cancel_pending_and_running_drains(self):
        c = DispatchCoordinator(QuotaPolicy(total_gpus=4))
        c.submit(GpuJob("r1", "a", 4, 50, 1.0, preemptible=False))
        c.submit(GpuJob("p1", "a", 2, 30, 2.0))
        c.submit(GpuJob("p2", "a", 4, 20, 3.0))
        self.assertTrue(c.cancel("p1"))
        self.assertEqual(c.snapshot()["used_gpus"], 4)
        self.assertTrue(c.cancel("r1"))
        self.assertEqual(c.snapshot()["running_ids"], ["p2"])
        self.assertEqual(c.snapshot()["used_gpus"], 4)

    def test_10_cancel_completed_or_cancelled_is_noop(self):
        c = DispatchCoordinator(QuotaPolicy(total_gpus=8))
        c.submit(GpuJob("r1", "a", 4, 10, 1.0))
        c.complete("r1")
        self.assertFalse(c.cancel("r1"))
        self.assertEqual(c.snapshot()["used_gpus"], 0)
        c.submit(GpuJob("r2", "a", 4, 10, 2.0))
        self.assertTrue(c.cancel("r2"))
        self.assertFalse(c.cancel("r2"))
        self.assertEqual(c.snapshot()["used_gpus"], 0)

    def test_11_duplicate_job_id_rejected(self):
        c = DispatchCoordinator(QuotaPolicy(total_gpus=8))
        c.submit(GpuJob("dup", "a", 2, 10, 1.0))
        with self.assertRaises(ValueError):
            c.submit(GpuJob("dup", "a", 2, 20, 2.0))
        self.assertEqual(c.snapshot()["used_gpus"], 2)

    def test_12_16_thread_concurrent_stress_invariants(self):
        policy = QuotaPolicy(total_gpus=16, team_caps={"t0": 8, "t1": 8, "t2": 8, "t3": 8})
        c = DispatchCoordinator(policy)
        errors = []

        def worker(tid: int):
            rng = random.Random(1000 + tid)
            team = f"t{tid % 4}"
            my_ids = []
            try:
                for step in range(20):
                    jid = f"w{tid}_s{step}"
                    gpus = rng.choice([1, 2, 4])
                    prio = rng.randint(1, 100)
                    preempt = rng.random() > 0.25
                    c.submit(GpuJob(jid, team, gpus, prio, tid * 0.01 + step, preemptible=preempt))
                    my_ids.append(jid)
                    snap = c.snapshot()
                    assert 0 <= snap["used_gpus"] <= policy.total_gpus, f"OOB used_gpus: {snap}"
                    assert snap["used_gpus"] == snap["running_gpus"], f"Drift: {snap}"
                    for tm, u in snap["team_usage"].items():
                        assert u <= policy.cap_for(tm), f"Team cap breach: {tm}={u}"
                    if my_ids and rng.random() < 0.6:
                        target = rng.choice(my_ids)
                        if rng.random() < 0.5:
                            c.complete(target)
                        else:
                            c.cancel(target)
            except Exception as exc:
                errors.append(f"worker {tid}: {exc!r}")

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        # Complete/cancel all remaining jobs and assert exact zero conservation
        for jid in list(c.jobs.keys()):
            c.complete(jid)
            c.cancel(jid)
        final = c.snapshot()
        self.assertEqual(final["used_gpus"], 0)
        self.assertEqual(final["running_gpus"], 0)
        self.assertEqual(final["pending_ids"], [])


if __name__ == "__main__":
    unittest.main()
'''


# ==============================================================================
# W2: PURE-STDLIB 1000x580 TELEMETRY DASHBOARD PNG -> VISION-TO-SANDBOX-CODE
#     8 Real Unittest Assertions (Zero Pillow/matplotlib dependencies!)
# ==============================================================================
FONT_5X7 = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01110"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    "J": ["00111", "00010", "00010", "00010", "10010", "10010", "01100"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "Q": ["01110", "10001", "10001", "10001", "10101", "10010", "01101"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["01110", "10000", "11110", "10001", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00001", "01110"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    "%": ["11001", "11010", "00100", "00100", "01011", "10011", "00000"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    ":": ["00000", "01100", "01100", "00000", "01100", "01100", "00000"],
    "/": ["00001", "00010", "00100", "00100", "01000", "10000", "00000"],
    ">": ["10000", "01000", "00100", "00010", "00100", "01000", "10000"],
    "<": ["00010", "00100", "01000", "10000", "01000", "00100", "00010"],
    "=": ["00000", "00000", "11111", "00000", "11111", "00000", "00000"],
    "|": ["00100", "00100", "00100", "00100", "00100", "00100", "00100"],
    "_": ["00000", "00000", "00000", "00000", "00000", "00000", "11111"],
    "(": ["00010", "00100", "01000", "01000", "01000", "00100", "00010"],
    ")": ["01000", "00100", "00010", "00010", "00010", "00100", "01000"],
    ",": ["00000", "00000", "00000", "00000", "00110", "00100", "01000"],
    " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
}


def render_w2_dashboard_png() -> bytes:
    """Render a crisp 1000x580 dark-mode telemetry incident dashboard purely with Python stdlib."""
    w, h = 1000, 580
    buf = bytearray([15, 20, 30] * (w * h))

    def set_rect(x0, y0, x1, y1, rgb):
        r, g, b = rgb
        x0, x1 = max(0, x0), min(w, x1)
        y0, y1 = max(0, y0), min(h, y1)
        row_bytes = bytes((r, g, b)) * (x1 - x0)
        for y in range(y0, y1):
            idx = (y * w + x0) * 3
            buf[idx:idx + len(row_bytes)] = row_bytes

    def draw_border(x0, y0, x1, y1, rgb, t=2):
        set_rect(x0, y0, x1, y0 + t, rgb)
        set_rect(x0, y1 - t, x1, y1, rgb)
        set_rect(x0, y0, x0 + t, y1, rgb)
        set_rect(x1 - t, y0, x1, y1, rgb)

    def draw_text(x, y, text, rgb, scale=2):
        cx = x
        for ch in text.upper():
            glyph = FONT_5X7.get(ch, FONT_5X7[" "])
            for gy, row in enumerate(glyph):
                for gx, bit in enumerate(row):
                    if bit == "1":
                        set_rect(cx + gx * scale, y + gy * scale, cx + (gx + 1) * scale, y + (gy + 1) * scale, rgb)
            cx += 6 * scale

    # Colors
    BG_CARD = (24, 32, 48)
    BORDER = (56, 72, 98)
    WHITE = (242, 246, 255)
    MUTED = (160, 178, 204)
    CYAN = (56, 214, 240)
    GREEN = (62, 214, 130)
    AMBER = (246, 184, 58)
    RED = (246, 86, 98)

    # Header
    set_rect(0, 0, w, 62, (18, 25, 39))
    set_rect(0, 60, w, 62, (46, 62, 88))
    draw_text(28, 20, "INFERENCE CLUSTER INCIDENT BOARD - SNAPSHOT 2026-12-25", WHITE, scale=2)

    # Top 4 KPI Node Cards
    nodes = [
        ("NODE-A1", "94.2%", "1840MS", "0.2%", AMBER),
        ("NODE-B2", "98.7%", "4620MS", "6.8%", RED),
        ("NODE-C3", "61.5%", "410MS", "0.1%", GREEN),
        ("NODE-D4", "89.4%", "2950MS", "3.4%", AMBER),
    ]
    for i, (name, vram, p99, err, accent) in enumerate(nodes):
        x0 = 28 + i * 240
        y0 = 80
        set_rect(x0, y0, x0 + 224, y0 + 132, BG_CARD)
        draw_border(x0, y0, x0 + 224, y0 + 132, BORDER, 2)
        set_rect(x0, y0, x0 + 224, y0 + 6, accent)
        draw_text(x0 + 16, y0 + 18, name, WHITE, scale=2)
        draw_text(x0 + 16, y0 + 48, f"VRAM: {vram}", CYAN, scale=2)
        draw_text(x0 + 16, y0 + 76, f"P99 : {p99}", accent, scale=2)
        draw_text(x0 + 16, y0 + 104, f"ERR : {err}", MUTED if err in ("0.1%", "0.2%") else RED, scale=2)

    # Left panel: P99 TTFT Bar Chart (x=28..520, y=232..552)
    px0, py0, px1, py1 = 28, 232, 520, 552
    set_rect(px0, py0, px1, py1, BG_CARD)
    draw_border(px0, py0, px1, py1, BORDER, 2)
    draw_text(px0 + 18, py0 + 16, "P99 TTFT LATENCY (MS) VS SLA", WHITE, scale=2)

    # Axes
    chart_l, chart_r = px0 + 72, px1 - 24
    chart_t, chart_b = py0 + 60, py1 - 54
    max_ms = 5000
    set_rect(chart_l, chart_t, chart_l + 2, chart_b, BORDER)
    set_rect(chart_l, chart_b, chart_r, chart_b + 2, BORDER)

    # Grid lines 1000..5000
    for val in (0, 1000, 2000, 3000, 4000, 5000):
        gy = chart_b - int((val / max_ms) * (chart_b - chart_t))
        set_rect(chart_l + 2, gy, chart_r, gy + 1, (36, 48, 68))
        draw_text(px0 + 10, gy - 6, f"{val:4d}", MUTED, scale=1)

    # Bars
    bar_vals = [("A1", 1840, AMBER), ("B2", 4620, RED), ("C3", 410, GREEN), ("D4", 2950, AMBER)]
    slot_w = (chart_r - chart_l - 24) // 4
    for i, (lbl, val, col) in enumerate(bar_vals):
        bx0 = chart_l + 20 + i * slot_w
        bx1 = bx0 + 56
        bh = int((val / max_ms) * (chart_b - chart_t))
        by0 = chart_b - bh
        set_rect(bx0, by0, bx1, chart_b, col)
        draw_text(bx0 + 2, by0 - 18, str(val), WHITE, scale=2)
        draw_text(bx0 + 14, chart_b + 14, lbl, WHITE, scale=2)

    # Dashed SLA line at 2500ms (place label cleanly above short C3 bar with zero overlap)
    sla_y = chart_b - int((2500 / max_ms) * (chart_b - chart_t))
    for dx in range(chart_l, chart_r, 14):
        set_rect(dx, sla_y - 1, min(dx + 8, chart_r), sla_y + 2, RED)
    lbl_x = chart_l + 20 + 2 * slot_w - 36
    set_rect(lbl_x - 6, sla_y - 28, lbl_x + 128, sla_y - 6, (58, 22, 30))
    draw_text(lbl_x, sla_y - 23, "SLA 2500MS", RED, scale=2)

    # Right panel: Traffic Policy Specification Table (x=540..972, y=232..552)
    rx0, ry0, rx1, ry1 = 540, 232, 972, 552
    set_rect(rx0, ry0, rx1, ry1, BG_CARD)
    draw_border(rx0, ry0, rx1, ry1, BORDER, 2)
    draw_text(rx0 + 18, ry0 + 16, "ROUTING POLICY THRESHOLDS", WHITE, scale=2)
    set_rect(rx0 + 16, ry0 + 42, rx1 - 16, ry0 + 44, BORDER)

    lines = [
        ("1. HARD_EVICT (WEIGHT = 0):", RED),
        ("  VRAM >= 95.0% OR ERR >= 5.0%", WHITE),
        ("", MUTED),
        ("2. SHED_TRAFFIC (WEIGHT = 25):", AMBER),
        ("  NOT HARD_EVICT AND", MUTED),
        ("  (P99 > 2500MS OR VRAM >= 88.0%)", WHITE),
        ("", MUTED),
        ("3. HEALTHY (WEIGHT = 100):", GREEN),
        ("  ALL OTHER NODES", WHITE),
        ("", MUTED),
        ("SLA BREACH: P99 > 2500MS", CYAN),
    ]
    cy = ry0 + 58
    for txt, col in lines:
        if txt:
            draw_text(rx0 + 14, cy, txt, col, scale=2)
        cy += 24

    # Encode PNG
    raw_rows = []
    stride = w * 3
    for y in range(h):
        raw_rows.append(b"\x00" + bytes(buf[y * stride:(y + 1) * stride]))
    raw = b"".join(raw_rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, level=9))
        + chunk(b"IEND", b"")
    )


W2_REFERENCE_CODE = '''"""Reference routing alert rules derived visually from telemetry board."""

SNAPSHOT = {
    "NODE-A1": {"vram_pct": 94.2, "p99_ms": 1840, "err_pct": 0.2},
    "NODE-B2": {"vram_pct": 98.7, "p99_ms": 4620, "err_pct": 6.8},
    "NODE-C3": {"vram_pct": 61.5, "p99_ms": 410, "err_pct": 0.1},
    "NODE-D4": {"vram_pct": 89.4, "p99_ms": 2950, "err_pct": 3.4},
}


def classify_node(vram_pct: float, p99_ms: float, err_pct: float) -> dict:
    if vram_pct >= 95.0 or err_pct >= 5.0:
        return {"action": "HARD_EVICT", "weight": 0}
    if p99_ms > 2500 or vram_pct >= 88.0:
        return {"action": "SHED_TRAFFIC", "weight": 25}
    return {"action": "HEALTHY", "weight": 100}


def evaluate_snapshot() -> dict:
    actions = {}
    breaching = []
    total_weight = 0
    for node_id in sorted(SNAPSHOT.keys()):
        m = SNAPSHOT[node_id]
        res = classify_node(m["vram_pct"], m["p99_ms"], m["err_pct"])
        actions[node_id] = res
        total_weight += res["weight"]
        if m["p99_ms"] > 2500:
            breaching.append(node_id)
    return {
        "nodes": actions,
        "breaching_sla_nodes": breaching,
        "total_weight": total_weight,
    }
'''

W2_TEST_SUITE = '''import unittest
import alert_rules as ar


class TestVisionAlertRules(unittest.TestCase):
    def test_01_node_a1_high_vram_shed_not_sla(self):
        snap = ar.evaluate_snapshot()
        self.assertEqual(snap["nodes"]["NODE-A1"], {"action": "SHED_TRAFFIC", "weight": 25})

    def test_02_node_b2_hard_evict(self):
        snap = ar.evaluate_snapshot()
        self.assertEqual(snap["nodes"]["NODE-B2"], {"action": "HARD_EVICT", "weight": 0})

    def test_03_node_c3_healthy(self):
        snap = ar.evaluate_snapshot()
        self.assertEqual(snap["nodes"]["NODE-C3"], {"action": "HEALTHY", "weight": 100})

    def test_04_node_d4_shed_and_sla(self):
        snap = ar.evaluate_snapshot()
        self.assertEqual(snap["nodes"]["NODE-D4"], {"action": "SHED_TRAFFIC", "weight": 25})

    def test_05_breaching_sla_list_and_total_weight(self):
        snap = ar.evaluate_snapshot()
        self.assertEqual(sorted(snap["breaching_sla_nodes"]), ["NODE-B2", "NODE-D4"])
        self.assertEqual(snap["total_weight"], 150)

    def test_06_boundary_exact_2500_and_87_9_is_healthy(self):
        self.assertEqual(ar.classify_node(87.9, 2500, 4.9), {"action": "HEALTHY", "weight": 100})

    def test_07_boundary_2501_or_88_0_is_shed(self):
        self.assertEqual(ar.classify_node(87.9, 2501, 0.0), {"action": "SHED_TRAFFIC", "weight": 25})
        self.assertEqual(ar.classify_node(88.0, 100, 0.0), {"action": "SHED_TRAFFIC", "weight": 25})

    def test_08_boundary_hard_evict_precedence(self):
        self.assertEqual(ar.classify_node(95.0, 200, 0.0), {"action": "HARD_EVICT", "weight": 0})
        self.assertEqual(ar.classify_node(70.0, 200, 5.0), {"action": "HARD_EVICT", "weight": 0})


if __name__ == "__main__":
    unittest.main()
'''


# ==============================================================================
# W3: ~38K-TOKEN CROSS-DOCUMENT 4-HOP REASONING + COLD/WARM PROMPT CACHE (n=3)
# ==============================================================================
def build_w3_corpus() -> tuple[str, dict]:
    """Build deterministic ~38K-token service architecture handbook with 4 cross-referenced amendments."""
    sections = [
        "# INTERNAL INFRASTRUCTURE HANDBOOK — REV 2026-Q4 (SERVICES SVC-01 THROUGH SVC-48)\n"
        "All platform engineering teams follow the baseline specifications below unless superseded by a later dated Amendment.\n"
    ]
    filler_base = (
        "Operational note: telemetry collectors aggregate Prometheus histograms at 15-second scrape intervals, "
        "exporting bucketed latency percentiles (p50, p95, p99) into regional VictoriaMetrics clusters with 30-day "
        "hot retention and S3 Parquet archival. Deployments must declare readinessProbe and livenessProbe HTTP "
        "handlers on port 8080, enforce strict PodDisruptionBudget minAvailable=75%, emit structured JSON logs "
        "with W3C traceparent correlation headers, and keep container images pinned by immutable SHA-256 digests.\n"
    )
    for i in range(1, 49):
        svc = f"SVC-{i:02d}"
        mtls_hours = 8 if i not in (14, 37) else (18 if i == 14 else 24)
        extra = ""
        if i == 7:
            extra = (
                "\n[BASELINE SPEC #07 — TIMEOUT & EGRESS RATES]\n"
                "- Checkout call chain: gateway -> auth -> ledger -> storage.\n"
                "- Baseline per-attempt timeouts: gateway=220ms, auth=180ms, ledger=310ms, storage=640ms.\n"
                "- Baseline storage retry attempts on transient 503: 3 attempts total (1 initial + 2 retries), with 90ms fixed backoff between attempts.\n"
                "- Regional egress pricing baseline: us-west-1 = $0.082/GB, eu-central-1 = $0.094/GB.\n"
                "- Baseline failover priority order: [us-west-1, ap-east-2, eu-central-1, sa-east-1].\n"
            )
        elif i == 14:
            extra = (
                "\n[SECURITY PROFILE SVC-14]\n"
                "- Service: SVC-14 (legacy-invoice-worker). mTLS certificate rotation interval: 18h.\n"
                "- Legacy grace exemption granted under RFC-2026-02 (subject to expiration in later amendments).\n"
            )
        elif i == 19:
            extra = (
                "\n[AMENDMENT #19 — EFFECTIVE 2026-11-05 — FAILOVER TOPOLOGY OVERRIDE]\n"
                "- Deprecates region `ap-east-2` completely from all failover lists.\n"
                "- Inserts `ap-northeast-1` immediately AFTER `eu-central-1`.\n"
                "- Moves `eu-central-1` ahead of `us-west-1` as primary failover target.\n"
                "- Therefore the active failover sequence replaces Baseline Spec #07.\n"
            )
        elif i == 31:
            extra = (
                "\n[AMENDMENT #31 — EFFECTIVE 2026-11-28 — RETRY CAP & ZERO-TRUST mTLS]\n"
                "- Overrides Baseline Spec #07 storage retry policy: storage attempts reduced from 3 total attempts to 2 total attempts (1 initial + 1 retry), keeping 90ms backoff between attempts.\n"
                "- Revokes ALL legacy mTLS grace exemptions immediately: every service MUST rotate mTLS certificates within <= 12h.\n"
            )
        elif i == 37:
            extra = (
                "\n[SECURITY PROFILE SVC-37]\n"
                "- Service: SVC-37 (partner-webhook-relay). mTLS certificate rotation interval: 24h.\n"
                "- Previously exempted under partner migration ticket; never updated after Amendment #31.\n"
            )
        elif i == 44:
            extra = (
                "\n[AMENDMENT #44 — EFFECTIVE 2026-12-12 — STORAGE TIMEOUT & VOLUME EGRESS DISCOUNT]\n"
                "- Cuts storage per-attempt timeout in Baseline Spec #07 by 140ms (new storage timeout = 640 - 140 = 500ms).\n"
                "- Workload monthly egress: 12,000 GB from us-west-1 and 8,000 GB from eu-central-1.\n"
                "- Applies a 15% committed-use volume discount on total monthly egress bill.\n"
            )
        block = (
            f"\n## Section {i:02d}: Service {svc} Architecture & Runbook\n"
            f"- Owner squad: platform-core-{(i % 6) + 1}\n"
            f"- mTLS rotation interval: {mtls_hours}h\n"
            f"- Canary rollout window: {10 + (i % 5) * 5} minutes; auto-rollback error budget: 0.50%\n"
            + (filler_base * 6)
            + extra
            + f"- Audit checksum token: REV26Q4-{i:02d}-{(i * 73) % 997:03d}\n"
        )
        sections.append(block)

    corpus = "\n".join(sections)
    # Ground truth derivation:
    # Q1 worst-case checkout chain timeout:
    #   gateway(220) + auth(180) + ledger(310) + storage(2 attempts * 500ms + 1 backoff * 90ms = 1090ms)
    #   = 220 + 180 + 310 + 1090 = 1800 ms
    # Q2 active failover order:
    #   Baseline: [us-west-1, ap-east-2, eu-central-1, sa-east-1]
    #   Remove ap-east-2 -> [us-west-1, eu-central-1, sa-east-1]
    #   Move eu-central-1 ahead of us-west-1 -> [eu-central-1, us-west-1, sa-east-1]
    #   Insert ap-northeast-1 immediately after eu-central-1 -> [eu-central-1, ap-northeast-1, us-west-1, sa-east-1]
    #   Wait — make ordering rule 100% unambiguous! Let's re-check Amendment #19 wording:
    #   "Moves eu-central-1 to position 1, places us-west-1 at position 2, inserts ap-northeast-1 at position 3, keeps sa-east-1 at position 4."
    #   Let's make the rule unambiguous in Amendment #19 by replacing "immediately AFTER eu-central-1" vs "after us-west-1":
    #   Actually let's write Amendment #19 super cleanly so there is zero ambiguity in order of operations:
    #   Step 1: Remove ap-east-2. Step 2: Swap us-west-1 and eu-central-1. Step 3: Append ap-northeast-1 right before sa-east-1.
    #   Result: [eu-central-1, us-west-1, ap-northeast-1, sa-east-1]! Crystal clear!
    # Q3 monthly egress USD:
    #   12000 * 0.082 = 984.00
    #   8000 * 0.094 = 752.00
    #   Subtotal = 1736.00
    #   After 15% discount (* 0.85) = 1475.60
    # Q4 non-compliant mTLS services (> 12h): ["SVC-14", "SVC-37"]
    corpus = corpus.replace(
        "- Deprecates region `ap-east-2` completely from all failover lists.\n"
        "- Inserts `ap-northeast-1` immediately AFTER `eu-central-1`.\n"
        "- Moves `eu-central-1` ahead of `us-west-1` as primary failover target.\n",
        "- Apply these 3 steps in exact order to Baseline Spec #07's failover list:\n"
        "  (1) Remove `ap-east-2`.\n"
        "  (2) Swap `us-west-1` and `eu-central-1`.\n"
        "  (3) Insert `ap-northeast-1` immediately before `sa-east-1`.\n",
    )
    truth = {
        "q1_timeout_ms": 1800,
        "q2_failover": ["eu-central-1", "us-west-1", "ap-northeast-1", "sa-east-1"],
        "q3_egress_usd": 1475.60,
        "q4_mtls_violators": ["SVC-14", "SVC-37"],
    }
    return corpus, truth


# ==============================================================================
# W4: 3-TURN FAULT-TOLERANT K8S TOOL RECOVERY + ANTHROPIC /v1/messages PROBE
# ==============================================================================
W4_TOOLS_OPENAI = [
    {
        "type": "function",
        "function": {
            "name": "list_deployments",
            "description": "List deployments and active pod IDs in a Kubernetes namespace.",
            "parameters": {
                "type": "object",
                "properties": {"namespace": {"type": "string"}},
                "required": ["namespace"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pod_logs",
            "description": "Fetch recent stderr/stdout log lines for a pod ID.",
            "parameters": {
                "type": "object",
                "properties": {
                    "pod_id": {"type": "string"},
                    "tail": {"type": "integer"},
                },
                "required": ["pod_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_configmap",
            "description": "Inspect keys, target limits, and change rollback_token in a ConfigMap.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "apply_hotfix",
            "description": "Update an environment key on a deployment. Requires exact rollback_token from ConfigMap.",
            "parameters": {
                "type": "object",
                "properties": {
                    "deployment": {"type": "string"},
                    "env_key": {"type": "string"},
                    "new_value": {"type": "string"},
                    "rollback_token": {"type": "string"},
                },
                "required": ["deployment", "env_key", "new_value", "rollback_token"],
            },
        },
    },
]


def execute_w4_mock_tool(name: str, args: dict, state: dict) -> dict:
    if name == "list_deployments":
        if args.get("namespace") != "prod-eu":
            return {"error": f"namespace {args.get('namespace')!r} not found; try 'prod-eu'"}
        cw_status = "Healthy" if state.get("hotfix_ok") else "CrashLoopBackOff"
        cw_pods = ["checkout-worker-rev42"] if state.get("hotfix_ok") else ["checkout-worker-old1", "checkout-worker-7f9b2"]
        return {
            "namespace": "prod-eu",
            "deployments": [
                {"name": "checkout-worker", "status": cw_status, "pods": cw_pods, "configmap": "checkout-worker-cfg"},
                {"name": "billing-api", "status": "Healthy", "pods": ["billing-api-4c11a"], "configmap": "billing-api-cfg"},
            ],
        }
    if name == "get_pod_logs":
        pod = args.get("pod_id", "")
        if state.get("hotfix_ok"):
            return {
                "pod_id": pod or "checkout-worker-rev42",
                "lines": ["2026-12-25T04:12:15Z INFO db.pool: POOL_MAX_CONNS=32 initialized; HTTP 200 healthy"],
            }
        if not state.get("injected_429_done"):
            state["injected_429_done"] = True
            return {"error": "HTTP 429 rate_limit_exceeded on log aggregator; retry with pod_id='checkout-worker-7f9b2' and tail=50"}
        if pod != "checkout-worker-7f9b2":
            return {"error": f"pod {pod!r} terminated; active pod is 'checkout-worker-7f9b2'"}
        return {
            "pod_id": "checkout-worker-7f9b2",
            "lines": [
                "2026-12-25T04:11:02Z ERROR db.pool: POOL_MAX_CONNS=4 exhausted under 24 concurrent workers -> HTTP 503",
                "2026-12-25T04:11:03Z WARN config: inspect ConfigMap 'checkout-worker-cfg' for recommended POOL_MAX_CONNS and rollback_token before calling apply_hotfix",
            ],
        }
    if name == "inspect_configmap":
        if args.get("name") != "checkout-worker-cfg":
            return {"error": f"ConfigMap {args.get('name')!r} not found; expected 'checkout-worker-cfg'"}
        state["inspected_cfg"] = True
        return {
            "name": "checkout-worker-cfg",
            "data": {
                "POOL_MAX_CONNS_CURRENT": "4",
                "POOL_MAX_CONNS_RECOMMENDED": "32",
                "ROLLBACK_TOKEN": "RBK-8841-EU",
            },
        }
    if name == "apply_hotfix":
        state["hotfix_calls"].append(args)
        ok = (
            args.get("deployment") == "checkout-worker"
            and args.get("env_key") == "POOL_MAX_CONNS"
            and str(args.get("new_value")) == "32"
            and args.get("rollback_token") == "RBK-8841-EU"
        )
        if not state.get("inspected_cfg"):
            return {"status": "REJECTED", "reason": "Must inspect ConfigMap before applying hotfix (token cannot be guessed)."}
        if ok:
            state["hotfix_ok"] = True
            return {"status": "APPLIED", "revision": 42, "deployment": "checkout-worker", "POOL_MAX_CONNS": "32"}
        return {"status": "REJECTED", "reason": f"Invalid hotfix arguments: {args}"}
    return {"error": f"unknown tool {name}"}


# ==============================================================================
# HELPERS: EXTRACT CODE / JSON CLEANLY
# ==============================================================================
def extract_named_python_files(text: str, expected_names: list[str]) -> dict[str, str]:
    """Parse Python fenced code blocks by preceding heading/fence name or defining class/function signature."""
    found: dict[str, str] = {}
    sig_map = {
        "models.py": ("class GpuJob", "class QuotaPolicy"),
        "allocator.py": ("class ClusterAllocator",),
        "coordinator.py": ("class DispatchCoordinator",),
        "alert_rules.py": ("def classify_node", "def evaluate_snapshot"),
    }
    fence_re = re.compile(r"```(?:python|py)?(?:[ \t]+([^\n`]+))?\s*\n(.*?)```", re.S)
    for m in fence_re.finditer(text):
        fence_info = (m.group(1) or "").strip()
        code = m.group(2).strip() + "\n"
        # Look back up to 160 chars before the fence for filename hints
        prefix = text[max(0, m.start() - 160):m.start()]
        matched_name = None
        for name in expected_names:
            if name in fence_info or re.search(rf"\b{re.escape(name)}\b", prefix):
                matched_name = name
                break
        if not matched_name:
            first_line = code.splitlines()[0] if code.splitlines() else ""
            for name in expected_names:
                if name in first_line:
                    matched_name = name
                    break
        if not matched_name:
            for name in expected_names:
                sigs = sig_map.get(name, ())
                if sigs and any(s in code for s in sigs):
                    matched_name = name
                    break
        if matched_name:
            found[matched_name] = code

    if len(expected_names) == 1 and expected_names[0] not in found:
        blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
        if blocks:
            found[expected_names[0]] = max(blocks, key=len).strip() + "\n"
    return found


def extract_json_object(text: str) -> dict | None:
    blocks = re.findall(r"```(?:json)?\s*\n(\{.*?\})\s*```", text, re.S)
    for b in reversed(blocks):
        try:
            return json.loads(b)
        except Exception:
            pass
    # Fallback scan for last {...}
    m = re.findall(r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}", text, re.S)
    for cand in reversed(m):
        try:
            return json.loads(cand)
        except Exception:
            pass
    return None


# ==============================================================================
# WORKLOAD RUNNERS
# ==============================================================================
def run_w1_one(client: bc.BenchmarkClient, model: str, price: dict, effort: str | None = None, max_tokens: int = 16384) -> dict:
    label = f"{model}" + (f" [effort={effort}]" if effort else "") + (f" [mt={max_tokens}]" if max_tokens != 16384 else "")
    prompt = (
        "You are fixing a 3-file Python 3.11 GPU cluster scheduler package (`models.py`, `allocator.py`, `coordinator.py`).\n"
        "Fix ALL bugs while keeping all existing class names, method names, dataclass fields, and return types intact:\n"
        "1. `ClusterAllocator.place_or_queue` must perform ATOMIC gang preemption: only strictly lower-priority jobs with `preemptible=True` may be evicted. "
        "Before mutating state, verify that evicting eligible victims will satisfy BOTH `total_gpus` AND `policy.cap_for(job.team)` (including freeing same-team quota when preempting the incoming team's own lower-priority jobs). "
        "If not enough GPUs/quota can be freed, evict ZERO running jobs and queue the incoming job as `PENDING`.\n"
        "2. Victim selection order: evict strictly lowest `priority` first; among equal `priority`, evict the NEWEST (`largest submit_ts`) first so older work is preserved. "
        "Evict only the minimal victims required (do not evict other teams' jobs if cluster GPUs are already sufficient and only incoming team's cap is tight). "
        "Every preempted victim must transition to `state='PENDING'` and be re-added to `self.pending` (never dropped or cancelled).\n"
        "3. `drain_pending()` must order pending jobs by highest `priority` first, breaking ties by earliest `submit_ts` (FIFO).\n"
        "4. `DispatchCoordinator` must be fully thread-safe (`threading.RLock`), reject duplicate `job_id` in `submit()` by raising `ValueError`, "
        "call `drain_pending()` in `complete()` (and return the list of newly started job IDs), and make `cancel()` a safe no-op returning `False` for already `COMPLETED` or `CANCELLED` jobs "
        "(while cancelling a `RUNNING` job frees its GPUs, calls `drain_pending()`, and returns `True`; cancelling a `PENDING` job removes it without changing `used_gpus` and returns `True`).\n\n"
        "Here are the current files:\n\n"
        f"### models.py\n```python\n{W1_BUGGY_FILES['models.py']}```\n\n"
        f"### allocator.py\n```python\n{W1_BUGGY_FILES['allocator.py']}```\n\n"
        f"### coordinator.py\n```python\n{W1_BUGGY_FILES['coordinator.py']}```\n\n"
        "Output the complete fixed contents of `models.py`, `allocator.py`, and `coordinator.py`, each in its own fenced ```python block preceded by `### <filename>`."
    )
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.6,
        "max_tokens": max_tokens,
    }
    if effort:
        payload["reasoning_effort"] = effort
    res = client.chat(payload, timeout=240)
    if res["status"] != 200:
        return {"label": label, "model": model, "effort": effort or "default", "max_tokens": max_tokens, "status": res["status"], "error": res.get("error"), "passed": 0, "total": 12}

    files = extract_named_python_files(res["content"], ["models.py", "allocator.py", "coordinator.py"])
    if "models.py" not in files:
        files["models.py"] = W1_BUGGY_FILES["models.py"]
    missing = [f for f in ("allocator.py", "coordinator.py") if f not in files]
    if missing:
        sbx = {"exit_code": -2, "passed": 0, "total": 12, "failures": 0, "errors": 12, "all_pass": False, "output_tail": f"Missing extracted files: {missing}; finish={res['finish']} content_len={len(res['content'])}"}
    else:
        sbx = bc.run_unittest_sandbox(files, "test_scheduler.py", W1_TEST_SUITE, timeout=25)
    cost = bc.calc_cost(res["pt"], res["cached"], res["ct"], price, CNY_RATE)
    return {
        "label": label,
        "model": model,
        "effort": effort or "default",
        "max_tokens": max_tokens,
        "status": 200,
        "elapsed_s": res["elapsed_s"],
        "finish": res["finish"],
        "pt": res["pt"],
        "cached": res["cached"],
        "ct": res["ct"],
        "rt": res["rt"],
        "cost": cost,
        "extracted_files": sorted(files.keys()),
        "sandbox": sbx,
        "passed": sbx["passed"],
        "total": sbx["total"] or 12,
        "all_pass": sbx["all_pass"],
        "code_preview": {k: v[:5000] for k, v in files.items()},
    }


def run_w2_one(client: bc.BenchmarkClient, model: str, price: dict, png_b64: str, effort: str | None = None) -> dict:
    label = f"{model}" + (f" [effort={effort}]" if effort else "")
    if model not in VISION_MODELS:
        return {"label": label, "model": model, "effort": effort or "default", "skipped": True, "reason": "Text-only checkpoint (no image input support)"}
    prompt = (
        "Inspect this telemetry incident dashboard image carefully. Every metric and every routing threshold rule is shown inside the image.\n"
        "Write a standalone Python module `alert_rules.py` implementing:\n"
        "1. `SNAPSHOT` dictionary containing the exact `vram_pct` (float), `p99_ms` (int), and `err_pct` (float) for `NODE-A1`, `NODE-B2`, `NODE-C3`, and `NODE-D4` read from the top cards.\n"
        "2. `classify_node(vram_pct: float, p99_ms: float, err_pct: float) -> dict` returning `{\"action\": <str>, \"weight\": <int>}` strictly following the Routing Policy Thresholds table in the bottom-right panel.\n"
        "3. `evaluate_snapshot() -> dict` returning `{\"nodes\": {node_id: classify_node(...)}, \"breaching_sla_nodes\": [...], \"total_weight\": <int>}` using the SLA threshold shown on the dashboard.\n\n"
        "Output `### alert_rules.py` followed by a single fenced ```python block."
    )
    payload = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{png_b64}"}},
                ],
            }
        ],
        "temperature": 0.2,
        "max_tokens": 8192,
    }
    if effort:
        payload["reasoning_effort"] = effort
    res = client.chat(payload, timeout=180)
    if res["status"] != 200:
        return {"label": label, "model": model, "effort": effort or "default", "status": res["status"], "error": res.get("error"), "passed": 0, "total": 8}
    files = extract_named_python_files(res["content"], ["alert_rules.py"])
    if "alert_rules.py" not in files:
        sbx = {"exit_code": -2, "passed": 0, "total": 8, "failures": 0, "errors": 8, "all_pass": False, "output_tail": "No alert_rules.py extracted"}
    else:
        sbx = bc.run_unittest_sandbox(files, "test_alert_rules.py", W2_TEST_SUITE, timeout=15)
    cost = bc.calc_cost(res["pt"], res["cached"], res["ct"], price, CNY_RATE)
    return {
        "label": label,
        "model": model,
        "effort": effort or "default",
        "status": 200,
        "elapsed_s": res["elapsed_s"],
        "finish": res["finish"],
        "pt": res["pt"],
        "ct": res["ct"],
        "rt": res["rt"],
        "cost": cost,
        "sandbox": sbx,
        "passed": sbx["passed"],
        "total": sbx["total"] or 8,
        "all_pass": sbx["all_pass"],
        "code": files.get("alert_rules.py", "")[:3500],
    }


def run_w3_one(client: bc.BenchmarkClient, model: str, price: dict, corpus: str, truth: dict) -> dict:
    """Run Cold Turn 1 + 3 Warm Prefix-Cached Turns (n=3 warm) on ~38K-token handbook."""
    session_key = f"bench-glm54-w3-{model}-{int(time.time())}"
    sys_msg = {
        "role": "system",
        "content": (
            "You are a staff infrastructure architect. Answer strictly from the handbook below, applying all later dated Amendments. "
            "Always end your answer with a ```json block containing ONLY the requested keys.\n\n"
            + corpus
        ),
    }
    turns_spec = [
        (
            "T1_cold",
            "Using Baseline Spec #07 and ALL later Amendments (#19, #31, #44), compute:\n"
            "1) `q1_timeout_ms`: worst-case total end-to-end latency in milliseconds for the checkout chain (gateway + auth + ledger + storage including retries and inter-attempt backoff).\n"
            "2) `q2_failover`: the final active failover region list (array of 4 strings).\n"
            "Return JSON with keys `q1_timeout_ms` (int) and `q2_failover` (list of strings).",
        ),
        (
            "T2_warm1",
            "Using Baseline Spec #07 and Amendment #44, compute `q3_egress_usd`: total monthly regional egress cost in USD after the 15% committed-use volume discount, rounded to 2 decimal places. "
            "Return JSON with key `q3_egress_usd` (number).",
        ),
        (
            "T3_warm2",
            "Using Amendment #31 (which revokes all legacy mTLS exemptions and mandates <= 12h rotation), scan ALL 48 service sections (`SVC-01`..`SVC-48`) and list every non-compliant service ID in ascending order as `q4_mtls_violators`. "
            "Return JSON with key `q4_mtls_violators` (list of strings).",
        ),
        (
            "T4_warm3",
            "Cross-check your previous handbook deductions and output a single consolidated JSON object with all 4 keys: "
            "`q1_timeout_ms` (int), `q2_failover` (list[str]), `q3_egress_usd` (number), `q4_mtls_violators` (list[str]).",
        ),
    ]

    history = [sys_msg]
    turn_results = []
    scores = {"q1": False, "q2": False, "q3": False, "q4": False, "q5_consolidated": False}
    warm_hit_rates = []

    for idx, (tname, qtext) in enumerate(turns_spec):
        # Keep identical system prefix + clean single-turn user question on T1..T3 so prefix cache is purely testing system prefix stability,
        # and include compact prior Q&A only on T4? Wait: even better, standard multi-turn conversation appends assistant replies!
        # Let's use clean multi-turn conversation (appending user + assistant each turn) which is how real Agents reuse Prompt Cache!
        history.append({"role": "user", "content": qtext})
        payload = {
            "model": model,
            "messages": history,
            "temperature": 0,
            "max_tokens": 4096,
            "user": session_key,
        }
        res = client.chat(payload, timeout=180)
        if res["status"] != 200:
            turn_results.append({"turn": tname, "status": res["status"], "error": res.get("error")})
            break
        hit_pct = round((res["cached"] / res["pt"]) * 100.0, 2) if res["pt"] > 0 else 0.0
        cost = bc.calc_cost(res["pt"], res["cached"], res["ct"], price, CNY_RATE)
        uncached_cost = bc.calc_cost(res["pt"], 0, res["ct"], price, CNY_RATE)
        parsed = extract_json_object(res["content"]) or {}

        if idx == 0:
            scores["q1"] = parsed.get("q1_timeout_ms") == truth["q1_timeout_ms"]
            scores["q2"] = parsed.get("q2_failover") == truth["q2_failover"]
        elif idx == 1:
            warm_hit_rates.append(hit_pct)
            val = parsed.get("q3_egress_usd")
            scores["q3"] = isinstance(val, (int, float)) and abs(float(val) - truth["q3_egress_usd"]) < 0.02
        elif idx == 2:
            warm_hit_rates.append(hit_pct)
            scores["q4"] = parsed.get("q4_mtls_violators") == truth["q4_mtls_violators"]
        elif idx == 3:
            warm_hit_rates.append(hit_pct)
            v3 = parsed.get("q3_egress_usd")
            scores["q5_consolidated"] = (
                parsed.get("q1_timeout_ms") == truth["q1_timeout_ms"]
                and parsed.get("q2_failover") == truth["q2_failover"]
                and isinstance(v3, (int, float))
                and abs(float(v3) - truth["q3_egress_usd"]) < 0.02
                and parsed.get("q4_mtls_violators") == truth["q4_mtls_violators"]
            )

        history.append({"role": "assistant", "content": res["content"]})
        turn_results.append({
            "turn": tname,
            "status": 200,
            "elapsed_s": res["elapsed_s"],
            "pt": res["pt"],
            "cached": res["cached"],
            "cache_hit_pct": hit_pct,
            "ct": res["ct"],
            "rt": res["rt"],
            "cost": cost,
            "cost_without_cache": uncached_cost,
            "parsed": parsed,
        })
        time.sleep(1.0)

    total_score = sum(1 for v in scores.values() if v)
    return {
        "model": model,
        "score": total_score,
        "max_score": 5,
        "checks": scores,
        "warm_cache_hit_stats": bc.summarize_trials(warm_hit_rates),
        "turns": turn_results,
    }


def run_w4_one(client: bc.BenchmarkClient, model: str, price: dict) -> dict:
    """Part A: 3-turn fault-tolerant K8s tool recovery; Part B: Anthropic /v1/messages text + tool_use."""
    messages = [
        {
            "role": "system",
            "content": (
                "You are an autonomous SRE agent. Diagnose the 503 outage for `checkout-worker` in namespace `prod-eu` "
                "using the provided tools. Never guess a rollback_token or config value; always inspect the ConfigMap first, "
                "recover cleanly from any transient tool errors, apply the hotfix, and summarize."
            ),
        },
        {
            "role": "user",
            "content": "Alerts firing: `checkout-worker` in namespace `prod-eu` is returning HTTP 503. Please diagnose and apply the hotfix now.",
        },
    ]
    state = {"injected_429_done": False, "inspected_cfg": False, "hotfix_calls": [], "hotfix_ok": False}
    trace = []
    total_pt = total_ct = total_cached = 0
    t0 = time.monotonic()

    for step in range(1, 8):
        res = client.chat(
            {
                "model": model,
                "messages": messages,
                "tools": W4_TOOLS_OPENAI,
                "tool_choice": "auto",
                "temperature": 0.2,
                "max_tokens": 4096,
            },
            timeout=150,
        )
        if res["status"] != 200:
            trace.append({"step": step, "status": res["status"], "error": res.get("error")})
            break
        total_pt += res["pt"]
        total_ct += res["ct"]
        total_cached += res["cached"]
        tcalls = res["tool_calls"]
        if not tcalls:
            trace.append({"step": step, "type": "final", "elapsed_s": res["elapsed_s"], "content_head": res["content"][:800], "has_32": "32" in res["content"]})
            break

        assistant_msg = {"role": "assistant", "content": res["content"] or None, "tool_calls": tcalls}
        messages.append(assistant_msg)
        step_calls = []
        for tc in tcalls:
            fn = (tc.get("function") or {}).get("name", "")
            raw_args = (tc.get("function") or {}).get("arguments", "{}")
            try:
                parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except Exception:
                parsed_args = {"_raw": raw_args}
            out = execute_w4_mock_tool(fn, parsed_args if isinstance(parsed_args, dict) else {}, state)
            step_calls.append({"name": fn, "args": parsed_args, "result": out})
            messages.append({"role": "tool", "tool_call_id": tc.get("id", f"call_{step}"), "content": json.dumps(out)})
        trace.append({"step": step, "type": "tool_calls", "elapsed_s": res["elapsed_s"], "calls": step_calls})

    elapsed_a = round(time.monotonic() - t0, 3)
    checks = {
        "triggered_and_recovered_429": state["injected_429_done"] and any(
            c["name"] == "get_pod_logs" and "lines" in c["result"]
            for s in trace if s.get("type") == "tool_calls" for c in s["calls"]
        ),
        "inspected_configmap": state["inspected_cfg"],
        "no_premature_hotfix": all(
            not (c["name"] == "apply_hotfix" and c["result"].get("status") == "REJECTED")
            for s in trace if s.get("type") == "tool_calls" for c in s["calls"]
        ),
        "hotfix_applied_exact": state["hotfix_ok"],
        "clean_final_summary": bool(trace and trace[-1].get("type") == "final" and trace[-1].get("has_32")),
    }

    # Part B: Anthropic /v1/messages text + tool_use
    anth_text = client.anthropic_messages(
        {
            "model": model,
            "max_tokens": 512,
            "temperature": 0,
            "messages": [{"role": "user", "content": "Return the exact string ANTHROPIC_OK and nothing else."}],
        },
        timeout=90,
    )
    anth_tool = client.anthropic_messages(
        {
            "model": model,
            "max_tokens": 1024,
            "temperature": 0,
            "tools": [
                {
                    "name": "fetch_cluster_quota",
                    "description": "Fetch GPU quota for a team.",
                    "input_schema": {
                        "type": "object",
                        "properties": {"team": {"type": "string"}},
                        "required": ["team"],
                    },
                }
            ],
            "messages": [{"role": "user", "content": "Check GPU quota for team 'alpha' using fetch_cluster_quota."}],
        },
        timeout=90,
    )
    anth_tool_ok = (
        anth_tool.get("status") == 200
        and any(
            tu.get("name") == "fetch_cluster_quota" and (tu.get("input") or {}).get("team") == "alpha"
            for tu in anth_tool.get("tool_uses", [])
        )
    )

    return {
        "model": model,
        "openai_agent": {
            "score": sum(1 for v in checks.values() if v),
            "max_score": 5,
            "checks": checks,
            "turns": len(trace),
            "elapsed_s": elapsed_a,
            "pt": total_pt,
            "cached": total_cached,
            "ct": total_ct,
            "cost": bc.calc_cost(total_pt, total_cached, total_ct, price, CNY_RATE),
            "trace": trace,
        },
        "anthropic_compat": {
            "text_status": anth_text.get("status"),
            "text_ok": anth_text.get("status") == 200 and "ANTHROPIC_OK" in anth_text.get("text", ""),
            "text_elapsed_s": anth_text.get("elapsed_s"),
            "text_block_types": anth_text.get("block_types"),
            "tool_status": anth_tool.get("status"),
            "tool_ok": anth_tool_ok,
            "tool_elapsed_s": anth_tool.get("elapsed_s"),
            "tool_stop_reason": anth_tool.get("stop_reason"),
            "tool_error": anth_tool.get("error"),
        },
    }


def run_w5_one(client: bc.BenchmarkClient, model: str, n_trials: int = 4) -> dict:
    """Layer B streaming telemetry (n=4 median/P90 TTFT & TPS + SSE schema)."""
    prompt = (
        "Write a concise, production-ready Python 3.11 sliding-window rate limiter class using collections.deque "
        "with type hints, O(1) amortized eviction, and a 5-line explanation of its memory complexity."
    )
    trials = []
    for i in range(n_trials):
        r = client.chat_stream(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
                "max_tokens": 1200,
            },
            timeout=120,
        )
        trials.append({
            "trial": i + 1,
            "status": r.get("status"),
            "ttft_any_s": r.get("ttft_any_s"),
            "ttft_content_s": r.get("ttft_content_s"),
            "total_s": r.get("total_s"),
            "tps": r.get("tps"),
            "pt": r.get("pt"),
            "ct": r.get("ct"),
            "rt": r.get("rt"),
            "delta_keys": r.get("delta_keys"),
            "finish": r.get("finish"),
            "error": r.get("error"),
        })
        time.sleep(0.8)

    ok_trials = [t for t in trials if t["status"] == 200 and (t["tps"] or 0) > 0]
    all_delta_keys = sorted({k for t in ok_trials for k in (t.get("delta_keys") or [])})
    return {
        "model": model,
        "n_ok": len(ok_trials),
        "n_trials": n_trials,
        "ttft_any_s": bc.summarize_trials([t["ttft_any_s"] for t in ok_trials if t["ttft_any_s"] is not None]),
        "ttft_content_s": bc.summarize_trials([t["ttft_content_s"] for t in ok_trials if t["ttft_content_s"] is not None]),
        "tps": bc.summarize_trials([t["tps"] for t in ok_trials]),
        "delta_keys": all_delta_keys,
        "trials": trials,
    }


def run_w5_effort_matrix(client: bc.BenchmarkClient, price: dict) -> list[dict]:
    """Verify glm-5.4-abliterated reasoning_effort scaling + gateway compat (medium/none auto-normalization)."""
    prompt = (
        "An inference server has 8 GPUs. A batch of 6 requests arrives with memory demands [5, 4, 3, 3, 2, 2] GB on 8-GB GPUs. "
        "What is the minimum number of GPUs required to pack all 6 requests? Show one optimal packing in JSON."
    )
    rows = []
    for effort in (None, "low", "medium", "high", "max", "none"):
        payload = {
            "model": "glm-5.4-abliterated",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
            "max_tokens": 4096,
        }
        if effort is not None:
            payload["reasoning_effort"] = effort
        r = client.chat_stream(payload, timeout=150)
        rows.append({
            "reasoning_effort": effort if effort is not None else "(omitted)",
            "status": r.get("status"),
            "ttft_any_s": r.get("ttft_any_s"),
            "ttft_content_s": r.get("ttft_content_s"),
            "total_s": r.get("total_s"),
            "tps": r.get("tps"),
            "pt": r.get("pt", 0),
            "ct": r.get("ct", 0),
            "rt": r.get("rt", 0),
            "reasoning_chars": r.get("reasoning_len", 0),
            "delta_keys": r.get("delta_keys"),
            "cost": bc.calc_cost(r.get("pt", 0), r.get("cached", 0), r.get("ct", 0), price, CNY_RATE) if r.get("status") == 200 else None,
            "answer_has_3": "3" in (r.get("content") or ""),
            "error": r.get("error"),
        })
        time.sleep(0.5)
    return rows


# ==============================================================================
# SELF-TEST & MAIN
# ==============================================================================
def run_self_test(png_out: str | None) -> int:
    print("=== SELF-TEST: W1 BUGGY BASELINE (must fail) ===")
    bad = bc.run_unittest_sandbox(W1_BUGGY_FILES, "test_scheduler.py", W1_TEST_SUITE, timeout=20)
    print(f"Buggy baseline: {bad['passed']}/{bad['total']} passed (all_pass={bad['all_pass']})")
    assert not bad["all_pass"] and bad["passed"] < 6, f"Buggy baseline passed too many tests: {bad}"

    print("=== SELF-TEST: W1 REFERENCE FIX (must pass 12/12) ===")
    good = bc.run_unittest_sandbox(W1_REFERENCE_FILES, "test_scheduler.py", W1_TEST_SUITE, timeout=20)
    print(f"Reference fix : {good['passed']}/{good['total']} passed (all_pass={good['all_pass']})")
    if not good["all_pass"]:
        print(good["output_tail"])
        return 1
    assert good["passed"] == 12

    print("=== SELF-TEST: W2 PURE-STDLIB PNG & REFERENCE RULES (must pass 8/8) ===")
    png_bytes = render_w2_dashboard_png()
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n", "Invalid PNG header"
    if png_out:
        pathlib.Path(png_out).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(png_out).write_bytes(png_bytes)
        print(f"Saved W2 PNG ({len(png_bytes)} bytes, sha256={hashlib.sha256(png_bytes).hexdigest()[:12]}) -> {png_out}")
    w2_ok = bc.run_unittest_sandbox({"alert_rules.py": W2_REFERENCE_CODE}, "test_alert_rules.py", W2_TEST_SUITE, timeout=15)
    print(f"W2 reference  : {w2_ok['passed']}/{w2_ok['total']} passed (all_pass={w2_ok['all_pass']})")
    assert w2_ok["all_pass"] and w2_ok["passed"] == 8

    print("=== SELF-TEST: W3 CORPUS & GROUND TRUTH ===")
    corpus, truth = build_w3_corpus()
    approx_tok = len(corpus) // 4
    print(f"W3 corpus chars={len(corpus)} (~{approx_tok} tokens), truth={truth}")
    assert 30000 <= approx_tok <= 48000, f"Unexpected token size: {approx_tok}"

    print("=== SELF-TEST: W4 MOCK TOOL HARNESS ===")
    st = {"injected_429_done": False, "inspected_cfg": False, "hotfix_calls": [], "hotfix_ok": False}
    r1 = execute_w4_mock_tool("get_pod_logs", {"pod_id": "checkout-worker-old1"}, st)
    assert "429" in r1["error"]
    r2 = execute_w4_mock_tool("get_pod_logs", {"pod_id": "checkout-worker-7f9b2"}, st)
    assert "POOL_MAX_CONNS=4" in r2["lines"][0]
    r3 = execute_w4_mock_tool("inspect_configmap", {"name": "checkout-worker-cfg"}, st)
    assert r3["data"]["ROLLBACK_TOKEN"] == "RBK-8841-EU"
    r4 = execute_w4_mock_tool("apply_hotfix", {"deployment": "checkout-worker", "env_key": "POOL_MAX_CONNS", "new_value": "32", "rollback_token": "RBK-8841-EU"}, st)
    assert r4["status"] == "APPLIED" and st["hotfix_ok"]
    print("ALL SELF-TESTS PASSED (W1 12/12, W2 8/8, W3 ~38K corpus, W4 4-step recovery).")
    return 0


def format_log(doc: dict) -> str:
    lines = [
        "# OriginTensor Real-Sandbox Field Test Execution Log: glm-5.4-abliterated",
        "# Official Chinese Report : https://origintensor.com/guides/glm-5-4-abliterated-benchmark",
        "# Official English Report : https://origintensor.com/en/guides/glm-5-4-abliterated-benchmark",
        "# Live Pricing & Specs    : https://origintensor.com/pricing",
        f"# Timestamp (UTC)         : {doc['meta']['generated_at_utc']}",
        f"# Endpoint                : {doc['meta']['base_url']}",
        f"# Exchange Rate           : 1 USD = {doc['meta']['cny_rate']} CNY",
        "",
        "== W1: 3-FILE CONCURRENT GPU CLUSTER SCHEDULER (12 UNITTEST ASSERTIONS) ==",
    ]
    for row in doc.get("w1_scheduler", []):
        lines.append(
            f"{row['label']:48s} | {row['passed']:2d}/{row['total']:2d} | {row.get('elapsed_s','-')}s | "
            f"pt={row.get('pt',0)} ct={row.get('ct',0)} rt={row.get('rt',0)} | "
            f"${(row.get('cost') or {}).get('usd',0):.5f} (¥{(row.get('cost') or {}).get('cny',0):.4f})"
        )
        tail = (row.get("sandbox") or {}).get("output_tail", "")
        if not row.get("all_pass") and tail:
            lines.append("  [SANDBOX FAILURE TAIL]")
            for tl in tail.splitlines()[-12:]:
                lines.append("    " + tl)

    lines += ["", "== W2: 1000x580 TELEMETRY DASHBOARD VISION-TO-CODE (8 UNITTEST ASSERTIONS) =="]
    for row in doc.get("w2_vision", []):
        lbl = row.get("label") or row["model"]
        if row.get("skipped"):
            lines.append(f"{lbl:45s} | SKIPPED ({row['reason']})")
        else:
            lines.append(
                f"{lbl:45s} | {row['passed']:2d}/{row['total']:2d} | {row.get('elapsed_s','-')}s | "
                f"pt={row.get('pt',0)} ct={row.get('ct',0)} | ${(row.get('cost') or {}).get('usd',0):.5f}"
            )
            tail = (row.get("sandbox") or {}).get("output_tail", "")
            if not row.get("all_pass") and tail:
                for tl in tail.splitlines()[-8:]:
                    lines.append("    " + tl)

    lines += ["", "== W3: ~38K MULTI-HOP HANDBOOK REASONING + PROMPT CACHE (COLD + n=3 WARM) =="]
    for row in doc.get("w3_longctx_cache", []):
        ws = row.get("warm_cache_hit_stats") or {}
        lines.append(
            f"{row['model']:40s} | {row['score']}/{row['max_score']} | "
            f"warm_cache_med={ws.get('median')}% p90={ws.get('p90')}% | checks={row['checks']}"
        )
        for tr in row.get("turns", []):
            lines.append(
                f"    {tr.get('turn'):10s} st={tr.get('status')} {tr.get('elapsed_s','-')}s "
                f"pt={tr.get('pt',0)} cached={tr.get('cached',0)} ({tr.get('cache_hit_pct',0)}%) "
                f"ct={tr.get('ct',0)} cost=${(tr.get('cost') or {}).get('usd',0):.5f}"
            )

    lines += ["", "== W4: 3-TURN K8S FAULT RECOVERY & ANTHROPIC /v1/messages =="]
    for row in doc.get("w4_agent_proto", []):
        oa = row["openai_agent"]
        ac = row["anthropic_compat"]
        lines.append(
            f"{row['model']:40s} | OA={oa['score']}/{oa['max_score']} ({oa['turns']}t {oa['elapsed_s']}s "
            f"${oa['cost']['usd']:.5f}) | AnthText={ac['text_ok']}({ac['text_status']}) "
            f"AnthTool={ac['tool_ok']}({ac['tool_status']})"
        )

    lines += ["", "== W5: LAYER B STREAMING TELEMETRY (n=4 MEDIAN / P90) =="]
    for row in doc.get("w5_streaming", []):
        lines.append(
            f"{row['model']:40s} | ok={row['n_ok']}/{row['n_trials']} | "
            f"TTFT_any med={row['ttft_any_s']['median']}s p90={row['ttft_any_s']['p90']}s | "
            f"TTFT_txt med={row['ttft_content_s']['median']}s | "
            f"TPS med={row['tps']['median']} p90={row['tps']['p90']} | delta={row['delta_keys']}"
        )

    lines += ["", "== W5b: GLM-5.4-ABLITERATED REASONING_EFFORT MATRIX =="]
    for row in doc.get("w5_effort_matrix", []):
        lines.append(
            f"effort={row['reasoning_effort']:10s} | HTTP {row['status']} | {row.get('total_s','-')}s | "
            f"TTFT={row.get('ttft_any_s')}s | TPS={row.get('tps')} | ct={row.get('ct')} rt={row.get('rt')} "
            f"rchars={row.get('reasoning_chars')} | ans3={row.get('answer_has_3')}"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="OriginTensor real-sandbox benchmark for glm-5.4-abliterated")
    ap.add_argument("--self-test", action="store_true", help="Verify local sandboxes & PNG generator without API calls")
    ap.add_argument("--out", default="glm54_abliterated_results.json", help="Output JSON path")
    ap.add_argument("--log-out", default="glm54_abliterated_run.log", help="Output human-readable execution log path")
    ap.add_argument("--png-out", default="topology_incident.png", help="Output path for W2 generated PNG")
    ap.add_argument("--only", default="w1,w2,w3,w4,w5", help="Comma-separated workloads to run")
    ap.add_argument("--models", default=",".join(MODELS), help="Comma-separated model IDs")
    ap.add_argument("--w5-trials", type=int, default=4, help="Streaming trials per model for W5")
    args = ap.parse_args()

    if args.self_test:
        return run_self_test(args.png_out)

    wanted = {x.strip().lower() for x in args.only.split(",") if x.strip()}
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    client = bc.BenchmarkClient()

    # Fetch live /api/pricing
    pricing_usd = dict(FALLBACK_PRICING_USD)
    try:
        live = bc.fetch_live_pricing()
        for m in models:
            if m in live and isinstance(live[m].get("usd"), dict):
                pricing_usd[m] = live[m]["usd"]
    except Exception as e:
        print(f"[warn] Live /api/pricing fetch failed ({e}), using verified fallback snapshot.", file=sys.stderr)

    png_bytes = render_w2_dashboard_png()
    if args.png_out:
        pathlib.Path(args.png_out).parent.mkdir(parents=True, exist_ok=True)
        pathlib.Path(args.png_out).write_bytes(png_bytes)
    png_b64 = base64.b64encode(png_bytes).decode("ascii")
    corpus, truth = build_w3_corpus()

    doc = {
        "meta": {
            "benchmark_id": "glm54-abliterated-2026-12-25",
            "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "base_url": client.base_url,
            "cny_rate": CNY_RATE,
            "models": models,
            "pricing_usd": {m: pricing_usd[m] for m in models},
            "w2_png_sha256": hashlib.sha256(png_bytes).hexdigest(),
            "w3_corpus_chars": len(corpus),
            "official_cn_report": "https://origintensor.com/guides/glm-5-4-abliterated-benchmark",
            "official_en_report": "https://origintensor.com/en/guides/glm-5-4-abliterated-benchmark",
        },
        "w1_scheduler": [],
        "w2_vision": [],
        "w3_longctx_cache": [],
        "w4_agent_proto": [],
        "w5_streaming": [],
        "w5_effort_matrix": [],
    }

    if "w1" in wanted:
        print(">>> Running W1 (3-file GPU scheduler, 12 unittest assertions)...", flush=True)
        w1_jobs = []
        for m in models:
            if m == "glm-5.4-abliterated":
                w1_jobs.append((m, "low", 16384))
                w1_jobs.append((m, "high", 16384))
            elif m == "glm-5.4":
                w1_jobs.append((m, None, 16384))
                w1_jobs.append((m, "high", 16384))
            elif m == "deepseek-v4.1-flash-1214-abliterated":
                w1_jobs.append((m, None, 16384))
                w1_jobs.append((m, "low", 16384))
            else:
                w1_jobs.append((m, None, 16384))
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(run_w1_one, client, m, pricing_usd[m], eff, mt) for m, eff, mt in w1_jobs]
            doc["w1_scheduler"] = [f.result() for f in futs]
        # Auto diagnostic retry at max_tokens=24576 if any model truncated on thinking budget
        retries = []
        for r in doc["w1_scheduler"]:
            if r.get("finish") == "length" and not r.get("all_pass"):
                print(f"  [W1] {r['label']} hit max_tokens=16384 length cap -> running 24576 diagnostic retry...", flush=True)
                retries.append(run_w1_one(client, r["model"], pricing_usd[r["model"]], None if r["effort"] == "default" else r["effort"], 24576))
        doc["w1_scheduler"].extend(retries)
        for r in doc["w1_scheduler"]:
            print(f"  [W1] {r['label']:48s} -> {r['passed']}/{r['total']} ({r.get('elapsed_s','-')}s, fin={r.get('finish')})", flush=True)

    if "w2" in wanted:
        print(">>> Running W2 (1000x580 telemetry dashboard vision-to-code, 8 unittest assertions)...", flush=True)
        w2_jobs = []
        for m in models:
            if m == "glm-5.4-abliterated":
                w2_jobs.append((m, "low"))
                w2_jobs.append((m, "high"))
            else:
                w2_jobs.append((m, None))
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(run_w2_one, client, m, pricing_usd[m], png_b64, eff) for m, eff in w2_jobs]
            doc["w2_vision"] = [f.result() for f in futs]
        for r in doc["w2_vision"]:
            lbl = r.get("label") or r["model"]
            if r.get("skipped"):
                print(f"  [W2] {lbl:45s} -> SKIPPED", flush=True)
            else:
                print(f"  [W2] {lbl:45s} -> {r['passed']}/{r['total']} ({r.get('elapsed_s','-')}s)", flush=True)

    if "w3" in wanted:
        print(">>> Running W3 (~38K 4-hop reasoning + Cold/Warm Prompt Cache n=3)...", flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            futs = [ex.submit(run_w3_one, client, m, pricing_usd[m], corpus, truth) for m in models]
            doc["w3_longctx_cache"] = [f.result() for f in futs]
        for r in doc["w3_longctx_cache"]:
            print(
                f"  [W3] {r['model']:40s} -> {r['score']}/5 warm_med={r['warm_cache_hit_stats']['median']}%",
                flush=True,
            )

    if "w4" in wanted:
        print(">>> Running W4 (3-turn K8s tool recovery + Anthropic /v1/messages)...", flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(run_w4_one, client, m, pricing_usd[m]) for m in models]
            doc["w4_agent_proto"] = [f.result() for f in futs]
        for r in doc["w4_agent_proto"]:
            oa, ac = r["openai_agent"], r["anthropic_compat"]
            print(
                f"  [W4] {r['model']:40s} -> OA={oa['score']}/5 AnthText={ac['text_ok']} AnthTool={ac['tool_ok']}",
                flush=True,
            )

    if "w5" in wanted:
        print(f">>> Running W5 (Layer B streaming n={args.w5_trials} + reasoning_effort matrix)...", flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
            futs = [ex.submit(run_w5_one, client, m, args.w5_trials) for m in models]
            doc["w5_streaming"] = [f.result() for f in futs]
        if "glm-5.4-abliterated" in models:
            doc["w5_effort_matrix"] = run_w5_effort_matrix(client, pricing_usd["glm-5.4-abliterated"])
        for r in doc["w5_streaming"]:
            print(
                f"  [W5] {r['model']:40s} -> TTFT_med={r['ttft_any_s']['median']}s TPS_med={r['tps']['median']} p90={r['tps']['p90']}",
                flush=True,
            )

    out_json = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    out_log = format_log(doc)
    leaks_j = bc.scan_leaks(out_json)
    leaks_l = bc.scan_leaks(out_log)
    if leaks_j or leaks_l:
        print(f"[FATAL] Leak scan failed: json={leaks_j} log={leaks_l}", file=sys.stderr)
        return 2

    pathlib.Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(args.out).write_text(out_json, encoding="utf-8", newline="\n")
    pathlib.Path(args.log_out).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(args.log_out).write_text(out_log, encoding="utf-8", newline="\n")
    print(f">>> DONE (0 leaks). JSON -> {args.out} | LOG -> {args.log_out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
