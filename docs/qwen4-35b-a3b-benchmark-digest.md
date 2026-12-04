# Qwen4 35B-A3B Production Benchmark Digest (`qwen4-35b-a3b` / `qwen4-35b-a3b-uncensored`)

> **Benchmark Date**: 2026-12-05 · **Gateway**: `https://api.origintensor.com/v1` (FX `1 USD = ¥6.67`)  
> **Chinese Digest (GitHub)**: [中文实测摘要（`benchmarks/qwen4-35b-a3b-benchmark-review.md`）](../benchmarks/qwen4-35b-a3b-benchmark-review.md)  
> **Full Chinese Engineering Review**: [Qwen4 35B-A3B 深度实测报告（OriginTensor 官方指南）](https://origintensor.com/guides/qwen4-35b-a3b-benchmark-review)  
> **Reproducible Script & Sanitized Raw Dataset**: [`scripts/bench_qwen4_35b_a3b.py`](../scripts/bench_qwen4_35b_a3b.py) | [`benchmarks/data/qwen4-35b-a3b-2026-12-05.json`](../benchmarks/data/qwen4-35b-a3b-2026-12-05.json)
>
> *This GitHub document is a condensed, developer-first benchmark digest with raw telemetry and verification scripts. For full narrative analysis and real-time RMB pricing, refer to the [OriginTensor official review](https://origintensor.com/guides/qwen4-35b-a3b-benchmark-review) and [live pricing table](https://origintensor.com/pricing).*

---

## Key Empirical Takeaways

1. **Extreme input cost floor (even on cold cache misses)**: `qwen4-35b-a3b` (FP8, 35B total / 3B active hybrid-attention MoE, 256K ctx / 32K max out) is priced at **¥0.50 / 1M in** (\$0.07425), **¥0.03 / 1M cache read** (\$0.00495, 93.3% off, zero cache-write fee), and **¥3.30 / 1M out** (\$0.495). Even when `cached_tokens == 0`, a 7.4K-token request (**¥0.003789**) is still **23.4% cheaper** than `qwen3.6-35b-a3b` after a **99.5% cache hit** (**¥0.004949**).
2. **Cache hit behavior across stateless replicas**: In a 5-round burst with an identical 7,424-token prefix, round 4 landed on a warm replica (`cached_tokens = 6,336`, **85.3% hit**), dropping the total bill by **-77.5%** (**¥0.003789 → ¥0.000854**). Observed burst hit rate (~25%) aligns closely with live pool telemetry (**28.2%**).
3. **Coding & 44K long-context recall**: Both `qwen4-35b-a3b` (FP8) and `qwen4-35b-a3b-uncensored` (NVFP4) scored **8/8 PASS** on automated Python `SlidingWindowRateLimiter` boundary unit tests (**¥0.001107** in default mode). On a **43,734-token** audit log needle-in-a-haystack test, `qwen4-35b-a3b` achieved **100% recall** with **2.04–3.02s TTFT** for **¥0.02245**.
4. **Two critical engineering guardrails**:
   - **Privacy (`NO_ZDR`)**: Neither `qwen4-35b-a3b` nor `qwen4-35b-a3b-uncensored` currently supports verified Zero Data Retention (ZDR). Both are explicitly flagged `⚠️ 不支持 ZDR` in the OriginTensor pricing table and console. Use `qwen3.6-35b-a3b` (ZDR) or `-private` hardware TEE models (`qwen3.6-35b-a3b-private`, `qwen3.8-27b-uncensored-private`, `deepseek-v4.1-flash-1017-private`, `amazon-ergo-1.0-private`) for sensitive workloads.
   - **Protocol selection for Agent tool calling**: Use OpenAI `/v1/chat/completions` — single tool calls, **parallel dual tool calls**, and `response_format={"type": "json_object"}` all passed cleanly. On Anthropic `/v1/messages`, plain text chat works (HTTP 200), but passing `tools` caused the model to hallucinate a text JSON reply instead of emitting a `tool_use` block.

---

## Benchmark Tables (Production Telemetry, 2026-12-05)

### 1. Live Pricing & Privacy Matrix (`1 USD = ¥6.67`)

| Model ID | Quant / Arch | Context / Max Out | Input (CNY / USD) | Cache Read (CNY / USD) | Output (CNY / USD) | Privacy |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `qwen4-35b-a3b` | FP8 · 35B/3B MoE | 256K / 32K | ¥0.50 (\$0.074) | ¥0.03 (\$0.005) | ¥3.30 (\$0.495) | ⚠️ `NO_ZDR` |
| `qwen4-35b-a3b-uncensored` | NVFP4 · 35B/3B MoE | 256K / 32K | ¥2.20 (\$0.330) | ¥0.22 (\$0.033) | ¥13.21 (\$1.980) | ⚠️ `NO_ZDR` |
| `qwen3.6-35b-a3b` | 35B/3B MoE | 1M / 64K | ¥1.23 (\$0.185) | ¥0.62 (\$0.092) | ¥8.80 (\$1.320) | `ZDR` |
| `qwen3.6-35b-a3b-private` | TEE · 35B/3B MoE | 256K / 256K | ¥2.20 (\$0.330) | ¥0.62 (\$0.092) | ¥13.98 (\$2.096) | `Intel TDX TEE` |

### 2. Speed, `reasoning_effort`, Coding & 44K Recall

| Suite / Config | Score / Result | TTFT | Total Time | Decode TPS | Tokens (In / Out) | Actual Bill (CNY) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Streaming 3x (`qwen4-35b-a3b`, default) | `stop` (3/3) | 0.92–1.96s | 4.20–5.27s | 105.9–177.2 | 75 / 397–407 | ¥0.00135–¥0.00139 |
| Streaming 2x (`qwen4-35b-a3b-uncensored`) | `stop` (2/2) | 1.25–1.68s | 3.45–4.04s | 127.1–145.7 | 75 / 299–321 | ¥0.00411–¥0.00440 |
| Scheduling puzzle (`default` / `none`) | Exact (`10`) | 1.49–2.36s | 6.70–7.01s | 122.7–156.1 | 190 / 677 | ¥0.002334 |
| Scheduling puzzle (`reasoning_effort=low`) | Exact (`10`) | 1.19s | 11.66s | 159.8 | 189 / 1,674 | ¥0.005616 |
| Scheduling puzzle (`medium` / `high`) | Exact (`10`) | 1.47–9.73s | 5.63–13.91s | 217.5–218.7 | 189 / 908 | ¥0.003095 |
| Python `SlidingWindowRateLimiter` (default) | **8/8 PASS** | 2.63s | 5.38s | 105.9 | 301 / 291 | **¥0.001107** |
| Python `SlidingWindowRateLimiter` (`medium`) | **8/8 PASS** | 5.67s | 14.82s | 220.5 | 300 / 2,016 | ¥0.006803 |
| Python `SlidingWindowRateLimiter` (`-uncensored`) | **8/8 PASS** | 1.67s | 4.77s | 111.6 | 301 / 345 | ¥0.005216 |
| Python `SlidingWindowRateLimiter` (`qwen3.6-35b-a3b`) | **8/8 PASS** | 1.24s | 3.13s | 190.9 | 290 / 360 | ¥0.003522 |
| 44K Audit Log Needle-in-a-Haystack (R1) | **3/3 PASS** | 3.02s | 4.83s | 133.6 | 43,734 / 241 | **¥0.022451** |

### 3. Prompt Cache 5-Round Burst (`7,424` Prefix Tokens)

| Model ID | Round | Cached Tokens | Hit Rate | Latency | Actual Bill (CNY) | Savings |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `qwen4-35b-a3b` | R1–R3, R5 (cold) | 0 | 0% | 1.71–2.42s | ¥0.003789 | Baseline |
| `qwen4-35b-a3b` | **R4 (warm hit)** | **6,336** | **85.3%** | **1.78s** | **¥0.000854** | **-77.5%** |
| `qwen4-35b-a3b-uncensored` | R1–R2 (cold) | 0 | 0% | 2.41–2.94s | ¥0.016768 | Baseline |
| `qwen4-35b-a3b-uncensored` | **R3 (warm hit)** | **6,336** | **85.3%** | **2.27s** | **¥0.004215** | **-74.9%** |
| `qwen3.6-35b-a3b` | R2 (warm hit) | 7,392 | 99.5% | 2.08s | ¥0.004949 | -46.9% vs R1 |

### 4. Protocol & Structured Output Matrix

| Test Case | Endpoint | Result | Practical Note |
| :--- | :--- | :---: | :--- |
| Single tool call | `/v1/chat/completions` | **PASS** | Valid JSON args; may include short filler `content` alongside `tool_calls`. |
| Parallel dual tool calls | `/v1/chat/completions` | **PASS** | Emitted both tool calls cleanly in one turn (`content=""`). |
| `response_format={"type":"json_object"}` | `/v1/chat/completions` | **PASS** | Returns pure parseable JSON (omitting it wraps output in Markdown fences). |
| Plain text chat | `/v1/messages` | **PASS** | HTTP 200, `stop_reason="end_turn"`. |
| Tool calling (`tools` schema) | `/v1/messages` | **DEGRADED** | Hallucinated JSON text instead of `tool_use`. Use `/v1/chat/completions` for `qwen4-35b-a3b` agents. |

---

## Quick Reproduce

```bash
export ORIGINTENSOR_API_KEY="sk-your-key"
python3 scripts/bench_qwen4_35b_a3b.py --model qwen4-35b-a3b
```

Need to estimate your own multi-turn bill? Try the [OriginTensor Prompt Cache Cost Calculator](https://origintensor.com/tools/llm-cache-cost-calculator).
