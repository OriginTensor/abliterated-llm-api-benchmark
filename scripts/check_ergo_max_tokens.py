#!/usr/bin/env python3
"""Reproduce Amazon Ergo 1.0 hidden-reasoning truncation.

The script sends the same coding prompt twice:
  * max_tokens=4096  -> expected empty content with finish_reason="length"
  * max_tokens=16384 -> expected non-empty content with finish_reason="stop"

Both OpenAI-compatible /v1/chat/completions and native Anthropic /v1/messages
are supported. Only the Python standard library is required.

Warning: this makes two paid API calls.

Example:
  export ORIGINTENSOR_API_KEY="YOUR_API_KEY"
  python scripts/check_ergo_max_tokens.py --protocol openai

Exit codes:
  0  expected truncation/restoration behavior reproduced
  1  behavior was not reproduced
  2  invalid arguments or missing API key
  3  one or more requests failed
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, Optional


DEFAULT_BASE_URL = "https://api.origintensor.com/v1"
DEFAULT_MODEL = "amazon-ergo-1.0"
DEFAULT_PROMPT = (
    "写出线程安全的 Python TTL-LRU 缓存类（要求 O(1) get/put、"
    "monotonic 惰性过期与容量淘汰，并解释数据结构选择）。"
)


@dataclass
class CaseResult:
    max_tokens: int
    finish_reason: str
    content_chars: int
    output_tokens: int
    reasoning_tokens: Optional[int]
    elapsed_s: float
    preview: str
    error: str = ""


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
        return "".join(parts)
    return ""


def _post_json(url: str, headers: Dict[str, str], payload: Dict[str, Any], timeout: int) -> Dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    started_at = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read().decode("utf-8", errors="replace")
        except Exception:
            raw = ""
        raise RuntimeError(f"HTTP {exc.code}: {raw[:500] or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach {url}: {exc.reason}") from exc

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"API returned non-JSON content: {raw[:300]}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("API returned an unexpected JSON shape")
    if data.get("error"):
        raise RuntimeError(f"API returned an error: {str(data['error'])[:500]}")
    data["_elapsed_s"] = time.perf_counter() - started_at
    return data


def call_openai(
    base_url: str,
    api_key: str,
    model: str,
    max_tokens: int,
    reasoning_effort: str,
    prompt: str,
    timeout: int,
) -> CaseResult:
    base = base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]
    url = base + "/chat/completions"
    payload: Dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a concise senior systems engineer. Reply in Chinese."},
            {"role": "user", "content": prompt},
        ],
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "stream": False,
    }
    if reasoning_effort:
        payload["reasoning_effort"] = reasoning_effort

    data = _post_json(
        url,
        {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        payload,
        timeout,
    )
    choices = data.get("choices") or []
    choice = choices[0] if choices and isinstance(choices[0], dict) else {}
    message = choice.get("message") or {}
    content = _content_text(message.get("content")) if isinstance(message, dict) else ""
    usage = data.get("usage") or {}
    details = usage.get("completion_tokens_details") or {}
    reasoning_tokens = details.get("reasoning_tokens") if isinstance(details, dict) else None

    return CaseResult(
        max_tokens=max_tokens,
        finish_reason=str(choice.get("finish_reason") or ""),
        content_chars=len(content.strip()),
        output_tokens=int(usage.get("completion_tokens") or 0),
        reasoning_tokens=int(reasoning_tokens) if reasoning_tokens is not None else None,
        elapsed_s=float(data.get("_elapsed_s") or 0.0),
        preview=content.strip().replace("\n", " ")[:100],
    )


def call_anthropic(
    base_url: str,
    api_key: str,
    model: str,
    max_tokens: int,
    prompt: str,
    timeout: int,
) -> CaseResult:
    base = base_url.rstrip("/")
    if base.endswith("/v1/messages"):
        base = base[: -len("/v1/messages")]
    elif base.endswith("/v1"):
        base = base[: -len("/v1")]
    url = base + "/v1/messages"
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "messages": [{"role": "user", "content": prompt}],
    }
    data = _post_json(
        url,
        {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        },
        payload,
        timeout,
    )
    content = _content_text(data.get("content"))
    usage = data.get("usage") or {}
    return CaseResult(
        max_tokens=max_tokens,
        finish_reason=str(data.get("stop_reason") or ""),
        content_chars=len(content.strip()),
        output_tokens=int(usage.get("output_tokens") or 0),
        reasoning_tokens=None,
        elapsed_s=float(data.get("_elapsed_s") or 0.0),
        preview=content.strip().replace("\n", " ")[:100],
    )


def run_case(args: argparse.Namespace, max_tokens: int) -> CaseResult:
    try:
        if args.protocol == "anthropic":
            return call_anthropic(
                base_url=args.base_url,
                api_key=args.api_key,
                model=args.model,
                max_tokens=max_tokens,
                prompt=args.prompt,
                timeout=args.timeout,
            )
        return call_openai(
            base_url=args.base_url,
            api_key=args.api_key,
            model=args.model,
            max_tokens=max_tokens,
            reasoning_effort=args.reasoning_effort,
            prompt=args.prompt,
            timeout=args.timeout,
        )
    except RuntimeError as exc:
        return CaseResult(
            max_tokens=max_tokens,
            finish_reason="ERROR",
            content_chars=0,
            output_tokens=0,
            reasoning_tokens=None,
            elapsed_s=0.0,
            preview="",
            error=str(exc),
        )


def print_report(results: list[CaseResult], protocol: str, model: str) -> None:
    print(f"Model: {model} | protocol: {protocol} | paid requests: 2")
    print()
    header = (
        f"{'max_tokens':>11} {'Finish':>12} {'Content':>8} {'Output':>9} "
        f"{'Reasoning':>10} {'Elapsed(s)':>11} {'Preview':<40}"
    )
    print(header)
    print("-" * len(header))
    for row in results:
        reasoning = str(row.reasoning_tokens) if row.reasoning_tokens is not None else "-"
        preview = row.error[:80] if row.error else (row.preview or "<empty>")
        print(
            f"{row.max_tokens:>11,} {row.finish_reason:>12} {row.content_chars:>8,} "
            f"{row.output_tokens:>9,} {reasoning:>10} {row.elapsed_s:>11.2f} {preview:<40}"
        )


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare Amazon Ergo 1.0 output at max_tokens=4096 and 16384.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        epilog="Exit codes: 0 reproduced; 1 not reproduced; 2 invalid args; 3 request failed.",
    )
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="OpenAI or Anthropic compatible base URL")
    parser.add_argument(
        "--api-key",
        default=os.environ.get("ORIGINTENSOR_API_KEY") or os.environ.get("OPENAI_API_KEY") or "",
        help="API key (or set ORIGINTENSOR_API_KEY / OPENAI_API_KEY)",
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Target model ID")
    parser.add_argument("--protocol", choices=("openai", "anthropic"), default="openai", help="API protocol")
    parser.add_argument("--low-max-tokens", type=int, default=4096, help="Small output budget for the truncation case")
    parser.add_argument("--high-max-tokens", type=int, default=16384, help="Larger output budget for the restored case")
    parser.add_argument("--reasoning-effort", default="low", help="OpenAI reasoning effort; empty string omits it")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT, help="Coding prompt used in both requests")
    parser.add_argument("--timeout", type=int, default=180, help="Per-request timeout in seconds")
    args = parser.parse_args(argv)

    if not args.api_key:
        print("Error: set ORIGINTENSOR_API_KEY / OPENAI_API_KEY or pass --api-key.", file=sys.stderr)
        return 2
    if args.low_max_tokens <= 0 or args.high_max_tokens <= args.low_max_tokens or args.timeout <= 0:
        print("Error: require 0 < low-max-tokens < high-max-tokens and a positive timeout.", file=sys.stderr)
        return 2

    results = [
        run_case(args, args.low_max_tokens),
        run_case(args, args.high_max_tokens),
    ]
    print_report(results, protocol=args.protocol, model=args.model)

    if any(row.error for row in results):
        for row in results:
            if row.error:
                print(f"\nRequest failed at max_tokens={row.max_tokens}: {row.error}", file=sys.stderr)
        return 3

    low, high = results
    truncated = low.finish_reason in {"length", "max_tokens"} and low.content_chars == 0
    restored = high.finish_reason in {"stop", "end_turn"} and high.content_chars > 0
    print()
    if truncated and restored:
        print("Reproduced: the small budget was consumed by hidden reasoning; 16384 restored visible output.")
        print("Production rule: keep max_tokens at 16384 for Ergo coding agents, and use a real test loop.")
        return 0

    print("Not reproduced: the endpoint/model did not show the expected empty-content truncation pattern.")
    print("Check the model ID, reasoning effort, protocol, and whether the provider changed hidden-reasoning behavior.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
