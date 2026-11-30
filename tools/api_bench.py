#!/usr/bin/env python3
"""Lightweight OpenAI-compatible streaming benchmark.

Measures TTFT, generation TPS, total latency, success rate, timeouts, API errors,
and interrupted streams. API keys are read from --api-key or OPENAI_API_KEY and
are never written to the result JSON.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from openai import OpenAI
except ImportError as exc:  # pragma: no cover - depends on local environment
    raise SystemExit(
        "Missing dependency: openai. Install with: python -m pip install -r tools/requirements.txt"
    ) from exc


DEFAULT_BASE_URL = "https://api.origintensor.com/v1"
DEFAULT_PROMPT = (
    "请详细解释 Transformer 架构中 KV Cache 的工作原理，并给出一段简短的 Python 伪代码示例。"
    "请用约 400~600 个汉字作答，直接给结论和示例，不要展开冗长的思维过程。"
)
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_TIKTOKEN_ENCODER: Any | None = None
_TIKTOKEN_TRIED = False


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_models(raw: str) -> list[str]:
    models = [item.strip() for item in raw.split(",") if item.strip()]
    if not models:
        raise argparse.ArgumentTypeError("--models must contain at least one model ID")
    # Preserve order while removing accidental duplicates.
    return list(dict.fromkeys(models))


def positive_int(raw: str) -> int:
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError("value must be >= 1")
    return value


def nonnegative_float(raw: str) -> float:
    value = float(raw)
    if value < 0:
        raise argparse.ArgumentTypeError("value must be >= 0")
    return value


def positive_float(raw: str) -> float:
    value = float(raw)
    if value <= 0:
        raise argparse.ArgumentTypeError("value must be > 0")
    return value


def redact(text: str, api_key: str) -> str:
    if not text:
        return text
    return text.replace(api_key, "***")


def classify_error(exc: Exception) -> str:
    name = type(exc).__name__.lower()
    if "timeout" in name or "timedout" in name:
        return "timeout"
    if "authentication" in name or "permission" in name:
        return "authentication_error"
    if "ratelimit" in name or "rate_limit" in name:
        return "rate_limit"
    if "connection" in name or "connect" in name:
        return "connection_error"
    if "api" in name or "status" in name or "http" in name:
        return "api_error"
    return "error"


def get_tiktoken_encoder() -> Any | None:
    global _TIKTOKEN_ENCODER, _TIKTOKEN_TRIED
    if _TIKTOKEN_TRIED:
        return _TIKTOKEN_ENCODER
    _TIKTOKEN_TRIED = True
    try:
        import tiktoken  # type: ignore

        _TIKTOKEN_ENCODER = tiktoken.get_encoding("o200k_base")
    except Exception:
        _TIKTOKEN_ENCODER = None
    return _TIKTOKEN_ENCODER


def estimate_tokens(text: str) -> tuple[int, str]:
    """Estimate completion tokens when upstream usage is absent."""
    if not text:
        return 0, "char_heuristic"
    encoder = get_tiktoken_encoder()
    if encoder is not None:
        try:
            return len(encoder.encode(text)), "tiktoken_estimate"
        except Exception:
            pass
    cjk_count = len(CJK_RE.findall(text))
    other_count = len(text) - cjk_count
    return cjk_count + math.ceil(other_count / 4), "char_heuristic"


def usage_to_dict(usage: Any) -> dict[str, Any] | None:
    if usage is None:
        return None
    result: dict[str, Any] = {}
    for field in (
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "prompt_tokens_details",
        "completion_tokens_details",
    ):
        value = getattr(usage, field, None)
        if value is None:
            continue
        if field.endswith("_details"):
            value = {
                key: getattr(value, key)
                for key in ("cached_tokens", "reasoning_tokens", "audio_tokens")
                if getattr(value, key, None) is not None
            }
        result[field] = value
    return result or None


def run_once(
    client: OpenAI,
    model: str,
    prompt: str,
    max_tokens: int,
    api_key: str,
) -> dict[str, Any]:
    started = time.perf_counter()
    ttft: float | None = None
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    finish_reason: str | None = None
    usage: dict[str, Any] | None = None
    status = "ok"
    error_type: str | None = None
    error_message: str | None = None

    try:
        with client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            stream=True,
            stream_options={"include_usage": True},
            max_tokens=max_tokens,
            temperature=0.2,
        ) as stream:
            for chunk in stream:
                chunk_usage = usage_to_dict(getattr(chunk, "usage", None))
                if chunk_usage:
                    usage = chunk_usage

                choices = getattr(chunk, "choices", None) or []
                for choice in choices:
                    delta = getattr(choice, "delta", None)
                    if delta is not None:
                        content = getattr(delta, "content", None)
                        if isinstance(content, str) and content:
                            if ttft is None:
                                ttft = time.perf_counter() - started
                            content_parts.append(content)
                        reasoning = (
                            getattr(delta, "reasoning_content", None)
                            or getattr(delta, "reasoning", None)
                        )
                        if isinstance(reasoning, str) and reasoning:
                            reasoning_parts.append(reasoning)

                    reason = getattr(choice, "finish_reason", None)
                    if reason:
                        finish_reason = str(reason)

        if finish_reason == "length" and ttft is None:
            status = "token_limit_no_content"
        elif ttft is None:
            status = "empty_content"
        elif finish_reason is None:
            # A clean iterator exit without finish_reason is indistinguishable
            # from a truncated upstream stream, so count it as interrupted.
            status = "interrupted"
    except Exception as exc:  # noqa: BLE001 - benchmark must record every failure
        status = classify_error(exc)
        error_type = type(exc).__name__
        error_message = redact(str(exc), api_key)[:1000]

    total = time.perf_counter() - started
    content_text = "".join(content_parts)
    reasoning_text = "".join(reasoning_parts)

    completion_tokens: int | None = None
    token_source = "missing"
    if usage and usage.get("completion_tokens") is not None:
        try:
            completion_tokens = int(usage["completion_tokens"])
            token_source = "usage"
        except (TypeError, ValueError):
            completion_tokens = None

    if completion_tokens is None:
        if content_text or reasoning_text:
            completion_tokens, token_source = estimate_tokens(content_text + reasoning_text)
        else:
            completion_tokens = 0
            token_source = "unavailable"
    elif completion_tokens == 0 and (content_text or reasoning_text):
        completion_tokens, token_source = estimate_tokens(content_text + reasoning_text)

    generation_seconds = None
    tps = None
    if ttft is not None and total > ttft and completion_tokens is not None:
        generation_seconds = total - ttft
        tps = completion_tokens / generation_seconds

    success = status == "ok"
    return {
        "success": success,
        "status": status,
        "ttft_seconds": round(ttft, 4) if ttft is not None else None,
        "total_seconds": round(total, 4),
        "generation_seconds": round(generation_seconds, 4) if generation_seconds is not None else None,
        "tps": round(tps, 2) if tps is not None else None,
        "completion_tokens": completion_tokens,
        "token_source": token_source,
        "content_chars": len(content_text),
        "reasoning_chars": len(reasoning_text),
        "finish_reason": finish_reason,
        "truncated": finish_reason == "length",
        "usage": usage,
        "error_type": error_type,
        "error_message": error_message,
    }


def mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def summarize(model: str, runs: list[dict[str, Any]]) -> dict[str, Any]:
    successful = [run for run in runs if run["success"]]
    failures = [run for run in runs if not run["success"]]
    error_counts: dict[str, int] = {}
    for run in failures:
        error_counts[run["status"]] = error_counts.get(run["status"], 0) + 1

    token_sources = sorted({run["token_source"] for run in runs})
    truncated_count = sum(1 for run in runs if run.get("truncated"))
    return {
        "model": model,
        "runs": len(runs),
        "successes": len(successful),
        "failures": len(failures),
        "success_rate": len(successful) / len(runs) if runs else 0.0,
        "avg_ttft_seconds": mean([run["ttft_seconds"] for run in successful if run["ttft_seconds"] is not None]),
        "avg_tps": mean([run["tps"] for run in successful if run["tps"] is not None]),
        "avg_total_seconds": mean([run["total_seconds"] for run in successful]),
        "avg_completion_tokens": mean(
            [float(run["completion_tokens"]) for run in successful if run["completion_tokens"] is not None]
        ),
        "token_sources": token_sources,
        "truncated_count": truncated_count,
        "error_counts": error_counts,
    }


def fmt(value: float | None, digits: int) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def md_escape(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def render_markdown(summary: list[dict[str, Any]]) -> str:
    lines = [
        "| Model | Success | Avg TTFT (s) | Avg TPS | Avg Total (s) | Avg Tokens | Notes |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for item in summary:
        notes = [", ".join(item["token_sources"]) or "n/a"]
        if item["error_counts"]:
            notes.append(
                "errors: " + ", ".join(f"{key}×{count}" for key, count in sorted(item["error_counts"].items()))
            )
        if item.get("truncated_count"):
            notes.append(f"length×{item['truncated_count']}")
        lines.append(
            "| {model} | {successes}/{runs} ({rate:.1%}) | {ttft} | {tps} | {total} | {tokens} | {notes} |".format(
                model=md_escape(item["model"]),
                successes=item["successes"],
                runs=item["runs"],
                rate=item["success_rate"],
                ttft=fmt(item["avg_ttft_seconds"], 2),
                tps=fmt(item["avg_tps"], 1),
                total=fmt(item["avg_total_seconds"], 2),
                tokens=fmt(item["avg_completion_tokens"], 0),
                notes=md_escape("; ".join(notes)),
            )
        )
    lines.extend(
        [
            "",
            "Averages use successful runs only. TPS = completion_tokens / (total_time - TTFT).",
            "Token source `usage` means upstream returned completion_tokens; other sources are estimates.",
        ]
    )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="OpenAI-compatible streaming API benchmark")
    parser.add_argument("--base-url", default=os.getenv("OPENAI_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--api-key", default=os.getenv("OPENAI_API_KEY"))
    parser.add_argument("--models", required=True, type=parse_models, help="Comma-separated model IDs")
    parser.add_argument("--runs", type=positive_int, default=3, help="Runs per model (default: 3)")
    parser.add_argument("--timeout", type=positive_float, default=180.0, help="Per-request timeout in seconds")
    parser.add_argument("--interval", type=nonnegative_float, default=2.0, help="Delay between requests in seconds")
    parser.add_argument("--max-tokens", type=positive_int, default=8192, help="Maximum completion tokens")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name("last_benchmark.json"),
        help="Result JSON path (default: tools/last_benchmark.json)",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if not args.api_key:
        parser.error("API key is required: pass --api-key or set OPENAI_API_KEY")
    if not args.base_url:
        parser.error("Base URL is required: pass --base-url or set OPENAI_BASE_URL")

    base_url = args.base_url.rstrip("/")
    client = OpenAI(
        api_key=args.api_key,
        base_url=base_url,
        timeout=args.timeout,
        max_retries=0,
    )

    started_at = utc_now()
    all_results: list[dict[str, Any]] = []
    summary: list[dict[str, Any]] = []
    total_requests = len(args.models) * args.runs
    request_index = 0

    print(f"Benchmark start: {started_at}", flush=True)
    print(f"Base URL: {base_url}", flush=True)
    print(f"Models: {len(args.models)} | Runs/model: {args.runs} | Requests: {total_requests}", flush=True)
    print(f"Timeout: {args.timeout:g}s | Interval: {args.interval:g}s | max_tokens: {args.max_tokens}", flush=True)
    print("API key: loaded (redacted)", flush=True)

    try:
        for model in args.models:
            model_runs: list[dict[str, Any]] = []
            for run_number in range(1, args.runs + 1):
                request_index += 1
                print(f"\n[{request_index}/{total_requests}] {model} | run {run_number}/{args.runs} ...", flush=True)
                result = run_once(client, model, DEFAULT_PROMPT, args.max_tokens, args.api_key)
                result["model"] = model
                result["run"] = run_number
                model_runs.append(result)
                all_results.append(result)

                if result["success"]:
                    print(
                        "  OK | TTFT {ttft:.2f}s | TPS {tps} | total {total:.2f}s | tokens {tokens} ({source})".format(
                            ttft=result["ttft_seconds"],
                            tps=fmt(result["tps"], 1),
                            total=result["total_seconds"],
                            tokens=result["completion_tokens"],
                            source=result["token_source"],
                        ),
                        flush=True,
                    )
                else:
                    detail = result["error_message"] or result["status"]
                    print(f"  FAIL | {result['status']} | {detail}", flush=True)

                if request_index < total_requests and args.interval:
                    time.sleep(args.interval)

            model_summary = summarize(model, model_runs)
            summary.append(model_summary)
            print(
                "  Summary | success {successes}/{runs} | avg TTFT {ttft}s | avg TPS {tps} tok/s".format(
                    successes=model_summary["successes"],
                    runs=model_summary["runs"],
                    ttft=fmt(model_summary["avg_ttft_seconds"], 2),
                    tps=fmt(model_summary["avg_tps"], 1),
                ),
                flush=True,
            )
    except KeyboardInterrupt:
        print("\nInterrupted by user; saving partial results.", flush=True)
    finally:
        finished_at = utc_now()
        payload = {
            "schema_version": 1,
            "started_at": started_at,
            "finished_at": finished_at,
            "config": {
                "base_url": base_url,
                "runs_per_model": args.runs,
                "timeout_seconds": args.timeout,
                "interval_seconds": args.interval,
                "max_tokens": args.max_tokens,
                "temperature": 0.2,
                "stream": True,
                "stream_options": {"include_usage": True},
                "prompt": DEFAULT_PROMPT,
            },
            "summary": summary,
            "results": all_results,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\nSaved raw results: {args.output}", flush=True)
        print("\n" + render_markdown(summary), flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
