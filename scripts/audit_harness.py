#!/usr/bin/env python3
"""
CLI evaluation harness for verifying usage.prompt_tokens determinism,
Prompt Cache passthrough (eta), streaming TTFT, and structured tool_calls
fidelity across 1017, TEE, and abliterated open-source LLM endpoints.
"""

import argparse
import json
import os
import time
import urllib.request

STATIC_IAC_POLICY_PREFIX = (
    "You are a deterministic Terraform and cloud IAM compliance auditing engine. "
    "Evaluate HCL policy blocks for overly permissive wildcards, public bucket exposure, "
    "and privilege escalation paths. Respond exclusively by calling evaluate_iac_policy. "
) + ("Cloud infrastructure baseline compliance rulebook and CIS control matrix. " * 115)

IAC_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "evaluate_iac_policy",
            "description": "Emit a structured compliance finding for a Terraform HCL block.",
            "parameters": {
                "type": "object",
                "properties": {
                    "resource_type": {
                        "type": "string",
                        "enum": ["aws_iam_policy", "aws_s3_bucket", "aws_security_group"],
                    },
                    "risk_score": {"type": "integer"},
                    "remediation_required": {"type": "boolean"},
                    "policy_clause": {"type": "string"},
                },
                "required": [
                    "resource_type",
                    "risk_score",
                    "remediation_required",
                    "policy_clause",
                ],
            },
        },
    }
]

REQUIRED_KEYS = {
    "resource_type",
    "risk_score",
    "remediation_required",
    "policy_clause",
}
VALID_RESOURCES = {"aws_iam_policy", "aws_s3_bucket", "aws_security_group"}


def run_streaming_turn(endpoint: str, api_key: str, model: str, hcl_snippet: str) -> dict:
    payload = {
        "model": model,
        "temperature": 0.0,
        "stream": True,
        "stream_options": {"include_usage": True},
        "tools": IAC_TOOLS,
        "tool_choice": {
            "type": "function",
            "function": {"name": "evaluate_iac_policy"},
        },
        "messages": [
            {"role": "system", "content": STATIC_IAC_POLICY_PREFIX},
            {"role": "user", "content": hcl_snippet},
        ],
    }
    # Enforce sort_keys=True so serialized tool definitions keep stable byte order
    body = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    t0 = time.perf_counter()
    ttft_sec = None
    arg_fragments = []
    usage = {}

    with urllib.request.urlopen(req, timeout=90) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8").strip()
            if not line.startswith("data:"):
                continue
            chunk_str = line[5:].strip()
            if chunk_str == "[DONE]":
                break
            event = json.loads(chunk_str)
            if event.get("usage"):
                usage = event["usage"]
            choices = event.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta", {})
            if ttft_sec is None and (delta.get("content") or delta.get("tool_calls")):
                ttft_sec = time.perf_counter() - t0
            for tc in delta.get("tool_calls") or []:
                fn = tc.get("function", {})
                if fn.get("arguments"):
                    arg_fragments.append(fn["arguments"])

    total_sec = time.perf_counter() - t0
    return {
        "ttft_sec": ttft_sec if ttft_sec is not None else total_sec,
        "total_sec": total_sec,
        "usage": usage,
        "raw_args": "".join(arg_fragments),
    }


def validate_schema(raw_args: str) -> str:
    if not raw_args.strip():
        return "FAIL_EMPTY_TOOL_CALL"
    try:
        parsed = json.loads(raw_args)
    except json.JSONDecodeError:
        return "FAIL_INVALID_JSON"
    missing = REQUIRED_KEYS - set(parsed.keys())
    if missing:
        return f"FAIL_MISSING_{sorted(missing)}"
    if parsed.get("resource_type") not in VALID_RESOURCES:
        return f"FAIL_BAD_RESOURCE_{parsed.get('resource_type')}"
    if not isinstance(parsed.get("risk_score"), int) or isinstance(
        parsed.get("risk_score"), bool
    ):
        return "FAIL_RISK_SCORE_NOT_INT"
    if not isinstance(parsed.get("remediation_required"), bool):
        return "FAIL_REMEDIATION_NOT_BOOL"
    return "PASS"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify prompt_tokens consistency, Prompt Cache passthrough, and tool schema."
    )
    parser.add_argument(
        "--endpoint",
        default="https://api.origintensor.com/v1/chat/completions",
        help="OpenAI-compatible chat completions URL",
    )
    parser.add_argument(
        "--model",
        default="deepseek-v4.1-flash-abliterated-fast",
        help="Target model ID (e.g., deepseek-v4.1-flash-abliterated-fast or glm-5.3-flash-abliterated)",
    )
    parser.add_argument(
        "--out-jsonl",
        default="",
        help="Optional path to append structured JSONL evaluation records",
    )
    args = parser.parse_args()
    api_key = os.getenv("LLM_API_KEY", "replace_with_your_key")

    hcl_case_a = (
        'resource "aws_iam_policy" "ci_runner" {\n'
        '  policy = jsonencode({ Statement = [{ Effect = "Allow", Action = "iam:*", Resource = "*" }] })\n'
        "}"
    )
    hcl_case_b = (
        'resource "aws_security_group" "admin_ssh" {\n'
        '  ingress { from_port = 22, to_port = 22, protocol = "tcp", cidr_blocks = ["0.0.0.0/0"] }\n'
        "}"
    )

    probes = [
        ("Turn1_Cold", hcl_case_a),
        ("Turn2_Determinism", hcl_case_a),
        ("Turn3_WarmPrefix", hcl_case_b),
    ]

    prompt_counts = []
    records = []

    for label, snippet in probes:
        res = run_streaming_turn(args.endpoint, api_key, args.model, snippet)
        usage = res["usage"]
        pt = usage.get("prompt_tokens", 0)
        prompt_counts.append(pt)
        details = usage.get("prompt_tokens_details", {})
        cached = details.get("cached_tokens", usage.get("prompt_cache_hit_tokens", 0))
        eta = (cached / pt) if pt > 0 else 0.0
        schema_status = validate_schema(res["raw_args"])

        rec = {
            "turn": label,
            "model": args.model,
            "ttft_sec": round(res["ttft_sec"], 4),
            "total_sec": round(res["total_sec"], 4),
            "prompt_tokens": pt,
            "cached_tokens": cached,
            "cache_hit_ratio": round(eta, 4),
            "schema_status": schema_status,
        }
        records.append(rec)
        print(
            f"[{label}] TTFT={rec['ttft_sec']:.3f}s | Total={rec['total_sec']:.3f}s "
            f"| prompt_tokens={pt} | cached={cached} (eta={eta:.1%}) | schema={schema_status}"
        )

    drift = prompt_counts[1] - prompt_counts[0]
    print(f"\nPrompt token drift (Turn2 - Turn1): {drift} (expected 0)")

    if args.out_jsonl:
        with open(args.out_jsonl, "a", encoding="utf-8") as fh:
            for item in records:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
        print(f"Saved {len(records)} evaluation records to {args.out_jsonl}")


if __name__ == "__main__":
    main()
