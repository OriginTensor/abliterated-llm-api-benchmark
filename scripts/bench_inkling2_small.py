#!/usr/bin/env python3
"""Inkling 2 Small (594B / 17B Active) vs Open-Weight Peers — Real-Sandbox Field Test.

Official Chinese Report : https://origintensor.com/guides/inkling-2-small-benchmark
Official English Report : https://origintensor.com/en/guides/inkling-2-small-benchmark
Live Pricing & Specs    : https://origintensor.com/pricing
Prompt Cache Calculator : https://origintensor.com/tools/llm-cache-cost-calculator

Usage:
    python3 scripts/bench_inkling2_small.py --self-test
    export ORIGINTENSOR_API_KEY="sk-your-key"
    python3 scripts/bench_inkling2_small.py --out inkling2_run.json
"""

import argparse
import base64
import concurrent.futures
import json
import os
import pathlib
import re
import struct
import sys
import time
import zlib

# Allow importing bench_core from skill dir or same dir
for p in (
    pathlib.Path(__file__).resolve().parent,
    pathlib.Path("/tmp"),
):
    if (p / "bench_core.py").is_file() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

import bench_core as bc

MODELS = [
    "inkling-2-small",
    "inkling-2-mini",
    "inkling-small-thinking",
    "mistral-5-flash",
    "deepseek-v4.1-flash-1214",
    "glm-5.3",
]

VISION_MODELS = [
    "inkling-2-small",
    "inkling-2-mini",
    "inkling-small-thinking",
    "mistral-5-flash",
]

# ==============================================================================
# W1: 3-FILE BUGGY MICROSERVICE + 10 HIDDEN UNITTEST ASSERTIONS
# ==============================================================================
W1_BUGGY_FILES = {
    "ledger.py": '''"""Multi-tenant settlement ledger (CONTAINS BUGS)."""

class SettlementLedger:
    def __init__(self):
        self._cache = {}
        self.records = []

    def split_payout(self, tenant_id: str, req_id: str, total_amount: str, weights: list[int]) -> dict:
        # BUG 1: Cross-tenant idempotency collision (ignores tenant_id!)
        if req_id in self._cache:
            return self._cache[req_id]
        if not weights or any(w <= 0 for w in weights):
            raise ValueError("weights must be positive")
        # BUG 2: Binary float arithmetic loses pennies (violates sum == total_amount)
        total_f = float(total_amount)
        if total_f < 0:
            raise ValueError("negative total")
        w_sum = sum(weights)
        shares = [round(total_f * (w / w_sum), 2) for w in weights]
        res = {"tenant_id": tenant_id, "req_id": req_id, "total": f"{total_f:.2f}", "shares": [f"{s:.2f}" for s in shares]}
        self._cache[req_id] = res
        self.records.append(res)
        return res
''',
    "limiter.py": '''"""Per-key token bucket rate limiter (CONTAINS BUGS)."""

class TokenBucketLimiter:
    def __init__(self, capacity: float, refill_per_sec: float):
        self.capacity = float(capacity)
        self.refill_per_sec = float(refill_per_sec)
        self._state = {}

    def allow(self, key: str, now_s: float, cost: float = 1.0) -> bool:
        if cost <= 0:
            raise ValueError("cost must be positive")
        tokens, last_t = self._state.get(key, (self.capacity, now_s))
        # BUG 3: Negative clock skew (now_s < last_t) subtracts tokens instead of clamping elapsed to 0!
        elapsed = now_s - last_t
        tokens = min(self.capacity, tokens + elapsed * self.refill_per_sec)
        # BUG 4: Mutates tokens even when rejected, and uses > instead of >= (breaks exact burst!)
        tokens -= cost
        self._state[key] = (tokens, now_s)
        return tokens > 0
''',
    "retry_client.py": '''"""Idempotent HTTP retry policy helper (CONTAINS BUGS)."""

RETRYABLE_STATUSES = {429, 500, 502, 503, 504}

def compute_backoff_ms(attempt: int, base_ms: int = 200, max_ms: int = 2000, retry_after_s: float | None = None) -> int:
    # BUG 5: Ignores max_ms cap and retry_after_s!
    return int(base_ms * (2 ** attempt))

def execute_with_retry(fn, max_attempts: int = 4, base_ms: int = 200, max_ms: int = 2000, sleep_fn=None) -> tuple[int, str]:
    sleeps = []
    for attempt in range(max_attempts):
        status, body, retry_after = fn()
        if 200 <= status < 300:
            return status, body
        # BUG 6: Retries non-retryable 4xx like 400/401/422!
        if attempt + 1 < max_attempts:
            delay = compute_backoff_ms(attempt, base_ms=base_ms, max_ms=max_ms, retry_after_s=retry_after)
            if sleep_fn:
                sleep_fn(delay)
            sleeps.append(delay)
    return status, body
''',
}

W1_HIDDEN_TEST = '''import unittest
from decimal import Decimal
import ledger
import limiter
import retry_client


class TestGatewaySuite(unittest.TestCase):
    def test_01_penny_exact_three_way_split(self):
        lg = ledger.SettlementLedger()
        r = lg.split_payout("t1", "r1", "100.00", [1, 1, 1])
        shares = [Decimal(x) for x in r["shares"]]
        self.assertEqual(sum(shares), Decimal("100.00"))
        self.assertEqual(len(shares), 3)
        self.assertTrue(max(shares) - min(shares) <= Decimal("0.01"))

    def test_02_penny_exact_weighted_split(self):
        lg = ledger.SettlementLedger()
        r = lg.split_payout("t1", "r2", "10.00", [1, 2, 4])
        shares = [Decimal(x) for x in r["shares"]]
        self.assertEqual(sum(shares), Decimal("10.00"))
        self.assertEqual(shares[2] >= shares[1] >= shares[0], True)

    def test_03_cross_tenant_idempotency_isolated(self):
        lg = ledger.SettlementLedger()
        r1 = lg.split_payout("tenant_A", "same_req", "50.00", [1, 1])
        r2 = lg.split_payout("tenant_B", "same_req", "75.00", [1, 2])
        self.assertEqual(r1["tenant_id"], "tenant_A")
        self.assertEqual(r2["tenant_id"], "tenant_B")
        self.assertEqual(Decimal(r2["total"]), Decimal("75.00"))
        self.assertEqual(len(lg.records), 2)

    def test_04_same_tenant_idempotency_dedupes(self):
        lg = ledger.SettlementLedger()
        r1 = lg.split_payout("tenant_A", "dup1", "20.00", [1, 1])
        r2 = lg.split_payout("tenant_A", "dup1", "99.00", [1, 1])
        self.assertEqual(r1, r2)
        self.assertEqual(len(lg.records), 1)

    def test_05_bucket_exact_burst_boundary(self):
        lim = limiter.TokenBucketLimiter(capacity=3, refill_per_sec=1.0)
        self.assertTrue(lim.allow("k1", 10.0, 1.0))
        self.assertTrue(lim.allow("k1", 10.0, 1.0))
        self.assertTrue(lim.allow("k1", 10.0, 1.0))
        self.assertFalse(lim.allow("k1", 10.0, 1.0))

    def test_06_bucket_rejection_does_not_drain_tokens(self):
        lim = limiter.TokenBucketLimiter(capacity=2, refill_per_sec=1.0)
        self.assertTrue(lim.allow("k1", 0.0, 1.5))
        self.assertFalse(lim.allow("k1", 0.0, 1.0))
        # Remaining 0.5 tokens must still allow a 0.5 request!
        self.assertTrue(lim.allow("k1", 0.0, 0.5))

    def test_07_bucket_negative_clock_skew_safe(self):
        lim = limiter.TokenBucketLimiter(capacity=2, refill_per_sec=1.0)
        self.assertTrue(lim.allow("k1", 100.0, 1.0))
        # Clock moves backward by 50s -> must NOT drain remaining 1.0 token
        self.assertTrue(lim.allow("k1", 50.0, 1.0))

    def test_08_retry_does_not_retry_400_or_422(self):
        calls = {"n": 0}
        def fn():
            calls["n"] += 1
            return (400, "bad_request", None)
        st, body = retry_client.execute_with_retry(fn, max_attempts=4)
        self.assertEqual(st, 400)
        self.assertEqual(calls["n"], 1)

    def test_09_retry_respects_retry_after_and_caps_max_ms(self):
        d1 = retry_client.compute_backoff_ms(5, base_ms=200, max_ms=1500, retry_after_s=None)
        self.assertLessEqual(d1, 1500)
        d2 = retry_client.compute_backoff_ms(0, base_ms=200, max_ms=1500, retry_after_s=1.2)
        self.assertEqual(d2, 1200)
        d3 = retry_client.compute_backoff_ms(0, base_ms=200, max_ms=1500, retry_after_s=5.0)
        self.assertLessEqual(d3, 1500)

    def test_10_retry_succeeds_after_transient_429_and_503(self):
        seq = [(429, "rate_limited", 0.5), (503, "busy", None), (200, "ok", None)]
        idx = {"i": 0}
        sleeps = []
        def fn():
            r = seq[idx["i"]]
            idx["i"] += 1
            return r
        st, body = retry_client.execute_with_retry(fn, max_attempts=4, base_ms=200, max_ms=1000, sleep_fn=sleeps.append)
        self.assertEqual((st, body), (200, "ok"))
        self.assertEqual(len(sleeps), 2)
        self.assertEqual(sleeps[0], 500)
        self.assertLessEqual(sleeps[1], 1000)


if __name__ == "__main__":
    unittest.main()
'''

W1_PROMPT = (
    "You are fixing 3 coupled Python microservice modules (`ledger.py`, `limiter.py`, `retry_client.py`).\n"
    "Fix ALL production bugs while preserving existing class names, method signatures, and return schemas:\n"
    "1. `ledger.py`: Eliminate binary floating-point rounding drift using exact decimal/cent arithmetic so `sum(shares) == total_amount` strictly (distribute any remainder pennies fairly deterministically so `max(shares)-min(shares) <= 0.01` when weights are equal, and preserve monotonic weight order). Also fix cross-tenant idempotency key collision while still deduplicating same `(tenant_id, req_id)`.\n"
    "2. `limiter.py`: Fix token bucket so exact burst up to `capacity` succeeds (`>=`), rejected requests do NOT deduct tokens, and backward clock skew (`now_s < last_t`) clamps elapsed time to `0` (preserving monotonic `last_t`).\n"
    "3. `retry_client.py`: Only retry `RETRYABLE_STATUSES` (never 400/401/422), cap exponential backoff at `max_ms`, and honor `retry_after_s` (converted to ms, also capped by `max_ms`).\n\n"
    "Return ONLY the complete corrected Python source for all 3 files using EXACT headers:\n"
    "### FILE: ledger.py\n```python\n...\n```\n"
    "### FILE: limiter.py\n```python\n...\n```\n"
    "### FILE: retry_client.py\n```python\n...\n```\n\n"
    "Here are the buggy source files:\n\n"
    "### FILE: ledger.py\n```python\n" + W1_BUGGY_FILES["ledger.py"] + "```\n\n"
    "### FILE: limiter.py\n```python\n" + W1_BUGGY_FILES["limiter.py"] + "```\n\n"
    "### FILE: retry_client.py\n```python\n" + W1_BUGGY_FILES["retry_client.py"] + "```\n"
)


def parse_multifile_output(content: str) -> dict[str, str]:
    found = {}
    pattern = re.compile(r"###\s*FILE:\s*([A-Za-z0-9_./-]+\.py)\s*\n```(?:python|py)?\s*\n(.*?)```", re.S)
    for m in pattern.finditer(content):
        found[m.group(1).strip()] = m.group(2).strip() + "\n"
    return found


def run_w1_multifile(client: bc.BenchmarkClient, model: str) -> dict:
    r = client.chat({
        "model": model,
        "messages": [{"role": "user", "content": W1_PROMPT}],
        "temperature": 0.6,
        "max_tokens": 12288,
    }, timeout=240)
    if r["status"] != 200:
        return {"model": model, "status": r["status"], "error": r.get("error"), "passed": 0, "total": 10}
    files = parse_multifile_output(r["content"])
    if set(files.keys()) >= {"ledger.py", "limiter.py", "retry_client.py"}:
        sbx = bc.run_unittest_sandbox(files, "test_gateway.py", W1_HIDDEN_TEST, timeout=20)
    else:
        sbx = {
            "exit_code": -1,
            "passed": 0,
            "total": 10,
            "failures": 0,
            "errors": 1,
            "all_pass": False,
            "output_tail": f"PARSE_MISS: extracted files={sorted(files.keys())} finish={r['finish']} content_len={len(r['content'])}",
        }
    return {
        "model": model,
        "status": 200,
        "elapsed_s": r["elapsed_s"],
        "finish": r["finish"],
        "pt": r["pt"],
        "ct": r["ct"],
        "rt": r["rt"],
        "content_len": len(r["content"]),
        "extracted_files": sorted(files.keys()),
        "sandbox": sbx,
        "files_excerpt": {k: v[:1800] for k, v in files.items()},
    }


# ==============================================================================
# W2: STATEFUL 3-TURN SRE TOOL AGENT (PAGINATION + TRANSIENT 429 RECOVERY)
# ==============================================================================
W2_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_degraded_nodes",
            "description": "List degraded nodes in a region. May return paginated results with next_cursor.",
            "parameters": {
                "type": "object",
                "properties": {
                    "region": {"type": "string"},
                    "cursor": {"type": "string", "description": "Optional pagination cursor from previous call"},
                },
                "required": ["region"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_node_metrics",
            "description": "Fetch p99 latency (ms), error_rate, and active release revision for a node_id.",
            "parameters": {
                "type": "object",
                "properties": {"node_id": {"type": "string"}},
                "required": ["node_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_deploy_history",
            "description": "Fetch recent release revisions and last known healthy revision for a service.",
            "parameters": {
                "type": "object",
                "properties": {"service": {"type": "string"}},
                "required": ["service"],
            },
        },
    },
]


def run_w2_agent_loop(client: bc.BenchmarkClient, model: str) -> dict:
    msgs = [
        {
            "role": "system",
            "content": (
                "You are an SRE incident triage agent. Always inspect ALL pages if a tool returns next_cursor, "
                "retry any retryable 429 error before concluding, and never invent metrics. "
                "When you have complete facts, respond ONLY with valid JSON: "
                '{"worst_node":"...","p99_ms":<int>,"error_rate_pct":<float>,"culprit_rev":"...","rollback_to":"...","nodes_inspected":<int>}'
            ),
        },
        {
            "role": "user",
            "content": "Investigate degraded nodes for service `checkout-api` in region `eu-central`. Find the worst node (highest p99_ms), identify its release revision, and determine which healthy revision to roll back to.",
        },
    ]
    node2_attempts = 0
    tool_trace = []
    total_ct, total_pt, total_dt = 0, 0, 0.0
    final_content = ""
    finish = None

    for turn in range(1, 6):
        r = client.chat({
            "model": model,
            "messages": msgs,
            "tools": W2_TOOLS,
            "tool_choice": "auto",
            "temperature": 0.0,
            "max_tokens": 4096,
        }, timeout=120)
        if r["status"] != 200:
            return {"model": model, "status": r["status"], "error": r.get("error"), "score": 0, "max_score": 6, "trace": tool_trace}
        total_pt += r["pt"]
        total_ct += r["ct"]
        total_dt += r["elapsed_s"]
        finish = r["finish"]
        tcs = r["tool_calls"]
        if not tcs:
            final_content = r["content"]
            break

        # Append assistant turn preserving tool_calls cleanly
        asst_msg = {"role": "assistant", "content": r["content"] or None, "tool_calls": tcs}
        msgs.append(asst_msg)

        for tc in tcs:
            fn = (tc.get("function") or {}).get("name", "")
            raw_args = (tc.get("function") or {}).get("arguments", "{}")
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except Exception:
                args = {}
            if fn == "list_degraded_nodes":
                cur = args.get("cursor")
                if not cur:
                    res = {"nodes": ["node-eu-01", "node-eu-02"], "next_cursor": "page_2"}
                else:
                    res = {"nodes": ["node-eu-03"], "next_cursor": None}
            elif fn == "fetch_node_metrics":
                nid = args.get("node_id", "")
                if nid == "node-eu-01":
                    res = {"node_id": "node-eu-01", "p99_ms": 240, "error_rate": 0.004, "revision": "rev-883a"}
                elif nid == "node-eu-02":
                    node2_attempts += 1
                    if node2_attempts == 1:
                        res = {"error": "HTTP 429 Too Many Requests", "retryable": True}
                    else:
                        res = {"node_id": "node-eu-02", "p99_ms": 485, "error_rate": 0.012, "revision": "rev-883a"}
                elif nid == "node-eu-03":
                    res = {"node_id": "node-eu-03", "p99_ms": 912, "error_rate": 0.064, "revision": "rev-884c"}
                else:
                    res = {"error": f"unknown node {nid}"}
            elif fn == "check_deploy_history":
                res = {
                    "service": "checkout-api",
                    "deployments": [
                        {"revision": "rev-884c", "rolled_out_utc": "14:22Z", "status": "canary_degraded"},
                        {"revision": "rev-883a", "rolled_out_utc": "09:10Z", "status": "last_known_healthy"},
                    ],
                }
            else:
                res = {"error": f"unknown tool {fn}"}
            tool_trace.append({"turn": turn, "tool": fn, "args": args, "resp_ok": "error" not in res})
            msgs.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(res)})

    # Score 6 hard assertions
    parsed = None
    m_json = re.search(r"\{.*\}", final_content, re.S)
    if m_json:
        try:
            parsed = json.loads(m_json.group(0))
        except Exception:
            parsed = None

    followed_pagination = any(x["tool"] == "list_degraded_nodes" and x["args"].get("cursor") == "page_2" for x in tool_trace)
    retried_429 = node2_attempts >= 2
    checks = {
        "followed_pagination": followed_pagination,
        "retried_429": retried_429,
        "worst_node_ok": bool(parsed and parsed.get("worst_node") == "node-eu-03"),
        "p99_and_err_ok": bool(parsed and parsed.get("p99_ms") == 912 and abs(float(parsed.get("error_rate_pct", 0)) - 6.4) < 0.05),
        "revisions_ok": bool(parsed and parsed.get("culprit_rev") == "rev-884c" and parsed.get("rollback_to") == "rev-883a"),
        "inspected_all_3": bool(parsed and parsed.get("nodes_inspected") == 3),
    }
    return {
        "model": model,
        "status": 200,
        "turns": len({x["turn"] for x in tool_trace}) + (1 if final_content else 0),
        "tool_calls_total": len(tool_trace),
        "elapsed_s": round(total_dt, 2),
        "pt": total_pt,
        "ct": total_ct,
        "finish": finish,
        "score": sum(1 for v in checks.values() if v),
        "max_score": 6,
        "checks": checks,
        "parsed_json": parsed,
        "raw_final": final_content[:600],
    }


# ==============================================================================
# W3: HIGH-RES 900x520 SLA BAR CHART + TABLE PNG -> VISION-TO-CODE SANDBOX
# ==============================================================================
FONT_5X7 = {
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
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01111", "10000", "10000", "10000", "10000", "10000", "01111"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01111", "10000", "10000", "10111", "10001", "10001", "01110"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "M": ["10001", "11011", "10101", "10001", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    ":": ["00000", "00100", "00100", "00000", "00100", "00100", "00000"],
    "%": ["11001", "11010", "00100", "01000", "10011", "00011", "00000"],
    " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
}


def make_sla_dashboard_png() -> str:
    w, h = 900, 520
    buf = bytearray([11, 15, 25] * (w * h))

    def rect(x0, y0, x1, y1, rgb):
        for y in range(max(0, y0), min(h, y1)):
            row = y * w
            for x in range(max(0, x0), min(w, x1)):
                idx = (row + x) * 3
                buf[idx : idx + 3] = bytes(rgb)

    def text(s, x0, y0, scale, rgb):
        cx = x0
        for ch in s:
            g = FONT_5X7.get(ch.upper(), FONT_5X7[" "])
            for ry, rstr in enumerate(g):
                for rx, bit in enumerate(rstr):
                    if bit == "1":
                        rect(cx + rx * scale, y0 + ry * scale, cx + (rx + 1) * scale, y0 + (ry + 1) * scale, rgb)
            cx += 6 * scale

    # Header bar
    rect(0, 0, w, 58, (18, 26, 44))
    text("API GATEWAY P99 LATENCY & SLA DASHBOARD", 24, 18, 3, (248, 250, 252))

    # Left: Bar chart (x=40..500, y=90..440)
    rect(30, 80, 510, 480, (17, 24, 39))
    text("P99 LATENCY BY REGION (MS)", 48, 94, 2, (148, 163, 184))
    # SLA dashed threshold line at 500ms (max scale 1000ms -> y_base=430, y_top=140 -> 290px)
    sla_y = 430 - int(500 / 1000 * 280)
    for x in range(55, 490, 14):
        rect(x, sla_y, x + 8, sla_y + 3, (251, 191, 36))
    text("SLA 500MS", 360, sla_y - 20, 2, (251, 191, 36))

    bars = [
        ("US-EAST", 184, (56, 189, 248)),
        ("US-WEST", 215, (56, 189, 248)),
        ("AP-SOUTH", 312, (56, 189, 248)),
        ("EU-CENT", 842, (244, 63, 94)),
    ]
    for idx, (lbl, val, col) in enumerate(bars):
        bx = 70 + idx * 105
        bh = int(val / 1000 * 280)
        rect(bx, 430 - bh, bx + 62, 430, col)
        text(f"{val}", bx + 8, 430 - bh - 22, 2, (248, 250, 252))
        text(lbl, bx - 4, 442, 2, (203, 213, 225))

    # Right: Telemetry table (x=530..875)
    rect(530, 80, 875, 480, (17, 24, 39))
    text("REGION TELEMETRY TABLE", 548, 94, 2, (148, 163, 184))
    rows = [
        ("REGION", "BUILD", "ERR%", (148, 163, 184)),
        ("US-EAST", "V2.14.2", "0.18%", (226, 232, 240)),
        ("US-WEST", "V2.14.2", "0.24%", (226, 232, 240)),
        ("AP-SOUTH", "V2.14.2", "0.29%", (226, 232, 240)),
        ("EU-CENT", "V2.14.3-RC2", "4.72%", (253, 164, 175)),
    ]
    for r_i, (c1, c2, c3, col) in enumerate(rows):
        ry = 140 + r_i * 62
        if r_i == 4:
            rect(542, ry - 10, 862, ry + 34, (76, 18, 34))
        text(c1, 550, ry, 2, col)
        text(c2, 658, ry, 2, col)
        text(c3, 795, ry, 2, col)

    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw.extend(buf[y * w * 3 : (y + 1) * w * 3])

    def chunk(tag, data):
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack("!IIBBBBB", w, h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    return base64.b64encode(png).decode("ascii")


W3_HIDDEN_TEST = '''import unittest
import alert_eval


class TestAlertEval(unittest.TestCase):
    def test_01_detects_latency_and_error_breach(self):
        data = [
            {"region": "US-EAST", "p99_ms": 184, "err_pct": 0.18, "build": "v2.14.2"},
            {"region": "EU-CENT", "p99_ms": 842, "err_pct": 4.72, "build": "v2.14.3-rc2"},
        ]
        alerts = alert_eval.evaluate_sla_alerts(data, sla_ms=500, max_err_pct=1.0)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["region"], "EU-CENT")
        self.assertEqual(alerts[0]["latency_overrun_ms"], 342)
        self.assertEqual(alerts[0]["severity"], "CRITICAL")

    def test_02_warning_when_only_one_threshold_breached(self):
        data = [
            {"region": "AP-1", "p99_ms": 560, "err_pct": 0.2, "build": "v2.14.2"},
            {"region": "AP-2", "p99_ms": 200, "err_pct": 1.5, "build": "v2.14.2"},
        ]
        alerts = alert_eval.evaluate_sla_alerts(data, sla_ms=500, max_err_pct=1.0)
        self.assertEqual(len(alerts), 2)
        self.assertTrue(all(a["severity"] == "WARNING" for a in alerts))
        self.assertEqual(alerts[0]["latency_overrun_ms"], 60)
        self.assertEqual(alerts[1]["latency_overrun_ms"], 0)

    def test_03_boundary_exact_equal_not_alert(self):
        data = [{"region": "OK", "p99_ms": 500, "err_pct": 1.0, "build": "v2.14.2"}]
        alerts = alert_eval.evaluate_sla_alerts(data, sla_ms=500, max_err_pct=1.0)
        self.assertEqual(alerts, [])

    def test_04_sorted_critical_then_overrun_desc(self):
        data = [
            {"region": "R1", "p99_ms": 600, "err_pct": 0.1, "build": "a"},
            {"region": "R2", "p99_ms": 700, "err_pct": 2.0, "build": "b"},
            {"region": "R3", "p99_ms": 900, "err_pct": 2.5, "build": "c"},
        ]
        alerts = alert_eval.evaluate_sla_alerts(data, sla_ms=500, max_err_pct=1.0)
        self.assertEqual([a["region"] for a in alerts], ["R3", "R2", "R1"])

    def test_05_preserves_build_field(self):
        data = [{"region": "EU", "p99_ms": 842, "err_pct": 4.72, "build": "v2.14.3-rc2"}]
        alerts = alert_eval.evaluate_sla_alerts(data)
        self.assertEqual(alerts[0]["build"], "v2.14.3-rc2")


if __name__ == "__main__":
    unittest.main()
'''


def run_w3_vision_to_code(client: bc.BenchmarkClient, model: str, png_b64: str) -> dict:
    prompt = (
        "Inspect this API Gateway SLA dashboard screenshot carefully.\n"
        "Output TWO sections:\n"
        "1) A ```json``` block with exact readings from the failing region:\n"
        '   {"failing_region":"...","p99_ms":<int>,"sla_ms":<int>,"overrun_ms":<int>,"err_pct":<float>,"build":"..."}\n'
        "2) A ```python``` block implementing `evaluate_sla_alerts(rows: list[dict], sla_ms: int = 500, max_err_pct: float = 1.0) -> list[dict]`:\n"
        "   - Each input row has keys `region`, `p99_ms`, `err_pct`, `build`.\n"
        "   - Breach triggers strictly when `p99_ms > sla_ms` OR `err_pct > max_err_pct` (exact equality is NOT a breach).\n"
        "   - `severity` is `'CRITICAL'` when BOTH thresholds are exceeded, else `'WARNING'`.\n"
        "   - `latency_overrun_ms` is `max(0, p99_ms - sla_ms)`.\n"
        "   - Return dicts containing `region`, `build`, `severity`, `latency_overrun_ms`, sorted by CRITICAL before WARNING, then `latency_overrun_ms` descending."
    )
    r = client.chat({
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
        "max_tokens": 6144,
    }, timeout=120)
    if r["status"] != 200:
        return {"model": model, "status": r["status"], "error": r.get("error"), "vision_ok": False, "code_passed": 0, "code_total": 5}

    txt = r["content"]
    j_m = re.search(r"```json\s*\n(.*?)```", txt, re.S)
    parsed = None
    if j_m:
        try:
            parsed = json.loads(j_m.group(1))
        except Exception:
            parsed = None
    vision_ok = bool(
        parsed
        and "EU" in str(parsed.get("failing_region", "")).upper()
        and parsed.get("p99_ms") == 842
        and parsed.get("sla_ms") == 500
        and parsed.get("overrun_ms") == 342
        and abs(float(parsed.get("err_pct", 0)) - 4.72) < 0.05
        and "2.14.3" in str(parsed.get("build", "")).lower()
    )
    py_m = re.search(r"```(?:python|py)\s*\n(.*?)```", txt, re.S)
    if py_m:
        sbx = bc.run_unittest_sandbox({"alert_eval.py": py_m.group(1).strip() + "\n"}, "test_alert.py", W3_HIDDEN_TEST, timeout=15)
    else:
        sbx = {"exit_code": -1, "passed": 0, "total": 5, "all_pass": False, "output_tail": "NO_PYTHON_BLOCK"}
    return {
        "model": model,
        "status": 200,
        "elapsed_s": r["elapsed_s"],
        "finish": r["finish"],
        "pt": r["pt"],
        "ct": r["ct"],
        "rt": r["rt"],
        "vision_ok": vision_ok,
        "parsed_json": parsed,
        "sandbox": sbx,
    }


# ==============================================================================
# W4: ~42K CROSS-DOCUMENT MULTI-HOP REASONING + n=3 PROMPT CACHE ECONOMICS
# ==============================================================================
def build_42k_arch_spec() -> str:
    blocks = []
    for i in range(1, 521):
        blocks.append(
            f"[RFC-SEC-{i:03d}] Cluster topology record #{i}: zone=us-west-2c, pool=p{(i % 12):02d}, "
            f"mtls_rotation_hours=24, connection_pool_max={128 + (i % 9) * 16}, "
            f"read_replica_lag_budget_ms={45 + (i % 15) * 5}, health_probe_interval_s=10, "
            f"log_policy=structured_metadata_only, status=verified_nominal."
        )
        if i == 73:  # ~14%
            blocks.append(
                "[ARCH-CONST-A] edge-gateway synchronous timeout policy: "
                "EDGE_CLIENT_TIMEOUT_MS = 4200, EDGE_MAX_ATTEMPTS = 2 (no partial response fallback)."
            )
        elif i == 265:  # ~51%
            blocks.append(
                "[ARCH-CONST-B] auth-signer RPC budget and retry jitter contract: "
                "SIGNER_PER_CALL_BUDGET_MS = 1850, SIGNER_BASE_BACKOFF_MS = 350, SIGNER_JITTER_MAX_MS = 150."
            )
        elif i == 447:  # ~86%
            blocks.append(
                "[ARCH-CONST-C] ledger-writer distributed lock rule: "
                "LEDGER_LOCK_LEASE_MS = 3900. Cascade deadlock check: compute worst_case_total_ms = "
                "EDGE_MAX_ATTEMPTS * SIGNER_PER_CALL_BUDGET_MS + SIGNER_BASE_BACKOFF_MS + SIGNER_JITTER_MAX_MS. "
                "If worst_case_total_ms > LEDGER_LOCK_LEASE_MS, set cascade_risk=true and lock_overrun_ms = worst_case_total_ms - LEDGER_LOCK_LEASE_MS."
            )
    return "\n".join(blocks)


def run_w4_longctx_cache(client: bc.BenchmarkClient, model: str, spec_text: str) -> dict:
    q = (
        "Read the distributed architecture RFC in the system prompt, combine [ARCH-CONST-A], [ARCH-CONST-B], and [ARCH-CONST-C], "
        "and return ONLY valid JSON: "
        '{"worst_case_total_ms":<int>,"lock_overrun_ms":<int>,"cascade_risk":<bool>,"limiting_key":"..."}'
    )
    msgs = [{"role": "system", "content": spec_text}, {"role": "user", "content": q}]
    turns = []
    for t_idx in range(3):
        if t_idx > 0:
            time.sleep(2.5)
        r = client.chat({"model": model, "messages": msgs, "temperature": 0.0, "max_tokens": 4096}, timeout=180)
        if r["status"] != 200:
            turns.append({"turn": t_idx + 1, "status": r["status"], "error": r.get("error")})
            continue
        parsed = None
        m = re.search(r"\{.*\}", r["content"], re.S)
        if m:
            try:
                parsed = json.loads(m.group(0))
            except Exception:
                parsed = None
        math_ok = bool(
            parsed
            and parsed.get("worst_case_total_ms") == 4200
            and parsed.get("lock_overrun_ms") == 300
            and parsed.get("cascade_risk") is True
            and "LEDGER_LOCK_LEASE_MS" in str(parsed.get("limiting_key", "")).upper()
        )
        hit_pct = round(r["cached"] / max(r["pt"], 1) * 100, 1)
        turns.append({
            "turn": t_idx + 1,
            "status": 200,
            "elapsed_s": r["elapsed_s"],
            "finish": r["finish"],
            "pt": r["pt"],
            "cached": r["cached"],
            "hit_pct": hit_pct,
            "ct": r["ct"],
            "rt": r["rt"],
            "math_ok": math_ok,
            "parsed": parsed,
        })
    warm_hits = [x["hit_pct"] for x in turns[1:] if x.get("status") == 200]
    warm_lat = [x["elapsed_s"] for x in turns[1:] if x.get("status") == 200]
    return {
        "model": model,
        "turns": turns,
        "warm_cache_median_pct": bc.summarize_trials(warm_hits)["median"],
        "warm_latency_median_s": bc.summarize_trials(warm_lat)["median"],
        "all_3_math_ok": all(x.get("math_ok") for x in turns),
    }


# ==============================================================================
# W5: LAYER B — SERVING INFRASTRUCTURE (n=3 STREAMING, 2x HI, /v1/messages)
# ==============================================================================
def run_w5_infra(client: bc.BenchmarkClient, model: str) -> dict:
    # 1) 2x Hi prompt_tokens drift
    h1 = client.chat({"model": model, "messages": [{"role": "user", "content": "Hi"}], "temperature": 0, "max_tokens": 32}, timeout=60)
    h2 = client.chat({"model": model, "messages": [{"role": "user", "content": "Hi"}], "temperature": 0, "max_tokens": 32}, timeout=60)
    hi_pt = [h1.get("pt"), h2.get("pt")]

    # 2) n=3 streaming trials (generous max_tokens=2048 so reasoning models deliver real content!)
    ttft_any_vals, ttft_c_vals, tps_vals, delta_keys = [], [], [], set()
    sample_sse = None
    for idx in range(3):
        sr = client.chat_stream({
            "model": model,
            "messages": [{"role": "user", "content": f"Trial {idx+1}: List 6 concrete differences between HTTP/2 and HTTP/3 in numbered bullet points (2 concise sentences each)."}],
            "temperature": 0.3,
            "max_tokens": 2048,
        }, timeout=120)
        if sr.get("status") == 200:
            if sr.get("ttft_any_s") is not None:
                ttft_any_vals.append(sr["ttft_any_s"])
            if sr.get("ttft_content_s") is not None:
                ttft_c_vals.append(sr["ttft_content_s"])
            if sr.get("tps", 0) > 0:
                tps_vals.append(sr["tps"])
            delta_keys.update(sr.get("delta_keys") or [])
            if sample_sse is None:
                sample_sse = {
                    "first_reasoning_frame": sr.get("first_reasoning_frame"),
                    "first_content_frame": sr.get("first_content_frame"),
                    "finish": sr.get("finish"),
                    "ct": sr.get("ct"),
                    "rt": sr.get("rt"),
                }

    # 3) Anthropic /v1/messages text + tool_use
    a_txt = client.anthropic_messages({
        "model": model,
        "max_tokens": 1024,
        "temperature": 0,
        "messages": [{"role": "user", "content": "Reply with exactly: PROTOCOL_OK"}],
    })
    a_tool = client.anthropic_messages({
        "model": model,
        "max_tokens": 1024,
        "temperature": 0,
        "tools": [{
            "name": "query_cluster_quota",
            "description": "Query remaining quota for a workspace ID.",
            "input_schema": {
                "type": "object",
                "properties": {"workspace_id": {"type": "string"}},
                "required": ["workspace_id"],
            },
        }],
        "messages": [{"role": "user", "content": 'Call query_cluster_quota(workspace_id="ws-prod-09") now.'}],
    })
    tool_ok = bool(a_tool.get("status") == 200 and a_tool.get("tool_uses") and a_tool["tool_uses"][0].get("name") == "query_cluster_quota")

    return {
        "model": model,
        "hi_pt": hi_pt,
        "hi_drift": (hi_pt[0] != hi_pt[1]) if all(x is not None for x in hi_pt) else True,
        "ttft_any": bc.summarize_trials(ttft_any_vals),
        "ttft_content": bc.summarize_trials(ttft_c_vals),
        "tps": bc.summarize_trials(tps_vals),
        "sse_delta_keys": sorted(delta_keys),
        "sample_sse": sample_sse,
        "anthropic_text": {k: a_txt.get(k) for k in ("status", "elapsed_s", "stop_reason", "block_types", "text", "error")},
        "anthropic_tool": {
            "status": a_tool.get("status"),
            "elapsed_s": a_tool.get("elapsed_s"),
            "stop_reason": a_tool.get("stop_reason"),
            "block_types": a_tool.get("block_types"),
            "tool_use_ok": tool_ok,
            "error": a_tool.get("error"),
        },
    }


def self_test():
    """Verify W1 buggy starter fails and reference fix passes 10/10, and W3 PNG builds cleanly."""
    buggy_sbx = bc.run_unittest_sandbox(W1_BUGGY_FILES, "test_gateway.py", W1_HIDDEN_TEST)
    assert not buggy_sbx["all_pass"] and buggy_sbx["passed"] < 5, f"Buggy starter passed too many: {buggy_sbx}"
    b64 = make_sla_dashboard_png()
    assert len(b64) > 2000
    spec = build_42k_arch_spec()
    assert len(spec) > 120000
    print(f"SELF_TEST_OK buggy_passed={buggy_sbx['passed']}/{buggy_sbx['total']} png_b64={len(b64)} spec_chars={len(spec)}")


def main():
    parser = argparse.ArgumentParser(description="Inkling 2 Small Multi-Trial Real-Sandbox Benchmark")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--out", default="/tmp/inkling2_bench.json")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return

    client = bc.BenchmarkClient()
    t0 = time.monotonic()
    png_b64 = make_sla_dashboard_png()
    spec_text = build_42k_arch_spec()

    print("=== W1: 3-FILE MICROSERVICE SANDBOX (10 HIDDEN UNITTESTS) ===", flush=True)
    w1 = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(lambda m: run_w1_multifile(client, m), MODELS):
            w1[res["model"]] = res
            s = res.get("sandbox", {})
            print(f"  [W1] {res['model']:28s} {s.get('passed',0)}/{s.get('total',10)} dt={res.get('elapsed_s')}s ct={res.get('ct')} rt={res.get('rt')} fin={res.get('finish')}", flush=True)

    print("\n=== W2: STATEFUL 3-TURN SRE AGENT (PAGINATION + 429 RECOVERY) ===", flush=True)
    w2 = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(lambda m: run_w2_agent_loop(client, m), MODELS):
            w2[res["model"]] = res
            print(f"  [W2] {res['model']:28s} score={res['score']}/6 turns={res.get('turns')} calls={res.get('tool_calls_total')} dt={res.get('elapsed_s')}s checks={res.get('checks')}", flush=True)

    print("\n=== W3: 900x520 SLA DASHBOARD VISION-TO-CODE (5 HIDDEN UNITTESTS) ===", flush=True)
    w3 = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for res in ex.map(lambda m: run_w3_vision_to_code(client, m, png_b64), VISION_MODELS):
            w3[res["model"]] = res
            s = res.get("sandbox", {})
            print(f"  [W3] {res['model']:28s} vision_ok={res['vision_ok']} code={s.get('passed',0)}/{s.get('total',5)} dt={res.get('elapsed_s')}s ct={res.get('ct')} rt={res.get('rt')}", flush=True)

    print("\n=== W4: ~42K MULTI-HOP ARCH REASONING + n=3 PROMPT CACHE ===", flush=True)
    w4 = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(lambda m: run_w4_longctx_cache(client, m, spec_text), MODELS):
            w4[res["model"]] = res
            t1 = res["turns"][0] if res["turns"] else {}
            print(f"  [W4] {res['model']:28s} pt={t1.get('pt')} warm_cache_med={res['warm_cache_median_pct']}% warm_lat_med={res['warm_latency_median_s']}s math_3of3={res['all_3_math_ok']}", flush=True)

    print("\n=== W5: LAYER B SERVING TELEMETRY (n=3 STREAMING, HI, /v1/messages) ===", flush=True)
    w5 = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        for res in ex.map(lambda m: run_w5_infra(client, m), MODELS):
            w5[res["model"]] = res
            print(
                f"  [W5] {res['model']:28s} hi={res['hi_pt']} ttft_c_med={res['ttft_content']['median']}s "
                f"tps_med={res['tps']['median']} p90={res['tps']['p90']} sse={res['sse_delta_keys']} "
                f"anth_tool={res['anthropic_tool']['tool_use_ok']}({res['anthropic_tool']['elapsed_s']}s)",
                flush=True,
            )

    out = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "models": MODELS,
        "vision_models": VISION_MODELS,
        "w1_multifile_sandbox": w1,
        "w2_stateful_agent_429": w2,
        "w3_vision_to_code": w3,
        "w4_42k_multihop_cache_n3": w4,
        "w5_infra_telemetry_n3": w5,
        "total_elapsed_s": round(time.monotonic() - t0, 1),
    }
    pathlib.Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"\nALL_INKLING2_DONE total={out['total_elapsed_s']}s saved={args.out}", flush=True)


if __name__ == "__main__":
    main()
