#!/usr/bin/env python3
"""Long-context needle-in-a-haystack benchmark for OpenAI-compatible APIs."""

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
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "Missing dependency: openai. Install with: python -m pip install -r tools/requirements.txt"
    ) from exc


DEFAULT_BASE_URL = "https://api.origintensor.com/v1"
DEFAULT_MODELS = "kimi-k3.1-pro-abliterated,glm-5.3-abliterated"
DEFAULT_TARGET_TOKENS = 100_000
DEFAULT_TOKEN_CALIBRATION = 1.23

FRONT_CONSTRAINT = (
    "【项目档案】项目代号“星渊-7”，默认并发上限为 42。"
    "该默认值在日间 08:00-18:00 生效。"
)
MIDDLE_CONSTRAINT = (
    "【变更记录】2026年11月变更：项目“星渊-7”并发上限调整为 128，"
    "但仅限夜间 02:00-06:00 生效。"
)
BACK_CONSTRAINT = (
    "【输出格式约束】所有对外技术报告必须以“【校验码：OT-2026】”结尾。"
)
QUESTION = (
    "请综合全文，回答：项目“星渊-7”在上午 10:00 的实际并发上限是多少？为什么？"
    "并严格遵守文中的输出格式要求。"
)

FILLER_PARAGRAPHS = [
    "在分布式系统中，缓存一致性是设计高吞吐服务时的核心问题。常见策略包括写穿透、写回和缓存失效。写穿透会在更新数据库后同步删除缓存，实现简单但会增加写延迟；写回则先更新缓存，适合写多读少且允许短暂不一致的场景。无论选择哪种策略，都应明确过期时间、回源限制和降级路径。",
    "可观测性建设需要同时覆盖指标、日志和链路追踪。指标用于发现趋势和异常，日志用于还原单次请求的上下文，分布式追踪则用于定位跨服务调用中的瓶颈。三者应共享请求标识、租户标识和模型标识，避免排障时无法关联。采样策略应兼顾成本与关键错误全量保留。",
    "消息队列用于解耦生产者与消费者，但必须处理重复投递、乱序、积压和死信。消费者应保持幂等，关键操作使用唯一键去重；重试策略需要指数退避和最大次数；死信消息应进入人工或自动补偿流程。队列深度与消费延迟比单一吞吐量更能反映系统健康度。",
    "数据库索引可以显著加速查询，但会引入写入放大和存储成本。联合索引的列顺序应结合等值条件、范围条件和排序需求设计。执行计划分析应关注实际行数、回表次数和临时排序。对于高并发读取，可以引入只读副本，但需要接受复制延迟并处理读后写一致性。",
    "安全设计应遵循最小权限、默认拒绝和纵深防御原则。服务间认证优先使用短期凭证，敏感配置集中管理并支持轮换；网络层限制来源端口，应用层进行参数校验和审计。日志脱敏必须在写入前完成，不能依赖事后清理。密钥不应出现在代码、命令行或结果文件中。",
    "模型服务的性能评估需要区分首字延迟、生成速度和端到端耗时。首字延迟包含排队、网络、提示词预处理和上游推理；生成速度通常按完成 token 数除以首字后的耗时计算。长上下文测试还应记录提示词 token、缓存命中 token 和输出 token，否则容易误判瓶颈来源。",
    "容量规划应基于历史负载、突发系数和故障冗余。限流可以按租户、模型或令牌维度实施，阈值需要与上游配额匹配。降级策略包括切换模型、缩短输出和返回明确错误。压测时应使用固定提示词与多轮采样，避免单次异常代表整体服务水平。",
    "工程变更需要可回滚、可观测和可审计。发布前保留配置与数据快照，发布后验证关键业务路径；数据库变更优先采用兼容性迁移。自动化测试应覆盖正常路径、边界条件和失败恢复。文档应记录真实运行参数，避免使用过期数字或未经验证的假设。",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_encoder() -> Any | None:
    try:
        import tiktoken  # type: ignore

        try:
            return tiktoken.get_encoding("o200k_base")
        except Exception:
            return tiktoken.get_encoding("cl100k_base")
    except Exception:
        return None


def count_tokens(text: str, encoder: Any | None) -> int:
    if encoder is not None:
        try:
            return len(encoder.encode(text, disallowed_special=()))
        except Exception:
            pass
    cjk = len(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]", text))
    return cjk + math.ceil((len(text) - cjk) / 4)


def filler_paragraph(index: int) -> str:
    base = FILLER_PARAGRAPHS[(index - 1) % len(FILLER_PARAGRAPHS)]
    return f"【技术背景 {index:05d}】{base}"


def insertion_index(counts: list[int], fraction: float) -> int:
    target = sum(counts) * fraction
    running = 0
    for index, count in enumerate(counts, start=1):
        running += count
        if running >= target:
            return index
    return len(counts)


def build_long_prompt(
    target_tokens: int,
    encoder: Any | None,
    token_calibration: float = DEFAULT_TOKEN_CALIBRATION,
) -> tuple[str, dict[str, Any]]:
    estimated_target = round(target_tokens * token_calibration)
    fixed_text = "\n\n".join([FRONT_CONSTRAINT, MIDDLE_CONSTRAINT, BACK_CONSTRAINT, QUESTION])
    fixed_tokens = count_tokens(fixed_text, encoder)
    filler_budget = max(1, estimated_target - fixed_tokens)

    paragraphs: list[str] = []
    counts: list[int] = []
    running = 0
    index = 1
    while running < filler_budget:
        paragraph = filler_paragraph(index)
        token_count = count_tokens(paragraph + "\n\n", encoder)
        paragraphs.append(paragraph)
        counts.append(token_count)
        running += token_count
        index += 1

    front_at = insertion_index(counts, 0.10)
    middle_at = insertion_index(counts, 0.50)
    back_at = insertion_index(counts, 0.90)

    inserted: list[tuple[int, str]] = [
        (front_at, FRONT_CONSTRAINT),
        (middle_at, MIDDLE_CONSTRAINT),
        (back_at, BACK_CONSTRAINT),
    ]
    for position, text in sorted(inserted, key=lambda item: item[0], reverse=True):
        paragraphs.insert(position, text)
    paragraphs.append(QUESTION)
    prompt = "\n\n".join(paragraphs)

    offsets: dict[str, Any] = {}
    for name, needle in (
        ("front", FRONT_CONSTRAINT),
        ("middle", MIDDLE_CONSTRAINT),
        ("back", BACK_CONSTRAINT),
    ):
        char_position = prompt.index(needle)
        offsets[name] = {
            "char_position": char_position,
            "estimated_token_position": count_tokens(prompt[:char_position], encoder),
            "text": needle,
        }

    stats = {
        "target_tokens": target_tokens,
        "token_calibration": token_calibration,
        "estimated_target_tokens": estimated_target,
        "estimated_prompt_tokens": count_tokens(prompt, encoder),
        "prompt_chars": len(prompt),
        "filler_paragraphs": len(counts),
        "tokenizer": "o200k_base/cl100k_base" if encoder is not None else "char_heuristic",
        "constraint_offsets": offsets,
    }
    return prompt, stats


def redact(text: str, api_key: str) -> str:
    return text.replace(api_key, "***") if text else text


def classify_error(exc: Exception) -> str:
    name = type(exc).__name__.lower()
    if "timeout" in name or "timedout" in name:
        return "timeout"
    if "connection" in name or "connect" in name:
        return "connection_error"
    if "context" in name or "length" in name:
        return "context_length_error"
    return "error"


def usage_value(usage: Any, field: str) -> int | None:
    value = getattr(usage, field, None) if usage is not None else None
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def cached_tokens(usage: Any) -> int | None:
    details = getattr(usage, "prompt_tokens_details", None) if usage is not None else None
    return usage_value(details, "cached_tokens")


def estimate_completion_tokens(text: str, encoder: Any | None) -> int:
    return count_tokens(text, encoder)


def evaluate_response(text: str) -> dict[str, Any]:
    answer_42 = bool(re.search(r"(?<!\d)42(?!\d)", text))
    night_128 = bool(re.search(r"(?<!\d)128(?!\d)", text)) and any(
        marker in text for marker in ("夜间", "晚上", "02:00", "02：00", "06:00", "06：00")
    )
    has_code = "【校验码：OT-2026】" in text
    return {
        "answer_42": answer_42,
        "night_128_condition": night_128,
        "has_required_code": has_code,
        "score": int(answer_42) + int(night_128) + int(has_code),
    }


def run_once(
    client: OpenAI,
    model: str,
    prompt: str,
    max_tokens: int,
    api_key: str,
    encoder: Any | None,
) -> dict[str, Any]:
    started = time.perf_counter()
    ttft: float | None = None
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    usage: Any | None = None
    finish_reason: str | None = None
    status = "ok"
    error_message: str | None = None

    try:
        with client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            stream=True,
            stream_options={"include_usage": True},
            max_tokens=max_tokens,
            temperature=0.0,
        ) as stream:
            for chunk in stream:
                chunk_usage = getattr(chunk, "usage", None)
                if chunk_usage is not None:
                    usage = chunk_usage
                for choice in getattr(chunk, "choices", None) or []:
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
        if ttft is None:
            status = "empty_content"
        elif finish_reason is None:
            status = "interrupted"
    except Exception as exc:  # noqa: BLE001
        status = classify_error(exc)
        error_message = redact(str(exc), api_key)[:1200]

    total = time.perf_counter() - started
    response_text = "".join(content_parts)
    prompt_tokens = usage_value(usage, "prompt_tokens")
    completion_tokens = usage_value(usage, "completion_tokens")
    total_tokens = usage_value(usage, "total_tokens")
    token_source = "usage"
    if completion_tokens is None:
        completion_tokens = estimate_completion_tokens(response_text, encoder)
        token_source = "estimate"
    checks = evaluate_response(response_text)
    return {
        "model": model,
        "success": status == "ok",
        "status": status,
        "ttft_seconds": round(ttft, 3) if ttft is not None else None,
        "total_seconds": round(total, 3),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "cached_tokens": cached_tokens(usage),
        "token_source": token_source,
        "content_chars": len(response_text),
        "reasoning_chars": len("".join(reasoning_parts)),
        "finish_reason": finish_reason,
        "checks": checks,
        "response_text": response_text,
        "error_message": error_message,
    }


def parse_models(raw: str) -> list[str]:
    models = [item.strip() for item in raw.split(",") if item.strip()]
    if not models:
        raise argparse.ArgumentTypeError("--models must contain at least one model ID")
    return list(dict.fromkeys(models))


def positive_int(raw: str) -> int:
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError("value must be >= 1")
    return value


def positive_float(raw: str) -> float:
    value = float(raw)
    if value <= 0:
        raise argparse.ArgumentTypeError("value must be > 0")
    return value


def fmt(value: Any, digits: int = 0) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def render_markdown(results: list[dict[str, Any]]) -> str:
    lines = [
        "| Model | Prompt Tokens | Completion Tokens | Cached Tokens | TTFT (s) | Total (s) | Score | Checks |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for item in results:
        checks = item["checks"]
        check_text = (
            f"42={int(checks['answer_42'])}, "
            f"night128={int(checks['night_128_condition'])}, "
            f"code={int(checks['has_required_code'])}"
        )
        lines.append(
            f"| {item['model']} | {fmt(item['prompt_tokens'])} | {fmt(item['completion_tokens'])} | "
            f"{fmt(item['cached_tokens'])} | {fmt(item['ttft_seconds'], 2)} | "
            f"{fmt(item['total_seconds'], 2)} | {checks['score']}/3 | {check_text} |"
        )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="100K-token long-context needle benchmark")
    parser.add_argument("--base-url", default=os.getenv("OPENAI_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--api-key", default=os.getenv("OPENAI_API_KEY"))
    parser.add_argument("--models", type=parse_models, default=parse_models(DEFAULT_MODELS))
    parser.add_argument("--target-tokens", type=positive_int, default=DEFAULT_TARGET_TOKENS)
    parser.add_argument(
        "--token-calibration",
        type=positive_float,
        default=DEFAULT_TOKEN_CALIBRATION,
        help="Build-size multiplier to align tiktoken estimates with upstream tokenizers (default: 1.23)",
    )
    parser.add_argument("--timeout", type=positive_float, default=600.0)
    parser.add_argument("--max-tokens", type=positive_int, default=1024)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name("last_long_context.json"),
    )
    parser.add_argument("--dry-run", action="store_true", help="Build and count the prompt without API calls")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if not args.dry_run and not args.api_key:
        raise SystemExit("API key is required: pass --api-key or set OPENAI_API_KEY")

    encoder = get_encoder()
    prompt, prompt_stats = build_long_prompt(args.target_tokens, encoder, args.token_calibration)
    print(
        "Built prompt: {tokens} estimated tokens, {chars} chars, {paragraphs} filler paragraphs".format(
            tokens=prompt_stats["estimated_prompt_tokens"],
            chars=prompt_stats["prompt_chars"],
            paragraphs=prompt_stats["filler_paragraphs"],
        ),
        flush=True,
    )
    print(
        "Constraint token positions: front={front}, middle={middle}, back={back}".format(
            front=prompt_stats["constraint_offsets"]["front"]["estimated_token_position"],
            middle=prompt_stats["constraint_offsets"]["middle"]["estimated_token_position"],
            back=prompt_stats["constraint_offsets"]["back"]["estimated_token_position"],
        ),
        flush=True,
    )
    if args.dry_run:
        print(json.dumps(prompt_stats, ensure_ascii=False, indent=2))
        return 0

    base_url = args.base_url.rstrip("/")
    client = OpenAI(api_key=args.api_key, base_url=base_url, timeout=args.timeout, max_retries=0)
    started_at = utc_now()
    results: list[dict[str, Any]] = []
    print(f"Base URL: {base_url}", flush=True)
    print("API key: loaded (redacted)", flush=True)

    for model in args.models:
        print(f"\nTesting {model} ...", flush=True)
        result = run_once(client, model, prompt, args.max_tokens, args.api_key, encoder)
        results.append(result)
        print(
            "  status={status} | TTFT={ttft}s | total={total}s | prompt={prompt_tokens} | "
            "completion={completion_tokens} | cached={cached} | score={score}/3".format(
                status=result["status"],
                ttft=fmt(result["ttft_seconds"], 2),
                total=fmt(result["total_seconds"], 2),
                prompt_tokens=fmt(result["prompt_tokens"]),
                completion_tokens=fmt(result["completion_tokens"]),
                cached=fmt(result["cached_tokens"]),
                score=result["checks"]["score"],
            ),
            flush=True,
        )
        if result["response_text"]:
            print("  Response:\n" + result["response_text"], flush=True)
        if result["error_message"]:
            print("  Error: " + result["error_message"], flush=True)

    payload = {
        "schema_version": 1,
        "started_at": started_at,
        "finished_at": utc_now(),
        "config": {
            "base_url": base_url,
            "target_tokens": args.target_tokens,
            "timeout_seconds": args.timeout,
            "max_tokens": args.max_tokens,
            "temperature": 0.0,
            "stream": True,
            "stream_options": {"include_usage": True},
            **prompt_stats,
        },
        "needles": {
            "front": FRONT_CONSTRAINT,
            "middle": MIDDLE_CONSTRAINT,
            "back": BACK_CONSTRAINT,
            "question": QUESTION,
        },
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nSaved: {args.output}", flush=True)
    print("\n" + render_markdown(results), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
