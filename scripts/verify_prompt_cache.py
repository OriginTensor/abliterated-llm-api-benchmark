#!/usr/bin/env python3
"""Verify Prompt Cache pass-through on any OpenAI-compatible endpoint.

The script sends the same long, deterministic prefix twice, then reports:
  * prompt_tokens_details.cached_tokens and cache hit rate;
  * time to first visible content token (TTFT);
  * estimated cost with and without cached input.

Only the Python standard library is required.

Example:
  export ORIGINTENSOR_API_KEY="YOUR_API_KEY"
  python scripts/verify_prompt_cache.py \
    --model deepseek-v4.1-flash-abliterated-fast

Exit codes:
  0  cache hit observed in round 2
  1  request or response error
  2  invalid arguments or missing API key
  3  cache could not be confirmed (usage missing or cached_tokens == 0)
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
from typing import Any, Dict, Iterable, Optional


DEFAULT_BASE_URL = "https://api.origintensor.com/v1"
DEFAULT_MODEL = "deepseek-v4.1-flash-abliterated-fast"


@dataclass
class RoundResult:
    round: int
    prompt_tokens: int
    cached_tokens: int
    completion_tokens: int
    cache_hit_pct: float
    ttft_s: Optional[float]
    total_s: float
    finish_reason: str
    output_chars: int
    input_cost: float
    cached_cost: float
    output_cost: float
    total_cost: float
    no_cache_cost: float
    usage_reported: bool


def build_prefix(char_count: int) -> str:
    """Build a deterministic prefix long enough to cross common cache minimums."""
    block = (
        "[CACHE-SPEC] Distributed prefix-cache routing must preserve the exact byte sequence. "
        "Tenant affinity is stable, cache writes are free, cache reads are billed at the published "
        "discount, and cached_tokens must be returned verbatim in usage metadata. "
        "The fixed specification below is intentionally repeated to create a long stable prefix.\n"
    )
    repeats = char_count // len(block) + 1
    return (block * repeats)[:char_count]


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") in {"text", "output_text"}:
                parts.append(str(item.get("text") or ""))
        return "".join(parts)
    return ""


def _usage_dict(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    usage = data.get("usage")
    return usage if isinstance(usage, dict) else None


def _parse_sse(lines: Iterable[bytes], started_at: float) -> Dict[str, Any]:
    content_parts = []
    ttft_s = None
    usage = None
    finish_reason = ""

    for raw_line in lines:
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line or not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            break
        try:
            event = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("error"):
            raise RuntimeError(f"API returned an error event: {str(event['error'])[:500]}")
        event_usage = _usage_dict(event)
        if event_usage is not None:
            usage = event_usage
        choices = event.get("choices") or []
        if not choices:
            continue
        choice = choices[0] if isinstance(choices[0], dict) else {}
        delta = choice.get("delta") or {}
        text = _content_text(delta.get("content")) if isinstance(delta, dict) else ""
        if text.strip() and ttft_s is None:
            ttft_s = time.perf_counter() - started_at
        if text:
            content_parts.append(text)
        if choice.get("finish_reason"):
            finish_reason = str(choice["finish_reason"])

    return {
        "content": "".join(content_parts),
        "ttft_s": ttft_s,
        "total_s": time.perf_counter() - started_at,
        "usage": usage,
        "finish_reason": finish_reason,
    }


def _parse_json_response(data: Dict[str, Any], started_at: float) -> Dict[str, Any]:
    choices = data.get("choices") or []
    choice = choices[0] if choices and isinstance(choices[0], dict) else {}
    message = choice.get("message") or {}
    return {
        "content": _content_text(message.get("content")) if isinstance(message, dict) else "",
        "ttft_s": None,
        "total_s": time.perf_counter() - started_at,
        "usage": _usage_dict(data),
        "finish_reason": str(choice.get("finish_reason") or ""),
    }


def _http_error_message(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read().decode("utf-8", errors="replace")
    except Exception:
        raw = ""
    return f"HTTP {exc.code}: {raw[:500] or exc.reason}"


def stream_chat(
    base_url: str,
    api_key: str,
    model: str,
    prefix: str,
    question: str,
    max_tokens: int,
    timeout: int,
) -> Dict[str, Any]:
    url = base_url.rstrip("/")
    if url.endswith("/chat/completions"):
        url = url[: -len("/chat/completions")]
    url += "/chat/completions"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": prefix},
            {"role": "user", "content": question},
        ],
        "max_tokens": max_tokens,
        "temperature": 0.0,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    started_at = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "").lower()
            if "text/event-stream" in content_type:
                return _parse_sse(response, started_at)
            raw = response.read().decode("utf-8", errors="replace")
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"API returned non-JSON content: {raw[:300]}") from exc
            if not isinstance(data, dict):
                raise RuntimeError("API returned an unexpected JSON shape")
            if data.get("error"):
                raise RuntimeError(f"API returned an error: {str(data['error'])[:500]}")
            return _parse_json_response(data, started_at)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(_http_error_message(exc)) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Could not reach {url}: {exc.reason}") from exc


def make_round_result(
    round_no: int,
    response: Dict[str, Any],
    input_price: float,
    cached_price: float,
    output_price: float,
) -> RoundResult:
    usage = response.get("usage") or {}
    prompt_tokens = int(usage.get("prompt_tokens") or 0)
    completion_tokens = int(usage.get("completion_tokens") or 0)
    details = usage.get("prompt_tokens_details") or {}
    cached_tokens = int(details.get("cached_tokens") or 0) if isinstance(details, dict) else 0
    uncached_tokens = max(prompt_tokens - cached_tokens, 0)

    input_cost = uncached_tokens * input_price / 1_000_000
    cached_cost = cached_tokens * cached_price / 1_000_000
    output_cost = completion_tokens * output_price / 1_000_000
    total_cost = input_cost + cached_cost + output_cost
    no_cache_cost = prompt_tokens * input_price / 1_000_000 + output_cost

    return RoundResult(
        round=round_no,
        prompt_tokens=prompt_tokens,
        cached_tokens=cached_tokens,
        completion_tokens=completion_tokens,
        cache_hit_pct=(100.0 * cached_tokens / prompt_tokens) if prompt_tokens else 0.0,
        ttft_s=response.get("ttft_s"),
        total_s=float(response.get("total_s") or 0.0),
        finish_reason=str(response.get("finish_reason") or ""),
        output_chars=len(response.get("content") or ""),
        input_cost=input_cost,
        cached_cost=cached_cost,
        output_cost=output_cost,
        total_cost=total_cost,
        no_cache_cost=no_cache_cost,
        usage_reported=response.get("usage") is not None,
    )


def _fmt_seconds(value: Optional[float]) -> str:
    return f"{value:.2f}" if value is not None else "n/a"


def print_report(results: list[RoundResult], currency: str, prefix_chars: int) -> None:
    print(f"Fixed prefix: {prefix_chars:,} characters (approximately {prefix_chars // 4:,} tokens)")
    print("Prices are estimates per 1M tokens; actual billing is determined by the provider.")
    print()
    header = (
        f"{'Round':<5} {'Prompt':>9} {'Cached':>9} {'Hit%':>7} {'TTFT(s)':>9} "
        f"{'Total(s)':>9} {'Output':>8} {'Finish':>10} {'Est.cost':>12}"
    )
    print(header)
    print("-" * len(header))
    for row in results:
        print(
            f"{row.round:<5} {row.prompt_tokens:>9,} {row.cached_tokens:>9,} "
            f"{row.cache_hit_pct:>6.2f}% {_fmt_seconds(row.ttft_s):>9} "
            f"{row.total_s:>9.2f} {row.completion_tokens:>8,} "
            f"{row.finish_reason or '-':>10} {currency + ' ' + format(row.total_cost, '.6f'):>12}"
        )

    if len(results) < 2:
        return
    first, second = results[0], results[1]
    print()
    print(f"Round 2 cache hit rate: {second.cache_hit_pct:.2f}%")
    if first.ttft_s is not None and second.ttft_s is not None:
        delta = second.ttft_s - first.ttft_s
        pct = (delta / first.ttft_s * 100.0) if first.ttft_s else 0.0
        print(f"TTFT change: {first.ttft_s:.2f}s -> {second.ttft_s:.2f}s ({pct:+.1f}%)")
    else:
        print("TTFT change: n/a (endpoint did not return a stream)")

    saved = second.no_cache_cost - second.total_cost
    saved_pct = (saved / second.no_cache_cost * 100.0) if second.no_cache_cost else 0.0
    print(
        f"Round 2 estimated cost: {currency} {second.total_cost:.6f}; "
        f"without cache: {currency} {second.no_cache_cost:.6f}; "
        f"saved: {currency} {saved:.6f} ({saved_pct:.1f}%)"
    )


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Send the same long prefix twice and verify Prompt Cache pass-through.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        epilog="Exit codes: 0 cache observed; 1 request error; 2 invalid args; 3 cache not confirmed.",
    )
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="OpenAI-compatible base URL")
    parser.add_argument(
        "--api-key",
        default=os.environ.get("ORIGINTENSOR_API_KEY") or os.environ.get("OPENAI_API_KEY") or "",
        help="API key (or set ORIGINTENSOR_API_KEY / OPENAI_API_KEY)",
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Target model ID")
    parser.add_argument("--prefix-chars", type=int, default=48_000, help="Deterministic prefix length in characters")
    parser.add_argument("--question", default="Reply with exactly: CACHE_OK", help="Question appended after the fixed prefix")
    parser.add_argument("--max-tokens", type=int, default=128, help="Maximum output tokens per round")
    parser.add_argument("--timeout", type=int, default=180, help="Per-request timeout in seconds")
    parser.add_argument("--delay", type=float, default=1.0, help="Delay between rounds in seconds")
    parser.add_argument("--input-price", type=float, default=1.20, help="Uncached input price per 1M tokens")
    parser.add_argument("--cached-price", type=float, default=0.25, help="Cached input price per 1M tokens")
    parser.add_argument("--output-price", type=float, default=4.50, help="Output price per 1M tokens")
    parser.add_argument("--currency", default="CNY", help="Currency label used for cost estimates")
    args = parser.parse_args(argv)

    if not args.api_key:
        print("Error: set ORIGINTENSOR_API_KEY / OPENAI_API_KEY or pass --api-key.", file=sys.stderr)
        return 2
    if args.prefix_chars <= 0 or args.max_tokens <= 0 or args.timeout <= 0 or args.delay < 0:
        print("Error: prefix-chars, max-tokens and timeout must be positive; delay must be non-negative.", file=sys.stderr)
        return 2
    if min(args.input_price, args.cached_price, args.output_price) < 0:
        print("Error: prices must be non-negative.", file=sys.stderr)
        return 2

    prefix = build_prefix(args.prefix_chars)
    results = []
    try:
        for round_no in (1, 2):
            response = stream_chat(
                base_url=args.base_url,
                api_key=args.api_key,
                model=args.model,
                prefix=prefix,
                question=args.question,
                max_tokens=args.max_tokens,
                timeout=args.timeout,
            )
            results.append(
                make_round_result(
                    round_no=round_no,
                    response=response,
                    input_price=args.input_price,
                    cached_price=args.cached_price,
                    output_price=args.output_price,
                )
            )
            if round_no == 1 and args.delay:
                time.sleep(args.delay)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print_report(results, currency=args.currency, prefix_chars=args.prefix_chars)
    second = results[1]
    if not second.usage_reported:
        print("\nWarning: usage metadata was not returned; cache pass-through cannot be confirmed.", file=sys.stderr)
        return 3
    if second.cached_tokens == 0:
        print(
            "\nWarning: round 2 cached_tokens=0. The endpoint may swallow cache metadata, "
            "or the prefix may be below its minimum cache threshold.",
            file=sys.stderr,
        )
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
