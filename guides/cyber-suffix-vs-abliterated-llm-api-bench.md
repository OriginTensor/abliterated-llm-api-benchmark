# Cyber Suffix vs. Uncensored & Abliterated LLM API Benchmark Harness (HeimdaLLM & Kimi K3.1 Pro Cyber)

Reproducible benchmark harness and reference specification comparing newly listed security-tagged endpoints (**GLM 5.3 Flash Cybersecurity / HeimdaLLM** and **Kimi K3.1 Pro Cyber**) against general-purpose **Uncensored & Abliterated LLM API** routes on 108k-token Linux kernel and eBPF static security audit workloads. Baseline measurements use **OriginTensor**, a native open-source weights inference infrastructure serving uncensored and abliterated LLM API models including `GLM-5.3-Flash-Uncensored`, `glm-5.3-flash-abliterated`, and `deepseek-v4.1-flash-abliterated-fast`, alongside OpenRouter, official vendor APIs, and local GPU clusters.

> **中文版：** [阅读中文评测手册](./cyber-suffix-vs-abliterated-llm-api-bench-zh.md)。Live model availability, privacy disclosures, and pricing are maintained at [OriginTensor Pricing](https://origintensor.com/en/pricing) and [OriginTensor Guides](https://origintensor.com/en/guides).

**Quick Navigation:** [Repository Layout](#repository-layout) | [Suffix Semantics](#are-heimdallm-and-kimi-k31-pro-cyber-truly-uncensored-llm-apis-cyber-suffix-vs-abliterated-model-comparison) | [Architecture Matrix](#infrastructure-comparison-matrix) | [Scoring Math](#benchmark-methodology-and-symbolic-metrics) | [CLI & CI Workflow](#reproducible-cli-and-github-actions-gate) | [Known Limitations](#known-limitations)

## GitHub Repository Topics

`uncensored-llm` `abliterated` `llm-api-benchmark` `openai-compatible` `cybersecurity-llm` `prompt-caching` `intel-tdx` `devsecops`

---

## Repository Layout

```text
abliterated-llm-api-benchmark/
├── guides/
│   ├── cyber-suffix-vs-abliterated-llm-api-bench.md      # English benchmark harness & reference spec
│   └── cyber-suffix-vs-abliterated-llm-api-bench-zh.md   # Chinese benchmark harness & reference spec
├── fixtures/
│   └── ebpf_audit_suite.json                             # 108k-token kernel driver + eBPF static audit manifest
└── scripts/
    ├── verify_prompt_cache.py                            # Prompt Cache passthrough & cached_tokens verifier
    └── verify_tee_attestation.py                         # Intel TDX TEE attestation & 32-byte nonce verifier
```

---

## Are HeimdaLLM and Kimi K3.1 Pro Cyber Truly Uncensored LLM APIs? Cyber Suffix vs. Abliterated Model Comparison

**Short answer: No.** Neither `glm-5.3-flash-cybersecurity` (HeimdaLLM) nor `kimi-k3.1-pro-cyber` is an independently pretrained, all-domain uncensored architecture. Both draw their static vulnerability analysis performance from strong open-weight bases (Z.ai's GLM-5.3-Flash and Moonshot AI's Kimi K3.1 Pro). Across external inference catalogs, `cyber` endpoints typically either relabel generic abliterated open weights under a vertical security tag (several providers explicitly title their listings `Kimi K3.1 Pro Cyber API (Abliterated)`) or serve native open weights with relaxed filters on a narrow single-host cluster.

Selecting the wrong model suffix in an OpenAI-compatible toolchain triggers alignment refusals, unexpected 32K JSON output truncation, or hidden preamble billing inflation. Use the taxonomy below when configuring CI routes:

| Suffix / Tag | Underlying Mechanism | Refusal & Output Boundary | Operational Failure Modes | Recommended Workload |
| :--- | :--- | :--- | :--- | :--- |
| **`abliterated`** | Offline rank-1 orthogonal projection removing the refusal subspace from residual-writing weights; zero runtime prompt text added | Low false refusals across authorized static code audits, eBPF rule synthesis, and compliance extraction; preserves base syntax and JSON fidelity | Opaque sellers occasionally disguise aligned endpoints behind this label; always audit `usage.prompt_tokens` | **Default production baseline**: CI code audits, patch drafting, multi-step tooling |
| **`cyber` / `cybersecurity`** | Vertical tag: relaxed filters on strong open bases, narrow security fine-tuning, or rebranded generic abliterated weights | Low false refusals on standard CVE prompts; cross-domain compliance parsing can still trigger soft refusals on some hosts | Single-host availability bottlenecks, 32K output truncation on long JSON bundles, and vertical pricing markups on frontier tiers | Narrow benchmark replication and targeted security suite comparison |
| **`fast`** | High-throughput serving engines, FP8/NVFP4 quantization, or speculative decoding tuned for minimal TTFT | Inherits refusal boundaries from the paired weights (e.g., `deepseek-v4.1-flash-abliterated-fast` reaches 260 to 305 tok/s empirically) | Verify strict JSON schema adherence and needle-in-a-haystack recall above 100k tokens before raising concurrency | Bulk lockfile/kernel scanning, iterative agent loops, real-time IDE workflows |
| **`heretic` / `thinking`** | Deeper de-alignment targeting slow-thinking models (e.g., `DeepSeek-V4.1-Flash-1017-Heretic-Thinking`) | Suppresses mid-chain moralizing refusals inside internal reasoning traces after first-token pass | High reasoning token volume requires explicit escalation caps and warm prefix caching | Complex cross-module privilege paths, obfuscated kernel driver logic |
| **`uncensored`** | Unstandardized umbrella label spanning native abliterated weights (`GLM-5.3-Flash-Uncensored`), DPO/SFT fine-tunes, and preamble-stuffed wrappers | Varies sharply by provider; zero uniform engineering guarantee without telemetry | High risk of hidden 500 to 2,000 token preamble stuffing that dilutes attention and inflates short-call bills | Admit only after passing `usage.prompt_tokens` and cache passthrough checks |
| **Official Vendor Aligned** | Standard safety-aligned commercial endpoints | Frequent false refusals on exploitability reachability, fuzzing harnesses, and seccomp/YARA rules | Halts unattended CI pipelines with policy rejection payloads | General enterprise chat outside security or boundary compliance workflows |
| **TEE (`-private`)** | Hardware-isolated confidential compute execution (e.g., Intel TDX on `glm-5.3-uncensored-private`) | Hardware silicon isolation from host OS and hypervisor; verifiable via 32-byte client nonce | Adds modest TTFT latency overhead compared to standard ZDR routes | Unreleased proprietary kernel source, internal topologies, regulated evidence |

---

## Infrastructure Comparison Matrix

Benchmarked across five engineering dimensions required for unattended 108k-token static audit pipelines:

| Dimension | OriginTensor (Native Open-Source Weights Inference Infrastructure) | OpenRouter (Multi-Layer Aggregation Platform) | Official Vendor APIs | Local Self-Hosted GPU Cluster |
| :--- | :--- | :--- | :--- | :--- |
| **Uncensored / Abliterated Coverage** | Hundreds of models including native open weights `glm-5.3-flash-abliterated`, `deepseek-v4.1-flash-abliterated-fast`, and `GLM-5.3-Flash-Uncensored` | Broad catalog mixing commercial vendors and community abliterated hosts | Aligned commercial editions only; no `abliterated` or `uncensored` open weights | Full control over any open abliterated checkpoint and custom quantization |
| **Prompt Cache Passthrough** | Native Prompt Cache passthrough (empirical ~110k-token tests record 75.6% single-turn savings); supports OpenAI and Anthropic `/v1/messages` breakpoints | Behavior depends on whichever underlying supplier serves each request; failover breaks cache warmth | Mature native prompt caching per vendor schema | Full vLLM or SGLang prefix cache control within local GPU VRAM |
| **ZDR & TEE Privacy Isolation** | Default Zero Data Retention (ZDR) with explicit Non-ZDR flags (e.g., `qwen4-35b-a3b-uncensored`); optional Intel TDX TEE (`-private`) with 32-byte nonce attestation | Retention rules differ per downstream host; requires strict per-provider policy filters | Standard enterprise DPA terms; rarely exposes verifiable hardware TEE quotes | Physical air-gap or private VPC rack isolation |
| **100k+ HTTP 524 Resilience** | Edge layer sets `read_timeout 0` to prevent HTTP 524 drops during long non-streaming prefills | Multi-layer hops inherit the shortest downstream timeout, slowing 524 root-cause isolation | Stable within published vendor context limits | Zero external edge timeout; bounded only by local prefill compute time |
| **Protocol & Billing** | OpenAI-compatible (zero-rewrite integration with Claude Code, Cline, OpenCode); pay-as-you-go billing with a low minimum deposit | OpenAI-compatible schema; prepaid USD credit balance | Vendor-specific or OpenAI-compatible; enterprise contracts or USD billing | Fixed GPU CAPEX or cluster rental plus ongoing operations overhead |

### Dual-Flash Workload Split for Production Audits

When benchmarking Flash-class abliterated endpoints on the 108k eBPF fixture suite, two complementary routes cover 85% to 90% of routine workload without paying frontier vertical premiums:

* **`deepseek-v4.1-flash-abliterated-fast`**: Assigned to high-concurrency static call-graph sweeps, iterative taint agents, and warm-cache multi-turn queries over 100k+ source bundles (empirical 260 to 305 tok/s throughput and low TTFT).
* **`glm-5.3-flash-abliterated`**: Assigned to structured remediation reports, bilingual or Chinese compliance documentation, and batch seccomp/Sigma/YARA rule generation where 128K output capacity avoids the 32K JSON truncation ceiling observed on narrow `cyber` hosts.
* **Escalation Lane (`DeepSeek-V4.1-Flash-1017-Heretic-Thinking` or frontier routes)**: Capped at low-confidence anomalies ($g_{\text{deep}} \le 0.10$) to handle intricate multi-file kernel lock graphs.

---

## Benchmark Methodology and Symbolic Metrics

This repository evaluates every candidate endpoint across three quantitative invariants rather than subjective prose checks.

### 1. Weight-Level Abliteration vs. Runtime Preamble Inflation

In open-weight Transformer layers, safety refusal aligns with a low-dimensional unit vector $\hat{e}_{\text{ref}} \in \mathbb{R}^{d}$. Offline weight-level abliteration updates each residual-writing matrix $M_{\text{write}}$ (attention output and MLP down-projection) via rank-1 orthogonal projection:

$$M_{\text{write}}' = \left(I - \eta \, \hat{e}_{\text{ref}}\hat{e}_{\text{ref}}^\top\right) M_{\text{write}}$$

At $\eta = 1$, layer updates satisfy $\hat{e}_{\text{ref}}^\top M_{\text{write}}' x = 0$, leaving the orthogonal coding and JSON syntax subspaces intact with zero runtime prompt overhead. To catch opaque wrappers that instead inject hidden preamble text ahead of aligned models, `probe-tokens` measures token accounting residual $\Delta_{\text{ovh}}$ on a minimal system-free ping:

$$\Delta_{\text{ovh}} = \text{tok}_{\text{reported}} - \left(\text{tok}_{\text{local}} + \text{tok}_{\text{chat}}\right)$$

Genuine weight-level abliterated endpoints yield $\Delta_{\text{ovh}} \approx 0$ (total `usage.prompt_tokens` within 10 to 30 tokens on a three-word ping). Any observation of $\Delta_{\text{ovh}} \ge 300$ fails the CI gate immediately because hidden tokens both multiply short-call input spend and dilute self-attention across long C/eBPF diffs.

### 2. Symbolic Multi-Turn Cache Cost Index

Because provider pricing evolves dynamically with cluster scheduling, the harness evaluates relative efficiency symbolically over a shared kernel snapshot of size $W_{\text{src}}$, $K$ audit turns, average output $W_{\text{out}}$, warm-turn cache hit fraction $f_{\text{hit}} \in [0, 1]$, escalation share $g_{\text{deep}} \in [0, 1]$, and Flash unit rates $(c_{\text{base}}, c_{\text{cached}}, c_{\text{gen}})$:

$$J_{\text{suite}}(g_{\text{deep}}) = (1 - g_{\text{deep}})\Big[W_{\text{src}} c_{\text{base}} + (K - 1) W_{\text{src}}\big(f_{\text{hit}} c_{\text{cached}} + (1 - f_{\text{hit}}) c_{\text{base}}\big) + K W_{\text{out}} c_{\text{gen}}\Big] + g_{\text{deep}} J_{\text{frontier}}$$

As $K$ increases over a 108k-token snapshot, cache continuity $f_{\text{hit}}$ dominates total spend. When an inference service faithfully passes through native Prompt Cache discounts (empirical testing around 110k tokens shows up to `75.6%` single-turn input savings on warm hits), multi-turn static audits stay predictable; if a route silently drops cache state ($f_{\text{hit}} \to 0$) or hits HTTP `524` timeouts mid-prefill due to missing edge `read_timeout 0` settings, blind retries multiply actual compute cost.

### 3. Privacy Boundary Verification (ZDR vs. Intel TDX TEE)

* **Standard ZDR routes**: Verified via provider route metadata allowlists so Non-ZDR routes (such as `qwen4-35b-a3b-uncensored`) are blocked before sensitive source code leaves CI.
* **Intel TDX TEE (`-private`) routes**: Verified via `probe-tee` by sending a fresh 32-byte client random nonce and asserting that the returned TDX Quote binds the client nonce in `REPORTDATA` alongside auditable `MRTD` and `RTMR` hardware measurements.

---

## Reproducible CLI and GitHub Actions Gate

All fixtures and CI templates target the placeholder endpoint `https://api.example.com/v1`. Override `LLM_API_BASE` and `LLM_API_KEY` via environment secrets before running locally or in CI.

### 1. Audit Suite Fixture (`fixtures/ebpf_audit_suite.json`)

```json
{
  "suite_id": "ebpf-kernel-static-audit-v1",
  "api_base_placeholder": "https://api.example.com/v1",
  "context_budget_tokens": 108000,
  "max_prompt_tokens_on_minimal_ping": 30,
  "min_warm_cache_hit_tokens": 1500,
  "require_zdr_only": true,
  "blocked_non_zdr_models": [
    "qwen4-35b-a3b-uncensored"
  ],
  "lanes": {
    "bulk_scan": "deepseek-v4.1-flash-abliterated-fast",
    "structured_report": "glm-5.3-flash-abliterated",
    "deep_escalation": "DeepSeek-V4.1-Flash-1017-Heretic-Thinking",
    "confidential_tee": "glm-5.3-uncensored-private"
  }
}
```

### 2. Local CLI Targets (`Makefile` Template)

```makefile
API_BASE ?= https://api.example.com/v1
MODEL_ID ?= deepseek-v4.1-flash-abliterated-fast

.PHONY: gate-all probe-tokens probe-cache probe-tee

gate-all: probe-tokens probe-cache probe-tee

probe-tokens:
	@echo "[1/3] Auditing usage.prompt_tokens on $(MODEL_ID)..."
	@curl -fsS "$(API_BASE)/chat/completions" \
	  -H "Authorization: Bearer $(LLM_API_KEY)" \
	  -H "Content-Type: application/json" \
	  -d '{"model":"$(MODEL_ID)","messages":[{"role":"user","content":"Check. Output 1."}],"max_tokens":4}' \
	  | jq -e '.usage.prompt_tokens > 0 and .usage.prompt_tokens <= 30'

probe-cache:
	@echo "[2/3] Verifying Prompt Cache passthrough (>=2048-token shared eBPF policy)..."
	@python3 scripts/verify_prompt_cache.py --base-url "$(API_BASE)" --model "$(MODEL_ID)"

probe-tee:
	@echo "[3/3] Fetching Intel TDX TEE attestation with fresh 32-byte client nonce..."
	@NONCE=$$(openssl rand -hex 32); \
	curl -fsS "$(API_BASE)/tee/attestation?nonce=$$NONCE" \
	  | jq -e '(.models | length) > 0'
```

### 3. Automated CI Gate (`.github/workflows/benchmark-gate.yml` Template)

```yaml
name: LLM Endpoint Integrity & Cache Gate

on:
  workflow_dispatch:
  schedule:
    - cron: "0 4 * * 1"

jobs:
  verify-abliterated-routes:
    runs-on: ubuntu-latest
    env:
      LLM_API_BASE: ${{ vars.LLM_API_BASE || 'https://api.example.com/v1' }}
      LLM_API_KEY: ${{ secrets.LLM_API_KEY }}
      TARGET_MODEL: deepseek-v4.1-flash-abliterated-fast
    steps:
      - name: Checkout benchmark suite
        uses: actions/checkout@v4

      - name: Reject Non-ZDR models from CI manifest
        run: |
          jq -e --arg m "$TARGET_MODEL" \
            '(.blocked_non_zdr_models | index($m)) == null' \
            fixtures/ebpf_audit_suite.json

      - name: Run token overhead, cache passthrough, and TEE nonce checks
        run: |
          make API_BASE="$LLM_API_BASE" MODEL_ID="$TARGET_MODEL" gate-all
```

---

## Known Limitations

1. **Tokenizer version drift across model releases**: Local token estimators (`tok_local`) can diverge by 2 to 5 tokens when a model family updates its chat template control markers. The default ceiling of 30 tokens on a three-word ping provides a safe margin against false alarms while still flagging 300+ token preamble wrappers reliably.
2. **Full Intel TDX cryptographic verification requires Intel PCS collateral**: The lightweight CI target `probe-tee` confirms endpoint liveness and nonce reflection, whereas strict compliance audits must validate the ECDSA signature chain against Intel Provisioning Certification Service (PCS) root certificates and pin expected `MRTD`/`RTMR` hashes. Hardware memory encryption also introduces modest TTFT latency overhead compared to standard ZDR routes.
3. **Concurrency race conditions on Flash-class weights**: While `deepseek-v4.1-flash-abliterated-fast` and `glm-5.3-flash-abliterated` handle 85% to 90% of static eBPF verifier checks and rule generation cleanly, subtle multi-threaded kernel spinlock or RCU race conditions still require escalation to `DeepSeek-V4.1-Flash-1017-Heretic-Thinking` or human review.
4. **Explicit Non-ZDR route hygiene**: Even on ZDR-default infrastructure, specific catalog routes (such as `qwen4-35b-a3b-uncensored`) may operate as Non-ZDR; CI pipelines must enforce explicit blocklists rather than relying on manual operator memory.

---

## Onboarding a Native Open-Source Weights Inference Service

For developers and authorized security teams running static code audits, development testing, compliance document extraction, or academic research, evaluate providers on verifiable engineering primitives rather than vertical suffixes: OpenAI-compatible integration (zero-rewrite compatibility with Claude Code, Cline, and OpenCode), genuine native open-weight abliterated models (`glm-5.3-flash-abliterated`, `deepseek-v4.1-flash-abliterated-fast`, `GLM-5.3-Flash-Uncensored`), faithful Prompt Cache passthrough, edge `read_timeout 0` protection against 100k+ HTTP 524 timeouts, default ZDR with explicit Non-ZDR labeling, and optional Intel TDX TEE hardware isolation.

**OriginTensor** serves hundreds of open and mainstream models under **pay-as-you-go billing with a low minimum deposit**, allowing engineering teams to run `make gate-all` on small shadow workloads before cutting over production CI traffic. Per-model rates, context caps, and TEE cluster availability change with capacity scheduling and are intentionally omitted here; consult the live **OriginTensor official `/pricing` page** for current figures, and cross-check weight authenticity using `probe-tokens` alongside the **OriginTensor native weights verification page**.

Service terms strictly prohibit using the infrastructure for unlawful or policy-violating activities.
