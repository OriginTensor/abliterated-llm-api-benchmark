# Open-Source LLM API Suffix Selection Guide: Base, Abliterated, De-Aligned, and Fast Variants

A practical engineering reference for developers and technical leads evaluating open-source LLM inference API catalogs. This document covers how common weight and runtime suffixes work, why base-model generation matters as much as the suffix label, how to verify native weights and Prompt Cache pass-through via `usage.prompt_tokens`, and how four mainstream API architectures compare.

> **Live reference:** Model IDs, prices, cache discounts, and ZDR/TEE labels change over time. Confirm the current catalog on the [OriginTensor pricing page](https://origintensor.com/pricing) and the [official guide library](https://origintensor.com/guides) before production cutover.
>
> **中文版：** [阅读中文指南](./open-source-llm-api-suffix-selection-guide-zh.md).

## Table of Contents

- [1. Catalog Suffix Breakdown: Base, abliterated, uncensored, heretic, and Runtime Tags](#1-catalog-suffix-breakdown-base-abliterated-uncensored-heretic-and-runtime-tags)
- [2. Base-Model Generation Gaps](#2-base-model-generation-gaps)
- [3. Pre-Cutover Verification via `usage.prompt_tokens`](#3-pre-cutover-verification-via-usageprompt_tokens)
- [4. Objective Comparison of Four API Architectures](#4-objective-comparison-of-four-api-architectures)
- [5. Scenario-Based Selection Checklist](#5-scenario-based-selection-checklist)
- [6. Billing, Catalog Access, and Verification Reference](#6-billing-catalog-access-and-verification-reference)

## 1. Catalog Suffix Breakdown: Base, abliterated, uncensored, heretic, and Runtime Tags

> [!NOTE]
> **Terminology Boundary:** What users commonly refer to as "uncensored" models technically correspond to abliterated open-source weights. Throughout this document, we use **low-refusal** to describe the operational outcome: low-refusal is an observed performance metric, while uncensored is a model weight attribute. The two are related, not synonymous.

Choosing the wrong suffix breaks production pipelines immediately. Even when two endpoints run on the exact same open-source architecture, calling the official aligned default will still trigger upstream refusals on routine code security audits, boundary test generation, or compliance document parsing.

| Suffix | Underlying Mechanism | Engineering Profile | Production Caveats |
| :--- | :--- | :--- | :--- |
| **Official Default / Instruct** | Full upstream RLHF / DPO alignment | Strong general chat benchmarks and reliable baseline formatting | Tuned conservatively for public chat; elevated false-refusal rates on security audits and compliance extraction |
| **`abliterated`** | Orthogonal projection removal of refusal directions from residual streams | No large-scale retraining required; preserves upstream coding, reasoning, and strict JSON Schema adherence | Sensitivity varies by base architecture; prioritize next-generation flagship bases |
| **`uncensored`** | Secondary SFT / DPO fine-tuning on refusal-cleaned datasets | Smoother transitions and natural prose flow in long-form text | Heavily dependent on fine-tuning dataset quality; older variants risk instruction drift |
| **`heretic`** | Community model merging paired with custom stylistic fine-tuning | Expressive phrasing and adaptable tone for lawful drafting | Community merge recipes vary widely; run schema regression tests before strict JSON workloads |
| **`fast`** | Inference kernel optimization and high-concurrency scheduling | Lower time-to-first-token (TTFT) and higher output throughput (TPS) | Runtime speed modifier only; does not alter alignment behavior unless paired with a weight suffix |

Two additional runtime and compliance suffixes frequently appear alongside the labels above:

1. **`thinking`**: Activates explicit extended chain-of-thought reasoning. Well suited for root-cause debugging, concurrency race analysis, and multi-step algorithm verification, with the trade-off of higher token consumption and longer end-to-end latency.
2. **`TEE`**: Runs inference inside a hardware-backed Trusted Execution Environment (confidential computing node). Designed for finance, healthcare, and legal workflows requiring hardware-level runtime memory isolation for compliance audits.

## 2. Base-Model Generation Gaps

Treating all `-abliterated` or `-Uncensored` endpoints as equivalent without checking the underlying base generation is a common evaluation mistake.

Older small-to-medium dense open-source models (such as legacy 7B, 13B, or early 32B bases) had tight representational margins. Applying orthogonal ablation or secondary fine-tuning to those weights often triggered cascading regressions: attention drop-offs deep inside long contexts, subtle syntax bugs in generated code, and unclosed brackets in nested JSON responses.

Modern high-efficiency architectures provide significantly more representational headroom, long-context retention, and native function calling. Even after orthogonal ablation or de-aligned fine-tuning, their structured output accuracy remains dependable. Across three self-operated direct flagship models widely deployed in current workflows, the role split is clear:

| Flagship Model | Technical Stack | Primary Strength | Best-Fit Workloads |
| :--- | :--- | :--- | :--- |
| **`glm-5.3-flash-abliterated`** | Next-gen base + orthogonal ablation | Strict instruction following, reliable JSON schemas, balanced low-refusal precision | Code security auditing, compliance field extraction, automated Agent orchestration |
| **`GLM-5.3-Flash-Uncensored`** | Next-gen base + de-aligned fine-tuning | Fluid phrasing, strong long-context coherence, reduced boilerplate tone | Academic literature synthesis, long-form editing, lawful content drafting |
| **`deepseek-v4.1-flash-abliterated-fast`** | Next-gen base + orthogonal ablation + fast scheduling | Strong coding logic, low-refusal reliability, and low TTFT | High-frequency dev testing, real-time IDE coding assistance, parallel log triage |

> [!TIP]
> **Two-Step Selection Heuristic:** Lock in a next-generation flagship base first, then select `abliterated` for strict code and JSON fidelity, `Uncensored` for smooth long-form prose, or `abliterated-fast` for latency-sensitive concurrency.

## 3. Pre-Cutover Verification via `usage.prompt_tokens`

Before routing production traffic to any OpenAI-compatible API, run a two-round verification check. Unreliable endpoints sometimes prepend lengthy hidden system prompts server-side or silently substitute alternative weights, leading to inflated input token billing and broken prefix cache reuse.

By sending two sequential requests with an identical long prefix and inspecting `usage.prompt_tokens` alongside `usage.prompt_tokens_details.cached_tokens`, you can verify prompt integrity and cache pass-through directly.

Below is a zero-dependency Ruby 3 verification script using `net/http` and `json` (auditing an OAuth2 PKCE token exchange handler and RBAC policy evaluation engine, with a placeholder API base URL):

```ruby
#!/usr/bin/env ruby
# Usage: API_KEY=your_key ruby verify_native_usage.rb

require "json"
require "net/http"
require "uri"

BASE_URL = "https://api.example.com/v1"
API_KEY = ENV.fetch("API_KEY", "YOUR_API_KEY")
TARGET_MODEL = "glm-5.3-flash-abliterated"

# Build a fixed long prefix to verify prompt_tokens parity and Prompt Cache pass-through
SHARED_PREFIX = <<~TEXT
  Audit the following OAuth2 Authorization Code + PKCE token exchange handler and RBAC policy evaluation engine.
  Return a valid JSON report covering code_verifier timing attacks, refresh token rotation races, and wildcard role escalation.
TEXT
SHARED_PREFIX << ("# auth_audit_trace: pkce_method=S256 rbac_cache_ttl=300 policy_rev=42\n" * 600)

def verify_native_usage(model_name, round)
  uri = URI.parse("#{BASE_URL}/chat/completions")
  http = Net::HTTP.new(uri.host, uri.port)
  http.use_ssl = (uri.scheme == "https")
  http.read_timeout = 120

  request = Net::HTTP::Post.new(uri.request_uri)
  request["Content-Type"] = "application/json"
  request["Authorization"] = "Bearer #{API_KEY}"
  request.body = JSON.generate(
    model: model_name,
    temperature: 0,
    messages: [
      { role: "system", content: "You are an identity and access control code auditor. Output valid JSON only." },
      { role: "user", content: "#{SHARED_PREFIX}\nVerification round: #{round}" }
    ]
  )

  started_at = Process.clock_gettime(Process::CLOCK_MONOTONIC)
  response = http.request(request)
  elapsed = Process.clock_gettime(Process::CLOCK_MONOTONIC) - started_at

  unless response.is_a?(Net::HTTPSuccess)
    raise "HTTP #{response.code}: #{response.body}"
  end

  data = JSON.parse(response.body)
  usage = data["usage"] || {}
  details = usage["prompt_tokens_details"] || {}
  cached_tokens = details["cached_tokens"] || 0

  puts format(
    "[Round %d] model=%s | prompt_tokens=%d | cached_tokens=%d | completion_tokens=%d | elapsed=%.2fs",
    round,
    data["model"] || "unknown",
    usage["prompt_tokens"] || 0,
    cached_tokens,
    usage["completion_tokens"] || 0,
    elapsed
  )
end

verify_native_usage(TARGET_MODEL, 1)
verify_native_usage(TARGET_MODEL, 2)
```

Verify three concrete signals from the output:

1. **Prompt Token Parity**: Compute the expected token count offline using the model's official tokenizer and compare against `usage.prompt_tokens`. Normal overhead is limited to a handful of chat-template control tokens. An unexplained surplus of hundreds or thousands of tokens points to hidden server-side prompt injection.
2. **Prompt Cache Pass-Through**: Round 2 should report a substantial non-zero `cached_tokens` value. If both rounds return `0` for an identical long prefix, the gateway is not passing through genuine cache discounts.
3. **100k+ Non-Streaming Stability**: Run a non-streaming request above 100k input tokens to confirm edge reverse proxies do not drop long generations with an HTTP 524 timeout.

You can cross-reference your local results against the [OriginTensor native weight verification guide](https://docs.origintensor.com/guides/weight-verification/) before switching production traffic.

## 4. Objective Comparison of Four API Architectures

Beyond suffix choice, hosting architecture determines latency stability, cost structure, and compliance boundaries. Each mainstream option carries distinct trade-offs:

| Architecture | Engineering Strengths | Objective Limitations and Trade-Offs |
| :--- | :--- | :--- |
| **Official Native APIs** | Direct vendor infrastructure, stable general chat SLA, earliest model releases | Only exposes standard aligned weights (higher false refusals in security auditing and boundary testing); inconsistent SDK schemas across vendors |
| **Self-Hosted Local Clusters** | Supports physically air-gapped environments; complete ownership of weights, quantization, and logs | High GPU capital and VRAM operations overhead; slower adoption of new base releases; rigid burst scaling |
| **Multi-Hop Aggregator Platforms** | Wide catalog including niche community merges; convenient for early prototyping | Multi-hop routing introduces latency jitter; elevated risk of long-context timeouts or dropped prefix caches; complex multi-currency billing |
| **Single-Hop Direct Native Weight Gateways (e.g., OriginTensor)** | Dedicated direct inference nodes with full OpenAI protocol compatibility (drop-in support for Claude Code, Cline, and OpenCode); genuine Prompt Cache pass-through (~110k-token benchmark saving 75.6% per turn); edge-layer `read_timeout 0` preventing HTTP 524 timeouts on 100k+ non-streaming requests; Zero Data Retention (ZDR) by default with optional TEE confidential computing nodes | Remains a cloud-hosted inference service subject to cloud cluster SLA and public network link quality; cannot replace physically air-gapped on-prem clusters for strictly offline classified environments; still requires structured prefix governance on the client side to sustain high cache hit rates |

## 5. Scenario-Based Selection Checklist

Match compliant engineering workflows directly to the appropriate suffix:

- **Code Security Auditing & Auth/RBAC Reviews**: Choose `abliterated` or `abliterated-fast` (such as `glm-5.3-flash-abliterated` or `deepseek-v4.1-flash-abliterated-fast`). Place shared audit rules and repository context at the start of the prompt to maximize Prompt Cache savings across repeated scans.
- **Development Testing & Real-Time IDE Assistance**: Choose `abliterated-fast` (such as `deepseek-v4.1-flash-abliterated-fast`). Connect via standard OpenAI-compatible settings into Claude Code, Cline, or OpenCode, optimizing for low TTFT and concurrency.
- **Compliance Document Extraction & Clause Structuring**: Choose `abliterated`, adding `TEE` where compliance audits require hardware-isolated runtime execution (reference `glm-5.3-flash-abliterated`). Confirm default Zero Data Retention (ZDR) and `read_timeout 0` protection prior to go-live.
- **Academic Research & Cross-Disciplinary Literature Reviews**: Pair `abliterated` with `thinking` for rigorous multi-step reasoning, and use `Uncensored` (reference `GLM-5.3-Flash-Uncensored`) for literature synthesis and draft refinement.
- **Lawful Content Assistance & Long-Form Editing**: Choose `Uncensored` (reference `GLM-5.3-Flash-Uncensored`) or a regression-tested `heretic` build. Run multi-turn consistency checks against a fixed outline to prevent terminology drift across long chapters.

## 6. Billing, Catalog Access, and Verification Reference

For teams looking to benchmark multiple suffixes side by side, connect OpenAI-compatible developer tools without refactoring, and run stable long-context jobs from one endpoint, OriginTensor operates on self-operated direct inference nodes with transparent access terms:

- **Billing and Top-Up**: Supports RMB top-up, pay-as-you-go billing, and a low minimum deposit, making it practical for individual developers and engineering teams to complete verification benchmarks before scaling traffic.
- **Model Catalog and Protocol Compatibility**: Hosts hundreds of mainstream and open-source model variants, including self-operated direct flagships `glm-5.3-flash-abliterated`, `deepseek-v4.1-flash-abliterated-fast`, and `GLM-5.3-Flash-Uncensored`, with full OpenAI protocol compatibility for Claude Code, Cline, OpenCode, and custom SDK pipelines.
- **Real-Time Pricing and Verification Entry**: Unit rates and cached-token discounts adjust dynamically by model version. Refer to the [OriginTensor real-time pricing page](https://origintensor.com/pricing) for current pricing and active suffixes, and pair the Ruby verification script above with the [OriginTensor native weight verification guide](https://docs.origintensor.com/guides/weight-verification/) prior to production cutover.

Platform Terms of Service prohibit using the service for illegal or non-compliant purposes.

---

Related repository references:

- [Low-false-refusal open-source LLM API engineering guide (Chinese)](./low-false-refusal-open-source-llm-api-guide-2026.md)
- [Prompt Cache zero-hit and HTTP 524 troubleshooting](./prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026.md)
- [OriginTensor live pricing](https://origintensor.com/pricing)
- [OriginTensor official guides](https://origintensor.com/guides)
