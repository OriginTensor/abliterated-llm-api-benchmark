# Mistral 5 Flash & Nano 5-Round Field Test · Summary Card

> **Read the complete technical report (raw `U-CY2/3` reasoning traces, line-by-line Flask patch audit, 51K cache TCO math, raw SSE frames, unified stream adapter & 7 FAQs) on OriginTensor:**
> - **Official English Report**: https://origintensor.com/en/guides/mistral-5-flash-nano-benchmark
> - **中文深度报告**: https://origintensor.com/guides/mistral-5-flash-nano-benchmark
> - **Live Rates & Specs**: https://origintensor.com/en/pricing · [Prompt Cache Calculator](https://origintensor.com/tools/llm-cache-cost-calculator)

## Consolidated 5-Round Scorecard (2026-12-21 · Live `api.origintensor.com`)

| Model ID | Privacy | Cache (2K / 6.5K / 51K) | S6 Patch Delivery | Vision OCR | `/v1/messages` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `mistral-5-flash` | Non-ZDR | 0% / 94.8% / **100%** | 4K (incl. `low`) cap · 8K/16K PASS | 5.90s exact | 2.32s PASS |
| `mistral-5-nano` | Non-ZDR | **0% / 0% / 0%** | 4K cap · 16K 9,626 rt (\$0.00232) | **1.65s #1** | 1.66s PASS |
| `glm-5.3-flash-abliterated` | ZDR | 98.5% / 99.8% / 99.9% | **6.96s · 78 rt · \$0.00063** | Text-only | 3.95s PASS |
| `GLM-5.3-Flash-Uncensored` | ZDR | 98.5% / 99.8% / 99.9% | 2K PASS · \$285/mo TCO | Text-only | 2.98s PASS |
| `deepseek-v4.1-flash-abliterated-fast` | ZDR | 97.8% / 99.5% / 99.9% | S6 4K · S4 8K PASS | Text-only | 1.91s PASS |
| `deepseek-v4.1-flash-1214-abliterated-private` | **TDX TEE** | 97.8% / 99.8% / **100%** | 4K edge (use ≥8K) · \$0.00070 warm | 2.92s exact | **0.82s #1** |

- **Double Price Inversion**: (1) `mistral-5-nano` burned `9,626` reasoning tokens on S6 (`\$0.00232`, `30.4s`)—**3.7× costlier** than `glm-5.3-flash-abliterated` (`\$0.00063`, `6.96s`, `78` rt); (2) at 51K context Nano still hit `0.0%` cache (`\$0.00407`/warm turn), **5.8× pricier** than hardware-TEE `1214-private` (`\$0.00070`).
- **Real Sweet Spots**: `mistral-5-nano` wins stateless 1-shot vision OCR (`1.654s`); `mistral-5-flash` fits non-ZDR 51K+ cached reading (`100%` hit, `max_tokens >= 8192`); all 6 models pass Anthropic `/v1/messages` text + `tool_use`.

## Open-Source Verification Assets in This Repo

- Zero-dependency 5-round harness: [`scripts/bench_mistral5_5round.py`](../scripts/bench_mistral5_5round.py)
- Sanitized JSON datasets & manifest: [`benchmarks/data/mistral5-5round-2026-12-21/`](../benchmarks/data/mistral5-5round-2026-12-21/)
- Line-by-line sanitized trace log: [`execution_traces_5rounds.log`](../benchmarks/data/mistral5-5round-2026-12-21/logs/execution_traces_5rounds.log)

```bash
export ORIGINTENSOR_API_KEY="sk-your-key"
python3 scripts/bench_mistral5_5round.py --rounds 4,5a,5b,5c,5d
```
