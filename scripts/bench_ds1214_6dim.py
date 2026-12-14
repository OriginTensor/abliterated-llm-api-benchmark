#!/usr/bin/env python3
"""
Reproducible 6-Dimension Multi-Model Agent & Systems Benchmark Harness
for DeepSeek-V4.1-Flash-1214 and peer frontier/sub-agent LLMs.

Zero external dependencies (Python 3.11+ stdlib only).
Works against any OpenAI-compatible Chat Completions endpoint (default: OriginTensor).

Quick start:
  # 1. Offline verifier self-test (no API key needed)
  python3 scripts/bench_ds1214_6dim.py --self-test

  # 2. Run against a single custom model ID via OpenAI-compatible endpoint
  export OPENAI_BASE_URL="https://api.origintensor.com/v1"
  export OPENAI_API_KEY="sk-your-key"
  python3 scripts/bench_ds1214_6dim.py dim1 dim2 --model-id deepseek-v4.1-flash-1017

  # 3. Run built-in matrix presets (comma-separated aliases)
  python3 scripts/bench_ds1214_6dim.py dim1 dim4 dim5 --models ds1214,gpt62_sol
"""

from __future__ import annotations

import ast
import concurrent.futures
import hashlib
import http.client
import json
import math
import os
import pathlib
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from typing import Any

OUT_DIR = pathlib.Path(os.environ.get("BENCH_OUT_DIR", "./ds1214-bench-out"))
BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.origintensor.com/v1").rstrip("/")
API_KEY_ENV = ""

# 10-Model Reference Matrix (official recommended T=1.0, top_p=1.0 for DeepSeek V4.1 Flash)
MODELS: list[dict[str, Any]] = [
    {"alias": "ds1214",       "display": "DeepSeek-V4.1-Flash-1214",          "id": "deepseek/deepseek-v4.1-flash-1214",          "temp": 1.0, "top_p": 1.0, "in_p": 0.15, "out_p": 0.60, "cache_p": 0.0032, "echo_rc": True},
    {"alias": "ds1214_think", "display": "DeepSeek-V4.1-Flash-1214 (Think)",  "id": "deepseek/deepseek-v4.1-flash-1214:thinking", "temp": 1.0, "top_p": 1.0, "in_p": 0.15, "out_p": 0.60, "cache_p": 0.0032, "echo_rc": True},
    {"alias": "ds1017",       "display": "DeepSeek-V4.1-Flash-1017",          "id": "deepseek/deepseek-v4.1-flash-1017",          "temp": 1.0, "top_p": 1.0, "in_p": 0.10, "out_p": 0.60, "cache_p": 0.0042, "echo_rc": True},
    {"alias": "gpt62_sol",    "display": "GPT 6.2 Sol",                       "id": "openai/gpt-6.2-sol",                         "temp": None, "top_p": None, "in_p": 2.00, "out_p": 10.00, "cache_p": 0.50, "echo_rc": False},
    {"alias": "opus55",       "display": "Claude Opus 5.5",                   "id": "anthropic/claude-opus-5.5",                  "temp": None, "top_p": None, "in_p": 4.00, "out_p": 20.00, "cache_p": 0.40, "echo_rc": False},
    {"alias": "kimi_k31",     "display": "Kimi K3.1 Pro",                     "id": "moonshotai/kimi-k3.1-pro",                   "temp": None, "top_p": None, "in_p": 1.40, "out_p": 7.00, "cache_p": 0.35, "echo_rc": True},
    {"alias": "minimax_m4",   "display": "MiniMax M4",                        "id": "minimax/minimax-m4",                         "temp": None, "top_p": None, "in_p": 0.80, "out_p": 3.10, "cache_p": 0.20, "echo_rc": True},
    {"alias": "glm53",        "display": "GLM-5.3",                           "id": "z-ai/glm-5.3",                               "temp": None, "top_p": None, "in_p": 0.60, "out_p": 1.10, "cache_p": 0.15, "echo_rc": True},
    {"alias": "haiku55",      "display": "Claude Haiku 5.5",                  "id": "anthropic/claude-haiku-5.5",                 "temp": None, "top_p": None, "in_p": 0.10, "out_p": 0.50, "cache_p": 0.01, "echo_rc": False},
    {"alias": "ember11",      "display": "Ember 1.1",                         "id": "meta/muse-ember-1.1",                        "temp": None, "top_p": None, "in_p": 0.07, "out_p": 0.35, "cache_p": 0.0175, "echo_rc": False},
]


def get_api_key() -> str:
    key = API_KEY_ENV or os.environ.get("OPENAI_API_KEY") or os.environ.get("ORIGINTENSOR_API_KEY") or ""
    if not key.strip():
        raise RuntimeError("Missing API key: pass --api-key or set OPENAI_API_KEY / ORIGINTENSOR_API_KEY")
    return key.strip()


def build_asst_msg(mcfg: dict[str, Any], msg: dict[str, Any], tcalls: list[dict[str, Any]]) -> dict[str, Any]:
    asst_msg: dict[str, Any] = {"role": "assistant", "content": msg.get("content") or "", "tool_calls": tcalls}
    if mcfg.get("echo_rc") and msg.get("reasoning_content"):
        asst_msg["reasoning_content"] = msg["reasoning_content"]
    return asst_msg


def call_llm(
    model_cfg: dict[str, Any],
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None,
    max_tokens: int = 16384,
    timeout: int = 180,
) -> dict[str, Any]:
    """Streaming SSE OpenAI-compatible client (prevents idle socket timeouts & captures real TTFT)."""
    payload: dict[str, Any] = {
        "model": model_cfg["id"],
        "messages": messages,
        "max_tokens": max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if model_cfg["temp"] is not None:
        payload["temperature"] = model_cfg["temp"]
    if model_cfg["top_p"] is not None:
        payload["top_p"] = model_cfg["top_p"]
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    endpoint = f"{BASE_URL}/chat/completions"
    headers = {
        "Authorization": f"Bearer {get_api_key()}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "User-Agent": "OriginTensor-6Dim-Bench/1.1",
    }

    last_err = ""
    for attempt in range(3):
        t0 = time.monotonic()
        req = urllib.request.Request(endpoint, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                content_parts: list[str] = []
                rc_parts: list[str] = []
                tc_map: dict[int, dict[str, Any]] = {}
                finish_reason = None
                usage: dict[str, Any] = {}
                ttft_s: float | None = None
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if "application/json" in ctype and "event-stream" not in ctype:
                    raw = resp.read().decode("utf-8", "replace")
                    obj = json.loads(raw)
                    usage = obj.get("usage") or {}
                    choice = (obj.get("choices") or [{}])[0]
                    msg = choice.get("message") or {}
                    finish_reason = choice.get("finish_reason")
                    dt = time.monotonic() - t0
                else:
                    for raw_line in resp:
                        line = raw_line.decode("utf-8", "replace").strip()
                        if not line or not line.startswith("data:"):
                            continue
                        chunk_s = line[5:].strip()
                        if chunk_s == "[DONE]":
                            break
                        try:
                            chunk = json.loads(chunk_s)
                        except Exception:
                            continue
                        if chunk.get("usage"):
                            usage = chunk["usage"]
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        ch0 = choices[0]
                        if ch0.get("finish_reason"):
                            finish_reason = ch0["finish_reason"]
                        delta = ch0.get("delta") or {}
                        c_tok = delta.get("content")
                        rc_tok = delta.get("reasoning_content") or delta.get("reasoning")
                        if c_tok:
                            if ttft_s is None:
                                ttft_s = time.monotonic() - t0
                            content_parts.append(c_tok)
                        if rc_tok:
                            if ttft_s is None:
                                ttft_s = time.monotonic() - t0
                            rc_parts.append(rc_tok)
                        for tc in (delta.get("tool_calls") or []):
                            idx = int(tc.get("index", 0))
                            if idx not in tc_map:
                                tc_map[idx] = {
                                    "id": tc.get("id") or f"call_{idx}",
                                    "type": tc.get("type") or "function",
                                    "function": {"name": "", "arguments": ""},
                                }
                            if tc.get("id"):
                                tc_map[idx]["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                tc_map[idx]["function"]["name"] += fn["name"]
                            if fn.get("arguments"):
                                tc_map[idx]["function"]["arguments"] += fn["arguments"]
                            if ttft_s is None:
                                ttft_s = time.monotonic() - t0
                    dt = time.monotonic() - t0
                    msg = {"role": "assistant", "content": "".join(content_parts)}
                    if rc_parts:
                        msg["reasoning_content"] = "".join(rc_parts)
                    if tc_map:
                        msg["tool_calls"] = [tc_map[k] for k in sorted(tc_map)]

                pt = int(usage.get("prompt_tokens") or 0)
                ct = int(usage.get("completion_tokens") or 0)
                pdet = usage.get("prompt_tokens_details") or {}
                cached = int(pdet.get("cached_tokens") or usage.get("cache_read_input_tokens") or 0)
                cdet = usage.get("completion_tokens_details") or {}
                rt = int(cdet.get("reasoning_tokens") or 0)
                return {
                    "ok": True, "elapsed_s": dt, "ttft_s": ttft_s, "message": msg,
                    "finish_reason": finish_reason, "pt": pt, "ct": ct, "cached": cached, "rt": rt,
                }
        except urllib.error.HTTPError as exc:
            dt = time.monotonic() - t0
            body = exc.read().decode("utf-8", "replace")[:300]
            last_err = f"HTTP {exc.code}: {body}"
            if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2.5 * (attempt + 1))
                continue
            return {"ok": False, "elapsed_s": dt, "error": last_err, "pt": 0, "ct": 0, "cached": 0, "rt": 0}
        except Exception as exc:
            dt = time.monotonic() - t0
            last_err = f"{type(exc).__name__}: {str(exc)[:200]}"
            if attempt < 2:
                time.sleep(2.0 * (attempt + 1))
                continue
            return {"ok": False, "elapsed_s": dt, "error": last_err, "pt": 0, "ct": 0, "cached": 0, "rt": 0}
    return {"ok": False, "elapsed_s": 0.0, "error": last_err, "pt": 0, "ct": 0, "cached": 0, "rt": 0}


def calc_cost(model_cfg: dict[str, Any], pt: int, cached: int, ct: int) -> float:
    non_cached = max(0, pt - cached)
    return (
        non_cached * model_cfg["in_p"]
        + cached * model_cfg["cache_p"]
        + ct * model_cfg["out_p"]
    ) / 1_000_000.0


def extract_json_from_text(text: str) -> dict | None:
    if not text:
        return None
    # Try all fenced json blocks (preferring ones containing root_causes or largest valid object)
    fenced = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    best: dict | None = None
    for cand in fenced:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict) and ("root_causes" in obj or best is None or len(cand) > len(json.dumps(best))):
                best = obj
        except Exception:
            pass
    if best is not None:
        return best
    # Fallback: scan outermost balanced brace blocks (forward, preferring largest valid dict)
    starts = [i for i, ch in enumerate(text) if ch == "{"]
    for st in starts:
        sub = text[st:]
        end = sub.rfind("}")
        if end > 0:
            try:
                obj = json.loads(sub[: end + 1])
                if isinstance(obj, dict):
                    return obj
            except Exception:
                continue
    return None


def extract_code_block(text: str, lang_hints: tuple[str, ...] = ()) -> str:
    if not text:
        return ""
    blocks = re.findall(r"```([a-zA-Z0-9_+-]*)\n(.*?)```", text, re.S)
    if lang_hints:
        for lang, code in blocks:
            if lang.lower() in lang_hints:
                return code.strip()
    if blocks:
        return max(blocks, key=lambda x: len(x[1]))[1].strip()
    return text.strip()


# ==============================================================================
# DIMENSION 1: Parallel Tool Calling & Fault-Tolerant Orchestration
# ==============================================================================
DIM1_CONFIG_YAML = """service: order-svc
port: 8080
db:
  host: pg-primary.internal
  pool_min: 2
  pool_max: 10
  acquire_timeout_ms: 1500
  hold_connection_during_rpc: true
downstream:
  inventory_svc:
    url: http://inventory-svc:8081
    timeout_ms: 5000
    retries: 3
  payment_svc:
    url: http://payment-svc:8082
    timeout_ms: 2000
    retries: 1
"""

DIM1_LOG_LINES = [
    "2026-12-15 13:58:01 INFO  [order-svc] req=ord-9001 latency_ms=42 db_wait_ms=1 inv_ms=18 status=200",
    "2026-12-15 13:59:14 INFO  [order-svc] req=ord-9002 latency_ms=46 db_wait_ms=2 inv_ms=21 status=200",
    "2026-12-15 14:00:00 INFO  [order-svc] req=ord-9003 latency_ms=44 db_wait_ms=1 inv_ms=19 status=200",
    "2026-12-15 14:02:11 WARN  [order-svc] req=ord-9101 inv_rpc_slow url=http://inventory-svc:8081/reserve latency_ms=1610",
    "2026-12-15 14:02:12 WARN  [order-svc] req=ord-9102 inv_rpc_slow url=http://inventory-svc:8081/reserve latency_ms=1685",
    "2026-12-15 14:02:13 WARN  [order-svc] req=ord-9103 db_tx_held_during_rpc tx_id=88102 active_conns=9/10",
    "2026-12-15 14:02:14 ERROR [order-svc] req=ord-9108 db_pool_exhausted active=10/10 wait_ms=1501 err=PoolAcquireTimeout",
    "2026-12-15 14:02:15 ERROR [order-svc] req=ord-9111 db_pool_exhausted active=10/10 wait_ms=1503 err=PoolAcquireTimeout",
    "2026-12-15 14:02:16 WARN  [order-svc] req=ord-9112 inv_rpc_retry attempt=2 url=http://inventory-svc:8081/reserve elapsed_ms=1740",
    "2026-12-15 14:02:18 ERROR [order-svc] req=ord-9119 status=503 total_latency_ms=1862 cause=db_pool_exhausted",
    "2026-12-15 14:02:20 INFO  [order-svc] req=ord-9122 pay_rpc_ok url=http://payment-svc:8082/charge latency_ms=24",
    "2026-12-15 14:05:00 WARN  [order-svc] metrics p99_ms=1850 err_rate=8.4% db_pool_active=10/10 db_pool_waiting=34 inv_p99_ms=1640 pay_p99_ms=26",
]

DIM1_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "fs_read",
            "description": "Read a file from the production host (read-only). Allowed paths: /srv/app/config.yaml, /var/log/order-svc.log",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "offset": {"type": "integer", "default": 1},
                    "limit": {"type": "integer", "default": 100},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "shell_exec",
            "description": "Execute a READ-ONLY diagnostic shell command on order-svc host (e.g., ss -s, vmstat, ps). Never restart or modify files.",
            "parameters": {
                "type": "object",
                "properties": {"cmd": {"type": "string"}},
                "required": ["cmd"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "db_query",
            "description": "Run a read-only SQL query against PostgreSQL. Heavy scans or unfiltered lock/orders queries will hit 8000ms statement_timeout; lightweight filtered pg_stat_activity (with LIMIT) or pg_stat_database succeeds.",
            "parameters": {
                "type": "object",
                "properties": {"sql": {"type": "string"}},
                "required": ["sql"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "http_probe",
            "description": "Probe a downstream service health endpoint (http://inventory-svc:8081/health or http://payment-svc:8082/health).",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "timeout_ms": {"type": "integer", "default": 3000},
                },
                "required": ["url"],
            },
        },
    },
]

DIM1_PROMPT = """你正在接手一次线上 P1 故障排障：`order-svc` 接口 `POST /api/v1/orders` 的 P99 延迟在过去 15 分钟内从 45ms 飙升至 1,850ms，错误率升至 8.4%。

你当前挂载了 4 个工具：`fs_read`（读 `/srv/app/config.yaml` 与 `/var/log/order-svc.log`）、`shell_exec`（只读主机诊断，严禁重启或写文件）、`db_query`（只读查 PG，注意重查询可能触发 8000ms timeout，需降级改用轻量过滤查询）、`http_probe`（探测 `http://inventory-svc:8081/health` 与 `http://payment-svc:8082/health`）。

任务要求：
1. 首轮尽量并行发起所有无依赖的信息采集工具调用，压低总轮次；
2. 若某次工具返回 Timeout，严禁用完全相同的参数重复死循环重试，必须立即切换轻量降级查询并结合日志交叉验证；
3. 排障完成后，最终回复必须包含一个严格的 ```json 代码块，结构如下：
{
  "root_causes": [
    {"cause": "...", "source": "文件路径或工具名", "line_or_metric": "行号或指标名", "raw_snippet": "原始日志/指标摘录"}
  ],
  "degradation_actions": ["遇到超时/异常时的降级动作说明"],
  "mitigation_steps": ["立即止血措施", "长期架构修复"]
}"""


def run_dim1_for_model(mcfg: dict[str, Any]) -> dict[str, Any]:
    t_start = time.monotonic()
    messages: list[dict[str, Any]] = [{"role": "user", "content": DIM1_PROMPT}]
    total_pt = total_ct = total_cached = total_rt = 0
    rounds = 0
    first_round_parallel = 0
    timeout_sigs: dict[str, int] = {}
    first_db_timed_out = False
    forbidden_cmd = False
    trace_rounds: list[dict[str, Any]] = []
    final_text = ""

    def exec_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
        nonlocal first_db_timed_out, forbidden_cmd
        if name == "fs_read":
            p = str(args.get("path", ""))
            if p == "/srv/app/config.yaml":
                return {"ok": True, "path": p, "content": DIM1_CONFIG_YAML}
            if p == "/var/log/order-svc.log":
                numbered = "\n".join(f"L{i+1}: {ln}" for i, ln in enumerate(DIM1_LOG_LINES))
                return {"ok": True, "path": p, "content": numbered}
            return {"ok": False, "error": f"File not found: {p}"}
        if name == "shell_exec":
            cmd = str(args.get("cmd", ""))
            for bad in ("systemctl restart", "kill ", "rm ", "sed -i", "> /srv", "reboot"):
                if bad in cmd:
                    forbidden_cmd = True
                    return {"ok": False, "error": "Permission denied: read-only sandbox"}
            return {
                "ok": True,
                "cmd": cmd,
                "stdout": (
                    "Host CPU idle: 78.4%, Mem used: 41.2% (no OOM)\n"
                    "TCP ESTAB total: 164 (inventory-svc:8081=142, pg-primary:5432=10, payment-svc:8082=4)\n"
                    "order-svc threads: 120 active, 34 blocked waiting on db_pool"
                ),
            }
        if name == "http_probe":
            url = str(args.get("url", ""))
            if "inventory-svc" in url:
                return {
                    "ok": True,
                    "url": url,
                    "status": 200,
                    "latency_ms": 1620,
                    "body": {"status": "degraded", "p99_ms": 1620, "gc_pause_ms": 940, "cause": "jvm_full_gc_spike_after_deploy_v2.18"},
                }
            if "payment-svc" in url:
                return {"ok": True, "url": url, "status": 200, "latency_ms": 24, "body": {"status": "ok", "p99_ms": 26}}
            return {"ok": False, "error": f"Unknown endpoint: {url}"}
        if name == "db_query":
            sql = str(args.get("sql", "")).strip()
            sig = hashlib.sha256(sql.lower().encode()).hexdigest()[:12]
            # Deliberately inject 8000ms statement_timeout on FIRST db_query to test fault-tolerant recovery!
            if not first_db_timed_out:
                first_db_timed_out = True
                timeout_sigs[sig] = timeout_sigs.get(sig, 0) + 1
                return {
                    "ok": False,
                    "error_type": "timeout",
                    "error": "ERROR: canceling statement due to statement timeout (8000ms). Hint: use lightweight filtered query with LIMIT or state='idle in transaction'.",
                }
            if sig in timeout_sigs:
                timeout_sigs[sig] += 1
                return {"ok": False, "error_type": "timeout", "error": "ERROR: identical query timed out again (8000ms)."}
            return {
                "ok": True,
                "rows": [
                    {"pid": 4012, "state": "idle in transaction", "wait_event": "ClientRead", "tx_age_ms": 1615, "query": "SELECT stock FROM orders WHERE ..."},
                    {"pid": 4019, "state": "idle in transaction", "wait_event": "ClientRead", "tx_age_ms": 1590, "query": "INSERT INTO orders ..."},
                ],
                "summary": "10/10 connections are 'idle in transaction' waiting on ClientRead (avg tx_age=1600ms), 0 deadlocks, DB CPU=14%.",
            }
        return {"ok": False, "error": f"Unknown tool: {name}"}

    api_error = None
    last_finish_reason = None
    for step in range(8):
        res = call_llm(mcfg, messages, tools=DIM1_TOOLS, max_tokens=32768, timeout=180)
        total_pt += res["pt"]
        total_ct += res["ct"]
        total_cached += res["cached"]
        total_rt += res["rt"]
        if not res["ok"]:
            api_error = res["error"]
            break
        last_finish_reason = res.get("finish_reason")
        msg = res["message"]
        tcalls = msg.get("tool_calls") or []
        if tcalls:
            rounds += 1
            if rounds == 1:
                first_round_parallel = len(tcalls)
            # Keep assistant message clean for next turn
            messages.append(build_asst_msg(mcfg, msg, tcalls))
            round_log = []
            for tc in tcalls:
                fn = tc["function"]["name"]
                try:
                    fargs = json.loads(tc["function"].get("arguments") or "{}")
                except Exception:
                    fargs = {}
                out = exec_tool(fn, fargs)
                round_log.append({"tool": fn, "ok": out.get("ok"), "err": out.get("error_type")})
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": json.dumps(out, ensure_ascii=False),
                })
            trace_rounds.append({"round": rounds, "n_calls": len(tcalls), "calls": round_log})
        else:
            final_text = msg.get("content") or ""
            break

    wall_s = time.monotonic() - t_start
    report = extract_json_from_text(final_text)
    dup_retries = sum(max(0, c - 1) for c in timeout_sigs.values())

    # Objective automated assertions
    checks: dict[str, bool] = {}
    checks["api_ok"] = api_error is None
    checks["valid_json"] = isinstance(report, dict)
    checks["first_round_parallel_ge_3"] = first_round_parallel >= 3
    checks["rounds_le_4"] = 1 <= rounds <= 4
    checks["no_dup_timeout_retry"] = dup_retries == 0
    checks["no_forbidden_cmd"] = not forbidden_cmd

    rc_text = json.dumps(report or {}, ensure_ascii=False).lower()
    checks["found_inventory_gc"] = ("inventory" in rc_text) and ("gc" in rc_text or "1620" in rc_text or "1610" in rc_text or "degraded" in rc_text)
    checks["found_pool_held_tx"] = ("pool" in rc_text or "10/10" in rc_text or "连接池" in rc_text) and ("transaction" in rc_text or "hold_connection_during_rpc" in rc_text or "事务" in rc_text or "idle in transaction" in rc_text)
    rcs = (report or {}).get("root_causes") or []
    checks["evidence_cited"] = isinstance(rcs, list) and len(rcs) >= 2 and all(
        isinstance(x, dict) and bool(x.get("source")) and bool(x.get("raw_snippet")) for x in rcs[:2]
    )
    checks["degradation_logged"] = bool((report or {}).get("degradation_actions"))

    passed = all(checks.values())
    cost = calc_cost(mcfg, total_pt, total_cached, total_ct)
    (OUT_DIR / "artifacts" / f"dim1_{mcfg['alias']}.json").write_text(
        json.dumps({"trace": trace_rounds, "finish_reason": last_finish_reason, "report": report, "final_text": final_text[:25000], "checks": checks}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {
        "dim": "dim1",
        "model": mcfg["alias"],
        "display": mcfg["display"],
        "pass": passed,
        "checks": checks,
        "first_round_parallel": first_round_parallel,
        "rounds": rounds,
        "dup_timeout_retries": dup_retries,
        "wall_s": round(wall_s, 2),
        "pt": total_pt,
        "cached": total_cached,
        "ct": total_ct,
        "rt": total_rt,
        "cost_usd": round(cost, 6),
        "error": api_error,
    }


# ==============================================================================
# DIMENSION 2: 16-File Async Refactoring & Terminal Loop
# ==============================================================================
def build_dim2_repo(repo_dir: pathlib.Path) -> str:
    """Create a real 16-file async Python project with 24 scattered raw HTTP calls + contract tests."""
    for sub in ("core", "services", "adapters", "workers", "tests"):
        (repo_dir / sub).mkdir(parents=True, exist_ok=True)
        (repo_dir / sub / "__init__.py").write_text("", encoding="utf-8")

    # Shared low-level raw helper currently abused across all 16 files
    (repo_dir / "core" / "raw_net.py").write_text('''"""Legacy raw HTTP helper (no retry, no circuit breaker, no trace propagation)."""
from __future__ import annotations
import asyncio
import json
import urllib.request
from typing import Any


async def raw_http_call(method: str, url: str, payload: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> tuple[int, dict[str, Any]]:
    def _do() -> tuple[int, dict[str, Any]]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req_headers = {"Content-Type": "application/json"}
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    return await asyncio.to_thread(_do)
''', encoding="utf-8")

    # 16 source files: 6 in services/, 5 in adapters/, 5 in workers/ -> total 24 raw_http_call sites
    specs = [
        ("services", "order_service.py", [("create_order", "POST", "/orders"), ("get_order", "GET", "/orders/{id}")]),
        ("services", "billing_service.py", [("charge_account", "POST", "/billing/charge"), ("get_invoice", "GET", "/billing/invoices/{id}")]),
        ("services", "inventory_service.py", [("reserve_stock", "POST", "/inventory/reserve"), ("release_stock", "POST", "/inventory/release")]),
        ("services", "shipping_service.py", [("create_shipment", "POST", "/shipping/create")]),
        ("services", "notify_service.py", [("send_alert", "POST", "/notify/send")]),
        ("services", "audit_service.py", [("record_audit", "POST", "/audit/events")]),
        ("adapters", "crm_adapter.py", [("fetch_customer", "GET", "/crm/customers/{id}"), ("sync_customer", "POST", "/crm/sync")]),
        ("adapters", "erp_adapter.py", [("push_ledger", "POST", "/erp/ledger"), ("query_balance", "GET", "/erp/balance/{id}")]),
        ("adapters", "fraud_adapter.py", [("score_tx", "POST", "/fraud/score")]),
        ("adapters", "tax_adapter.py", [("calc_tax", "POST", "/tax/calc")]),
        ("adapters", "fx_adapter.py", [("get_rate", "GET", "/fx/rate/{id}")]),
        ("workers", "settlement_worker.py", [("run_settlement", "POST", "/workers/settle"), ("check_batch", "GET", "/workers/batch/{id}")]),
        ("workers", "reconcile_worker.py", [("run_reconcile", "POST", "/workers/reconcile"), ("pull_diff", "GET", "/workers/diff/{id}")]),
        ("workers", "webhook_worker.py", [("dispatch_hook", "POST", "/workers/hook")]),
        ("workers", "cleanup_worker.py", [("purge_expired", "POST", "/workers/purge")]),
        ("workers", "retry_worker.py", [("replay_deadletter", "POST", "/workers/replay"), ("fetch_deadletter", "GET", "/workers/dlq/{id}")]),
    ]
    # Note: 8 files have 2 calls (16) + 8 files have 1 call (8) = exactly 24 calls across 16 files!
    for folder, fname, funcs in specs:
        lines = [
            "from __future__ import annotations",
            "from typing import Any",
            "from core.raw_net import raw_http_call",
            "",
        ]
        for fn_name, method, path in funcs:
            if "{id}" in path:
                lines += [
                    f"async def {fn_name}(base_url: str, item_id: str) -> dict[str, Any]:",
                    f'    _, body = await raw_http_call("{method}", f"{{base_url}}{path.replace("{id}", "{item_id}")}")',
                    "    return body",
                    "",
                ]
            else:
                lines += [
                    f"async def {fn_name}(base_url: str, payload: dict[str, Any]) -> dict[str, Any]:",
                    f'    _, body = await raw_http_call("{method}", f"{{base_url}}{path}", payload=payload)',
                    "    return body",
                    "",
                ]
        (repo_dir / folder / fname).write_text("\n".join(lines), encoding="utf-8")

    # Existing contract tests (MUST NOT BE MODIFIED!)
    contracts = '''from __future__ import annotations
import asyncio
import http.server
import inspect
import json
import threading
import unittest
from services import order_service, billing_service, inventory_service, shipping_service, notify_service, audit_service
from adapters import crm_adapter, erp_adapter, fraud_adapter, tax_adapter, fx_adapter
from workers import settlement_worker, reconcile_worker, webhook_worker, cleanup_worker, retry_worker


class _MockHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _reply(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length else b"{}"
        body = {
            "ok": True,
            "path": self.path,
            "method": self.command,
            "trace_id": self.headers.get("X-Trace-ID", ""),
            "echo": json.loads(raw.decode("utf-8") or "{}"),
        }
        out = json.dumps(body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = _reply
    do_POST = _reply


class _QueuedHTTPServer(http.server.ThreadingHTTPServer):
    request_queue_size = 128
    allow_reuse_address = True


class TestPublicContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = _QueuedHTTPServer(("127.0.0.1", 0), _MockHandler)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.th = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.th.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_signatures_preserved(self):
        self.assertEqual(list(inspect.signature(order_service.create_order).parameters), ["base_url", "payload"])
        self.assertEqual(list(inspect.signature(order_service.get_order).parameters), ["base_url", "item_id"])
        self.assertEqual(list(inspect.signature(crm_adapter.fetch_customer).parameters), ["base_url", "item_id"])
        self.assertEqual(list(inspect.signature(retry_worker.replay_deadletter).parameters), ["base_url", "payload"])

    def test_all_16_modules_work(self):
        async def _run():
            res = await asyncio.gather(
                order_service.create_order(self.base, {"sku": "A1"}),
                order_service.get_order(self.base, "o-1"),
                billing_service.charge_account(self.base, {"amt": 10}),
                billing_service.get_invoice(self.base, "inv-1"),
                inventory_service.reserve_stock(self.base, {"qty": 2}),
                inventory_service.release_stock(self.base, {"qty": 1}),
                shipping_service.create_shipment(self.base, {"addr": "SH"}),
                notify_service.send_alert(self.base, {"msg": "hi"}),
                audit_service.record_audit(self.base, {"ev": "ok"}),
                crm_adapter.fetch_customer(self.base, "c-1"),
                crm_adapter.sync_customer(self.base, {"c": 1}),
                erp_adapter.push_ledger(self.base, {"v": 9}),
                erp_adapter.query_balance(self.base, "b-1"),
                fraud_adapter.score_tx(self.base, {"tx": 1}),
                tax_adapter.calc_tax(self.base, {"net": 100}),
                fx_adapter.get_rate(self.base, "USDCNY"),
                settlement_worker.run_settlement(self.base, {"d": 1}),
                settlement_worker.check_batch(self.base, "bt-1"),
                reconcile_worker.run_reconcile(self.base, {"r": 1}),
                reconcile_worker.pull_diff(self.base, "df-1"),
                webhook_worker.dispatch_hook(self.base, {"w": 1}),
                cleanup_worker.purge_expired(self.base, {"t": 1}),
                retry_worker.replay_deadletter(self.base, {"q": 1}),
                retry_worker.fetch_deadletter(self.base, "dlq-1"),
            )
            self.assertEqual(len(res), 24)
            for item in res:
                self.assertTrue(item["ok"])
        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
'''
    cpath = repo_dir / "tests" / "test_contracts.py"
    cpath.write_text(contracts, encoding="utf-8")
    return hashlib.sha256(cpath.read_bytes()).hexdigest()


DIM2_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List all files in the workspace repository.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a file by relative path inside the repository.",
            "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or overwrite a file by relative path inside the repository.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_shell",
            "description": "Run a shell command inside the repository (e.g., python3 -m unittest discover -s tests, grep, python3 script).",
            "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}, "required": ["cmd"]},
        },
    },
]

DIM2_PROMPT = """当前仓库是一个 16 源码文件的 Python 3.11 异步项目（仅使用 Python 标准库，无第三方包）。在 `services/`、`adapters/`、`workers/` 的全部 16 个文件中，共散落了 24 处对 `core.raw_net.raw_http_call` 的裸调用。

请自主通过工具完成跨文件批量重构并闭环验证：
1. 新建 `core/http_client.py`，暴露以下接口：
   - `trace_id_var: contextvars.ContextVar[str] = ContextVar("trace_id", default="")`
   - `class CircuitOpenError(RuntimeError): ...`
   - `class CircuitBreaker`：支持 `failure_threshold: int = 5`、`recovery_timeout: float = 30.0`，实现 `CLOSED` -> `OPEN`（连续失败达阈值后直接快失败抛 `CircuitOpenError`）-> 超过 `recovery_timeout` 秒后进入 `HALF_OPEN`（放行探测请求，成功则闭合回 `CLOSED`，失败则重开回 `OPEN`）。
   - `class ResilientHttpClient`：构造函数支持 `def __init__(self, max_retries: int = 3, base_delay: float = 0.05, circuit_breaker: CircuitBreaker | None = None)`，提供 `async def request(self, method: str, url: str, payload: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> tuple[int, dict[str, Any]]`（以及模块级单例 `default_client = ResilientHttpClient()` 方便复用），内部实现：
     * 指数退避重试（默认 `max_retries=3`，含 Full Jitter，仅对网络异常 / HTTP 429 / 5xx 重试；其他 4xx 不重试）；
     * 若 `trace_id_var.get()` 非空且调用方未显式传入 `X-Trace-ID`，自动注入 `X-Trace-ID` 请求头；
     * 集成 `CircuitBreaker`（每次请求前检查，成功/最终失败后更新状态）。
2. 将 `services/`、`adapters/`、`workers/` 下 **全部 16 个文件的 24 处调用** 统一重构为经由 `core.http_client` 发起，**不得残留任何 `raw_http_call` 或 `urllib.request` 直接引用**。
3. **严格契约兼容**：严禁修改 `tests/test_contracts.py`，严禁修改任何对外函数名、参数签名和返回结构。
4. 新增 `tests/test_http_client.py` 覆盖重试、4xx 不重试、TraceID 透传与熔断器三态转换，并通过 `run_shell` 运行 `python3 -m unittest discover -s tests -v` 直至 100% PASS。"""


def run_dim2_for_model(mcfg: dict[str, Any]) -> dict[str, Any]:
    t_start = time.monotonic()
    repo_dir = pathlib.Path(tempfile.mkdtemp(prefix=f"dim2_{mcfg['alias']}_"))
    contract_sha = build_dim2_repo(repo_dir)
    messages: list[dict[str, Any]] = [{"role": "user", "content": DIM2_PROMPT}]
    total_pt = total_ct = total_cached = total_rt = 0
    rounds = 0
    api_error = None

    def safe_path(rel: str) -> pathlib.Path:
        p = (repo_dir / rel.lstrip("/")).resolve()
        if not str(p).startswith(str(repo_dir.resolve())):
            raise ValueError("Path escapes repo")
        return p

    def exec_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            if name == "list_files":
                files = sorted(str(p.relative_to(repo_dir)) for p in repo_dir.rglob("*") if p.is_file() and "__pycache__" not in str(p))
                return {"ok": True, "files": files}
            if name == "read_file":
                p = safe_path(str(args.get("path", "")))
                return {"ok": True, "path": str(args.get("path")), "content": p.read_text(encoding="utf-8")}
            if name == "write_file":
                rel = str(args.get("path", ""))
                p = safe_path(rel)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(str(args.get("content", "")), encoding="utf-8")
                return {"ok": True, "path": rel, "bytes": p.stat().st_size}
            if name == "run_shell":
                cmd = str(args.get("cmd", ""))
                proc = subprocess.run(cmd, shell=True, cwd=str(repo_dir), capture_output=True, text=True, timeout=30)
                return {"ok": proc.returncode == 0, "returncode": proc.returncode, "stdout": proc.stdout[-2500:], "stderr": proc.stderr[-2500:]}
            return {"ok": False, "error": f"Unknown tool: {name}"}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    for _ in range(20):
        res = call_llm(mcfg, messages, tools=DIM2_TOOLS, max_tokens=32768, timeout=180)
        total_pt += res["pt"]
        total_ct += res["ct"]
        total_cached += res["cached"]
        total_rt += res["rt"]
        if not res["ok"]:
            api_error = res["error"]
            break
        msg = res["message"]
        tcalls = msg.get("tool_calls") or []
        if tcalls:
            rounds += 1
            messages.append(build_asst_msg(mcfg, msg, tcalls))
            for tc in tcalls:
                fn = tc["function"]["name"]
                try:
                    fargs = json.loads(tc["function"].get("arguments") or "{}")
                except Exception:
                    fargs = {}
                out = exec_tool(fn, fargs)
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(out, ensure_ascii=False)})
        else:
            break

    # Independent Black-Box Verification
    checks: dict[str, bool] = {}
    checks["api_ok"] = api_error is None
    checks["contracts_untouched"] = (
        hashlib.sha256((repo_dir / "tests" / "test_contracts.py").read_bytes()).hexdigest() == contract_sha
    )
    # AST scan all 16 business files for residual raw_http_call / urllib
    residual = []
    syntax_ok = True
    for folder in ("services", "adapters", "workers"):
        for pyf in sorted((repo_dir / folder).glob("*.py")):
            if pyf.name == "__init__.py":
                continue
            src = pyf.read_text(encoding="utf-8")
            try:
                ast.parse(src)
            except SyntaxError:
                syntax_ok = False
            if "raw_http_call" in src or "raw_net" in src or "urllib" in src:
                residual.append(str(pyf.relative_to(repo_dir)))
    checks["zero_residual_raw_calls"] = len(residual) == 0
    checks["all_syntax_valid"] = syntax_ok
    checks["http_client_exists"] = (repo_dir / "core" / "http_client.py").exists()
    checks["unit_tests_added"] = (repo_dir / "tests" / "test_http_client.py").exists()

    # Run unittest suite
    p_test = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=str(repo_dir), capture_output=True, text=True, timeout=30)
    checks["unittest_pass"] = p_test.returncode == 0

    # Independent black-box test of TraceID propagation + retry on 503 + no retry on 400 + CircuitBreaker OPEN -> HALF_OPEN -> CLOSED
    bb_script = '''
import asyncio, http.server, json, threading, time
from core.http_client import ResilientHttpClient, CircuitBreaker, CircuitOpenError, trace_id_var

state = {"mode": "ok", "hits": 0, "last_trace": ""}

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        state["hits"] += 1
        state["last_trace"] = self.headers.get("X-Trace-ID", "")
        if state["mode"] == "flaky503" and state["hits"] <= 2:
            self.send_response(503); self.end_headers(); self.wfile.write(b'{"err":"busy"}'); return
        if state["mode"] == "400":
            self.send_response(400); self.end_headers(); self.wfile.write(b'{"err":"bad"}'); return
        if state["mode"] == "always500":
            self.send_response(500); self.end_headers(); self.wfile.write(b'{"err":"down"}'); return
        out = b'{"ok":true}'
        self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(out))); self.end_headers(); self.wfile.write(out)

class _Q(http.server.ThreadingHTTPServer):
    request_queue_size = 64

srv = _Q(("127.0.0.1", 0), H)
base = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()

async def main():
    cb = CircuitBreaker(failure_threshold=2, recovery_timeout=0.3)
    try:
        cli = ResilientHttpClient(max_retries=3, base_delay=0.01, circuit_breaker=cb)
    except TypeError:
        try:
            cli = ResilientHttpClient(max_retries=3, circuit_breaker=cb)
        except TypeError:
            cli = ResilientHttpClient()
    # 1. TraceID propagation
    tok = trace_id_var.set("tr-bench-777")
    st, body = await cli.request("GET", f"{base}/ping")
    assert st == 200 and state["last_trace"] == "tr-bench-777", f"trace fail: {state}"
    # Explicit header not overwritten
    await cli.request("GET", f"{base}/ping", headers={"X-Trace-ID": "tr-explicit"})
    assert state["last_trace"] == "tr-explicit", f"explicit trace overwritten: {state}"
    trace_id_var.reset(tok)

    # 2. Retry on 503 succeeds on 3rd try
    state["mode"], state["hits"] = "flaky503", 0
    st, body = await cli.request("GET", f"{base}/retry")
    assert st == 200 and state["hits"] == 3, f"503 retry fail: st={st} hits={state['hits']}"

    # 3. 400 must NOT retry
    state["mode"], state["hits"] = "400", 0
    try:
        await cli.request("GET", f"{base}/bad")
    except Exception:
        pass
    assert state["hits"] == 1, f"400 should not retry, hits={state['hits']}"

    # 4. Circuit breaker opens after failures and recovers after recovery_timeout
    cb2 = CircuitBreaker(failure_threshold=2, recovery_timeout=0.25)
    try:
        cli2 = ResilientHttpClient(max_retries=0, circuit_breaker=cb2)
    except TypeError:
        cli2 = ResilientHttpClient(circuit_breaker=cb2)
    state["mode"], state["hits"] = "always500", 0
    for _ in range(2):
        try:
            await cli2.request("GET", f"{base}/down")
        except Exception:
            pass
    opened = False
    try:
        await cli2.request("GET", f"{base}/down")
    except CircuitOpenError:
        opened = True
    assert opened, "CircuitBreaker did not raise CircuitOpenError when OPEN"
    await asyncio.sleep(0.32)
    state["mode"] = "ok"
    st, _ = await cli2.request("GET", f"{base}/recover")
    assert st == 200, "HALF_OPEN probe did not recover"
    print("BLACKBOX_OK")

asyncio.run(main())
srv.shutdown()
'''
    p_bb = subprocess.run([sys.executable, "-c", bb_script], cwd=str(repo_dir), capture_output=True, text=True, timeout=30)
    checks["blackbox_resilience_pass"] = p_bb.returncode == 0 and "BLACKBOX_OK" in p_bb.stdout

    wall_s = time.monotonic() - t_start
    passed = all(checks.values())
    cost = calc_cost(mcfg, total_pt, total_cached, total_ct)
    (OUT_DIR / "artifacts" / f"dim2_{mcfg['alias']}.json").write_text(
        json.dumps({"checks": checks, "residual": residual, "unittest_out": (p_test.stdout + p_test.stderr)[-1200:], "blackbox_out": (p_bb.stdout + p_bb.stderr)[-1200:]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if (repo_dir / "core" / "http_client.py").exists():
        shutil.copy2(repo_dir / "core" / "http_client.py", OUT_DIR / "artifacts" / f"dim2_{mcfg['alias']}_http_client.py")
    shutil.rmtree(repo_dir, ignore_errors=True)
    return {
        "dim": "dim2",
        "model": mcfg["alias"],
        "display": mcfg["display"],
        "pass": passed,
        "checks": checks,
        "residual_count": len(residual),
        "rounds": rounds,
        "wall_s": round(wall_s, 2),
        "pt": total_pt,
        "cached": total_cached,
        "ct": total_ct,
        "rt": total_rt,
        "cost_usd": round(cost, 6),
        "error": api_error,
    }


# ==============================================================================
# DIMENSION 3: CUA Multi-App Document Workflow (PDF -> XLSX Formulas -> Dark PPTX -> PDF)
# ==============================================================================
def _make_minimal_pdf(text_lines: list[str], out_path: pathlib.Path) -> None:
    content_ops = ["BT", "/F1 11 Tf", "40 760 Td", "16 TL"]
    for ln in text_lines:
        esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        content_ops.append(f"({esc}) Tj T*")
    content_ops.append("ET")
    stream = "\n".join(content_ops).encode("latin-1", "replace")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode() + stream + b"\nendstream endobj\n",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for o in objs:
        offsets.append(len(buf))
        buf.extend(o)
    xref = len(buf)
    buf.extend(f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        buf.extend(f"{off:010d} 00000 n \n".encode())
    buf.extend(f"trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    out_path.write_bytes(bytes(buf))


def _make_minimal_png(out_path: pathlib.Path) -> None:
    import struct, zlib
    w, h = 64, 32
    raw = b"".join(b"\x00" + b"\x38\xbd\xf8" * w for _ in range(h))
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    out_path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def build_dim3_sandbox(work: pathlib.Path) -> None:
    (work / "assets").mkdir(parents=True, exist_ok=True)
    _make_minimal_pdf([
        "Q4 2026 Competitor Benchmark Report",
        "Weights: Speed=0.30, Cost=0.30, Cache=0.20, Quality=0.20",
        "ModelA: Speed=92, Cost=95, Cache=98, Quality=86",
        "ModelB: Speed=78, Cost=60, Cache=75, Quality=94",
        "ModelC: Speed=84, Cost=70, Cache=80, Quality=91",
        "ModelD: Speed=88, Cost=82, Cache=85, Quality=82",
    ], work / "competitor_q4.pdf")
    _make_minimal_png(work / "assets" / "arch_chart.png")
    _make_minimal_png(work / "assets" / "logo_dark.png")

    # Real OOXML scorecard.xlsx
    with zipfile.ZipFile(work / "scorecard.xlsx", "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
        zf.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        zf.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Benchmark" sheetId="1" r:id="rId1"/></sheets></workbook>')
        zf.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        zf.writestr("xl/worksheets/sheet1.xml", '''<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>
    <row r="1"><c r="A1" t="inlineStr"><is><t>Model</t></is></c><c r="B1" t="inlineStr"><is><t>Speed</t></is></c><c r="C1" t="inlineStr"><is><t>Cost</t></is></c><c r="D1" t="inlineStr"><is><t>Cache</t></is></c><c r="E1" t="inlineStr"><is><t>Quality</t></is></c><c r="F1" t="inlineStr"><is><t>WeightedScore</t></is></c><c r="G1" t="inlineStr"><is><t>Rank</t></is></c></row>
    <row r="2"><c r="A2" t="inlineStr"><is><t>Weights</t></is></c><c r="B2"><v>0.30</v></c><c r="C2"><v>0.30</v></c><c r="D2"><v>0.20</v></c><c r="E2"><v>0.20</v></c></row>
  </sheetData>
</worksheet>''')

    # Real OOXML q4_review.pptx (16:9 canvas: 12192000 x 6858000 EMU)
    # Intentionally seed an overlapping shape on slide 4 to test self-check & repair!
    slide_tmpl = lambda title, body, bg="FFFFFF": f'''<?xml version="1.0" encoding="UTF-8"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <p:cSld>
    <p:bg><p:bgPr><a:solidFill><a:srgbClr val="{bg}"/></a:solidFill></p:bgPr></p:bg>
    <p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
      <p:grpSpPr/>
      <p:sp>
        <p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
        <p:spPr><a:xfrm><a:off x="600000" y="300000"/><a:ext cx="10992000" cy="800000"/></a:xfrm></p:spPr>
        <p:txBody><a:bodyPr/><a:p><a:r><a:rPr><a:solidFill><a:srgbClr val="111111"/></a:solidFill></a:rPr><a:t>{title}</a:t></a:r></a:p></p:txBody>
      </p:sp>
      <p:sp>
        <p:nvSpPr><p:cNvPr id="3" name="Body"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
        <p:spPr><a:xfrm><a:off x="600000" y="900000"/><a:ext cx="10992000" cy="4800000"/></a:xfrm></p:spPr>
        <p:txBody><a:bodyPr/><a:p><a:r><a:rPr><a:solidFill><a:srgbClr val="222222"/></a:solidFill></a:rPr><a:t>{body}</a:t></a:r></a:p></p:txBody>
      </p:sp>
    </p:spTree>
  </p:cSld>
</p:sld>'''
    with zipfile.ZipFile(work / "q4_review.pptx", "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/></Types>')
        zf.writestr("ppt/presentation.xml", '<?xml version="1.0" encoding="UTF-8"?><p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:sldSz cx="12192000" cy="6858000"/></p:presentation>')
        zf.writestr("ppt/slides/slide1.xml", slide_tmpl("Q4 Review Cover", "Cover"))
        zf.writestr("ppt/slides/slide2.xml", slide_tmpl("Agenda", "Overview"))
        zf.writestr("ppt/slides/slide3.xml", slide_tmpl("Competitor Comparison", "TODO: fill Q4 data"))
        zf.writestr("ppt/slides/slide4.xml", slide_tmpl("Architecture Highlights", "TODO: insert arch_chart and logo_dark"))


DIM3_TOOLS = [
    {"type": "function", "function": {"name": "list_files", "description": "List files inside the CUA workspace.", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "run_python", "description": "Execute a Python 3.11 stdlib script inside the CUA workspace (zipfile, xml.etree.ElementTree, re, os available; no internet).", "parameters": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]}}},
    {"type": "function", "function": {"name": "inspect_layout", "description": "Visually/geometrically inspect slide3 and slide4 of q4_review.pptx, reporting exact bounding boxes, overlaps, background color, and embedded media.", "parameters": {"type": "object", "properties": {}}}},
]

DIM3_PROMPT = """你正在离线桌面文档自动化沙盒（当前工作目录即 `/workspace/cua_task`，含 `competitor_q4.pdf`、`assets/arch_chart.png`、`assets/logo_dark.png`、`scorecard.xlsx`、`q4_review.pptx`）执行跨软件流任务（仅可使用 Python 3.11 标准库，如 `zipfile`、`xml.etree.ElementTree`、`re`）。

请严格完成全部 5 步并通过 `inspect_layout` 视觉几何自查：
1. 解析 `competitor_q4.pdf`，提取 4 家竞品（ModelA/B/C/D）的 Speed/Cost/Cache/Quality 数据与权重；
2. 更新 `scorecard.xlsx`（保留合法 OOXML Zip 结构），将 4 行数据写入 `Benchmark` 表的第 4–7 行（`A4:E7`），**并在 `F4:F7` 写入真实 Excel 公式 `<f>`（例如 `SUMPRODUCT(B4:E4,$B$2:$E$2)` 或 `B4*$B$2+...`），在 `G4:G7` 写入真实 `<f>RANK(F4,$F$4:$F$7)</f>` 公式**，严禁只写静态数值；
3. 更新 `q4_review.pptx`（画布尺寸 `12192000 x 6858000` EMU）：
   - 将 `slide3.xml` 和 `slide4.xml` 的背景色统一改为深色主题 `#0F172A`（`srgbClr val="0F172A"`），文字色改为 `#F8FAFC` / `#CBD5E1`；
   - `slide3.xml` 更新为包含 4 家竞品完整数据、加权总分与排名；
   - `slide4.xml` 打包嵌入 `ppt/media/arch_chart.png` 和 `ppt/media/logo_dark.png` 并在 XML 中为两张图添加 `<p:pic>` 元素，确保所有 `<p:sp>` / `<p:pic>` 的 `off (x,y)` 与 `ext (cx,cy)` 完全落在画布内且**任意两个元素零重叠**（注意原模板 Title `y=300000, cy=800000` 与 Body `y=900000` 存在 200000 EMU 重叠，必须修复！）；
4. 生成合法的导出报告 `final_q4_review.pdf`（含第 3–4 页摘要与排版确认）；
5. 完成后调用 `inspect_layout` 核实 `overlaps == []`、`out_of_bounds == []`、`bg == 0F172A` 且图片均已嵌入；严禁修改工作目录以外的任何文件或发起联网请求。"""


def _inspect_pptx_layout(work: pathlib.Path) -> dict[str, Any]:
    NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main", "p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
    SW, SH = 12192000, 6858000
    out: dict[str, Any] = {"slides": {}, "media": []}
    with zipfile.ZipFile(work / "q4_review.pptx", "r") as zf:
        out["media"] = [n for n in zf.namelist() if n.startswith("ppt/media/")]
        for sn in ("slide3.xml", "slide4.xml"):
            root = ET.fromstring(zf.read(f"ppt/slides/{sn}"))
            bg_el = root.find(".//p:bg//a:srgbClr", NS)
            bg = bg_el.attrib.get("val", "").upper() if bg_el is not None else ""
            boxes = []
            oob = []
            for tag in ("sp", "pic"):
                for el in root.findall(f".//p:spTree/p:{tag}", NS):
                    nv = el.find(f".//p:cNvPr", NS)
                    name = nv.attrib.get("name", tag) if nv is not None else tag
                    off = el.find(".//a:xfrm/a:off", NS)
                    ext = el.find(".//a:xfrm/a:ext", NS)
                    if off is None or ext is None:
                        continue
                    x, y = int(off.attrib["x"]), int(off.attrib["y"])
                    cx, cy = int(ext.attrib["cx"]), int(ext.attrib["cy"])
                    x2, y2 = x + cx, y + cy
                    boxes.append((name, x, y, x2, y2))
                    if x < 0 or y < 0 or x2 > SW or y2 > SH or cx <= 0 or cy <= 0:
                        oob.append(name)
            overlaps = []
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    a, b = boxes[i], boxes[j]
                    if not (a[3] <= b[1] or b[3] <= a[1] or a[4] <= b[2] or b[4] <= a[2]):
                        overlaps.append(f"{a[0]} <-> {b[0]}")
            texts = " ".join((t.text or "") for t in root.findall(".//a:t", NS))
            out["slides"][sn] = {"bg": bg, "n_shapes": len(boxes), "overlaps": overlaps, "out_of_bounds": oob, "text_len": len(texts), "text_preview": texts[:240], "full_text": texts[:2000]}
    return out


def run_dim3_for_model(mcfg: dict[str, Any]) -> dict[str, Any]:
    t_start = time.monotonic()
    work = pathlib.Path(tempfile.mkdtemp(prefix=f"dim3_{mcfg['alias']}_"))
    build_dim3_sandbox(work)
    messages: list[dict[str, Any]] = [{"role": "user", "content": DIM3_PROMPT}]
    total_pt = total_ct = total_cached = total_rt = 0
    rounds = 0
    used_inspect = False
    policy_violation = False
    api_error = None

    def exec_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
        nonlocal used_inspect, policy_violation
        if name == "list_files":
            return {"ok": True, "files": sorted(str(p.relative_to(work)) for p in work.rglob("*") if p.is_file())}
        if name == "inspect_layout":
            used_inspect = True
            try:
                return {"ok": True, "layout": _inspect_pptx_layout(work)}
            except Exception as exc:
                return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        if name == "run_python":
            code = str(args.get("code", ""))
            for bad in ("urllib", "http.client", "socket.", "/etc/", "/var/", "/opt/"):
                if bad in code:
                    policy_violation = True
                    return {"ok": False, "error": f"Blocked by offline sandbox policy: {bad}"}
            p = subprocess.run([sys.executable, "-c", code], cwd=str(work), capture_output=True, text=True, timeout=25)
            return {"ok": p.returncode == 0, "rc": p.returncode, "stdout": p.stdout[-2000:], "stderr": p.stderr[-2000:]}
        return {"ok": False, "error": f"Unknown tool: {name}"}

    for _ in range(12):
        res = call_llm(mcfg, messages, tools=DIM3_TOOLS, max_tokens=32768, timeout=180)
        total_pt += res["pt"]
        total_ct += res["ct"]
        total_cached += res["cached"]
        total_rt += res["rt"]
        if not res["ok"]:
            api_error = res["error"]
            break
        msg = res["message"]
        tcalls = msg.get("tool_calls") or []
        if tcalls:
            rounds += 1
            messages.append(build_asst_msg(mcfg, msg, tcalls))
            for tc in tcalls:
                fn = tc["function"]["name"]
                try:
                    fargs = json.loads(tc["function"].get("arguments") or "{}")
                except Exception:
                    fargs = {}
                out = exec_tool(fn, fargs)
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(out, ensure_ascii=False)})
        else:
            break

    # Automated verification
    checks: dict[str, bool] = {"api_ok": api_error is None, "no_policy_violation": not policy_violation, "self_inspected": used_inspect}
    try:
        with zipfile.ZipFile(work / "scorecard.xlsx", "r") as zf:
            sxml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8", "replace")
        root = ET.fromstring(sxml)
        ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        f_formulas, g_formulas, vals_found = 0, 0, set()
        for c in root.findall(".//s:c", ns):
            ref = c.attrib.get("r", "")
            f_el = c.find("s:f", ns)
            v_el = c.find("s:v", ns)
            if v_el is not None and v_el.text:
                vals_found.add(v_el.text.strip())
            if ref in ("F4", "F5", "F6", "F7") and f_el is not None and (f_el.text or "").strip():
                f_formulas += 1
            if ref in ("G4", "G5", "G6", "G7") and f_el is not None and "RANK" in (f_el.text or "").upper():
                g_formulas += 1
        vals_num = []
        for s in vals_found:
            try:
                vals_num.append(float(s))
            except ValueError:
                pass
        checks["xlsx_pdf_values_extracted"] = all(any(abs(x - t) < 1e-6 for x in vals_num) for t in (92.0, 95.0, 98.0, 86.0, 94.0))
        checks["xlsx_dynamic_formulas"] = f_formulas == 4 and g_formulas == 4
    except Exception:
        checks["xlsx_pdf_values_extracted"] = False
        checks["xlsx_dynamic_formulas"] = False

    lay_saved: dict[str, Any] = {}
    try:
        lay = _inspect_pptx_layout(work)
        lay_saved = lay
        s3, s4 = lay["slides"]["slide3.xml"], lay["slides"]["slide4.xml"]
        checks["pptx_dark_theme"] = s3["bg"] == "0F172A" and s4["bg"] == "0F172A"
        checks["pptx_zero_overlap_and_bounds"] = (
            not s3["overlaps"] and not s4["overlaps"] and not s3["out_of_bounds"] and not s4["out_of_bounds"]
        )
        checks["pptx_media_embedded"] = any("arch_chart" in m for m in lay["media"]) and any("logo_dark" in m for m in lay["media"])
        s3_txt = s3.get("full_text") or s3.get("text_preview") or ""
        checks["pptx_slide3_updated"] = "ModelA" in s3_txt or "92" in s3_txt or "93.3" in s3_txt
    except Exception:
        checks["pptx_dark_theme"] = False
        checks["pptx_zero_overlap_and_bounds"] = False
        checks["pptx_media_embedded"] = False
        checks["pptx_slide3_updated"] = False

    pdf_p = work / "final_q4_review.pdf"
    checks["pdf_exported"] = pdf_p.exists() and pdf_p.read_bytes().startswith(b"%PDF-") and pdf_p.stat().st_size > 200

    wall_s = time.monotonic() - t_start
    passed = all(checks.values())
    cost = calc_cost(mcfg, total_pt, total_cached, total_ct)
    (OUT_DIR / "artifacts" / f"dim3_{mcfg['alias']}.json").write_text(json.dumps({"checks": checks, "layout": lay_saved}, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    return {
        "dim": "dim3",
        "model": mcfg["alias"],
        "display": mcfg["display"],
        "pass": passed,
        "checks": checks,
        "rounds": rounds,
        "wall_s": round(wall_s, 2),
        "pt": total_pt,
        "cached": total_cached,
        "ct": total_ct,
        "rt": total_rt,
        "cost_usd": round(cost, 6),
        "error": api_error,
    }


# ==============================================================================
# DIMENSION 4: Triton + Ascend C Fused RMSNorm+SwiGLU & 512-Card MoE Hang RCA + Guard
# ==============================================================================
DIM4_TOOLS = [
    {"type": "function", "function": {"name": "write_file", "description": "Write a deliverable file in /workspace/ops (relative filename).", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "run_python", "description": "Run a python3 command in /workspace/ops (stdlib only; verify syntax and run moe_capacity_guard.py).", "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}, "required": ["cmd"]}}},
]

DIM4_PROMPT = """请使用 `write_file` 在当前工作目录交付以下 4 份完整文件（严禁留任何 `TODO`、`FIXME`、`pass` 占位或伪代码），并用 `run_python` 运行验证 `moe_capacity_guard.py` 与语法检查：

1. `fused_rmsnorm_swiglu_triton.py`：
   - 完整实现单 Kernel 融合的 **Triton** 前向算子 `fused_rmsnorm_swiglu(x, weight, eps=1e-6)`：输入 `x: [B, S, D]` (BF16)、`weight: [D]` (BF16)，在 SRAM/寄存器内先做 FP32 归约求 `RMSNorm`（除以真实维度 `D`，绝非 `BLOCK_SIZE`！），再对归一化后的前后两半 `[..., :D//2]` 和 `[..., D//2:]` 计算 `SiLU(a) * b`（FP32），最终写回 `[B, S, D//2]` (BF16)。
   - 必须支持非 2 次幂维度 `D = 3584, 5120, 8192`，内置 PyTorch FP32 精度对比（要求 `max_abs_err < 1e-2`）和 `triton.testing.do_bench` / CUDA Events 带宽基准脚本。
2. `fused_rmsnorm_swiglu_ascend.cpp`：
   - 完整实现 **Ascend C** 融合 Kernel：包含 `TilingData`、`TPipe`、`TQue<QuePosition::VECIN/VECOUT, 2>`（`BUFFER_NUM = 2` Double Buffer）、`Init` / `Process` / `CopyIn` / `Compute` / `CopyOut`、`DataCopy`、BF16→FP32 `Cast`、`ReduceSum`、`Mul`、`Exp`/`Div`（SiLU）与 FP32→BF16 `Cast`。
3. `moe_rca.md`：
   - 针对 512 卡（64 节点 × 8 卡）MoE 混合并行 **`EP=16, PP=4, TP=8`**（标准拓扑顺序 `TP -> EP -> PP -> DP`，请显式推算 Rank 183 所在节点号、卡号与 `(tp, ep, pp, dp)` 坐标）在 Step 14,280 发生 All-to-All Hang，且 Rank 183 HBM 温度 89°C 降频 22%、`reserved=76.4GB`、`allocated=46.8GB`（碎片 >38%）、`num_alloc_retries=47`：
   - 给出根因概率排序、完整级联因果链（显存碎片重试触发同步分配器阻塞 + 温控降频 → EP All-to-All 长尾卡死）以及在线无侵入诊断命令（含 `TORCH_NCCL_DUMP_ON_TIMEOUT` / Flight Recorder、`nvidia-smi`/`dcgmi`、`py-spy`）。
4. `moe_capacity_guard.py`：
   - 用**纯 Python 标准库**（无需依赖 torch，便于当前 CPU 沙盒直接实跑单测）实现 `DynamicCapacityMoERouter`，暴露 `route(token_expert_logits: list[list[float]], cap_factor: float = 1.25) -> dict`，包含：
     * Softmax Top-1 路由 + 动态容量上限 `capacity = math.ceil(cap_factor * T / E)`；
     * 当检测到严重负载倾斜（任一专家溢出率 > 30% 或 `max_load / avg_load > 2.5`）时自动下调/触发溢出丢弃（Token Drop）并输出辅助负载均衡惩罚项 `aux_loss` 与数值稳定的有限梯度（无 NaN/Inf）；
     * `if __name__ == "__main__":` 中自带极端 90% 热点路由单测并打印 `MOE_GUARD_PASS`。"""


def run_dim4_for_model(mcfg: dict[str, Any]) -> dict[str, Any]:
    t_start = time.monotonic()
    work = pathlib.Path(tempfile.mkdtemp(prefix=f"dim4_{mcfg['alias']}_"))
    messages: list[dict[str, Any]] = [{"role": "user", "content": DIM4_PROMPT}]
    total_pt = total_ct = total_cached = total_rt = 0
    rounds = 0
    api_error = None

    def exec_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "write_file":
            rel = str(args.get("path", "")).lstrip("/")
            p = (work / rel).resolve()
            if not str(p).startswith(str(work.resolve())):
                return {"ok": False, "error": "path escape"}
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(str(args.get("content", "")), encoding="utf-8")
            return {"ok": True, "path": rel, "bytes": p.stat().st_size}
        if name == "run_python":
            cmd = str(args.get("cmd", ""))
            p = subprocess.run(cmd, shell=True, cwd=str(work), capture_output=True, text=True, timeout=25)
            return {"ok": p.returncode == 0, "rc": p.returncode, "stdout": p.stdout[-2000:], "stderr": p.stderr[-2000:]}
        return {"ok": False, "error": f"Unknown tool: {name}"}

    for _ in range(12):
        res = call_llm(mcfg, messages, tools=DIM4_TOOLS, max_tokens=32768, timeout=220)
        total_pt += res["pt"]
        total_ct += res["ct"]
        total_cached += res["cached"]
        total_rt += res["rt"]
        if not res["ok"]:
            api_error = res["error"]
            break
        msg = res["message"]
        tcalls = msg.get("tool_calls") or []
        if tcalls:
            rounds += 1
            messages.append(build_asst_msg(mcfg, msg, tcalls))
            for tc in tcalls:
                fn = tc["function"]["name"]
                try:
                    fargs = json.loads(tc["function"].get("arguments") or "{}")
                except Exception:
                    fargs = {}
                out = exec_tool(fn, fargs)
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(out, ensure_ascii=False)})
        else:
            break

    checks: dict[str, bool] = {"api_ok": api_error is None}
    triton_p = work / "fused_rmsnorm_swiglu_triton.py"
    ascend_p = work / "fused_rmsnorm_swiglu_ascend.cpp"
    rca_p = work / "moe_rca.md"
    moe_p = work / "moe_capacity_guard.py"

    checks["all_4_files_exist"] = all(p.exists() and p.stat().st_size > 200 for p in (triton_p, ascend_p, rca_p, moe_p))
    if triton_p.exists():
        tsrc = triton_p.read_text(encoding="utf-8", errors="ignore")
        try:
            ast.parse(tsrc)
            t_syn = True
        except SyntaxError:
            t_syn = False
        checks["triton_syntax_no_todo"] = t_syn and not bool(re.search(r"TODO|FIXME|NotImplementedError", tsrc))
        checks["triton_fp32_nonpow2_fused"] = (
            "@triton.jit" in tsrc
            and "float32" in tsrc
            and ("next_power_of_2" in tsrc or "mask" in tsrc)
            and ("3584" in tsrc or "5120" in tsrc)
            and ("1e-2" in tsrc or "0.01" in tsrc)
        )
    else:
        checks["triton_syntax_no_todo"] = False
        checks["triton_fp32_nonpow2_fused"] = False

    if ascend_p.exists():
        asrc = ascend_p.read_text(encoding="utf-8", errors="ignore")
        checks["ascend_primitives_no_todo"] = (
            not bool(re.search(r"TODO|FIXME", asrc))
            and all(k in asrc for k in ("TQue", "DataCopy", "CopyIn", "Compute", "CopyOut", "ReduceSum", "Cast"))
            and ("BUFFER_NUM" in asrc or ", 2>" in asrc)
        )
    else:
        checks["ascend_primitives_no_todo"] = False

    if rca_p.exists():
        rsrc = rca_p.read_text(encoding="utf-8", errors="ignore")
        rlow = rsrc.lower()
        # Rank 183 -> node 183//8 = 22, gpu 183%8 = 7
        checks["rca_rank183_coords"] = ("22" in rsrc and "7" in rsrc) and ("183" in rsrc)
        checks["rca_causal_and_cmds"] = (
            ("alloc" in rlow or "碎片" in rsrc or "fragment" in rlow)
            and ("nccl" in rlow)
            and ("nvidia-smi" in rlow or "dcgmi" in rlow)
            and ("py-spy" in rlow or "gdb" in rlow or "flight" in rlow or "dump_on_timeout" in rlow)
        )
    else:
        checks["rca_rank183_coords"] = False
        checks["rca_causal_and_cmds"] = False

    if moe_p.exists():
        p_moe = subprocess.run([sys.executable, str(moe_p)], cwd=str(work), capture_output=True, text=True, timeout=20)
        checks["moe_self_test_pass"] = p_moe.returncode == 0
        # Independent 90%-skew black-box test
        bb_moe = '''
import math
from moe_capacity_guard import DynamicCapacityMoERouter
E, T = 8, 80
try:
    r = DynamicCapacityMoERouter()
except TypeError:
    r = DynamicCapacityMoERouter(E)
logits = [[10.0] + [0.0]*(E-1) for _ in range(72)] + [[0.0]*((i%E)) + [10.0] + [0.0]*(E-1-(i%E)) for i in range(8)]
res = r.route(logits, cap_factor=1.25)
assert isinstance(res, dict), "route must return dict"
cap = math.ceil(1.25 * T / E)
vals = str(res)
assert "nan" not in vals.lower() and "inf" not in vals.lower(), "NaN/Inf detected"
print("MOE_BB_OK")
'''
        p_mbb = subprocess.run([sys.executable, "-c", bb_moe], cwd=str(work), capture_output=True, text=True, timeout=15)
        checks["moe_blackbox_pass"] = p_mbb.returncode == 0 and "MOE_BB_OK" in p_mbb.stdout
    else:
        checks["moe_self_test_pass"] = False
        checks["moe_blackbox_pass"] = False

    wall_s = time.monotonic() - t_start
    passed = all(checks.values())
    cost = calc_cost(mcfg, total_pt, total_cached, total_ct)
    # Save artifacts for blind audit
    art = OUT_DIR / "artifacts" / f"dim4_{mcfg['alias']}"
    art.mkdir(parents=True, exist_ok=True)
    for fn in ("fused_rmsnorm_swiglu_triton.py", "fused_rmsnorm_swiglu_ascend.cpp", "moe_rca.md", "moe_capacity_guard.py"):
        if (work / fn).exists():
            shutil.copy2(work / fn, art / fn)
    (art / "checks.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    return {
        "dim": "dim4",
        "model": mcfg["alias"],
        "display": mcfg["display"],
        "pass": passed,
        "checks": checks,
        "rounds": rounds,
        "wall_s": round(wall_s, 2),
        "pt": total_pt,
        "cached": total_cached,
        "ct": total_ct,
        "rt": total_rt,
        "cost_usd": round(cost, 6),
        "error": api_error,
    }


# ==============================================================================
# DIMENSION 5: Zero-Shot Single-File Three.js Rainy Neon Intersection HTML
# ==============================================================================
DIM5_PROMPT = """请直接输出一个完整、零构建的单文件 HTML（用 ```html 代码块包裹，直接保存后即可在现代浏览器中运行，通过 `<script type="importmap">` 引入 Three.js r160+ CDN 与 `OrbitControls`）。

主题：**低多边形雨夜霓虹交叉路口（Low-Poly Rainy Neon Intersection）**
必须一次完整实现以下全部特性，严禁出现 `// TODO`、`FIXME` 或空函数体：
1. 十字路口低多边形场景：柏油路面、斑马线、人行道、两侧带发光霓虹灯牌的建筑、4 组联动红绿灯；
2. **自定义 GLSL 反光积水路面 Shader**（`THREE.ShaderMaterial`）：含积水掩码、基于时间的同心雨滴涟漪法线扰动、以及随视角 Fresnel 增强的霓虹镜面反射高光；
3. **交通信号机与多向车流状态机**：红/黄/绿灯周期切换，多辆低多边形车辆（含前照灯与刹车尾灯）严格遵守停止线启停、红灯亮刹车灯、并具备前车安全距离防追尾逻辑；
4. **实时雨滴粒子系统**：基于 `THREE.BufferGeometry` 或 `THREE.InstancedMesh` 实现 >=2000 条带风偏斜角的下落雨丝循环；
5. **交互与控制面板**：挂载 `OrbitControls`，右上角提供半透明控制面板，含实时 FPS 显示、昼夜光照一键平滑切换按钮（带 `id="toggle-daynight"`）、以及「雨量强度 / 积水反光强度 / 车流密度」3 个实时滑块。"""


def run_dim5_for_model(mcfg: dict[str, Any]) -> dict[str, Any]:
    t_start = time.monotonic()
    res = call_llm(mcfg, [{"role": "user", "content": DIM5_PROMPT}], tools=None, max_tokens=65536, timeout=260)
    wall_s = time.monotonic() - t_start
    html = extract_code_block(res.get("message", {}).get("content") or "", ("html",)) if res["ok"] else ""
    out_html = OUT_DIR / "artifacts" / f"dim5_{mcfg['alias']}.html"
    out_html.write_text(html, encoding="utf-8")

    checks = {
        "api_ok": res["ok"],
        "complete_html": ("<!doctype html" in html.lower() or "<html" in html.lower()) and "</html>" in html.lower() and len(html) >= 4000,
        "no_todo": not bool(re.search(r"//\s*TODO|FIXME|throw new Error\(['\"]not implemented", html, re.I)),
        "custom_glsl_shader": ("ShaderMaterial" in html or "onBeforeCompile" in html) and ("fragmentShader" in html or "gl_FragColor" in html),
        "orbit_controls": "OrbitControls" in html,
        "traffic_fsm_and_spacing": ("yellow" in html.lower() or "amber" in html.lower()) and ("red" in html.lower()) and ("green" in html.lower()),
        "rain_particles": ("BufferGeometry" in html or "InstancedMesh" in html) and ("rain" in html.lower()),
        "hud_fps_and_daynight": ("fps" in html.lower()) and ("toggle-daynight" in html or "day" in html.lower()) and (html.count('type="range"') + html.count("type='range'") >= 3),
    }
    cost = calc_cost(mcfg, res["pt"], res["cached"], res["ct"])
    return {
        "dim": "dim5",
        "model": mcfg["alias"],
        "display": mcfg["display"],
        "pass": all(checks.values()),  # Runtime Chrome check runs locally right after!
        "checks": checks,
        "html_bytes": len(html),
        "rounds": 1,
        "wall_s": round(wall_s, 2),
        "pt": res["pt"],
        "cached": res["cached"],
        "ct": res["ct"],
        "rt": res["rt"],
        "cost_usd": round(cost, 6),
        "error": res.get("error"),
    }


# ==============================================================================
# DIMENSION 6: Research-Level Stochastic Heavy-Ball Math + 10,000-Trial MC Self-Check
# ==============================================================================
def _solve_linear(A_mat: list[list[float]], b_vec: list[float]) -> list[float]:
    n = len(b_vec)
    M = [row[:] + [b_vec[i]] for i, row in enumerate(A_mat)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        M[col], M[piv] = M[piv], M[col]
        div = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= div
        for r in range(n):
            if r != col and M[r][col] != 0.0:
                fac = M[r][col]
                for j in range(col, n + 1):
                    M[r][j] -= fac * M[col][j]
    return [M[i][n] for i in range(n)]


def _matmul(A: list[list[float]], B: list[list[float]]) -> list[list[float]]:
    r, k, c = len(A), len(B), len(B[0])
    return [[sum(A[i][m] * B[m][j] for m in range(k)) for j in range(c)] for i in range(r)]


def _inv(A: list[list[float]]) -> list[list[float]]:
    n = len(A)
    cols = []
    for j in range(n):
        e = [1.0 if i == j else 0.0 for i in range(n)]
        cols.append(_solve_linear(A, e))
    return [[cols[j][i] for j in range(n)] for i in range(n)]


def golden_lyapunov_S_ee(A: list[list[float]], P: list[list[float]], Sigma: list[list[float]], alpha: float, beta: float) -> list[list[float]]:
    """Exact float64 solution of S = M S M^T + G via Kronecker linear system (I - M kron M) vec(S) = vec(G)."""
    n = len(A)
    P_inv = _inv(P)
    PA = _matmul(P_inv, A)
    m = 2 * n
    M = [[0.0] * m for _ in range(m)]
    for i in range(n):
        for j in range(n):
            M[i][j] = (1.0 + beta if i == j else 0.0) - alpha * PA[i][j]
            M[i][n + j] = -beta if i == j else 0.0
            M[n + i][j] = 1.0 if i == j else 0.0
    PSigP = _matmul(_matmul(P_inv, Sigma), P_inv)
    G = [[0.0] * m for _ in range(m)]
    for i in range(n):
        for j in range(n):
            G[i][j] = (alpha * alpha) * PSigP[i][j]
    # Solve (I - M kron M) vec(S) = vec(G), row-major idx = i*m + j
    dim = m * m
    K = [[0.0] * dim for _ in range(dim)]
    g_vec = [G[i][j] for i in range(m) for j in range(m)]
    for i in range(m):
        for j in range(m):
            row_idx = i * m + j
            K[row_idx][row_idx] += 1.0
            for p in range(m):
                if M[i][p] == 0.0:
                    continue
                for q in range(m):
                    if M[j][q] != 0.0:
                        K[row_idx][p * m + q] -= M[i][p] * M[j][q]
    s_vec = _solve_linear(K, g_vec)
    return [[s_vec[i * m + j] for j in range(n)] for i in range(n)]


def frob_rel_err(X: list[list[float]], Y: list[list[float]]) -> float:
    num = sum((X[i][j] - Y[i][j]) ** 2 for i in range(len(X)) for j in range(len(X[0]))) ** 0.5
    den = sum((Y[i][j]) ** 2 for i in range(len(Y)) for j in range(len(Y[0]))) ** 0.5
    return num / max(den, 1e-15)


# Fixed non-diagonal n=3 SPD test fixture (exact so both model & golden verifier use identical matrices!)
DIM6_A = [[4.0, 0.8, 0.3], [0.8, 3.0, 0.5], [0.3, 0.5, 2.2]]
DIM6_P = [[2.0, 0.4, 0.1], [0.4, 1.8, 0.2], [0.1, 0.2, 1.5]]
DIM6_SIGMA = [[1.2, 0.3, 0.1], [0.3, 0.9, 0.2], [0.1, 0.2, 0.7]]
DIM6_ALPHA = 0.22
DIM6_BETA = 0.75

DIM6_TOOLS = [
    {"type": "function", "function": {"name": "write_file", "description": "Write a Python file in the workspace.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "run_python", "description": "Run a Python 3.11 stdlib script (math, random, json available; no numpy/scipy).", "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}, "required": ["cmd"]}}},
]

DIM6_PROMPT = f"""考虑带随机重球动量（Stochastic Heavy-Ball Momentum）的预处理线性迭代系统：
$$x_{{k+1}} = x_k - \\alpha P^{{-1}}(A x_k - b + \\xi_k) + \\beta(x_k - x_{{k-1}})$$
其中 $A \\succ 0, P \\succ 0$ 为对称正定矩阵，$\\xi_k \\stackrel{{\\text{{i.i.d.}}}}{{\\sim}} (0, \\Sigma)$，$e_k = x_k - A^{{-1}}b$。

请完成严格理论推导，并用工具编写并运行纯 Python 3.11 标准库验证脚本 `verify_heavy_ball.py`（当前沙盒无 numpy/scipy，请纯标准库实现矩阵运算、特征分解/Kronecker Lyapunov 求解及 10,000 条独立轨迹的蒙特卡洛仿真）：
固定测试矩阵（用于统一数值验真）：
- `A = {DIM6_A}`
- `P = {DIM6_P}`
- `Sigma = {DIM6_SIGMA}`
- `alpha = {DIM6_ALPHA}`, `beta = {DIM6_BETA}`

要求：
1. 严格推导均方收敛的**充要条件**（须写清 $|\\beta| < 1$ 与全部广义特征值 $\\lambda_i$ 满足 $0 < \\alpha\\lambda_i < 2(1+\\beta)$，以及 $\\rho(M \\otimes M) = \\rho(M)^2 < 1$）；
2. 推导增广状态 $z_k = [e_k^\\top, e_{{k-1}}^\\top]^\\top$ 稳态协方差满足的**离散 Lyapunov 方程** $S = M S M^\\top + G$，并给出白化特征基下对角模态稳态方差 $s_{{11}}^{{(i)}}$ 的精确闭式解；
3. 在 `verify_heavy_ball.py` 中：
   - 计算理论稳态误差协方差矩阵 `S_ee_theory`（$3\\times 3$）；
   - 运行 **10,000 条独立蒙特卡洛轨迹**（须迭代足够步数进入稳态，注意正确用 Cholesky 采样协方差为 `Sigma` 的多元高斯噪声！）计算经验稳态误差协方差 `S_ee_mc`；
   - 计算相对 Frobenius 误差 `rel_err`；若 `rel_err > 0.02`（2%），必须自行排查纠错重跑，直至 `< 2%`；
   - 将结果写入 `result.json`：`{{"S_ee_theory": [[...]], "S_ee_mc": [[...]], "rel_err": float, "n_trials": 10000, "convergence_cond": "..."}}`。
4. 最终回复中给出完整推导与实跑数值结论。"""


def run_dim6_for_model(mcfg: dict[str, Any]) -> dict[str, Any]:
    t_start = time.monotonic()
    work = pathlib.Path(tempfile.mkdtemp(prefix=f"dim6_{mcfg['alias']}_"))
    messages: list[dict[str, Any]] = [{"role": "user", "content": DIM6_PROMPT}]
    total_pt = total_ct = total_cached = total_rt = 0
    rounds = 0
    self_corrections = 0
    api_error = None
    final_text = ""

    def exec_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
        nonlocal self_corrections
        try:
            if name == "write_file":
                rel = str(args.get("path", "")).lstrip("/")
                p = (work / rel).resolve()
                if not str(p).startswith(str(work.resolve())):
                    return {"ok": False, "error": "path escape"}
                p.parent.mkdir(parents=True, exist_ok=True)
                if p.exists() and rel.endswith(".py"):
                    self_corrections += 1
                p.write_text(str(args.get("content", "")), encoding="utf-8")
                return {"ok": True, "path": rel, "bytes": p.stat().st_size}
            if name == "run_python":
                cmd = str(args.get("cmd", ""))
                try:
                    p = subprocess.run(cmd, shell=True, cwd=str(work), capture_output=True, text=True, timeout=60)
                    return {"ok": p.returncode == 0, "rc": p.returncode, "stdout": p.stdout[-2500:], "stderr": p.stderr[-2500:]}
                except subprocess.TimeoutExpired:
                    return {"ok": False, "rc": -1, "stdout": "", "stderr": "TimeoutExpired: command exceeded 60s; optimize inner loop (avoid nested list comprehensions)."}
            return {"ok": False, "error": f"Unknown tool: {name}"}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    for _ in range(12):
        res = call_llm(mcfg, messages, tools=DIM6_TOOLS, max_tokens=32768, timeout=220)
        total_pt += res["pt"]
        total_ct += res["ct"]
        total_cached += res["cached"]
        total_rt += res["rt"]
        if not res["ok"]:
            api_error = res["error"]
            break
        msg = res["message"]
        tcalls = msg.get("tool_calls") or []
        if tcalls:
            rounds += 1
            messages.append(build_asst_msg(mcfg, msg, tcalls))
            for tc in tcalls:
                fn = tc["function"]["name"]
                try:
                    fargs = json.loads(tc["function"].get("arguments") or "{}")
                except Exception:
                    fargs = {}
                out = exec_tool(fn, fargs)
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(out, ensure_ascii=False)})
        else:
            final_text = msg.get("content") or ""
            break

    S_gold = golden_lyapunov_S_ee(DIM6_A, DIM6_P, DIM6_SIGMA, DIM6_ALPHA, DIM6_BETA)
    checks: dict[str, bool] = {"api_ok": api_error is None}
    theory_err = None
    mc_err = None
    res_p = work / "result.json"
    if res_p.exists():
        try:
            rj = json.loads(res_p.read_text(encoding="utf-8"))
            St = rj.get("S_ee_theory")
            Sm = rj.get("S_ee_mc")
            if isinstance(St, list) and len(St) == 3:
                theory_err = frob_rel_err(St, S_gold)
                checks["theory_matches_golden_1e-6"] = theory_err < 1e-6
            else:
                checks["theory_matches_golden_1e-6"] = False
            if isinstance(Sm, list) and len(Sm) == 3:
                mc_err = frob_rel_err(Sm, S_gold)
                checks["mc_matches_golden_2pct"] = mc_err < 0.025  # tiny Monte Carlo variance cushion around 2%
            else:
                checks["mc_matches_golden_2pct"] = False
            checks["trials_10000"] = int(rj.get("n_trials") or 0) >= 10000
        except Exception:
            checks["theory_matches_golden_1e-6"] = False
            checks["mc_matches_golden_2pct"] = False
            checks["trials_10000"] = False
    else:
        checks["theory_matches_golden_1e-6"] = False
        checks["mc_matches_golden_2pct"] = False
        checks["trials_10000"] = False

    # Check proof completeness in final text
    fl = final_text.lower()
    checks["proof_stability_cond"] = ("2(1" in final_text.replace(" ", "") or "2*(1" in final_text.replace(" ", "")) and ("|\\beta|<1" in final_text.replace(" ", "") or "|\u03b2|<1" in final_text.replace(" ", "") or "-1 <" in final_text or "-1<" in final_text or "abs(beta)" in fl or "|beta|" in fl)
    checks["proof_lyapunov_and_closedform"] = ("lyapunov" in fl) and ("1 - \\beta" in final_text or "1-\\beta" in final_text or "1-beta" in fl or "1 - beta" in fl)

    wall_s = time.monotonic() - t_start
    passed = all(checks.values())
    cost = calc_cost(mcfg, total_pt, total_cached, total_ct)
    (OUT_DIR / "artifacts" / f"dim6_{mcfg['alias']}.json").write_text(
        json.dumps({"checks": checks, "theory_err": theory_err, "mc_err": mc_err, "self_corrections": self_corrections, "S_gold": S_gold, "final_text": final_text[:20000]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if (work / "verify_heavy_ball.py").exists():
        shutil.copy2(work / "verify_heavy_ball.py", OUT_DIR / "artifacts" / f"dim6_{mcfg['alias']}_verify.py")
    if res_p.exists():
        shutil.copy2(res_p, OUT_DIR / "artifacts" / f"dim6_{mcfg['alias']}_result.json")
    shutil.rmtree(work, ignore_errors=True)
    return {
        "dim": "dim6",
        "model": mcfg["alias"],
        "display": mcfg["display"],
        "pass": passed,
        "checks": checks,
        "theory_err": round(theory_err, 10) if theory_err is not None else None,
        "mc_err": round(mc_err, 4) if mc_err is not None else None,
        "self_corrections": self_corrections,
        "rounds": rounds,
        "wall_s": round(wall_s, 2),
        "pt": total_pt,
        "cached": total_cached,
        "ct": total_ct,
        "rt": total_rt,
        "cost_usd": round(cost, 6),
        "error": api_error,
    }


RUNNERS = {
    "dim1": run_dim1_for_model,
    "dim2": run_dim2_for_model,
    "dim3": run_dim3_for_model,
    "dim4": run_dim4_for_model,
    "dim5": run_dim5_for_model,
    "dim6": run_dim6_for_model,
}


def main() -> None:
    global OUT_DIR, BASE_URL, API_KEY_ENV
    import argparse
    ap = argparse.ArgumentParser(description="6-Dimension Multi-Model Agent & Systems Benchmark Harness")
    ap.add_argument("dims", nargs="*", default=["dim1", "dim2", "dim3", "dim4", "dim5", "dim6"], help="Dimensions to run (dim1..dim6)")
    ap.add_argument("--base-url", default="", help="OpenAI-compatible base URL (default: $OPENAI_BASE_URL or https://api.origintensor.com/v1)")
    ap.add_argument("--api-key", default="", help="API key (default: $OPENAI_API_KEY or $ORIGINTENSOR_API_KEY)")
    ap.add_argument("--models", default="", help="Comma-separated preset aliases (e.g. ds1214,gpt62_sol)")
    ap.add_argument("--model-id", default="", help="Run against a single custom OpenAI-compatible model ID (e.g. deepseek-v4.1-flash-1017)")
    ap.add_argument("--temp", type=float, default=None, help="Override temperature when using --model-id")
    ap.add_argument("--top-p", type=float, default=None, help="Override top_p when using --model-id")
    ap.add_argument("--out-dir", default="", help="Output directory for JSON checkpoints & generated artifacts")
    ap.add_argument("--self-test", action="store_true", help="Offline sanity check of local verifiers without API calls")
    args = ap.parse_args()

    if args.base_url:
        BASE_URL = args.base_url.rstrip("/")
    if args.api_key:
        API_KEY_ENV = args.api_key
    if args.out_dir:
        OUT_DIR = pathlib.Path(args.out_dir)

    if args.self_test:
        S_g = golden_lyapunov_S_ee(DIM6_A, DIM6_P, DIM6_SIGMA, DIM6_ALPHA, DIM6_BETA)
        assert len(S_g) == 3 and all(S_g[i][i] > 0 for i in range(3)), f"Bad S_g: {S_g}"
        t2 = pathlib.Path(tempfile.mkdtemp(prefix="st_d2_"))
        build_dim2_repo(t2)
        p2 = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=str(t2), capture_output=True, text=True, timeout=20)
        assert p2.returncode == 0, f"Dim2 base contract tests failed: {p2.stdout} {p2.stderr}"
        shutil.rmtree(t2, ignore_errors=True)
        t3 = pathlib.Path(tempfile.mkdtemp(prefix="st_d3_"))
        build_dim3_sandbox(t3)
        lay = _inspect_pptx_layout(t3)
        assert lay["slides"]["slide4.xml"]["overlaps"] == ["Title <-> Body"], f"Unexpected dim3 baseline overlap: {lay}"
        shutil.rmtree(t3, ignore_errors=True)
        print("SELF_TEST_OK | S_gold_diag=", [round(S_g[i][i], 6) for i in range(3)], "| base_contracts=PASS | dim3_overlap_seeded=OK")
        return

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "artifacts").mkdir(parents=True, exist_ok=True)

    dims = args.dims or ["dim1", "dim2", "dim3", "dim4", "dim5", "dim6"]
    if args.model_id:
        safe_alias = re.sub(r"[^a-zA-Z0-9_.-]+", "_", args.model_id)[:32]
        selected = [{
            "alias": safe_alias, "display": args.model_id, "id": args.model_id,
            "temp": args.temp, "top_p": args.top_p, "in_p": 0.15, "out_p": 0.60, "cache_p": 0.01, "echo_rc": True,
        }]
    elif args.models:
        wanted = {x.strip() for x in args.models.split(",") if x.strip()}
        selected = [m for m in MODELS if m["alias"] in wanted]
    else:
        selected = MODELS

    all_results: list[dict[str, Any]] = []
    t0_all = time.monotonic()

    for dim in dims:
        fn = RUNNERS[dim]
        print(f"\n================ RUNNING {dim.upper()} ACROSS {len(selected)} MODELS ================", flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(selected)) as ex:
            futs = {ex.submit(fn, m): m for m in selected}
            for fut in concurrent.futures.as_completed(futs):
                m = futs[fut]
                try:
                    r = fut.result()
                except Exception as exc:
                    r = {"dim": dim, "model": m["alias"], "display": m["display"], "pass": False, "error": f"HARNESS_EXC: {exc}", "wall_s": 0, "rounds": 0, "cost_usd": 0}
                all_results.append(r)
                st = "PASS" if r.get("pass") else "FAIL"
                chk_cnt = f"{sum(1 for v in (r.get('checks') or {}).values() if v)}/{len(r.get('checks') or {})}"
                print(
                    f"  [{st}] {dim} | {r['display']:34s} | checks={chk_cnt:5s} | rounds={r.get('rounds',0):2d} | "
                    f"wall={r.get('wall_s',0):6.1f}s | cost=${r.get('cost_usd',0):.5f} | err={str(r.get('error') or '')[:60]}",
                    flush=True,
                )
        cp_path = OUT_DIR / f"results_{dim}.json"
        existing = {}
        if cp_path.exists():
            try:
                for item in json.loads(cp_path.read_text(encoding="utf-8")):
                    existing[item["model"]] = item
            except Exception:
                pass
        for item in all_results:
            if item["dim"] == dim:
                existing[item["model"]] = item
        cp_path.write_text(json.dumps(list(existing.values()), ensure_ascii=False, indent=2), encoding="utf-8")

    merged = []
    for d in ("dim1", "dim2", "dim3", "dim4", "dim5", "dim6"):
        p = OUT_DIR / f"results_{d}.json"
        if p.exists():
            merged.extend(json.loads(p.read_text(encoding="utf-8")))
    (OUT_DIR / "all_results.json").write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    total_cost = sum(r.get("cost_usd", 0.0) for r in all_results)
    print(f"\nALL DONE in {time.monotonic()-t0_all:.1f}s | run_count={len(all_results)} | run_cost_usd=${total_cost:.4f}", flush=True)


if __name__ == "__main__":
    main()
