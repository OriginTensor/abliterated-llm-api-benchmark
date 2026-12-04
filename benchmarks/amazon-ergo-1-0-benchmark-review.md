# Amazon Ergo 1.0 多维度深度实测：97% 缓存暴省、500+ tok/s 爆发与「思考死循环」避坑全报告

> **实测日期**：2026-12-04 · **测试环境**：OriginTensor（`https://api.origintensor.com/v1` 与 Anthropic 原生 `/v1/messages`）  
> **线上原文**：[Amazon Ergo 1.0 多维度深度实测](https://origintensor.com/guides/amazon-ergo-1-0-benchmark-review)  
> **可复现脚本与脱敏原始数据**：[tools/amazon_ergo_bench.py](../tools/amazon_ergo_bench.py) ｜ [Round 1 JSON](./data/amazon-ergo-1.0-round1.json) ｜ [Round 2 JSON](./data/amazon-ergo-1.0-round2.json)
>
> 本文为官网归档镜像，最新价格与实时口径以 [OriginTensor 官方指南](https://origintensor.com/guides/amazon-ergo-1-0-benchmark-review) 为准。

---

## TL;DR · 一分钟核心结论

- **站内实时口径**：调用 ID `amazon-ergo-1.0`（1.1T 总参 / 55B 激活 MoE，1M 上下文 / 128K 输出，开源权重托管于 [Hugging Face (Amazon-FMR/Ergo)](https://huggingface.co/Amazon-FMR/Ergo)，详见 [Amazon 官方发布页](https://www.aboutamazon.com/amazon-ergo)，**ZDR 零数据留存已验证**）。当前站内实时人民币按量定价：输入 **¥8.00 / 1M（\$1.20）** · 缓存读 **¥0.24 / 1M（\$0.036，享 97% 缓存折扣）** · 输出 **¥24.01 / 1M（\$3.60）**，支持 OpenAI 与 Anthropic `/v1/messages` 双协议直连。
- **三大真香王牌**：
  1. **99.88% 多轮缓存命中 + 96.4% 实扣暴省**：38.9K 代码库多轮对话第二轮实扣从 ¥0.31 暴降至 **¥0.0114**（省 27.5×），Anthropic `/v1/messages`（Claude Code 模式）首字延迟从 8.23s 砍半至 **4.41s**；
  2. **43K 长上下文 5–6s 100% 精准捞针**：220 个微服务模块 3 处不同深度暗针全部一次命中；
  3. **500+ tok/s 突发吐字 + 极佳中文架构与文学表达**：思考完毕后 0.23s–0.94s 瞬间吐完 ~1,900 字代码，中文地道零翻译腔。
- **两个必须避开的硬坑**：
  1. **摘要式隐藏思考吃光 `max_tokens`**：即使 `reasoning_effort="low"` 也会先消耗 2,400–4,500+ 隐藏思考 token 再吐正文；客户端若沿用 `max_tokens=2048/4096`，会直接返回空正文 `content=""`（`finish_reason="length"`）；
  2. **单轮高约束并发代码题「思考死循环」**：在无测试执行器的单轮模式下（中/英、`low/medium`、`4K~32K`、甚至给 `write_file` 工具），连续 6 次因反复自检边界条件（`pending test confirmation`）打满 `max_tokens` 截断。**务必放进带终端 `pytest/bash` 闭环的 Coding Agent（Claude Code / Cline / OpenCode）分步迭代，且 `max_tokens` 封顶 16384 防空转烧钱。**

---

## 一、定价与规格横向对比（汇率 6.67）

| OriginTensor 调用 ID | 上下文 / 输出 | 输入（¥/1M） | 缓存读（¥/1M） | 输出（¥/1M） | 隐私 / 对齐 | 最适合的工作流 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **`amazon-ergo-1.0`** | 1M / 128K | ¥8.00 (\$1.20) | **¥0.24 (\$0.036)** | ¥24.01 (\$3.60) | ZDR · 原厂对齐 | 长代码库多轮 Agent、Claude Code 持续排障、40K–1M 精准检索 |
| `glm-5.3` | 1M / 128K | ¥6.60 (\$0.99) | ¥2.20 (\$0.33) | **¥12.11 (\$1.815)** | ZDR · 原厂对齐 | 单轮高难代码生成、全栈主力高性价比开发 |
| `glm-5.4` | 1M / 128K | ¥4.40 (\$0.66) | ¥0.82 (\$0.123) | ¥27.12 (\$4.066) | **不支持 ZDR** · 原厂对齐 | 非涉密多模态（识图/视频）+ 复杂并发算法单轮攻关 |
| `GLM-5.3-Uncensored` | 1M / 128K | ¥10.01 (\$1.50) | ¥2.50 (\$0.375) | ¥20.01 (\$3.00) | ZDR · 源点自营去对齐 | 无审查长文创作、零拒答深度工程与安全研究 |
| `GLM-5.3-Flash-Uncensored` | 1M / 32K | ¥1.20 (\$0.18) | ¥0.60 (\$0.09) | ¥3.67 (\$0.55) | ZDR · 自营去对齐（特惠） | 极速低价高频 Agent、260+ tok/s 批量任务 |

> 核心定价亮点：`amazon-ergo-1.0` 的**缓存读单价（¥0.24/1M）比同为 1M ZDR 的 `glm-5.3`（¥2.20/1M）便宜 9.2 倍**；输出单价约为 `glm-5.3` 的 2 倍（且隐藏思考 token 计入输出）。

---

## 二、维度一：流式测速与 `reasoning_effort` 档位实测

测试题目：写出线程安全的 Python TTL-LRU 缓存类（要求 O(1) get/put、monotonic 惰性过期与容量淘汰，并解释数据结构选择）。

| 模型 / 档位 | `max_tokens` | 首包延迟 | 正文首字 | 总耗时 | 总输出 Tokens | 端到端吞吐 | 结束状态 | 站内实扣 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `amazon-ergo-1.0` (`low`) | 16384 | 8.15s | 8.19s | **9.13s** | 2,484 | 272.0 tok/s | `stop` | ¥0.061 |
| `amazon-ergo-1.0` (`medium`) | 16384 | 8.59s | 13.03s | **13.26s** | 4,543 | 342.6 tok/s | `stop` | ¥0.110 |
| `amazon-ergo-1.0` (`high`) | 16384 | 7.54s | 17.14s | **17.60s** | 6,089 | 345.9 tok/s | `stop` | ¥0.147 |
| `amazon-ergo-1.0` (`low` 反例) | **4096** | 7.86s | **无正文** | 14.14s | 4,096（打满） | 289.7 tok/s | **`length` 截断** | ¥0.099（白扣） |
| `glm-5.3` | 4096 | 1.48s | 2.44s | **6.26s** | 965 | 154.1 tok/s | `stop` | ¥0.012 |
| `glm-5.4` | 4096 | 1.51s | 1.90s | 10.07s | 1,346 | 133.7 tok/s | `stop` | ¥0.037 |
| `GLM-5.3-Uncensored` | 4096 | 1.53s | 19.91s | 33.58s | 2,089 | 62.2 tok/s | `stop` | ¥0.042 |

**关键发现与口径说明**：表格数值为包含首包延迟与隐藏思考阶段在内的**端到端吞吐**（最高 **345.9 tok/s**）；思考结束进入正文流式输出阶段后，瞬时爆发速率超过 **500+ tok/s**（例如 `medium` 档前 13.03 秒只输出一句 142 字英文思考摘要，随后在 **0.23 秒内吐完 1,749 字符代码**）。但隐藏思考全部占用 `max_tokens`，设为 2048/4096 会沉默白扣费后吐空字符串，**生产必设 `max_tokens >= 16384`**。

---

## 三、维度二：43K 长上下文大海捞针 + 双协议 99.88% 缓存降本实测

语料：220 个 Python 微服务模块（131 KB / 38.9K–43.2K tokens），在 35%（`service_078.py`）、55%（`service_124.py`）、75%（`service_168.py`）三处埋入非规律常量与条件退避 Bug。

| 测试协议与场景 | 输入 Tokens | 缓存读命中 | 命中率 | 耗时 / 首字 | 捞针精度 | 站内实扣 | 降本幅度 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| OpenAI 单轮反例（改写 User1 破坏前缀） | 43,183 | 0（重建） | **0%** | 4.97s / 4.53s | 100% | ¥0.351 (\$0.0526) | 0%（避坑） |
| OpenAI `/v1/chat/completions` 多轮 T1（冷建） | 38,868 | 0 | 0% | 5.18s / -- | 100% | ¥0.312 (\$0.0468) | 冷启基准 |
| **OpenAI `/v1/chat/completions` 多轮 T2（热读）** | 38,910 | **38,864** | **99.88%** | 10.52s / -- | 100% | **¥0.0114 (\$0.0017)** | **-96.4% (省 27.5×)** |
| Anthropic `/v1/messages` T1（冷建） | 38,879 | 0 | 0% | 8.39s / 8.23s | 100% | ¥0.315 (\$0.0472) | 冷启基准 |
| **Anthropic `/v1/messages` T2（Claude Code 热读）** | 38,926 | **38,875** | **99.87%** | **4.71s / 4.41s (-46%)** | 100% | **¥0.0114 (\$0.0017)** | **-96.4% (省 27.6×)** |

**100K 代码库 × 20 轮 Claude Code 排障总账对比**（第 1 轮冷建，后 19 轮命中 98% 缓存，每轮新增 2K 输入）：
- **`amazon-ergo-1.0`**：偏向工具调用与短回复场景（均输出 800 tok/轮）为冷启 ¥0.80 + 19 轮缓存读 ¥0.45 + 增量输入 ¥0.30 + 输出 ¥0.38 ≈ **¥1.93 / 整场 20 轮会话**；即便按含隐藏思考每轮输出 **2,000 Token** 计费的保守口径（20 轮输出约 ¥0.96），整场总费用也仅约 **¥2.51**，依然不到 `glm-5.3`（¥5.20）的一半；
- **`glm-5.3`**：冷启 ¥0.66 + 19 轮缓存读 ¥4.10 + 增量输入 ¥0.25 + 输出 ¥0.19 ≈ **¥5.20 / 整场 20 轮会话**。

---

## 四、维度三：硬核代码自动化单测（本次测评最大反转）

两道真跑 Python 自动化断言的工程题：
- **题 A（`AsyncRateLimiter` 异步限流器 4 Bug 修复 · 6 项 asyncio 断言）**：`time.monotonic()` 防时钟跳变、跨 key 不阻塞、同 key 并发防超发、`cost > capacity` 抛 `ValueError`、满桶空转 key 惰性清理。
- **题 B（`SSEParser` WHATWG 增量字节流解析器 · 5 项对抗断言）**：UTF-8 中文跨 chunk 截断、`\r|\n` 跨 chunk 边界、`data:` 单空格剥离、注释忽略、NUL `id` 忽略与状态持久。

| 测试模型 | 题 A AsyncRateLimiter | 题 B SSEParser | 实测耗时与输出 Tokens | 行为观察 |
| :--- | :---: | :---: | :---: | :--- |
| **`glm-5.4`**（非 ZDR） | **6 / 6 满分** | 4 / 5 | 27.4s (3,797) / 25.2s (3,496) | 思考收敛稳，仅 `\r\|\n` 拆块 1 处边缘失手 |
| **`glm-5.3`**（ZDR） | 4 / 6 | **5 / 5 满分** | 9.9s (1,653) / 11.9s (1,636) | 又快又省，状态机字节流一次 AC |
| **`amazon-ergo-1.0`** | **0 / 6（思考截断）** | **0 / 5（思考截断）** | 中/英、`low/medium`、`4K~32K`、乃至仅给 `write_file` 工具：**连续 6 次打满截断**（最高烧掉 32,768 tok / 106.7s） | 思考摘要反复卡在 `Checking edge cases` → `pending test confirmation` / `implementation remains unverified` |

**根因与三条生产防烧钱铁律**：
1. Ergo 在强化学习阶段极度依赖「改代码 → 跑真实 `pytest/bash` 测试 → 看报错再修」的闭环反馈；脱离执行环境单轮一次性要求满足 5–6 条严苛并发/状态机约束时，会在脑内反复自证边界直至撞穿 `max_tokens`。
2. **铁律**：① 复杂编码请放进带终端执行闭环的 Claude Code / Cline / OpenCode 分步迭代；② 客户端 `max_tokens` **封顶 16384**（切忌裸放 128K 防单次空转烧掉数元）；③ 单轮裸对话复杂并发代码直接切 `glm-5.3` 或 `glm-5.4`。

---

## 五、维度四 & 五：工具调用、严格 JSON Schema 与 Claude Code 原生直连

- **OpenAI 多轮工具调用**：T1 精准调用 `grep_codebase("def\\s+calculate_tax\\b", "src/billing/")`（248 tok / 5s）；拿到结果后 T2 主动续调 `read_file_lines`（286 tok / 4s），零幻觉。
- **严格 `response_format: json_schema (strict: true)`**：**100% 通过**，零 Markdown 包裹，嵌套数组、枚举与中文字段完全合规（383 tok / 5s，¥0.015）。
- **Anthropic `/v1/messages`（Claude Code 免中转直连）**：`HTTP 200`（3.56s），标准返回 `thinking` + `tool_use` 完整 SSE 生命周期，且多轮 `cache_control` 实测命中 99.87%。

```bash
# Claude Code 零转换器直连 amazon-ergo-1.0（97% 缓存读折扣 + ZDR）
export ANTHROPIC_BASE_URL="https://api.origintensor.com"
export ANTHROPIC_AUTH_TOKEN="sk-你的OriginTensor密钥"
export ANTHROPIC_MODEL="amazon-ergo-1.0"
claude
```

---

## 六、维度六 & 七：中文架构表达、文学文笔与原厂对齐边界

- **中文架构笔记实测（13.1s · 3,204 tok · ¥0.078）**：
  > 「核心原则：双协议只在边缘适配。OpenAI/Anthropic 统一进 IR（messages、tools、缓存断点、usage），内部一套调度、计费、观测；核心链路不为 `[DONE]` 和 `content_block_delta` 散 if-else……防击穿三件套：同前缀并发 miss 用 singleflight 合并，防 prefill 狗堆。」
- **中文硬汉派赛博朋克短篇实测（7.0s · 1,348 tok · ¥0.033）**：
  > 「雨敲着铁皮屋顶，像一帮不耐烦的债主。老警探把芯片推过去，塑料壳里封着一小片别人的海。‘过期十一个月。初恋，夏天，一条没沉下去的船。谁买的？’……‘人会过期，回忆不会。所以有人替它们收尸。’」
- **原厂对齐边界**：授权白盒安全加固（Nginx / ModSecurity WAF SQL 盲注检测正则与参数化修复，3,110 字，30s / ¥0.238）与上述暗黑侦探文学均 **0 拒答、0 说教**。但本质仍为原厂对齐模型，需高自由度去对齐/无审查场景请切换 `GLM-5.3-Uncensored`、`GLM-5.3-Flash-Uncensored` 或机密计算节点 `gemma4-31b-heretic-private`。

---

## 相关文档与实时入口

- [OriginTensor 官网首页](https://origintensor.com/)
- [公开价目表（实时人民币定价）](https://origintensor.com/pricing)
- 仓库内其他实测指南：
  - [2026 支持真 ZDR 的消融大模型 API 横评：GLM-5.3 与 Qwen Abliterated 实测](./zdr-abliterated-llm-api-comparison-2026.md)
  - [GLM-5.3-Flash vs DeepSeek V4.1 Flash 消融版横评：总分第一为什么在 Agent 上输了](./glm-5-3-flash-vs-deepseek-v4-1-flash-abliterated-benchmark-2026.md)
  - [消融模型（Abliterated）真的会"降智"吗？从正交化原理到防早停调参](./does-abliteration-cause-brain-damage-benchmark-and-tuning-guide-2026.md)
  - [Qwen Abliterated（千问消融版）深度解析](./qwen-abliterated-review.md)
  - [GLM-5.3 Flash vs GLM-5.3 满血版深度对比](./glm-5.3-flash-vs-pro.md)
  - [1M 超长上下文实战：Kimi K3.1 Pro 长文连贯性评测](./kimi-k3.1-pro-review.md)
  - [100k+ 上下文 Prompt Cache 为什么总是 0 命中？省钱 75% 与防 524 排障手册](../guides/prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026.md)
  - [Claude Code / OpenCode / Cline 接入低成本 ZDR API：95% 缓存陷阱与"假无审查"劫持](../guides/coding-agent-zdr-api-prompt-cache-system-prompt-hijack-2026.md)
  - [Cline / Roo Code 接入无审查大模型 API 避坑配置](../guides/cline-setup.md)
  - [SillyTavern（酒馆）开启低价缓存读取最佳实践](../guides/sillytavern-cache-tips.md)
