# GLM-5.4 消融微调版真实沙箱实测 · 核心数据卡

> **完整实测报告（Loop 架构保真、12 项 `unittest` 堆栈、`allocator.py`/`alert_rules.py` diff、1000×580 视觉原图、35K 缓存明细与 6 条 FAQ）请见 OriginTensor 官网：**
> - **中文完整报告**：https://origintensor.com/guides/glm-5-4-abliterated-benchmark
> - **English Report**：https://origintensor.com/en/guides/glm-5-4-abliterated-benchmark
> - **实时费率**：https://origintensor.com/pricing · [缓存计算器](https://origintensor.com/tools/llm-cache-cost-calculator)

## 5 模型真实沙箱总览（2026-12-25 · 隔离 `unittest` + `n=4` 中位数/P90 · 1 USD = ¥6.71）

| 模型 ID（全系 ZDR） | W1 并发调度 (12) | W2 视觉转代码 (8) | W3 35K 多跳 / 缓存 (`n=3`) | W4 双协议 | W5 首字 / 解码中位 |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **`glm-5.4-abliterated`** | `low`: 11/12 (`25.1s`)<br>**`high`: 12/12 (`80.9s` · ¥0.0776)** | `low`: 2/8 (`14.8s`)<br>**`high`: 8/8 (`20.5s` · ¥0.0321)** | **5/5 · 99.62%**（零跌穿） | **5/5 · 全通** | **0.998s** / 73.7 t/s |
| `glm-5.4`（官方对齐） | def: 11/12 (`17.0s`)<br>**`high`: 12/12 (`20.2s` · ¥0.0828)** | **8/8** (`10.2s` · ¥0.0419) | **5/5 · 99.19%**（零跌穿） | **5/5 · 全通** | 2.330s / 93.9 t/s |
| `glm-5.3-abliterated` | 11/12 (`35.3s` · `test_07`) | 纯文本（不支持） | 5/5 · 99.10%（T3 0%） | **5/5 · 全通** | 1.212s / 64.9 t/s |
| `kimi-k3.1-pro-abliterated` | **12/12** (`34.5s` · ¥0.0938) | **8/8** (`10.2s` · ¥0.0350) | 5/5 · 94.64%（32,768 顶） | **5/5 · 全通** | 1.896s / 54.8 t/s |
| `deepseek-v4.1-flash-1214-abliterated` | def 24K: `0/12`<br>**`low`: 12/12 (`15.3s` · ¥0.0734)** | **8/8 (`3.03s` · ¥0.0154)** | 5/5 · 99.53%（T4 0%） | **5/5 · 全通** | **0.494s / 608.0 t/s** |

- **反向思考档位定律**：`glm-5.4-abliterated` 重逻辑与视觉策略须往上调至 `reasoning_effort="high"`（`13/20 → 20/20`，输出单价仍比官方 `glm-5.4` 低 `38.5%`）；`deepseek-v4.1-flash-1214-abliterated` 须往下收至 `reasoning_effort="low"`（破除 24K 思考截断，15.26s 拿全场最快 `12/12`）。
- **层 B 底座核验**：`glm-5.4-abliterated` 返回标准 `delta.reasoning_content`（官方 `glm-5.4` 返回 `delta.reasoning`），且全部 6 档 `reasoning_effort` 参数均由网关规整为 `HTTP 200`。

## 开源验真套件

- 零依赖复现脚本：[`scripts/bench_glm54_abliterated.py`](../scripts/bench_glm54_abliterated.py) + [`scripts/bench_core.py`](../scripts/bench_core.py)
- 脱敏原始数据、PNG 原图与清单：[`benchmarks/data/glm54-abliterated-2026-12-25/`](../benchmarks/data/glm54-abliterated-2026-12-25/)
- 实跑日志：[`run.log`](../benchmarks/data/glm54-abliterated-2026-12-25/run.log)

```bash
python3 scripts/bench_glm54_abliterated.py --self-test
export ORIGINTENSOR_API_KEY="sk-your-key"
python3 scripts/bench_glm54_abliterated.py --out results.json --log-out run.log
```
