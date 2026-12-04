#!/usr/bin/env python3
"""
Amazon Ergo 1.0 Reproducible Benchmark Script (Zero External Dependencies)

Verifies three core dimensions on OriginTensor (or any OpenAI + Anthropic dual-protocol gateway):
  1. OpenAI /v1/chat/completions streaming TTFT & TPS (with max_tokens=16384 to avoid hidden-reasoning truncation)
  2. Anthropic native /v1/messages direct compatibility (zero protocol converter required)
  3. Multi-turn long-context Prompt Cache hit rate (cached_tokens & cost reduction across consecutive rounds)

Usage:
  export ORIGINTENSOR_API_KEY="sk-your-key"
  python3 tools/amazon_ergo_bench.py --model amazon-ergo-1.0 --rounds 2 --cache-kb 120

Full 7-dimension benchmark report:
  https://origintensor.com/guides/amazon-ergo-1-0-benchmark-review
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Tuple


def post_json(url: str, headers: Dict[str, str], payload: Dict[str, Any], timeout: int = 180) -> Tuple[int, Dict[str, Any], float]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw), time.perf_counter() - t0
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(raw), time.perf_counter() - t0
        except Exception:
            return e.code, {"error": raw[:400]}, time.perf_counter() - t0


def stream_openai_chat(base_url: str, api_key: str, model: str, max_tokens: int, reasoning_effort: str) -> Dict[str, Any]:
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload: Dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a concise senior systems engineer. Reply in Chinese."},
            {"role": "user", "content": "用 200 字以内说明 KV Cache 前缀缓存为什么能显著降低长上下文 Agent 成本。"},
        ],
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if reasoning_effort:
        payload["reasoning_effort"] = reasoning_effort

    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    t0 = time.perf_counter()
    ttft = None
    content_chunks = []
    usage = None

    with urllib.request.urlopen(req, timeout=180) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data_str = line[5:].strip()
            if data_str == "[DONE]":
                break
            try:
                evt = json.loads(data_str)
            except Exception:
                continue
            if evt.get("usage"):
                usage = evt["usage"]
            choices = evt.get("choices") or []
            if choices:
                delta = choices[0].get("delta") or {}
                txt = delta.get("content") or ""
                if txt:
                    if ttft is None:
                        ttft = time.perf_counter() - t0
                    content_chunks.append(txt)

    total_s = time.perf_counter() - t0
    comp_tokens = (usage or {}).get("completion_tokens", 0)
    decode_s = max(total_s - (ttft or 0.0), 0.001)
    tps = round(comp_tokens / decode_s, 1) if comp_tokens else None
    return {
        "model": model,
        "reasoning_effort": reasoning_effort,
        "max_tokens": max_tokens,
        "ttft_s": round(ttft, 2) if ttft is not None else None,
        "total_s": round(total_s, 2),
        "tps_approx": tps,
        "usage": usage,
        "output_preview": "".join(content_chunks)[:120],
    }


def test_anthropic_messages(anthropic_base: str, api_key: str, model: str, max_tokens: int) -> Dict[str, Any]:
    url = anthropic_base.rstrip("/") + "/v1/messages"
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "user", "content": "Reply with one concise sentence confirming Anthropic /v1/messages protocol works."}
        ],
    }
    status, data, elapsed = post_json(url, headers, payload)
    text = ""
    if isinstance(data.get("content"), list):
        text = "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
    return {
        "http_status": status,
        "elapsed_s": round(elapsed, 2),
        "usage": data.get("usage"),
        "preview": text[:120],
    }


def test_prompt_cache(base_url: str, api_key: str, model: str, rounds: int, cache_kb: int, max_tokens: int) -> list[Dict[str, Any]]:
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    # Deterministic long system context (~4 chars/token -> 120 KB ~ 30K tokens)
    block = (
        "Module Specification: Distributed KV-Cache Prefix Router v4.2 — "
        "Maintain deterministic hash-ring affinity per tenant prefix, enforce zero-disk-write "
        "streaming pass-through, and report prompt_tokens_details.cached_tokens verbatim.\n"
    )
    repeats = max(50, int((cache_kb * 1024) / len(block.encode("utf-8"))))
    long_prefix = "".join(f"[SEC-{i:04d}] {block}" for i in range(repeats))
    needle = "CANARY_CODE_98472: target_latency_budget_ms=1450"
    long_prefix = long_prefix[: len(long_prefix) // 2] + f"\n{needle}\n" + long_prefix[len(long_prefix) // 2 :]

    questions = [
        "Find CANARY_CODE_98472 in the specification and output only the exact value of target_latency_budget_ms.",
        "Confirm again what target_latency_budget_ms is specified next to CANARY_CODE_98472, in one short line.",
        "Summarize in one sentence why deterministic hash-ring affinity matters in the specification above.",
    ]

    results = []
    for i in range(rounds):
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": long_prefix},
                {"role": "user", "content": questions[i % len(questions)]},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.0,
        }
        status, data, elapsed = post_json(url, headers, payload)
        usage = data.get("usage") or {}
        prompt_toks = usage.get("prompt_tokens", 0)
        cached_toks = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
        hit_pct = round(100.0 * cached_toks / prompt_toks, 2) if prompt_toks else 0.0
        answer = ""
        choices = data.get("choices") or []
        if choices:
            answer = ((choices[0].get("message") or {}).get("content") or "").strip()
        results.append({
            "round": i + 1,
            "http_status": status,
            "elapsed_s": round(elapsed, 2),
            "prompt_tokens": prompt_toks,
            "cached_tokens": cached_toks,
            "cache_hit_pct": hit_pct,
            "completion_tokens": usage.get("completion_tokens", 0),
            "answer_preview": answer[:100],
        })
        if i + 1 < rounds:
            time.sleep(2)
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Reproducible Amazon Ergo 1.0 API benchmark (TTFT, /v1/messages, Prompt Cache)")
    parser.add_argument("--base-url", default="https://api.origintensor.com/v1", help="OpenAI-compatible base URL")
    parser.add_argument("--anthropic-base", default="https://api.origintensor.com", help="Anthropic-compatible base URL")
    parser.add_argument("--api-key", default=os.environ.get("ORIGINTENSOR_API_KEY", ""), help="API key (or set ORIGINTENSOR_API_KEY)")
    parser.add_argument("--model", default="amazon-ergo-1.0", help="Target model ID")
    parser.add_argument("--max-tokens", type=int, default=16384, help="Max tokens (recommend >= 8192 for hidden-reasoning models)")
    parser.add_argument("--reasoning-effort", default="low", help="Reasoning effort: low / medium / high")
    parser.add_argument("--rounds", type=int, default=2, help="Consecutive rounds for Prompt Cache test")
    parser.add_argument("--cache-kb", type=int, default=120, help="Approximate fixed prefix size in KB (~120 KB ~ 30K+ tokens)")
    parser.add_argument("--output", default="", help="Optional path to save JSON result")
    args = parser.parse_args()

    if not args.api_key:
        print("Error: please set ORIGINTENSOR_API_KEY or pass --api-key", file=sys.stderr)
        return 2

    report: Dict[str, Any] = {
        "model": args.model,
        "base_url": args.base_url,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    print(f"[1/3] Streaming TTFT & TPS ({args.model}, effort={args.reasoning_effort}, max_tokens={args.max_tokens})...")
    report["stream_speed"] = stream_openai_chat(args.base_url, args.api_key, args.model, args.max_tokens, args.reasoning_effort)
    print("     ->", json.dumps(report["stream_speed"], ensure_ascii=False))

    print(f"[2/3] Anthropic native /v1/messages compatibility ({args.model})...")
    report["anthropic_messages"] = test_anthropic_messages(args.anthropic_base, args.api_key, args.model, args.max_tokens)
    print("     ->", json.dumps(report["anthropic_messages"], ensure_ascii=False))

    print(f"[3/3] Multi-turn Prompt Cache test ({args.rounds} rounds, ~{args.cache_kb} KB fixed prefix)...")
    report["prompt_cache"] = test_prompt_cache(args.base_url, args.api_key, args.model, args.rounds, args.cache_kb, args.max_tokens)
    for row in report["prompt_cache"]:
        print("     ->", json.dumps(row, ensure_ascii=False))

    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"Saved report to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
