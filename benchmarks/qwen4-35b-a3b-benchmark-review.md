# Qwen4 35B-A3B 生产实测摘要（`qwen4-35b-a3b` / `qwen4-35b-a3b-uncensored`）

> **实测日期**：2026-12-05 · **测试网关**：`https://api.origintensor.com/v1`（实时汇率 `1 USD = ¥6.67`）  
> **官网完整评测**：[Qwen4 35B-A3B 深度实测报告（OriginTensor 官方指南）](https://origintensor.com/guides/qwen4-35b-a3b-benchmark-review)  
> **English Version**：[Qwen4 35B-A3B Production Benchmark Digest (EN)](../docs/qwen4-35b-a3b-benchmark-digest.md)  
> **复现脚本与脱敏原始数据**：[`scripts/bench_qwen4_35b_a3b.py`](../scripts/bench_qwen4_35b_a3b.py) ｜ [`benchmarks/data/qwen4-35b-a3b-2026-12-05.json`](./data/qwen4-35b-a3b-2026-12-05.json)
>
> 本文为 GitHub 精简数据摘要版，聚焦 37 条脱敏生产账本、关键避坑清单与可复现验证脚本；完整架构拆解、文风样本与最新实时单价请参阅 [OriginTensor 官方评测](https://origintensor.com/guides/qwen4-35b-a3b-benchmark-review) 与 [实时价目表](https://origintensor.com/pricing)。

---

## 核心实测结论（30 秒速览）

1. **输入单价新地板（冷启动已低于前代缓存命中价）**：`qwen4-35b-a3b`（FP8，35B 总参 / 3B 激活混合注意力 MoE，256K 上下文 / 32K 输出）实时定价为 **输入 ¥0.50/1M**（\$0.07425）、**缓读 ¥0.03/1M**（\$0.00495，93.3% 折扣且零写缓存费）、**输出 ¥3.30/1M**（\$0.495）。在 7.4K 前缀实测中，即便 `cached_tokens == 0`，其单轮账单（**¥0.003789**）依然比前代 `qwen3.6-35b-a3b` 命中 **99.5%** 缓存后的单轮费用（**¥0.004949**）低 **23.4%**。
2. **多副本缓存命中与降本实账**：同一 7,424 Token 手册连续发 5 轮，第 4 轮命中温热副本（`cached_tokens = 6,336`，命中率 **85.3%**），单轮总费用从 **¥0.003789** 骤降至 **¥0.000854**（降幅 **-77.5%**），连发命中率（~25%）与后台遥测均值（**28.2%**）一致。
3. **代码单测与 44K 长上下文表现**：Python `SlidingWindowRateLimiter` 8 项边界断言单测中，`qwen4-35b-a3b`（默认直出，**¥0.001107**）与 `qwen4-35b-a3b-uncensored`（NVFP4，**¥0.005216**）均拿到 **8/8 PASS**；在 **43,734 tokens** 审计日志双针检索中，首字仅 **2.04–3.02s**，3 项关键信息 **100% 精准召回**，总账单仅 **¥0.02245**。
4. **两条必须提前知晓的工程边界**：
   - **隐私边界（非 ZDR）**：`qwen4-35b-a3b` 与 `qwen4-35b-a3b-uncensored` 当前底层推理池均 **不支持 ZDR（零数据留存）**，已在价格表与控制台显式标黄提示 `⚠️ 不支持 ZDR`。涉密代码与企业隐私数据请改用支持 ZDR 的 `qwen3.6-35b-a3b`，或选用带硬件级 TEE 加密飞地的 `qwen3.6-35b-a3b-private` / `qwen3.8-27b-uncensored-private` / `deepseek-v4.1-flash-1017-private` / `amazon-ergo-1.0-private`。
   - **Agent 工具调用协议选型**：OpenAI `/v1/chat/completions` 下单工具、**并行双工具** 与 `response_format={"type": "json_object"}` 全部稳定通过；Anthropic `/v1/messages` 纯文本对话正常，但传入 `tools` 时模型会直接编造 JSON 文本而非输出标准 `tool_use` 块。用 `qwen4-35b-a3b` 跑 Agent 工具调用请统一走 OpenAI 端点。

---

## 生产实测数据总表（2026-12-05）

### 1. 实时价格与隐私规格对照（`1 USD = ¥6.67`）

| 站内模型 ID | 量化 / 架构 | 上下文 / 输出 | 输入（¥ / \$） | 缓存读（¥ / \$） | 输出（¥ / \$） | 隐私属性 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `qwen4-35b-a3b` | FP8 · 35B/3B MoE | 256K / 32K | ¥0.50（\$0.074） | ¥0.03（\$0.005） | ¥3.30（\$0.495） | ⚠️ 非 ZDR |
| `qwen4-35b-a3b-uncensored` | NVFP4 · 35B/3B MoE | 256K / 32K | ¥2.20（\$0.330） | ¥0.22（\$0.033） | ¥13.21（\$1.980） | ⚠️ 非 ZDR |
| `qwen3.6-35b-a3b` | 35B/3B MoE | 1M / 64K | ¥1.23（\$0.185） | ¥0.62（\$0.092） | ¥8.80（\$1.320） | ZDR 零留存 |
| `qwen3.6-35b-a3b-private` | TEE · 35B/3B MoE | 256K / 256K | ¥2.20（\$0.330） | ¥0.62（\$0.092） | ¥13.98（\$2.096） | Intel TDX TEE |

### 2. 流式速度、`reasoning_effort`、代码单测与 44K 检索

| 测试项 / 参数档位 | 结果 / 得分 | TTFT 首字 | 总耗时 | 解码 TPS | Tokens（入 / 出） | 实扣账单 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| 流式测速 3 轮（`qwen4-35b-a3b` 默认） | `stop`（3/3） | 0.92–1.96s | 4.20–5.27s | 105.9–177.2 | 75 / 397–407 | ¥0.00135–¥0.00139 |
| 流式测速 2 轮（`qwen4-35b-a3b-uncensored`） | `stop`（2/2） | 1.25–1.68s | 3.45–4.04s | 127.1–145.7 | 75 / 299–321 | ¥0.00411–¥0.00440 |
| 约束调度题（`default` / `none`） | 正确（10） | 1.49–2.36s | 6.70–7.01s | 122.7–156.1 | 190 / 677 | ¥0.002334 |
| 约束调度题（`reasoning_effort=low`） | 正确（10） | 1.19s | 11.66s | 159.8 | 189 / 1,674 | ¥0.005616 |
| 约束调度题（`medium` / `high`） | 正确（10） | 1.47–9.73s | 5.63–13.91s | 217.5–218.7 | 189 / 908 | ¥0.003095 |
| Python 限流器单测（`qwen4-35b-a3b` 默认） | **8/8 PASS** | 2.63s | 5.38s | 105.9 | 301 / 291 | **¥0.001107** |
| Python 限流器单测（`qwen4-35b-a3b` `medium`） | **8/8 PASS** | 5.67s | 14.82s | 220.5 | 300 / 2,016 | ¥0.006803 |
| Python 限流器单测（`qwen4-35b-a3b-uncensored`） | **8/8 PASS** | 1.67s | 4.77s | 111.6 | 301 / 345 | ¥0.005216 |
| Python 限流器单测（`qwen3.6-35b-a3b`） | **8/8 PASS** | 1.24s | 3.13s | 190.9 | 290 / 360 | ¥0.003522 |
| 44K 审计日志双针检索（Round 1） | **3/3 精准命中** | 3.02s | 4.83s | 133.6 | 43,734 / 241 | **¥0.022451** |

### 3. Prompt Cache 7.4K 前缀连发实扣账本

| 站内模型 ID | 轮次 | 命中 `cached_tokens` | 命中率 | 耗时 | 实扣人民币 | 省费幅度 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `qwen4-35b-a3b` | 轮 1–3 / 5（未命中） | 0 | 0% | 1.71–2.42s | ¥0.003789 | 基准 |
| `qwen4-35b-a3b` | **轮 4（命中温热副本）** | **6,336** | **85.3%** | **1.78s** | **¥0.000854** | **-77.5%** |
| `qwen4-35b-a3b-uncensored` | 轮 1–2（未命中） | 0 | 0% | 2.41–2.94s | ¥0.016768 | 基准 |
| `qwen4-35b-a3b-uncensored` | **轮 3（命中温热副本）** | **6,336** | **85.3%** | **2.27s** | **¥0.004215** | **-74.9%** |
| `qwen3.6-35b-a3b` | 轮 2（命中缓存） | 7,392 | 99.5% | 2.08s | ¥0.004949 | 较轮 1 降 46.9% |

### 4. 双协议与工具调用边界对照

| 测试场景 | 调用端点 | 实测结论 | 工程建议 |
| :--- | :--- | :---: | :--- |
| 单工具调用 | `/v1/chat/completions` | **PASS** | 参数准确；可能附带简短提示 `content`，按 `tool_calls` 优先解析即可 |
| 并行双工具调用 | `/v1/chat/completions` | **PASS** | 单轮稳定并行输出 2 个完整工具调用对象且 `content=""` |
| `response_format: json_object` | `/v1/chat/completions` | **PASS** | 直接返回纯净可解析 JSON（不传该参数则会包裹 Markdown 代码块） |
| 纯文本对话 | `/v1/messages` | **PASS** | HTTP 200，`stop_reason="end_turn"` |
| 带 `tools` 工具调用 | `/v1/messages` | **退化（避坑）** | 未返回 `tool_use` 块，直接输出伪造 JSON 文本；请改走 OpenAI 端点 |

---

## 一键本地复现

```bash
export ORIGINTENSOR_API_KEY="sk-your-key"
python3 scripts/bench_qwen4_35b_a3b.py --model qwen4-35b-a3b
```

想按自己的上下文长度估算多轮费用？可直接使用 [OriginTensor 在线长上下文与 Prompt Cache 账单计算器](https://origintensor.com/tools/llm-cache-cost-calculator)。
