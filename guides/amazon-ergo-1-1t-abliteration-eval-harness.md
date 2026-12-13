# Amazon Ergo 1.1T vs. 39-Tensor Abliteration: MoE License Audit, Suffix Disambiguation & WASI Tool-Calling Evaluation Harness

Engineering evaluation harness for auditing `Amazon Ergo 1.1T` (55B active parameters, 64 Transformer layers, 256 routed experts per layer, 1M context window), community 39-tensor abliteration builds (widely searched as `Ergo-Uncensored`), and production `uncensored / abliterated LLM API` alternatives (`deepseek-v4.1-flash-abliterated-fast`, `glm-5.3-flash-abliterated`, and `GLM-5.3-Flash-Uncensored`) on native open-source weights inference infrastructure such as **OriginTensor**.

Surgical 39-tensor abliteration inside a 1.1-trillion-parameter sparse MoE is a compelling interpretability result proving that refusal mechanisms cluster in shared BF16 attention paths rather than 4-bit routed coding experts. Promoting community `Ergo-Uncensored` into commercial CI pipelines, however, collides with three concrete engineering barriers: **custom open-weights license inheritance**, **a `626 GB` MXFP4 static VRAM floor**, and **hosted checkpoint drift** that degrades strict typed Function Calling. This repository provides a zero-dependency Python CLI harness to verify `usage.prompt_tokens` determinism, `system_fingerprint` stability, Prompt Cache passthrough ($\eta$), and typed JSON Schema fidelity across OpenAI-compatible endpoints.

> **中文版：** [阅读中文评测手册](./amazon-ergo-1-1t-abliteration-eval-harness-zh.md)。Live model availability, privacy disclosures, and pricing are maintained at [OriginTensor Pricing](https://origintensor.com/en/pricing) and the [Official Technical Guide](https://origintensor.com/en/guides/amazon-ergo-1-1t-abliterated-moe-guide).

## Harness Components

```text
abliterated-llm-api-benchmark/
|-- guides/
|   |-- amazon-ergo-1-1t-abliteration-eval-harness.md
|   |-- amazon-ergo-1-1t-abliteration-eval-harness-zh.md
|-- scripts/
|   |-- ergo_eval_cli.py          # Zero-dependency CLI for prompt_tokens drift, fp stability, cache eta & schema checks
```

The harness is self-contained: legitimate WebAssembly / WASI host-import capability audit fixtures and the strict `audit_wasi_manifest` tool schema are embedded in `scripts/ergo_eval_cli.py`, so there are no extra fixture files or third-party packages to install.

## Recommended Topics

`amazon-ergo` `moe-abliteration` `uncensored-llm` `abliterated` `llm-api-benchmark` `openai-compatible` `prompt-cache` `function-calling-eval` `wasi-security`

## Commercial License Constraints & Model Selection Matrix

Before evaluating endpoints, align one terminology distinction that routinely causes friction between systems engineers and legal teams. In developer search and technical threads, "uncensored" models refer to de-aligned open-source weights engineered to lower false refusals on legitimate workloads such as WASI sandbox auditing, systems security reviews, compliance extraction, and academic research. Abliteration and low false refusal rates are closely related, not identical: abliteration is the weight-level orthogonal projection, whereas low false refusal is the observed task metric.

Amazon Ergo does not ship under Apache-2.0 or MIT. It ships under the custom **Amazon Ergo Open-Weights License**. While it permits running, fine-tuning, modifying, and commercial distribution, three binding clauses travel with every derivative weight:

1. **Mandatory license inheritance**: Modifying 39 tensors does not detach the weights from the original Ergo license, regardless of permissive software licenses posted on helper script repositories.
2. **Lawful use and Exhibit A Acceptable Use Policy (AUP)**: Deployers bear full responsibility for testing and safety guardrails. Several community hosts have already pulled self-hosted abliterated mirrors after reviewing the license and AUP, exposing production pipelines pinned to niche community mirrors to sudden supply cutoff.
3. **Model-as-a-Service (MaaS) revenue cap**: Offering hosted MaaS requires a separate written agreement with Amazon once trailing 12-month consolidated revenue across affiliated entities exceeds \$20 million USD.

The matrix below compares stock Amazon Ergo 1.1T, community 39-tensor variants, and two lightweight production abliterated lanes:

| Model ID / Variant | Architecture & Weight Profile | License & Supply Continuity | Tool Calling & Hardware Footprint | Privacy Isolation & Ideal Fit |
| :--- | :--- | :--- | :--- | :--- |
| `Amazon Ergo 1.1T` (Original) | 1.1T total / 55B active sparse MoE, 64 layers, 256 MXFP4 routed experts + BF16 attention | Amazon Ergo Open-Weights License (Exhibit A AUP + \$20M MaaS cap); stable official hosting | Strong 1M context and long-range coding; default alignment occasionally triggers false refusals on raw syscall audit fixtures | Legal-approved pipelines genuinely requiring 1M single-repository context windows |
| `Ergo-Uncensored` (Community 39-Tensor) | Public recipe edits 39 BF16 attention output projections (layers 14 to 52); 256 MXFP4 experts byte-identical | Inherits original license and AUP; community mirrors have pulled weights after term reviews | High `626 GB` MXFP4 static VRAM floor; hosted builds frequently diverge from the public 39-tensor checkpoint | Research baselines and offline interpretability probing rather than core production CI |
| `deepseek-v4.1-flash-abliterated-fast` | DeepSeek abliterated open-source weights paired with low-latency concurrent scheduling | Clean open-source weights lineage with steady production availability | Preserves native Function Calling fidelity; predictable throughput and TCO on concurrent CI audits | Pair with default Zero Data Retention (ZDR) and optional TEE enclaves as primary production lane |
| `glm-5.3-flash-abliterated` / `GLM-5.3-Flash-Uncensored` | Lightweight GLM-family abliterated / uncensored open-source weights | Mature open-source ecosystem suited to multilingual and Chinese compliance workflows | Steady extraction on dense Chinese and English policy manuals; drop-in OpenAI-compatible companion lane | Same ZDR / optional TEE tiering; secondary lane for long regulatory specs and fallback |

### Decoding Common Suffixes (`abliterated`, `uncensored`, `heretic`, `fast`)

* **`abliterated`**: Surgical orthogonal removal of refusal subspaces (`deepseek-v4.1-flash-abliterated-fast`, `glm-5.3-flash-abliterated`). Preserves coding syntax and strict JSON Schema adherence best.
* **`uncensored`**: Broader public naming (`GLM-5.3-Flash-Uncensored`, `Ergo-Uncensored`) covering dataset-tuned or hybrid de-alignment recipes; always verify typed JSON output before CI promotion.
* **`heretic`**: Aggressive community forks that raise projection strength $\beta$ or edit wider layer ranges. Expect higher schema drift under strict integer and boolean constraints unless validated against a regression suite.
* **`fast`**: Runtime and scheduling tier tuned for concurrent CI workers and multi-turn latency without shrinking weight precision.

## Underlying Mechanics

### 1. Why 39 BF16 Tensors Work While 4-Bit Expert Edits Drift

Across Ergo's 64 layers, the 256 routed experts per layer account for almost the entire weight footprint and are quantized to 4-bit **MXFP4**. Applying delicate low-rank updates on a 4-bit grid and requantizing introduces rounding noise that degrades coding logic stored inside the experts. Attention output projection matrices, by contrast, remain in 16-bit **BF16**. The public community recipe leaves all 256 MXFP4 routed experts byte-identical and modifies only 39 BF16 attention output projection tensors across layers 14 through 52.

Because Amazon Ergo supports both non-thinking and thinking inference modes, layer-wise activation probing reveals that the refusal axes triggered in those two modes diverge noticeably, with cosine similarity falling below $0.6$. Engineers therefore extract both the non-thinking refusal vector $\mathbf{v}_{\text{std}}$ and the thinking refusal vector $\mathbf{v}_{\text{think}}$ at each target layer, apply Gram-Schmidt orthogonalization to construct a 2D orthonormal basis $U = [\hat{\mathbf{u}}_1, \hat{\mathbf{u}}_2]$, map it through pre-residual layer normalization and per-channel scaling to obtain $\tilde{U}$, and compute the orthogonal projection in FP64 before rounding once back to BF16:

$$
W' = W - \beta \cdot \tilde{U}\tilde{U}^{\top} W
$$

Here $\beta$ controls projection strength ($\beta = 1$ removes the refusal subspace orthogonally, while $\beta > 1$ flips its sign).

The production trap is that **several hosted APIs do not actually serve the public 39-tensor BF16 checkpoint**. Some hosted builds apply a heavier internal edit touching shared experts and down-projections across all 256 MXFP4 routed experts in layers 18 through 55 (roughly 5.5% of 4-bit codes modified), or crank $\beta$ aggressively. Once edits enter 4-bit routed experts, strict integer and boolean typing inside `tool_calls` drifts. If a serving pool mixes multiple checkpoints under one model string, `system_fingerprint` flaps between consecutive calls.

### 2. The `626 GB` MXFP4 VRAM Floor & Privacy Tiering

Activating 55B parameters per token reduces compute FLOPs, not resident memory: all 1.1T weights must stay loaded in GPU HBM so any token can route to any expert across 64 layers. Public static weight footprints before 1M-context KV Cache and runtime activations start at **`626 GB` in MXFP4**, **`1.17 TB` in MXFP8**, and **`2.22 TB` in BF16**. Self-hosting requires at least an 8-GPU high-VRAM node, pays 64-layer All-to-All expert-parallel communication overhead (degrading to costly All-Reduce without high-speed RDMA), and burns idle VRAM during off-peak hours.

When routing workloads to hosted OpenAI-compatible endpoints instead, split privacy into two deliberate tiers:

* **Default Zero Data Retention (ZDR)**: Prompts and completions stay strictly in volatile memory during inference with zero disk persistence and zero training retention, adding no hardware encryption latency. Fit for routine plugin audits and anonymized manifests.
* **Optional TEE (Trusted Execution Environment) Hardware Isolation**: Locks inference context inside an encrypted enclave with remote attestation and encrypted PCIe bus verification so host operators cannot inspect plaintext memory. Reserve TEE strictly for proprietary source repositories, regulated datasets, or confidential architectures so public workloads never pay an avoidable Time-To-First-Token (TTFT) tax.

### 3. Three Silent Prefix Cache & Token Accounting Defects

Before trusting any endpoint in CI, guard against three defects that zero out `cached_tokens` and skew `usage.prompt_tokens`:

1. **Dynamic metadata at the top of `system`**: Prepending timestamps, commit hashes, or job IDs on line one invalidates block-level prefix hashing from token one. Move dynamic metadata to the tail of `user`.
2. **Unstable JSON key order inside `tools`**: Unsorted object keys alter serialized bytes and rendered prompt templates across runs. Enforce deterministic `sort_keys=True` serialization.
3. **Hidden prompt wrapping in multi-layer aggregation**: Multi-layer aggregation setups sometimes prepend undisclosed system instructions or swap the backend to a lightweight checkpoint with a different tokenizer vocabulary, causing returned `usage.prompt_tokens` to diverge from the official local tokenizer count.

## Reproducible Verification Harness (`scripts/ergo_eval_cli.py`)

The standalone CLI in [`scripts/ergo_eval_cli.py`](../scripts/ergo_eval_cli.py) uses only the Python standard library. Auditing legitimate **WebAssembly / WASI Plugin Capability & Host-Import Sandbox Manifests (`audit_wasi_manifest`)** across three turns, it enforces four CI gates and writes structured JSONL records:

1. **Client Prefix SHA-256 Digest & Zero Token Drift**: Computes a 12-character SHA-256 digest of the canonicalized `system` + `tools` prefix and asserts `Turn2_Determinism - Turn1_Cold == 0` for `usage.prompt_tokens` (printing `B/tok` for offline checks against the official local tokenizer).
2. **`system_fingerprint` Uniqueness**: Tracks unique fingerprints across all three turns to catch mixed backend builds.
3. **Prompt Cache Passthrough ($\eta$)**: Measures `cached_tokens / prompt_tokens` on `Turn3_WarmPrefix` while keeping the static WASI capability rubric intact.
4. **Strict Typed Schema Validation & Non-Zero CI Exit**: Validates enum bounds, positive integer `max_memory_pages` (guarding against Python's `bool` subclassing `int`), and boolean `blocks_plugin_load`, exiting with code `1` on any drift or schema regression.

```python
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
```

### Quick Run Commands

```bash
export LLM_API_KEY="your_api_key_here"

# Primary abliterated fast lane
python3 scripts/ergo_eval_cli.py \
  --endpoint https://api.origintensor.com/v1/chat/completions \
  --model deepseek-v4.1-flash-abliterated-fast \
  --out-jsonl ergo_eval_results.jsonl

# Secondary GLM abliterated lane
python3 scripts/ergo_eval_cli.py \
  --endpoint https://api.origintensor.com/v1/chat/completions \
  --model glm-5.3-flash-abliterated \
  --out-jsonl ergo_eval_results.jsonl
```

## Reference Testbed & Honest Engineering Limitations

When moving off niche community 1.1T mirrors onto stable production lanes spanning `deepseek-v4.1-flash-abliterated-fast`, `glm-5.3-flash-abliterated`, and `GLM-5.3-Flash-Uncensored`, **OriginTensor** is a clean reference testbed. Operated as a native open-source weights inference service exposing OpenAI-compatible endpoints, it covers hundreds of open-source models with native Prompt Cache discount passthrough, default Zero Data Retention (ZDR), optional TEE hardware-isolated compute instances, and `usage.prompt_tokens` verification against native open-source weights. Accounts run on pay-as-you-go billing with a low minimum deposit, with current per-model and cached pricing listed on its [`/pricing`](https://origintensor.com/en/pricing) page.

Before cutting production CI queues over, account for two concrete engineering trade-offs:

1. **Multi-year community peak-load telemetry is still maturing**: As a newer native open-source weights inference service, OriginTensor does not yet have multi-year public community stress-test datasets across every regional traffic peak. Run `scripts/ergo_eval_cli.py` under shadow traffic during your heaviest CI windows for several days to map actual P95/P99 latency curves and rate-limit thresholds before promoting it to your primary lane.
2. **Respect capacity boundaries and migration economics**: Lightweight abliterated fast models simplify operations and compress TCO for daily WASI sandbox auditing, static analysis, and concurrent tool calling, yet they do not share the raw parameter capacity of a 1T+ sparse MoE when stuffing an entire 1M-token monorepo into a single cross-module refactor. Likewise, if your stack runs tiny request volumes or relies heavily on proprietary closed-source features, avoid unnecessary migration; keep `TEE` strictly scoped to confidential payloads rather than public plugin manifests.

Open-weights license obligations, model availability, privacy isolation terms, and live rates are governed by the respective rights holders and the service agreement of the chosen inference provider. This harness and its WASI fixtures are intended strictly for lawful software engineering, sandbox capability auditing, and technical benchmarking.
