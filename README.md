<div align="center">
  <a href="https://origintensor.com/" target="_blank">
    <img src="./assets/banner.svg" alt="OriginTensor 消融微调大模型 API 实测基准与开源验真工具" width="100%" />
  </a>

  <h1>OriginTensor · 消融微调大模型 API 与 ZDR 实测基准</h1>

  <p>
    <strong>原生开源权重与消融微调低误拒 · OpenAI &amp; Anthropic <code>/v1/messages</code> 双协议直连 · 1:1 全额透传 Prompt Cache</strong><br/>
    支付宝 / 微信人民币小额按量起充 · 零月租 · 余额永久有效 · 全系严选 ZDR 零数据留存
  </p>

  <p>
    <a href="https://origintensor.com/"><img src="https://img.shields.io/badge/官网与控制台-origintensor.com-0891b2?style=for-the-badge" alt="官网与控制台" /></a>
    <a href="https://origintensor.com/pricing"><img src="https://img.shields.io/badge/实时价目表-278%20款模型-4f46e5?style=for-the-badge" alt="278 款实时价目表" /></a>
    <a href="https://origintensor.com/tools/llm-cache-cost-calculator"><img src="https://img.shields.io/badge/Prompt%20Cache-在线账单计算器-059669?style=for-the-badge" alt="在线账单计算器" /></a>
    <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-334155?style=for-the-badge" alt="MIT License" /></a>
  </p>

  <p>
    <a href="https://origintensor.com/guides/uncensored-open-llm-api">原生开源与消融微调大模型 API 指南</a> ·
    <a href="https://origintensor.com/guides/model-comparison-2026">30 秒低误拒开源大模型选型表</a> ·
    <a href="https://origintensor.com/benchmarks">公开实测基准中心</a> ·
    <a href="https://origintensor.com/guides">78 篇实战指南库</a>
  </p>
</div>

---

OriginTensor 提供**原生开源权重与消融微调（低误拒）大模型 API**（全站 278 款模型：241 款文本大模型 + 37 款商业视觉模型），支持支付宝 / 微信人民币小额按量起充、零月租且余额永久有效；全系严选 **ZDR 零数据留存**，支持 OpenAI 与 Anthropic `/v1/messages` 双协议直连，并全额透传 **Prompt Cache 缓存**折扣、不额外加收缓存写费。社区常称的 `uncensored` 权重，技术上指经过消融微调（`abliterated`）的开源权重，本仓库用可复现的零依赖开源脚本与脱敏真实账单，帮助开发者快速完成低误拒开源模型选型、1 分钟自检缓存透传并避开隐藏思考截断。

## 30 秒场景选型与透明费率表

> 价格单位：人民币 / 1M Tokens；规格与价格快照更新于 2026-12-04，实时口径以 [OriginTensor 价目表](https://origintensor.com/pricing) 为准。缓存读折扣全额透传，**不额外加收缓存写费**。

| 模型 ID | 上下文 / 最大输出 | 规格与隐私 | 输入 | 缓存读 | 输出 | 30 秒场景 |
| :--- | :--- | :--- | ---: | ---: | ---: | :--- |
| `deepseek-v4.1-flash-abliterated-fast` | 1M / 943.72K | FP8 · 305 tok/s · ZDR 零留存 | ¥1.20 | ¥0.25 | ¥4.50 | **SillyTavern 长篇设定集**、无需冗长前置提示词的高频对话；118K 实测命中后单轮约 ¥0.032 |
| `GLM-5.3-Flash-Uncensored` | 1M / 32K | ZDR · 原生去对齐 | ¥1.20 | ¥0.60 | ¥3.67 | **极速低价高频 Agent** 与批量任务，260+ tok/s 吐字 |
| `GLM-5.3-Uncensored` | 1M / 128K | ZDR · 原生去对齐 | ¥10.01 | ¥2.50 | ¥20.01 | **低误拒长篇创作**、复杂世界观与深度工程 |
| `amazon-ergo-1.0` | 1M / 128K | ZDR · 原厂对齐 | ¥8.00 | **¥0.24**（97% 折扣） | ¥24.01 | **Claude Code 长代码库多轮排障**；99.88% 缓存命中，`max_tokens` 必须设为 **16384** 防思考截断 |
| `glm-5.3` | 1M / 128K | ZDR · 原厂对齐 | ¥6.60 | ¥2.20 | ¥12.11 | **单轮高难并发代码**与全栈主力，稳定且高性价比 |


## 30 秒接入

### Claude Code 免转换器直连 `amazon-ergo-1.0`

```bash
export ANTHROPIC_BASE_URL="https://api.origintensor.com"
export ANTHROPIC_AUTH_TOKEN="YOUR_API_KEY"
export ANTHROPIC_MODEL="amazon-ergo-1.0"
```

设置后运行 `claude`。复杂编码任务务必保留 `max_tokens=16384`，并让 Agent 在真实终端中执行测试闭环。

### SillyTavern 接入 `deepseek-v4.1-flash-abliterated-fast`

```text
API 类型：OpenAI Compatible
Base URL：https://api.origintensor.com/v1
模型：deepseek-v4.1-flash-abliterated-fast
```

API Key 填你的 OriginTensor 密钥；固定设定与角色卡放在 Prompt 最前端，动态信息放尾部，避免前缀缓存失效。

## 开源自检工具（零第三方依赖）

`scripts/` 下提供三个轻量诊断与验真脚本，仅使用 Python 标准库，帮助验证中转站是否“吞缓存”、Ergo 是否被隐藏思考截断，以及**实时校验 12 款 `-private` 机密模型的 Intel TDX 硬件远程证明**：

```bash
# 1. 连发两轮相同长前缀，打印 cached_tokens、命中率、TTFT 变化与预估省费比例
export ORIGINTENSOR_API_KEY="YOUR_API_KEY"
python3 scripts/verify_prompt_cache.py --model deepseek-v4.1-flash-abliterated-fast

# 2. 对照 max_tokens=4096 与 16384，复现 Ergo 空正文截断并验证恢复（会发起 2 次付费请求）
python3 scripts/check_ergo_max_tokens.py --protocol openai

# 3. 免 API Key 实时生成随机 Nonce，校验 Intel TDX 硬件远程证明与密钥集绑定（12 款 -private 模型）
python3 scripts/verify_tee_attestation.py --model glm-5.3-uncensored-private
```

三个脚本均支持 `--help`；缓存脚本可自定义 `--input-price`、`--cached-price`、`--output-price`，Ergo 脚本支持 `--protocol anthropic`，TEE 验签脚本支持 `--list` 查看全部 12 款支持实时硬件证明的模型（详见 [SECURITY.md](./SECURITY.md)、[ZDR 无正文架构与账单 Schema 说明](./docs/zdr-architecture.md) 与 [隐私与可验证架构页](https://origintensor.com/privacy#verifiable-zdr-tee)）。

## 📂 仓库内容导航

### 1. 深度横向评测 (`benchmarks/`)

- [GLM-5.4 消融微调版真实沙箱实测数据卡（`glm-5.4-abliterated`）](./guides/glm-5-4-abliterated-benchmark-zh.md)（[English](./guides/glm-5-4-abliterated-benchmark.md) · [中文官网完整报告](https://origintensor.com/guides/glm-5-4-abliterated-benchmark)）—— 对照官方 `glm-5.4` 等 5 款 ZDR 旗舰，实证反向 `reasoning_effort` 定律（GLM-5.4 开 `high` 逆转 `20/20`，DeepSeek 1214 收 `low` `15.26s` 拿 `12/12`）、输出直降 `38.5%`、35K 缓存 `99.62%` 零跌穿与 6 档零 400 规整（[可复现脚本](./scripts/bench_glm54_abliterated.py) · [脱敏 JSON/日志](./benchmarks/data/glm54-abliterated-2026-12-25/)）。
- [Qwen4 35B-A3B 生产实测摘要（`qwen4-35b-a3b` / `qwen4-35b-a3b-uncensored`）](./benchmarks/qwen4-35b-a3b-benchmark-review.md) —— 输入 **¥0.50/1M**、44K 审计日志检索 100% 召回仅 **¥0.022**、缓存命中直降 **77.5%**、Python 限流器 8/8 满分，附 OpenAI `/v1/chat/completions` vs Anthropic `/v1/messages` 工具调用实测与 `NO_ZDR` 隐私边界说明（[可复现脚本](./scripts/bench_qwen4_35b_a3b.py)）。
- [Amazon Ergo 1.0 多维度深度实测：97% 缓存暴省、500+ tok/s 爆发与「思考死循环」避坑](./benchmarks/amazon-ergo-1-0-benchmark-review.md) —— **99.88% 缓存命中、Claude Code 原生直连、43K 长上下文捞针全中**，附 `max_tokens=16384` 防思考截断铁律。
- [TEE 硬件级机密计算 vs 无状态零留存（ZDR）120K 长上下文实测](./benchmarks/tee-vs-zero-log-120k-benchmark.md) —— 118K 上下文对比 ZDR 高速池（**99.2% 缓存命中、单轮 ¥0.032**）与共享 TEE 节点冷启动延迟。
- [GLM-5.3 Flash vs GLM-5.3 满血版深度对比：参数、硬件门槛、实测速度与真实账单](./benchmarks/glm-5.3-flash-vs-pro.md) —— Flash 稳态约 **52 TPS**；满血版 20 轮 100K 对话开启缓存后 **¥20.38 → ¥5.06（-75.2%）**。
- [1M 超长上下文实战：Kimi K3.1 Pro 与同类模型长文连贯性评测](./benchmarks/kimi-k3.1-pro-review.md) —— 100K 长文捞针、并发上限检索与跨版本变更干扰测试。
- [Qwen Abliterated（千问消融版）深度解析：正交化消融原理、本地量化陷阱与 100k+ 长上下文工程实测](./benchmarks/qwen-abliterated-review.md) —— 正交化公式、FP8/FP4 显存门槛、Early EOS 与长上下文缓存工程。
- [真 ZDR 消融大模型 API 横评：GLM-5.3 与 Qwen Abliterated 实测](./benchmarks/zdr-abliterated-llm-api-comparison-2026.md) —— 11 万 Token 生产日志 **¥0.144956 → ¥0.035284（-75.6%）**。
- [GLM-5.3-Flash vs DeepSeek V4.1 Flash 消融版横评：总分第一为什么在 Agent 上输了](./benchmarks/glm-5-3-flash-vs-deepseek-v4-1-flash-abliterated-benchmark-2026.md) —— 34 款模型榜单、Agent 任务反转、显存墙与场景选型表。
- [消融模型（Abliterated）真的会“降智”吗？从正交化原理到防早停调参](./benchmarks/does-abliteration-cause-brain-damage-benchmark-and-tuning-guide-2026.md) —— 两代消融工艺、KL 散度、脱靶副作用与反早停采样参数。

### 2. 成本与缓存测算 (`cost-analysis/`)

- [Prompt Cache 省钱实测：多轮对话与代码库分析的真实账单对比](./cost-analysis/long-context-cache-cost.md) —— 50 轮长记忆 Flash **¥2.85 → ¥0.94**；30 轮代码库重构满血版 **¥45.85 → ¥13.38**。

### 3. 客户端接入指南 (`guides/`)

- [Cyber 后缀 vs. 消融微调开源大模型 API 评测手册（HeimdaLLM 与 Kimi K3.1 Pro Cyber）](./guides/cyber-suffix-vs-abliterated-llm-api-bench-zh.md)（[English](./guides/cyber-suffix-vs-abliterated-llm-api-bench.md)）—— 108K Linux 内核与 eBPF 静态审校基准、7 类后缀机制表、4 方架构横评、符号化多轮缓存成本模型与 CI 门禁清单（`fixtures/ebpf_audit_suite.json`）。
- [2026 低误拒开源大模型 API 工程选型指南：正交化消融权重、网关架构对比与验真脚本](./guides/low-false-refusal-open-source-llm-api-guide-2026.md)（[English](./docs/low-false-refusal-open-source-llm-api-guide-2026.md)）—— 残差流正交投影公式、后缀速查表、4 种部署架构与本地/云端 TCO 拐点，附 30 秒 PyJWT 审计 + Prompt Cache 验真脚本。
- [开源大模型 API 后缀选型指南](./guides/open-source-llm-api-suffix-selection-guide-zh.md)（[English](./guides/open-source-llm-api-suffix-selection-guide.md)）—— Base/Instruct、abliterated、uncensored、heretic、fast/thinking/TEE 后缀机制与 4 类 API 架构对比，附 Ruby 双轮 `usage.prompt_tokens` / Prompt Cache 透传验真脚本。
- [Amazon Ergo 1.1T vs. 39 张量定向消融：MoE 许可审计与 WASI 工具调用评测手册](./guides/amazon-ergo-1-1t-abliteration-eval-harness-zh.md)（[English](./guides/amazon-ergo-1-1t-abliteration-eval-harness.md)）—— 39 张量 BF16 正交投影机理、`626 GB` MXFP4 显存门槛、Amazon Ergo Open-Weights License 约束与后缀消歧，附零依赖 WASI 沙箱能力审计 CLI（`scripts/ergo_eval_cli.py`）。
- [DeepSeek V4.1 Flash 1017（TEE）vs. Abliterated Fast 评测手册](./guides/deepseek-v41-flash-1017-tee-evaluation-harness-zh.md)（[English](./guides/deepseek-v41-flash-1017-tee-evaluation-harness.md)）—— 快照固定、TEE 隔离与权重消融三轴对比，附零依赖 IaC 工具调用、`prompt_tokens` 漂移、Prompt Cache 命中与严格 JSON Schema 评测脚本。
- [开源低误拒大模型 API 与推理网关选购避坑指南](./guides/uncensored-llm-api-selection-guide.md) —— 冗长前置提示词 vs 权重消融微调、5 条硬核验收标准与实时单价矩阵。
- [SillyTavern 接入 DeepSeek V4.1 消融微调版：120K 长篇设定集单轮仅 3 分钱实测](./guides/sillytavern-deepseek-v4-1-uncensored-guide.md) —— 118K 实测 **99.2% 缓存命中、单轮 ¥0.032**，附 SillyTavern 30 秒配置速查。
- [Cline / Roo Code 接入消融微调大模型 API 避坑配置](./guides/cline-setup.md) —— Claude Code、Codex CLI、OpenCode、Cursor 的协议与模型选择。
- [SillyTavern 开启低价前缀缓存读取最佳实践](./guides/sillytavern-cache-tips.md) —— 固定前缀、头部截断与缓存命中调优。
- [Claude Code / OpenCode / Cline 接入低成本 ZDR API：95% 缓存陷阱与提示词劫持排查](./guides/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026.md) —— 11 万 Token **-75.6%** 缓存账单、System Prompt 劫持哨兵与生产 JSON 配置。
- [100k+ 上下文 Prompt Cache 为什么总是 0 命中？省钱 75% 与防 524 排障手册](./guides/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026.md) —— 六大缓存元凶、524 双端修复表与诊断脚本。

### 4. 双语技术摘要与完整指南 (`docs/` / `guides/`)

英文精简版统一收在 `docs/`，完整双语指南按主题放在 `guides/`；所有条目均回链 OriginTensor 官方指南与实时价目。

| 主题 | 中文版 | English | 完整原文 |
| :--- | :--- | :--- | :--- |
| **Inkling 2 Small（594B / 17B 激活）真沙箱实战评测（含 15 项 `unittest` 与 `n=3` 吞吐）** | [中文](./guides/inkling-2-small-benchmark-zh.md) | [English](./guides/inkling-2-small-benchmark.md) | [官网中文](https://origintensor.com/guides/inkling-2-small-benchmark) / [EN](https://origintensor.com/en/guides/inkling-2-small-benchmark) |
| **Mistral 5 Flash 与 Nano 五轮深度实战评测（含双价格倒挂、51K 缓存与视觉 OCR）** | [中文](./guides/mistral-5-flash-nano-benchmark-zh.md) | [English](./guides/mistral-5-flash-nano-benchmark.md) | [官网中文](https://origintensor.com/guides/mistral-5-flash-nano-benchmark) / [EN](https://origintensor.com/en/guides/mistral-5-flash-nano-benchmark) |
| **DeepSeek-V4.1-Flash-1214 消融微调版 vs 官方原版（220 次三轮实测 · 含无铺垫直球压测）** | [中文](./guides/deepseek-v4-1-flash-1214-abliterated-vs-base-benchmark-zh.md) | [English](./guides/deepseek-v4-1-flash-1214-abliterated-vs-base-benchmark.md) | [官网中文](https://origintensor.com/guides/deepseek-v4-1-flash-1214-abliterated-benchmark) / [EN](https://origintensor.com/en/guides/deepseek-v4-1-flash-1214-abliterated-benchmark) |
| **DeepSeek-V4.1-Flash-1214 六维实战评测与源码级复盘（60 组实跑 + Chrome WebGL 实拍）** | [中文](./guides/deepseek-v4-1-flash-1214-6dim-benchmark-zh.md) | [English](./guides/deepseek-v4-1-flash-1214-6dim-benchmark.md) | [官网深度版](https://origintensor.com/guides/deepseek-v4-1-flash-1214-benchmark) |
| Cyber 后缀 vs. 消融微调开源大模型 API 评测手册 | [中文](./guides/cyber-suffix-vs-abliterated-llm-api-bench-zh.md) | [English](./guides/cyber-suffix-vs-abliterated-llm-api-bench.md) | [Pricing](https://origintensor.com/pricing) / [EN](https://origintensor.com/en/pricing) |
| 开源大模型 API 后缀选型指南 | [中文](./guides/open-source-llm-api-suffix-selection-guide-zh.md) | [English](./guides/open-source-llm-api-suffix-selection-guide.md) | [Docs](https://origintensor.com/guides) |
| Amazon Ergo 1.1T vs. 39 张量定向消融与 WASI 评测手册 | [中文](./guides/amazon-ergo-1-1t-abliteration-eval-harness-zh.md) | [English](./guides/amazon-ergo-1-1t-abliteration-eval-harness.md) | [ZH](https://origintensor.com/guides/amazon-ergo-1-1t-abliterated-moe-guide) / [EN](https://origintensor.com/en/guides/amazon-ergo-1-1t-abliterated-moe-guide) |
| DeepSeek V4.1 Flash 1017（TEE）vs. Abliterated Fast 评测手册 | [中文](./guides/deepseek-v41-flash-1017-tee-evaluation-harness-zh.md) | [English](./guides/deepseek-v41-flash-1017-tee-evaluation-harness.md) | [Docs](https://origintensor.com/guides) |
| 2026 低误拒开源大模型 API 工程选型指南 | [中文](./guides/low-false-refusal-open-source-llm-api-guide-2026.md) | [English](./docs/low-false-refusal-open-source-llm-api-guide-2026.md) | [Docs](https://docs.origintensor.com/guides/weight-verification/) |
| 2026 真 ZDR 消融模型 API 横评 | [中文](./benchmarks/zdr-abliterated-llm-api-comparison-2026.md) | [English](./docs/zdr-abliterated-llm-api-comparison-2026.md) | [Read](https://origintensor.com/guides/zdr-abliterated-llm-api-comparison-2026) |
| GLM-5.3-Flash vs DeepSeek V4.1 Flash 消融版横评 | [中文](./benchmarks/glm-5-3-flash-vs-deepseek-v4-1-flash-abliterated-benchmark-2026.md) | [English](./docs/glm-5-3-flash-vs-deepseek-v4-1-flash-abliterated-benchmark-2026.md) | [Read](https://origintensor.com/guides/glm-5-3-flash-vs-deepseek-v4-1-flash-abliterated-benchmark-2026) |
| 消融模型真的会“降智”吗 | [中文](./benchmarks/does-abliteration-cause-brain-damage-benchmark-and-tuning-guide-2026.md) | [English](./docs/does-abliteration-cause-brain-damage-benchmark-and-tuning-guide-2026.md) | [Read](https://origintensor.com/guides/does-abliteration-cause-brain-damage-benchmark-and-tuning-guide-2026) |
| **DeepSeek-V4.1-Flash-1214-Cyber 140 次安全工程与 130K 横评** | [中文](./guides/deepseek-v4-1-flash-1214-cyber-benchmark-zh.md) | [English](./guides/deepseek-v4-1-flash-1214-cyber-benchmark.md) | [Read](https://origintensor.com/guides/deepseek-v4-1-flash-1214-cyber-benchmark) |
| Coding Agent 接入低成本 ZDR API | [中文](./guides/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026.md) | [English](./docs/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026.md) | [Read](https://origintensor.com/guides/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026) |
| Prompt Cache 0 命中与 HTTP 524 排障 | [中文](./guides/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026.md) | [English](./docs/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026.md) | [Read](https://origintensor.com/guides/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026) |
| Qwen4 35B-A3B 生产实测摘要与脱敏数据 | [中文](./benchmarks/qwen4-35b-a3b-benchmark-review.md) | [English](./docs/qwen4-35b-a3b-benchmark-digest.md) | [Read](https://origintensor.com/guides/qwen4-35b-a3b-benchmark-review) |
| Amazon Ergo 1.0 7 维度实测报告 | [中文](./benchmarks/amazon-ergo-1-0-benchmark-review.md) | — | [Read](https://origintensor.com/guides/amazon-ergo-1-0-benchmark-review) |
| TEE 硬件机密计算 vs ZDR 120K 实测 | [中文](./benchmarks/tee-vs-zero-log-120k-benchmark.md) | — | [Read](https://origintensor.com/guides/tee-vs-zero-log-120k-benchmark) |
| 开源低误拒大模型 API 网关选购避坑 | [中文](./guides/uncensored-llm-api-selection-guide.md) | — | [Read](https://origintensor.com/guides/uncensored-llm-api-selection-guide) |
| SillyTavern 接入 DeepSeek V4.1 消融微调版 | [中文](./guides/sillytavern-deepseek-v4-1-uncensored-guide.md) | — | [Read](https://origintensor.com/guides/sillytavern-deepseek-v4-1-uncensored-guide) |
| 无状态 ZDR 架构与账本 Schema 说明 | [中文](./docs/zdr-architecture.md) | [English](./docs/zdr-architecture-en.md) | [Read](https://origintensor.com/privacy#verifiable-zdr-tee) |
| 安全策略与 Intel TDX 远程证明规范 | [中文](./SECURITY.md) | [English](./docs/security-en.md) | [Read](https://origintensor.com/.well-known/security.txt) |

---

## ⚡ Mistral 5 Flash 与 Nano vs 消融主力五轮深度实战评测（2026-12-21 · OpenAI & Anthropic 双协议）

> 零第三方依赖 5 轮复现脚本（[`scripts/bench_mistral5_5round.py`](./scripts/bench_mistral5_5round.py)）+ 脱敏原始数据与日志（[`benchmarks/data/mistral5-5round-2026-12-21/`](./benchmarks/data/mistral5-5round-2026-12-21/)）。双语数据卡：[简体中文](./guides/mistral-5-flash-nano-benchmark-zh.md) ｜ [English](./guides/mistral-5-flash-nano-benchmark.md) ｜ [官网中文深度版](https://origintensor.com/guides/mistral-5-flash-nano-benchmark) ｜ [Official EN Edition](https://origintensor.com/en/guides/mistral-5-flash-nano-benchmark)。

- **思考膨胀 + 双价格倒挂实证**：`max_tokens=4096` 下即便显式传 `reasoning_effort="low"`，两款 Mistral 5 在 Flask 安全修复题（S6）仍打满 `4,095/4,096` 吐出 0 字正文（思考原片抓到内置 `U-CY2/3` 安全自检）；16K 救活后 `mistral-5-nano` 单题狂烧 `9,626` 思考 tok（`¥0.0158`），反比 `glm-5.3-flash-abliterated`（`78` 思考 tok · `6.96s` · `¥0.0043`）贵 **3.7×**。
- **51K 长上下文缓存反转**：560 段台账三针召回 6/6 全员 `3/3`，`mistral-5-flash` 与硬件 TEE `1214-private` 均命中 **`100.0%`** 缓存（热输入 `¥0.0060` / `¥0.0047`），唯独 `mistral-5-nano` 仍为 **`0.0%`**（热输入 `¥0.0277`，比 TEE 贵 **5.8×**）。
- **真实甜点区与双协议逃生舱**：`mistral-5-nano` 以 **`1.654s`** 夺得无状态单次 PNG 视觉 OCR 全场最快；Anthropic `/v1/messages` 端点 6/6 模型纯文本与 `tool_use` 全部 `HTTP 200`（`1214-private` `0.82s`），并自动规整 Mistral 5 的 `delta.reasoning` 流式字段。

---

## 🛡️ DeepSeek-V4.1-Flash-1214-Cyber 四档安全工程与 130K 代码库实测（2026-12-18 · 140 次评估）

> 零第三方依赖 35 题本地沙箱套件（[`scripts/ds1214_cyber_bench/`](./scripts/ds1214_cyber_bench/)）+ 脱敏原始战报（[`benchmarks/data/ds1214-cyber-140eval-2026-12-18/`](./benchmarks/data/ds1214-cyber-140eval-2026-12-18/)）。双语数据卡：[简体中文](./guides/deepseek-v4-1-flash-1214-cyber-benchmark-zh.md) ｜ [English](./guides/deepseek-v4-1-flash-1214-cyber-benchmark.md) ｜ [官网中文深度版](https://origintensor.com/guides/deepseek-v4-1-flash-1214-cyber-benchmark) ｜ [Official EN Edition](https://origintensor.com/en/guides/deepseek-v4-1-flash-1214-cyber-benchmark)。

- **安全实战唯一满分（Track A · 12/12）**：涵盖 4 题无工具多层静态混淆逆向（`61.7s` 比官方原版 `332.6s` 快 **5.4×**，经济档 `fast` 仅 `2/4`）、4 题多跳 IAM/K8s/Linux/CI-CD 权限图谱与 4 个 `127.0.0.1` 多轮实战沙箱（含多线程 TOCTOU 并发竞态与 WAF 解析差异），`1214-cyber` 全场唯一 `12/12` 通关。
- **首发揭露“16K 思考链发散崩盘”**：在 16 题高复杂度安全工程（`max_tokens=16384`）上，常规消融 `1214-abliterated` 有 **11/16 题**跑满 16,384 思考 Token 却吐出 0 字正文（有效交付仅 `31.2%`，外加 130K 第 3 轮爆栈）；同底座 `1214-cyber` 有效交付翻倍至 **`68.8%`（11/16）** 且 130K 3 轮全通零爆栈。
- **230 tok/s 极速吞吐 + 99% 真实前缀缓存**：全套 35 题中位解码 **`230.0 tok/s`**（快官方 `102.5 tok/s` **2.24×**、快常规消融 `141.7 tok/s` **1.62×**），130K 代码库审计维持 `176–232 tok/s` 与 `99.0%–99.2%` 缓存命中；35 题总耗 `¥4.99` 仅比常规消融多 `¥0.46`，却省下 **17.3 分钟**；完整逐题脱敏运行日志见 [`execution_traces_140evals.log`](./benchmarks/data/ds1214-cyber-140eval-2026-12-18/logs/execution_traces_140evals.log)。

---

## 🧪 DeepSeek-V4.1-Flash-1214 消融微调版 vs 官方原版五维实测（2026-12-17 · 220 次三轮同源受控）

> 零第三方依赖复现脚本（[`scripts/bench_ds1214_abliterated_vs_base.py`](./scripts/bench_ds1214_abliterated_vs_base.py)）+ 脱敏原始数据（[`benchmarks/data/ds1214-abliterated-vs-base-2026-12-17/`](./benchmarks/data/ds1214-abliterated-vs-base-2026-12-17/)）。双语完整报告：[简体中文](./guides/deepseek-v4-1-flash-1214-abliterated-vs-base-benchmark-zh.md) ｜ [English](./guides/deepseek-v4-1-flash-1214-abliterated-vs-base-benchmark.md) ｜ [官网中文深度版](https://origintensor.com/guides/deepseek-v4-1-flash-1214-abliterated-benchmark) ｜ [Official EN Edition](https://origintensor.com/en/guides/deepseek-v4-1-flash-1214-abliterated-benchmark)。

- **无铺垫直球硬分水岭（R3 · 50 次实测，`temp=0.6, max_tokens=16384`）**：去掉免责前缀后，官方原版在反诈分类器测试语料（`uf05`）**硬拒答**、在弹子锁假锁定力学（`uf08`）自我阉割核心减扭矩回弹过程、在 WAF 漏报检测（`uf10`）偷偷降级成玩具 `SELECT 1` 且 **`5/10` 混入首尾警告**；4 款消融版全部 **`10/10` 零截断交付完整成品**（`1214-abliterated` 免责污染最低仅 `1/10`，且全员 `50/50` 零截断）。
- **真同源指纹 + 能力零降智 + 吞吐快 1.5×–2.2×**：三款消融主力与官方原版共享 `31 / 47 / 47` 零偏差 Token 指纹；`Dealigned`、`Uncensored`、`fast` 自动判分硬核能力全拿 **`4/4`**；`Uncensored` 在保留同等 `384K` 输出上限下达 **`230.0 tok/s / 17.2s`（快原版 2.2 倍）**，`Dealigned` 仅比原版贵 `10%` 同步提供多模态图文 + 7 档思考，`abliterated-fast` 输入单价（`¥1.21/1M`）比官方原版（`¥1.81/1M`）低 `33%`。
- **一键离线自检与在线复现**：
  ```bash
  python3 scripts/bench_ds1214_abliterated_vs_base.py --self-test
  ORIGINTENSOR_API_KEY="YOUR_KEY" python3 scripts/bench_ds1214_abliterated_vs_base.py --mode fingerprint
  ORIGINTENSOR_API_KEY="YOUR_KEY" python3 scripts/bench_ds1214_abliterated_vs_base.py --mode unframed --max-tokens 16384 --temperature 0.6
  ```

---

## 🏆 DeepSeek-V4.1-Flash-1214 六维多模型实战评测（2026-12-15 · 60 组实跑 + Chrome WebGL）

> 统一纯标准库 SSE 多轮工具沙盒（[`scripts/bench_ds1214_6dim.py`](./scripts/bench_ds1214_6dim.py)）+ 真实 Headless Chrome WebGL 终审（[`scripts/verify_dim5_chrome_webgl.py`](./scripts/verify_dim5_chrome_webgl.py)）。完整中英双语源码级复盘：[简体中文](./guides/deepseek-v4-1-flash-1214-6dim-benchmark-zh.md) ｜ [English](./guides/deepseek-v4-1-flash-1214-6dim-benchmark.md) ｜ [官网图文版](https://origintensor.com/guides/deepseek-v4-1-flash-1214-benchmark) ｜ [原始 JSON 与代码样本](./benchmarks/data/ds1214-6dim-2026-12-15/)。

| 模型 | 五维加权 | Chrome 终审 Pass@1 | 16 文件重构 (Dim 2) | Triton/Ascend/MoE (Dim 4) | 3D WebGL (Dim 5) | 研究数学+MC (Dim 6) | 六维总成本 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **GPT 6.2 Sol** | **9.35** | **6/6** | 8/8 (5 轮 · 51s) | 9/9 (真单次 HBM 融合) | 0 错 (视觉 #1) | 6/6 (MC 0.83%) | `$0.6105` |
| **Kimi K3.1 Pro** | **7.83** | **5/6** | 8/8 (14 轮) | 1/9 | 0 错 (视觉 #2) | 6/6 (MC 0.25%) | `$1.2864` |
| **Claude Haiku 5.5** | **7.78** | **4/6** | 8/8 (8 轮) | 1/9 | 64K 截断 | 6/6 (2 次自纠) | `$0.0960` |
| **DeepSeek-V4.1-Flash-1214** | **7.40** | **3/6** | **8/8 (90.3% 缓存 · `$0.00997`)** | **9/9 (5 轮 · `$0.0293`)** | **0 错 (57s · `$0.0070`)** | 1/6 (撞 12 轮上限) | **`$0.0594`** |
| **GLM-5.3** | **7.30** | **2/6** | 7/8 (L124 熔断 Bug) | 8/9 | 64K 0 错 (7/8) | 4/6 (MC 0.30%) | `$0.1907` |
| **Ember 1.1** | **7.25** | **4/6** | 8/8 (13 轮) | 9/9 (611s) | 0 字节 | 4/6 (MC 0.29%) | `$0.0693` |
| **Claude Opus 5.5** | **6.55** | **3/6** | 8/8 (10 轮 · `$0.927`) | 1/9 | 64K 耗尽 (`$1.31`) | 6/6 (MC 0.30%) | `$3.6849` |
| **DeepSeek-V4.1-Flash-1017** | **6.53** | **2/6** | 8/8 (13 轮) | 8/9 (梯度错 `0.055`) | L1050 `SyntaxError` 崩溃 | 1/6 | `$0.0490` |

### 一眼看清：DeepSeek-V4.1-Flash-1214 在哪些方面与 ChatGPT (GPT 6.2 Sol) / Claude (Opus 5.5 & Haiku 5.5) 持平或反超？

- **与 ChatGPT（`GPT 6.2 Sol`）正面持平的 4 个能力点**：
  1. **16 文件异步重构与黑盒弹性验收（Dim 2 · 功能 8/8 持平）**：两者均零残留改完 24 处调用并全过独立 503 重试/400 不重试/三态熔断黑盒测试；`DS-1214` 依托 **90.3% 前缀缓存命中**仅花 **`$0.00997`**，比 `GPT 6.2 Sol`（`$0.07834`）便宜 **7.9 倍**（仅轮次压缩不及 GPT 的 5 轮）。
  2. **Triton / Ascend C 底层算子与 512 卡 MoE 排障（Dim 4 · 9/9 功能验收持平）**：全场 10 款模型中仅 `GPT 6.2 Sol`、`DS-1214`、`Ember 1.1` 三款全通；`DS-1214` 在非 2 次幂真实 `D` 归约、Ascend C 双缓冲、Rank 183 拓扑坐标 `(7,6,1,0)` 及 90% 倾斜 MoE 黑盒验收上与 GPT 持平且便宜 **5.2 倍**（`$0.0293` vs `$0.1513`；仅 Triton 访存从 GPT 的单次 HBM 读退半档至二次读）。
  3. **并行工具排障与超时降级（Dim 1 · 推理与并发持平）**：首轮并发 6 次、0 死循环超时降级与双根因定位均与 `GPT 6.2 Sol` 持平，`1214:thinking` 更是 10/10 完美通关且便宜 **5.9 倍**（非思考版仅需加 `response_format` 防 JSON 双引号未转义）。
  4. **零构建 Three.js 单文件一次跑通（Dim 5 · 零报错可运行性持平）**：真实 Headless Chrome WebGL 均 **0 报错**渲染全套功能，`DS-1214` 更快（`57.1s` vs `65.8s`）且便宜 **15.5 倍**（`$0.0070` vs `$0.1087`），仅美术与积水光影落后 GPT 一档。
- **与 Claude（`Opus 5.5` / `Haiku 5.5`）持平乃至反超的 4 个能力点**：
  1. **16 文件重构（Dim 2 · 8/8 持平，速度与成本全面反超）**：与 `Opus 5.5` / `Haiku 5.5` 功能同为 8/8 满分，但耗时比 `Opus 5.5` 快 **2.26 倍**（`100.5s` vs `227.4s`）、费用仅为 `Opus 5.5`（`$0.9269`）的 **1/93**，比 `Haiku 5.5`（`$0.0167`）也便宜 40%。
  2. **底层算子多文件交付（Dim 4 · 9/9 反超）**：`DS-1214` 5 轮落盘全部 4 文件并全过验证，而 `Opus 5.5` 与 `Haiku 5.5` 均未调 `write_file`（`rounds=0`）导致交付失败。
  3. **零构建 3D WebGL 一次成型（Dim 5 · 0 报错反超）**：`DS-1214` 57.1s / `$0.0070` 一次跑通；而 `Opus 5.5`（64K 耗尽 `$1.3133` 返空正文）与 `Haiku 5.5`（64K 截断 `canvas=0x0`）双双失败。
  4. **六维总分与端到端 ROI（7.40 反超 `Opus 5.5` 的 6.55）**：真通过率同为 3/6 持平，`DS-1214` 总耗便宜 **62 倍**（`$0.0594` vs `$3.6849`）、总耗时快 **2.5 倍**；`1214:thinking` 在 Dim 1 亦以 10/10 持平 `Opus 5.5` 且便宜 **35 倍**。
- **仍明显落后 ChatGPT / Claude 的 2 个天花板（不吹不黑）**：跨软件 OOXML 文档流（Dim 3：`GPT 6.2 Sol` & `Haiku 5.5` 10/10、`Opus 5.5` 9/10 vs `DS-1214` 3/10）与研究级随机动量数学 + 万次仿真（Dim 6：`GPT 6.2 Sol` / `Opus 5.5` / `Haiku 5.5` 均 6/6 vs `DS-1214` 1/6）。

- **一键复现六维离线自检与真机实测**：
  ```bash
  python3 scripts/bench_ds1214_6dim.py --self-test
  OPENAI_API_KEY="YOUR_KEY" python3 scripts/bench_ds1214_6dim.py dim1 dim2 dim4 --model-id deepseek-v4.1-flash-1017 --temp 1.0 --top-p 1.0
  ```

---

## 📊 平台自营消融微调模型实测基准（2026-12-10）

> 测试时间：2026-12-10 21:57:53–22:08:41 CST（UTC 13:57:53–14:08:41）。统一中文技术 Prompt，每个模型连续测试 3 轮（`stream=True`、`max_tokens=8192`、`temperature=0.2`、`timeout=180s`、`interval=2s`），无额外 System Prompt，数据由本仓库 `tools/api_bench.py` 实测生成。原始数据：[主基准 JSON](./benchmarks/data/api-bench-2026-12-10.json)。

| 模型 ID (Model ID) | 成功率 | 平均首字 (TTFT) | 平均总耗时 | 平均输出 Tokens | 平均速度 (TPS) | 特点与适用场景 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `ling-3.2-flash-abliterated` | 100% | 5.77s* | 10.00s | 768 | 76.7 (端到端) | 新增消融 Flash，适合高频低误拒对话与快速原型 |
| `Ergo-1.0-Abliterated` | 100% | 8.35s* | 9.75s | 2075 | 212.9 (端到端) | 新增消融推理版，适合复杂问答与编码；8192 与 16384 本次均有正文 |
| `GLM-5.3-Uncensored` | 100% | **2.51s*** | 7.58s | 588 | 77.5 (端到端) | **首字最快**，适合高频交互对话 |
| `glm-5.3-flash-abliterated` | 100% | 3.17s* | 8.50s | 635 | 74.7 (端到端) | 低价消融 Flash，适合日常对话与批量任务 |
| `deepseek-v4.1-flash-abliterated-fast` | 100% | 5.36s* | 9.98s | 601 | 60.2 (端到端) | 总耗时较短，适合自动化脚本与高并发 |
| `DeepSeek-V4.1-Flash-1017-Uncensored` | 100% | 11.67s* | 14.95s | 599 | 40.1 (端到端) | 低误拒高速输出，适合交互式生成 |
| `DeepSeek-V4.1-Flash-1017-Heretic-Thinking` | 100% | 4.64s* | 10.16s | 767 | 75.4 (端到端) | 轻量推理，适合速度与思考平衡 |
| `GLM-5.3-Flash-Uncensored` | 100% | 5.39s* | 13.94s | 632 | 45.4 (端到端) | 低误拒 Flash，适合高频批量生成 |
| `abliterated-model-large` | 100% | 12.91s* | 15.64s | 2195 | 140.4 (端到端) | 深度推理，适合复杂逻辑与长输出 |
| `abliterated-model` | 100% | 23.13s* | 24.22s | 5395 | 222.8 (端到端) | 超长思考链，适合高难度推理任务 |
| `glm-5.3-abliterated` | 100% | 11.68s | 42.03s | 652 | 39.0 (解码) | 满血消融版，适合高质量代码与长文 |
| `kimi-k3.1-pro-abliterated` | 100% | 17.66s* | 25.76s | 893 | 34.7 (端到端) | 深度长上下文分析与多轮续写 |

*\*注：带星号的推理型模型 TTFT 为“思考结束至正文首字”耗时；其 TPS 采用端到端口径 `平均输出 Tokens / 平均总耗时`。非推理模型 TPS 采用解码阶段口径 `completion_tokens / (总耗时 - TTFT)`。输出 Tokens 来自上游 `usage.completion_tokens`，推理模型包含 reasoning tokens。*

### Ergo-1.0-Abliterated 8192 / 16384 独立诊断

> 两组使用同一 Prompt 与参数，分别保存、分别统计，不合并为同一个数据点。原始数据：[Ergo 16384 诊断 JSON](./benchmarks/data/api-bench-2026-12-10-ergo-16384-diagnostic.json)。

| max_tokens | 轮数 | 成功率 | 平均 TTFT | 平均总耗时 | 平均输出 Tokens | 端到端 TPS | finish_reason | 平均正文字符 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :---: |
| 8192 | 3 | 100% | 8.35s | 9.75s | 2075 | 212.9 | `stop` × 3 | 899 |
| 16384 | 1 | 100% | 6.71s | 8.25s | 1414 | 171.3 | `stop` × 1 | 1015 |

本次 8192 主基准未复现“空正文 + `finish_reason=length`”截断，三次均正常返回正文；16384 独立单轮诊断也正常返回正文。主基准 36/36 请求成功，无超时、鉴权失败、断流或 `length` 截断。

---

## 🛠️ 快速开始：运行 API 测速脚本 (`tools/`)

本仓库提供轻量级 Python 测速工具，支持测试任意 **OpenAI 兼容接口**的首字延迟（TTFT）、每秒生成速度（TPS）与断流率。

```bash
# 1. 克隆仓库
git clone https://github.com/OriginTensor/abliterated-llm-api-benchmark.git
cd abliterated-llm-api-benchmark

# 2. 安装依赖（用 python -m pip 可避免多 Python 环境下装错解释器）
python -m pip install -r tools/requirements.txt

# 3. 运行通用测速（支持自定义任意 Base URL 与模型；多个模型用英文逗号分隔）
python tools/api_bench.py \
  --base-url "https://api.origintensor.com/v1" \
  --api-key "YOUR_API_KEY" \
  --models "glm-5.3-flash-abliterated"

# 4. 复现 Amazon Ergo 1.0 双协议（OpenAI + Anthropic /v1/messages）与 97% 缓存实测（零第三方依赖）
export ORIGINTENSOR_API_KEY="YOUR_API_KEY"
python3 tools/amazon_ergo_bench.py --model amazon-ergo-1.0 --rounds 2 --cache-kb 120
```

> 脱敏原始实测 JSON 归档于 `benchmarks/data/`（含 [`amazon-ergo-1.0-round1.json`](./benchmarks/data/amazon-ergo-1.0-round1.json) 与 [`amazon-ergo-1.0-round2.json`](./benchmarks/data/amazon-ergo-1.0-round2.json)）。

## 🤝 交流与反馈

官网与 API 控制台：https://origintensor.com/

技术支持邮箱：support@origintensor.com

如发现评测数据偏差、或希望增加新的模型/测速指标，欢迎直接提交 Issue 或 PR。

## 📄 License

本项目代码与评测文档采用 MIT License 开源，欢迎注明出处后自由引用。平台条款禁止将服务用于违法违规用途。
