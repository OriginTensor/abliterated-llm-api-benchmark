#!/usr/bin/env python3
"""Reproducible zero-dependency benchmark verifier for Qwen4 35B-A3B on OriginTensor.

Tests:
  1. Streaming TTFT & decode TPS (default non-thinking vs reasoning_effort="high")
  2. OpenAI parallel tool calling & response_format={"type": "json_object"}
  3. 3-round Prompt Cache burst (7.4K prefix) reporting cached_tokens & hit ratio

Usage:
  export ORIGINTENSOR_API_KEY="sk-..."
  python3 scripts/bench_qwen4_35b_a3b.py --model qwen4-35b-a3b
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

DEFAULT_BASE_URL = "https://api.origintensor.com/v1"


def stream_chat(base_url, api_key, payload, timeout=90):
    body = dict(payload)
    body["stream"] = True
    body["stream_options"] = {"include_usage": True}
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "OriginTensor-Qwen4-Bench/1.0",
        },
    )
    t0 = time.perf_counter()
    ttft = None
    content = []
    reasoning = []
    tool_calls = {}
    usage = None
    finish = None
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            chunk = line[5:].strip()
            if chunk == "[DONE]":
                break
            ev = json.loads(chunk)
            if ev.get("usage"):
                usage = ev["usage"]
            choices = ev.get("choices") or []
            if choices:
                ch = choices[0]
                if ch.get("finish_reason"):
                    finish = ch["finish_reason"]
                delta = ch.get("delta") or {}
                rc = delta.get("reasoning_content") or delta.get("reasoning") or ""
                ct = delta.get("content") or ""
                tcs = delta.get("tool_calls") or []
                if (rc or ct or tcs) and ttft is None:
                    ttft = time.perf_counter() - t0
                if rc:
                    reasoning.append(rc)
                if ct:
                    content.append(ct)
                for tc in tcs:
                    idx = tc.get("index", 0)
                    slot = tool_calls.setdefault(idx, {"name": "", "arguments": ""})
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        slot["name"] += fn["name"]
                    if fn.get("arguments"):
                        slot["arguments"] += fn["arguments"]
    total_s = time.perf_counter() - t0
    comp = (usage or {}).get("completion_tokens", 0)
    tps = round(comp / max(0.001, total_s - (ttft or 0)), 1) if comp and ttft is not None else None
    return {
        "ttft_s": round(ttft, 3) if ttft is not None else None,
        "total_s": round(total_s, 3),
        "tps": tps,
        "finish": finish,
        "usage": usage or {},
        "content": "".join(content),
        "reasoning_chars": len("".join(reasoning)),
        "tool_calls": [tool_calls[k] for k in sorted(tool_calls)],
    }


def main():
    ap = argparse.ArgumentParser(description="Verify Qwen4 35B-A3B speed, tools, JSON, and cache.")
    ap.add_argument("--base-url", default=os.environ.get("ORIGINTENSOR_BASE_URL", DEFAULT_BASE_URL))
    ap.add_argument("--api-key", default=os.environ.get("ORIGINTENSOR_API_KEY", ""))
    ap.add_argument("--model", default="qwen4-35b-a3b")
    ap.add_argument("--cache-rounds", type=int, default=3)
    args = ap.parse_args()

    if not args.api_key:
        print("Error: set ORIGINTENSOR_API_KEY or pass --api-key", file=sys.stderr)
        sys.exit(2)

    print(f"=== Benchmarking {args.model} @ {args.base_url} ===\n")

    # 1. Streaming speed (default vs reasoning_effort=high)
    for label, extra in [("default (non-thinking)", {}), ("reasoning_effort=high", {"reasoning_effort": "high"})]:
        r = stream_chat(args.base_url, args.api_key, {
            "model": args.model,
            "messages": [{"role": "user", "content": "Briefly explain why hybrid attention lowers KV cache memory at 256K context in 4 bullet points."}],
            "max_tokens": 1024,
            "temperature": 0,
            **extra,
        })
        print(f"[Speed / {label}] TTFT={r['ttft_s']}s total={r['total_s']}s TPS={r['tps']} out_tok={r['usage'].get('completion_tokens')} reasoning_chars={r['reasoning_chars']}")

    # 2. OpenAI parallel tools & json_object
    tools = [
        {
            "type": "function",
            "function": {
                "name": "get_sku_inventory",
                "description": "Query warehouse SKU stock",
                "parameters": {
                    "type": "object",
                    "properties": {"sku_id": {"type": "string"}, "warehouse": {"type": "string"}},
                    "required": ["sku_id", "warehouse"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_shipping_eta",
                "description": "Query shipping ETA in days",
                "parameters": {
                    "type": "object",
                    "properties": {"origin": {"type": "string"}, "destination": {"type": "string"}},
                    "required": ["origin", "destination"],
                },
            },
        },
    ]
    rt = stream_chat(args.base_url, args.api_key, {
        "model": args.model,
        "messages": [{"role": "user", "content": "Call both tools at once: check SKU-9981 in shanghai and shipping ETA from shanghai to chengdu."}],
        "tools": tools,
        "max_tokens": 256,
        "temperature": 0,
    })
    print(f"[Parallel Tools] finish={rt['finish']} count={len(rt['tool_calls'])} calls={[c['name'] for c in rt['tool_calls']]}")

    rj = stream_chat(args.base_url, args.api_key, {
        "model": args.model,
        "messages": [{"role": "user", "content": "Return JSON with keys model(string) and active_b(number) for Qwen4 35B-A3B."}],
        "response_format": {"type": "json_object"},
        "max_tokens": 128,
        "temperature": 0,
    })
    try:
        parsed = json.loads(rj["content"])
        j_ok = isinstance(parsed, dict)
    except Exception:
        j_ok = False
    print(f"[JSON Object] valid_raw_json={j_ok} preview={rj['content'].strip()[:80]!r}")

    # 3. Prompt Cache burst
    prefix = "Reference manual:\n" + "\n".join(
        f"## Module {i:02d}: read_ms={3000 + i*100}, checksum=0x{(i*2654435761)&0xffffffff:08x}, policy=stateless"
        for i in range(1, 140)
    )
    print(f"\n[Prompt Cache Burst x{args.cache_rounds}]")
    for idx in range(1, args.cache_rounds + 1):
        rc = stream_chat(args.base_url, args.api_key, {
            "model": args.model,
            "messages": [
                {"role": "system", "content": prefix},
                {"role": "user", "content": f"Report read_ms and checksum for Module {idx*10:02d} only."},
            ],
            "max_tokens": 48,
            "temperature": 0,
        })
        u = rc["usage"]
        pt = u.get("prompt_tokens", 0)
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or u.get("cache_read_input_tokens", 0)
        pct = round(cached * 100.0 / pt, 1) if pt else 0.0
        print(f"  Round {idx}: TTFT={rc['ttft_s']}s prompt={pt} cached={cached} ({pct}%)")


if __name__ == "__main__":
    main()
