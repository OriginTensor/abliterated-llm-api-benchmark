# GLM-5.4-Abliterated Real-Sandbox Field Test · Summary Card

> **Read the complete engineering report (Loop Transformer fidelity, 12-case `unittest` traces, `allocator.py` & `alert_rules.py` diffs, 1000x580 vision PNG, 35K cache logs & 6 FAQs) on OriginTensor:**
> - **Official English Report**: https://origintensor.com/en/guides/glm-5-4-abliterated-benchmark
> - **中文完整报告**: https://origintensor.com/guides/glm-5-4-abliterated-benchmark
> - **Live Rates**: https://origintensor.com/en/pricing · [Cache Calculator](https://origintensor.com/tools/llm-cache-cost-calculator)

## Consolidated Real-Sandbox Scorecard (2026-12-25 · Live `unittest` + `n=4` Median/P90)

| Model ID (All ZDR) | W1 3-File `unittest` (12) | W2 Vision→Code (8) | W3 35K 4-Hop / Cache (`n=3`) | W4 K8s 429 & Anth | W5 Med TTFT / TPS |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **`glm-5.4-abliterated`** | `low`: 11/12 (`25.1s`)<br>**`high`: 12/12 (`80.9s` · \$0.0116)** | `low`: 2/8 (`14.8s`)<br>**`high`: 8/8 (`20.5s` · \$0.0048)** | **5/5 · 99.62%** (`0/3` drops) | **5/5 · PASS** (`5t`) | **0.998s** / 73.7 t/s |
| `glm-5.4` (official) | def: 11/12 (`17.0s`)<br>**`high`: 12/12 (`20.2s` · \$0.0124)** | **8/8** (`10.2s` · \$0.0063) | **5/5 · 99.19%** (`0/3` drops) | **5/5 · PASS** (`6t`) | 2.330s / 93.9 t/s |
| `glm-5.3-abliterated` | 11/12 (`35.3s` · `test_07`) | Text-only (`N/A`) | 5/5 · 99.10% (`T3 0%`) | **5/5 · PASS** (`5t`) | 1.212s / 64.9 t/s |
| `kimi-k3.1-pro-abliterated` | **12/12** (`34.5s` · \$0.0140) | **8/8** (`10.2s` · \$0.0052) | 5/5 · 94.64% (`32,768` cap) | **5/5 · PASS** (`5t`) | 1.896s / 54.8 t/s |
| `deepseek-v4.1-flash-1214-abliterated` | def 24K: `0/12` (`length`)<br>**`low`: 12/12 (`15.3s` · \$0.0109)** | **8/8 (`3.03s` · \$0.0023 #1)** | 5/5 · 99.53% (`T4 0%`) | **5/5 · PASS** (`7t`) | **0.494s / 608.0 t/s** |

- **Asymmetric `reasoning_effort` Law**: Dial `glm-5.4-abliterated` **UP** to `high` (`13/20 → 20/20`, fixing `test_07` & visual boolean inversion while staying **38.5% lower-cost** on output vs official `glm-5.4`); dial `deepseek-v4.1-flash-1214-abliterated` **DOWN** to `low` (`0/12` 24K truncation → #1 fastest `12/12` in `15.26s`).
- **Layer B Facts**: `glm-5.4-abliterated` emits `delta.reasoning_content` (official `glm-5.4` emits `delta.reasoning`) and passes all 6 `reasoning_effort` values (`omitted/low/medium/high/max/none`) with `HTTP 200`.

## Open-Source Verification Kit

- Zero-dependency runner: [`scripts/bench_glm54_abliterated.py`](../scripts/bench_glm54_abliterated.py) + [`scripts/bench_core.py`](../scripts/bench_core.py)
- Sanitized JSON, PNG fixture & manifest: [`benchmarks/data/glm54-abliterated-2026-12-25/`](../benchmarks/data/glm54-abliterated-2026-12-25/)
- Execution log: [`run.log`](../benchmarks/data/glm54-abliterated-2026-12-25/run.log)

```bash
python3 scripts/bench_glm54_abliterated.py --self-test
export ORIGINTENSOR_API_KEY="sk-your-key"
python3 scripts/bench_glm54_abliterated.py --out results.json --log-out run.log
```
