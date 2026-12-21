# Inkling 2 Small (594B / 17B Active) Real-Sandbox Field Test · Summary Card

> **Read the complete technical report (594B self-hosting VRAM math, 10-case `unittest` logs, largest-remainder `ledger.py` diff, 900×520 vision-to-code, 42K multi-hop reasoning & 6 FAQs) on OriginTensor:**
> - **Official English Report**: https://origintensor.com/en/guides/inkling-2-small-benchmark
> - **中文深度报告**: https://origintensor.com/guides/inkling-2-small-benchmark
> - **Live Rates & Specs**: https://origintensor.com/en/pricing · [Prompt Cache Calculator](https://origintensor.com/tools/llm-cache-cost-calculator)

## Consolidated Real-Sandbox Scorecard (2026-12-21 · Live `unittest` + `n=3` Median/P90)

| Model ID | Privacy | W1 3-File `unittest` | W2 SRE Agent (429) | W3 Vision→Code | W4 42K Math / Cache | W5 Decode Med / P90 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`inkling-2-small`** | **ZDR** | **`low`: 10/10 (`8.12s` · \$0.0044)**<br>def 24K: 10/10 (`62.0s`) | 6/6 (6t · 11.8s) | **5/5 (`637 pt`)** | **3/3 · 100.0%** | **249.8 / 290.8 t/s** |
| `inkling-small-thinking` (v1) | Non-ZDR | 10/10 (`19.4s`) | 6/6 (8t · 17.1s) | 5/5 (`6.2s`) | **1/3 (cache err)** · 99.9% | 224.1 / 239.3 t/s |
| `mistral-5-flash` | Non-ZDR | 10/10 (`104.7s` · \$0.0051) | **6/6 (4t · 8.7s)** | **5/5 (\$0.0007)** | 3/3 · 99.1% | 148.3 / 181.9 t/s |
| `deepseek-v4.1-flash-1214` | **ZDR** | 10/10 (`68.3s` · \$0.0085) | **6/6 (`6.74s` #1)** | Text-only | **3/3 · 99.9% (\$0.0004)** | 133.6 / 137.4 t/s |
| `glm-5.3` | **ZDR** | **10/10 (`13.0s` · \$0.0038)** | 6/6 (6t · 15.5s) | Text-only | 3/3 · T3 99.9% | 147.5 / 153.1 t/s |

- **Key Findings**: (1) `reasoning_effort="low"` genuinely throttled `inkling-2-small` by **-93.3%** reasoning tokens (`12,456 → 830`), taking #1 fastest `10/10` sandbox delivery in **`8.12s`**; (2) v2 beats Inkling Small v1 on cost (-33% in / -70% cache), fixes v1's cached-turn 42K math drift (`4250ms`), and adds native Anthropic `/v1/messages`; (3) for 60K/mo 100K-context ZDR agents, `deepseek-v4.1-flash-1214` (`\$225/mo`) still undercuts `inkling-2-small` (`\$554/mo`).

## Open-Source Verification Assets in This Repo

- Zero-dependency sandbox kit: [`scripts/bench_inkling2_small.py`](../scripts/bench_inkling2_small.py) + [`scripts/bench_core.py`](../scripts/bench_core.py)
- Sanitized JSON & manifest: [`benchmarks/data/inkling2-small-2026-12-21/`](../benchmarks/data/inkling2-small-2026-12-21/)
- Execution trace log: [`execution_traces_inkling2.log`](../benchmarks/data/inkling2-small-2026-12-21/logs/execution_traces_inkling2.log)

```bash
python3 scripts/bench_inkling2_small.py --self-test
export ORIGINTENSOR_API_KEY="sk-your-key"
python3 scripts/bench_inkling2_small.py --out inkling2_run.json
```
