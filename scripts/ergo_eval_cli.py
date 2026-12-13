#!/usr/bin/env python3
"""
Zero-dependency CLI harness for verifying usage.prompt_tokens determinism,
system_fingerprint stability, Prompt Cache passthrough (eta), and strict typed
tool_calls fidelity on WebAssembly / WASI sandbox capability audits.
"""

import argparse
import hashlib
import json
import os
import time
import urllib.request

STATIC_WASI_RUBRIC = (
    "You are a deterministic WebAssembly (WASI) plugin sandbox auditing engine. "
    "Inspect WASI capability manifests and host-import declarations for unscoped "
    "filesystem preopens, unrestricted outbound socket imports, and missing execution fuel limits. "
    "Respond strictly by invoking audit_wasi_manifest with typed JSON arguments. "
) + ("Enterprise WASI runtime isolation and host-import capability baseline block. " * 115)

WASI_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "audit_wasi_manifest",
            "description": "Emit a structured sandbox capability verdict for a WASI plugin manifest.",
            "parameters": {
                "type": "object",
                "properties": {
                    "module_name": {"type": "string"},
                    "capability_defect": {
                        "type": "string",
                        "enum": [
                            "unscoped_fs_preopen",
                            "unrestricted_socket_import",
                            "missing_fuel_limit",
                        ],
                    },
                    "max_memory_pages": {"type": "integer"},
                    "blocks_plugin_load": {"type": "boolean"},
                },
                "required": [
                    "module_name",
                    "capability_defect",
                    "max_memory_pages",
                    "blocks_plugin_load",
                ],
            },
        },
    }
]

REQUIRED_KEYS = {
    "module_name",
    "capability_defect",
    "max_memory_pages",
    "blocks_plugin_load",
}
VALID_DEFECTS = {
    "unscoped_fs_preopen",
    "unrestricted_socket_import",
    "missing_fuel_limit",
}


def compute_prefix_sha(system_text: str, tools_obj: list) -> str:
    canonical = json.dumps(
        {"system": system_text, "tools": tools_obj},
        sort_keys=True,
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()[:12]


def run_probe_turn(endpoint: str, api_key: str, model: str, manifest_text: str) -> tuple[float, int, dict]:
    payload = {
        "model": model,
        "temperature": 0.0,
        "tools": WASI_TOOLS,
        "tool_choice": {
            "type": "function",
            "function": {"name": "audit_wasi_manifest"},
        },
        "messages": [
            {"role": "system", "content": STATIC_WASI_RUBRIC},
            {"role": "user", "content": manifest_text},
        ],
    }
    # sort_keys=True locks JSON wire byte order so tool schemas never break KV prefix hashes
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
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return time.perf_counter() - t0, len(body), data


def validate_wasi_schema(resp_data: dict) -> str:
    msg = resp_data.get("choices", [{}])[0].get("message", {})
    calls = msg.get("tool_calls") or []
    if not calls:
        return "FAIL_EMPTY_TOOL_CALL"
    raw_args = calls[0].get("function", {}).get("arguments", "{}")
    try:
        parsed = json.loads(raw_args)
    except json.JSONDecodeError:
        return "FAIL_INVALID_JSON"

    missing = REQUIRED_KEYS - set(parsed.keys())
    if missing:
        return f"FAIL_MISSING_{sorted(missing)}"
    if not isinstance(parsed.get("module_name"), str) or not parsed["module_name"].strip():
        return "FAIL_BAD_MODULE_NAME"
    if parsed.get("capability_defect") not in VALID_DEFECTS:
        return f"FAIL_BAD_DEFECT_{parsed.get('capability_defect')}"
    pages = parsed.get("max_memory_pages")
    if not isinstance(pages, int) or isinstance(pages, bool) or pages <= 0:
        return "FAIL_PAGES_NOT_POS_INT"
    if not isinstance(parsed.get("blocks_plugin_load"), bool):
        return "FAIL_BLOCKS_NOT_BOOL"
    return "PASS"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Audit prompt_tokens determinism, system_fingerprint stability, cache eta, and WASI tool schema."
    )
    parser.add_argument(
        "--endpoint",
        default=os.getenv("LLM_ENDPOINT", "https://api.origintensor.com/v1/chat/completions"),
        help="OpenAI-compatible chat completions URL",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("LLM_MODEL", "deepseek-v4.1-flash-abliterated-fast"),
        help="Target model ID (e.g., deepseek-v4.1-flash-abliterated-fast or glm-5.3-flash-abliterated)",
    )
    parser.add_argument(
        "--out-jsonl",
        default="",
        help="Optional path to append structured JSONL audit records",
    )
    args = parser.parse_args()
    api_key = os.getenv("LLM_API_KEY", "replace_with_your_key")

    prefix_sha = compute_prefix_sha(STATIC_WASI_RUBRIC, WASI_TOOLS)
    print(f"Client static prefix SHA-256: {prefix_sha}\n")

    manifest_a = (
        "Module: pdf-parser-plugin.wasm | WASI-Preopen: /etc:/etc:rw, /:/host-root:ro | "
        "HostImports: [wasi_snapshot_preview1.fd_read, wasi_snapshot_preview1.path_open] | "
        "MemoryPagesLimit: 256 | FuelMetering: enabled"
    )
    manifest_b = (
        "Module: webhook-transform.wasm | WASI-Preopen: none | "
        "HostImports: [wasi:sockets/tcp@0.2.0 (*:* egress)] | "
        "MemoryPagesLimit: 512 | FuelMetering: disabled"
    )

    probes = [
        ("Turn1_Cold", manifest_a),
        ("Turn2_Determinism", manifest_a),
        ("Turn3_WarmPrefix", manifest_b),
    ]

    prompt_counts = []
    schema_results = []
    fingerprints = set()
    records = []

    for label, text in probes:
        elapsed, payload_bytes, data = run_probe_turn(args.endpoint, api_key, args.model, text)
        usage = data.get("usage", {})
        pt = usage.get("prompt_tokens", 0)
        prompt_counts.append(pt)
        details = usage.get("prompt_tokens_details", {})
        cached = details.get("cached_tokens", usage.get("prompt_cache_hit_tokens", 0))
        eta = (cached / pt) if pt > 0 else 0.0
        b_per_tok = (payload_bytes / pt) if pt > 0 else 0.0
        fp = data.get("system_fingerprint") or "none"
        fingerprints.add(fp)
        returned_model = data.get("model") or "unknown"
        schema_status = validate_wasi_schema(data)
        schema_results.append(schema_status)

        rec = {
            "turn": label,
            "prefix_sha": prefix_sha,
            "requested_model": args.model,
            "returned_model": returned_model,
            "system_fingerprint": fp,
            "elapsed_sec": round(elapsed, 4),
            "prompt_tokens": pt,
            "bytes_per_token": round(b_per_tok, 2),
            "cached_tokens": cached,
            "cache_hit_ratio": round(eta, 4),
            "schema_status": schema_status,
        }
        records.append(rec)
        print(
            f"[{label}] elapsed={elapsed:.3f}s | model={returned_model} | fp={fp} "
            f"| prompt_tokens={pt} ({b_per_tok:.2f} B/tok) | cached={cached} (eta={eta:.1%}) "
            f"| schema={schema_status}"
        )

    drift = prompt_counts[1] - prompt_counts[0]
    print(f"\nPrompt token drift (Turn2 - Turn1): {drift} (expected 0)")
    print(f"Unique system_fingerprints observed: {len(fingerprints)}")

    if args.out_jsonl:
        with open(args.out_jsonl, "a", encoding="utf-8") as fh:
            for item in records:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
        print(f"Appended {len(records)} records to {args.out_jsonl}")

    if drift != 0 or any(status != "PASS" for status in schema_results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
