#!/usr/bin/env python3
"""Reusable zero-dependency benchmark core for OriginTensor model field tests.

Official Reports:
- https://origintensor.com/benchmarks
- https://origintensor.com/guides/inkling-2-small-benchmark
"""

import json
import math
import os
import pathlib
import re
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

DEFAULT_BASE = os.environ.get("ORIGINTENSOR_BASE_URL", "https://api.origintensor.com").rstrip("/")


def load_key_from_env_or_ops() -> str:
    key = os.environ.get("ORIGINTENSOR_API_KEY") or os.environ.get("OT_API_KEY") or ""
    if not key:
        raise RuntimeError("Set ORIGINTENSOR_API_KEY before running.")
    return key


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    xs = sorted(values)
    k = (len(xs) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(xs[int(k)], 3)
    return round(xs[f] + (xs[c] - xs[f]) * (k - f), 3)


def summarize_trials(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "median": None, "p90": None, "min": None, "max": None, "values": []}
    return {
        "n": len(values),
        "median": round(statistics.median(values), 3),
        "p90": percentile(values, 90),
        "min": round(min(values), 3),
        "max": round(max(values), 3),
        "values": [round(x, 3) for x in values],
    }


def post_json(url: str, headers: dict, payload: dict, timeout: int = 180) -> tuple[int, dict, float]:
    t0 = time.monotonic()
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            doc = json.loads(resp.read().decode("utf-8"))
            return resp.status, doc, round(time.monotonic() - t0, 3)
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode("utf-8", "replace")[:400]}, round(time.monotonic() - t0, 3)
    except Exception as e:
        return -1, {"error": str(e)[:240]}, round(time.monotonic() - t0, 3)


class BenchmarkClient:
    def __init__(self, api_key: str | None = None, base_url: str = DEFAULT_BASE):
        self.api_key = api_key or load_key_from_env_or_ops()
        self.base_url = base_url.rstrip("/")

    def chat(self, payload: dict, timeout: int = 180) -> dict:
        st, doc, dt = post_json(
            f"{self.base_url}/v1/chat/completions",
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": "OpenAI/Python 1.65.0",
            },
            payload,
            timeout=timeout,
        )
        if st != 200:
            return {"status": st, "elapsed_s": dt, "error": doc.get("error")}
        ch0 = (doc.get("choices") or [{}])[0]
        msg = ch0.get("message") or {}
        u = doc.get("usage") or {}
        content = (msg.get("content") or "").strip()
        reasoning = (msg.get("reasoning_content") or msg.get("reasoning") or "").strip()
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens", u.get("cache_read_input_tokens", 0)) or 0
        rt = (u.get("completion_tokens_details") or {}).get("reasoning_tokens", u.get("reasoning_tokens", 0)) or 0
        return {
            "status": 200,
            "elapsed_s": dt,
            "returned_model": doc.get("model"),
            "finish": ch0.get("finish_reason"),
            "msg_keys": sorted(msg.keys()),
            "tool_calls": msg.get("tool_calls") or [],
            "pt": u.get("prompt_tokens", 0),
            "cached": cached,
            "ct": u.get("completion_tokens", 0),
            "rt": rt,
            "content": content,
            "reasoning": reasoning,
            "raw_message": msg,
        }

    def chat_stream(self, payload: dict, timeout: int = 120) -> dict:
        body = dict(payload, stream=True, stream_options={"include_usage": True})
        req = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": "OpenAI/Python 1.65.0",
            },
            method="POST",
        )
        t0 = time.monotonic()
        ttft_any, ttft_content, first_t, last_t = None, None, None, None
        delta_keys, content_parts, reason_parts = set(), [], []
        first_reasoning_frame, first_content_frame, final_usage_frame = None, None, None
        finish_reason, usage = None, {}
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                for raw in resp:
                    line = raw.decode("utf-8", "ignore").strip()
                    if not line.startswith("data:"):
                        continue
                    chunk_s = line[5:].strip()
                    if chunk_s == "[DONE]":
                        break
                    try:
                        obj = json.loads(chunk_s)
                    except Exception:
                        continue
                    if obj.get("usage"):
                        usage = obj["usage"]
                        final_usage_frame = obj
                    chs = obj.get("choices") or []
                    if not chs:
                        continue
                    finish_reason = chs[0].get("finish_reason") or finish_reason
                    d = chs[0].get("delta") or {}
                    for k, v in d.items():
                        if v:
                            delta_keys.add(k)
                    r_piece = d.get("reasoning_content") or d.get("reasoning") or ""
                    c_piece = d.get("content") or ""
                    now = time.monotonic()
                    if r_piece or c_piece:
                        if ttft_any is None:
                            ttft_any = now - t0
                            first_t = now
                        last_t = now
                    if r_piece:
                        if first_reasoning_frame is None:
                            first_reasoning_frame = obj
                        reason_parts.append(r_piece)
                    if c_piece:
                        if ttft_content is None:
                            ttft_content = now - t0
                            first_content_frame = obj
                        content_parts.append(c_piece)
            total = time.monotonic() - t0
            ct = usage.get("completion_tokens", 0)
            gen_s = (last_t - first_t) if (last_t and first_t and last_t > first_t) else max(total - (ttft_any or 0), 0.001)
            tps = round(ct / gen_s, 1) if (ct > 0 and gen_s > 0.05) else 0.0
            return {
                "status": 200,
                "ttft_any_s": round(ttft_any, 3) if ttft_any is not None else None,
                "ttft_content_s": round(ttft_content, 3) if ttft_content is not None else None,
                "total_s": round(total, 3),
                "tps": tps,
                "finish": finish_reason,
                "pt": usage.get("prompt_tokens", 0),
                "cached": (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0,
                "ct": ct,
                "rt": (usage.get("completion_tokens_details") or {}).get("reasoning_tokens", 0) or 0,
                "delta_keys": sorted(delta_keys),
                "content": "".join(content_parts).strip(),
                "reasoning_len": len("".join(reason_parts)),
                "first_reasoning_frame": first_reasoning_frame,
                "first_content_frame": first_content_frame,
                "final_usage_frame": final_usage_frame,
            }
        except Exception as e:
            return {"status": -1, "error": str(e)[:240]}

    def anthropic_messages(self, payload: dict, timeout: int = 120) -> dict:
        st, doc, dt = post_json(
            f"{self.base_url}/v1/messages",
            {
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
                "User-Agent": "Anthropic/Python 0.49.0",
            },
            payload,
            timeout=timeout,
        )
        if st != 200:
            return {"status": st, "elapsed_s": dt, "error": doc.get("error")}
        blocks = doc.get("content") or []
        return {
            "status": 200,
            "elapsed_s": dt,
            "stop_reason": doc.get("stop_reason"),
            "block_types": [b.get("type") for b in blocks if isinstance(b, dict)],
            "text": " ".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip(),
            "tool_uses": [b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_use"],
            "usage": doc.get("usage") or {},
        }


def run_unittest_sandbox(files: dict[str, str], test_filename: str, test_code: str, timeout: int = 20) -> dict:
    """Write model-produced source files + hidden unittest suite to an isolated temp dir and execute live."""
    with tempfile.TemporaryDirectory(prefix="ot_bench_sbx_") as td:
        root = pathlib.Path(td)
        for rel, content in files.items():
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8", newline="\n")
        (root / test_filename).write_text(test_code, encoding="utf-8", newline="\n")
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "unittest", "-v", test_filename[:-3]],
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=timeout,
                env={"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"},
            )
            combined = (proc.stdout + "\n" + proc.stderr).strip()
            ran_m = re.search(r"Ran (\d+) tests?", combined)
            total = int(ran_m.group(1)) if ran_m else 0
            fails = len(re.findall(r"^FAIL:", combined, re.M))
            errs = len(re.findall(r"^ERROR:", combined, re.M))
            passed = max(0, total - fails - errs) if proc.returncode != 0 else total
            if total == 0 and proc.returncode != 0:
                # ImportError / SyntaxError before test discovery
                passed = 0
            return {
                "exit_code": proc.returncode,
                "passed": passed,
                "total": total,
                "failures": fails,
                "errors": errs,
                "all_pass": (proc.returncode == 0 and total > 0),
                "output_tail": combined[-2200:],
            }
        except subprocess.TimeoutExpired:
            return {"exit_code": -9, "passed": 0, "total": 0, "failures": 0, "errors": 1, "all_pass": False, "output_tail": f"TIMEOUT after {timeout}s"}


def fetch_live_pricing(url: str = "https://origintensor.com/api/pricing") -> dict[str, dict]:
    req = urllib.request.Request(url, headers={"User-Agent": "OT-BenchCore/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        doc = json.loads(r.read().decode("utf-8"))
    return {x["model_name"]: x for x in doc.get("data", []) if "model_name" in x}


def calc_cost(pt: int, cached: int, ct: int, price_usd: dict, cny_rate: float = 6.81) -> dict:
    uncached = max(0, pt - cached)
    usd = (uncached * price_usd["in"] + cached * price_usd["cache"] + ct * price_usd["out"]) / 1_000_000.0
    return {"usd": round(usd, 6), "cny": round(usd * cny_rate, 5)}


