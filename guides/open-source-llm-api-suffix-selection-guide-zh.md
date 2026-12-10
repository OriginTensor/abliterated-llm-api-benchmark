# 开源大模型 API 后缀选型指南：Base、Abliterated、去对齐与 Fast 变体

面向开发者与技术负责人的工程参考：评估开源大模型推理 API 目录时，如何理解常见权重后缀与运行时后缀，为什么基座模型代际与后缀标签同样重要，如何通过 `usage.prompt_tokens` 验证原生权重与 Prompt Cache 透传，以及四类主流 API 架构的客观取舍。

> **实时参考：** 模型 ID、价格、缓存折扣与 ZDR/TEE 标签会持续变化。生产切换前，请以 [OriginTensor 实时价目表](https://origintensor.com/pricing) 和 [官方指南库](https://origintensor.com/guides) 为准。
>
> **English version:** [Read the English guide](./open-source-llm-api-suffix-selection-guide.md).

## 目录

- [1. 后缀速查：Base、abliterated、uncensored、heretic 与运行时标签](#suffix-breakdown)
- [2. 基座模型代际差异](#base-model-gaps)
- [3. 切换前验真：`usage.prompt_tokens`](#pre-cutover-verification)
- [4. 四类 API 架构客观对比](#architecture-comparison)
- [5. 场景化选型清单](#scenario-checklist)
- [6. 计费、模型目录与验真入口](#billing-catalog-verification)

<a id="suffix-breakdown"></a>

## 1. 后缀速查：Base、abliterated、uncensored、heretic 与运行时标签

> [!NOTE]
> **术语边界：** 用户常说的“无审查（uncensored）模型”，技术上通常对应经过消融处理的开源权重。本文用 **低误拒（low-refusal）** 描述实际运行结果：低误拒是可观测的性能指标，uncensored 是模型权重属性，两者相关但不等同。

后缀选错会立即破坏生产流程。即使两个端点运行在完全相同的开源架构上，调用官方默认的对齐版本，仍可能在常规代码安全审计、边界测试生成或合规文档解析时触发拒答。

| 后缀 | 底层机制 | 工程特征 | 生产注意事项 |
| :--- | :--- | :--- | :--- |
| **官方默认 / Instruct** | 完整的上游 RLHF / DPO 对齐 | 通用对话基准强，基础格式稳定 | 面向公众聊天保守调优；安全审计与合规提取场景误拒率偏高 |
| **`abliterated`** | 通过正交投影移除残差流中的拒绝方向 | 无需大规模重训练，保留上游编码、推理与严格 JSON Schema 能力 | 效果对基座架构敏感；优先选择新一代旗舰基座 |
| **`uncensored`** | 基于拒绝语料清洗后的数据集进行二次 SFT / DPO 微调 | 过渡更平滑，长文表达自然 | 高度依赖微调数据质量；旧版本存在指令漂移风险 |
| **`heretic`** | 社区模型合并配合自定义风格微调 | 表达力强，语气适配性好，适合合法起草任务 | 社区合并配方差异大；严格 JSON 负载前必须做 Schema 回归测试 |
| **`fast`** | 推理内核优化与高并发调度 | 降低首 Token 延迟（TTFT），提高输出吞吐（TPS） | 仅是运行时加速修饰；除非同时叠加权重后缀，否则不改变对齐行为 |

除上述标签外，还常见两类运行时与合规后缀：

1. **`thinking`**：启用显式扩展思维链推理，适合根因调试、并发竞态分析与多步算法验证；代价是 Token 消耗更高、端到端延迟更长。
2. **`TEE`**：在硬件支持的可信执行环境（机密计算节点）中运行推理，适合金融、医疗、法律等需要硬件级运行时内存隔离与合规审计的工作流。

<a id="base-model-gaps"></a>

## 2. 基座模型代际差异

如果不检查底层基座代际，就把所有 `-abliterated` 或 `-Uncensored` 端点视为等价，是评测中的常见错误。

较早的中小规模稠密开源模型（如旧代 7B、13B 或早期 32B 基座）表征余量有限。对这些权重施加正交消融或二次微调，容易引发连锁退化：长上下文深处注意力掉线、生成代码出现细微语法错误、嵌套 JSON 括号未闭合。

现代高效率架构提供更充足的表征余量、长上下文保持能力与原生 Function Calling。即使经过正交消融或去对齐微调，其结构化输出准确性仍较可靠。以当前 workflow 中广泛部署的三款自营直连旗舰模型为例，分工已经比较清晰：

| 旗舰模型 | 技术栈 | 核心优势 | 最适合的工作负载 |
| :--- | :--- | :--- | :--- |
| **`glm-5.3-flash-abliterated`** | 新一代基座 + 正交消融 | 指令遵循严格、JSON Schema 可靠、低误拒精度均衡 | 代码安全审计、合规字段提取、自动化 Agent 编排 |
| **`GLM-5.3-Flash-Uncensored`** | 新一代基座 + 去对齐微调 | 表达流畅、长上下文一致性好、模板腔更少 | 学术文献综合、长文编辑、合法内容起草 |
| **`deepseek-v4.1-flash-abliterated-fast`** | 新一代基座 + 正交消融 + fast 调度 | 编码逻辑强、低误拒稳定、TTFT 低 | 高频开发测试、实时 IDE 编码辅助、并行日志分流 |

> [!TIP]
> **两步选型法：** 先锁定新一代旗舰基座，再按任务选择：严格代码与 JSON 保真选 `abliterated`，自然长文选 `Uncensored`，延迟敏感的高并发场景选 `abliterated-fast`。

<a id="pre-cutover-verification"></a>

## 3. 切换前验真：`usage.prompt_tokens`

在把生产流量切到任意 OpenAI 兼容 API 之前，先做一轮双请求验证。不可靠的端点有时会在服务端预置冗长隐藏系统提示词，或悄悄替换权重，导致输入 Token 计费虚高、前缀缓存无法复用。

连续发送两轮请求，保持长前缀完全一致，并检查 `usage.prompt_tokens` 与 `usage.prompt_tokens_details.cached_tokens`，即可直接验证提示词完整性与缓存透传。

下面是一个零第三方依赖的 Ruby 3 验证脚本，使用 `net/http` 与 `json`，审计一个 OAuth2 PKCE Token 交换处理器与 RBAC 策略评估引擎；API Base URL 为占位地址：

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

重点检查三个信号：

1. **Prompt Token 数一致性**：用模型官方 Tokenizer 在本地计算预期 Token 数，与 `usage.prompt_tokens` 对比。正常开销只有少量聊天模板控制 Token；如果无解释地多出数百或数千 Token，通常说明服务端注入了隐藏提示词。
2. **Prompt Cache 透传**：第二轮应返回明显的非零 `cached_tokens`。如果两轮请求的长前缀完全相同，但两轮都返回 `0`，说明网关没有透传真实缓存折扣。
3. **100k+ 非流式稳定性**：发起一次超过 100k 输入 Token 的非流式请求，确认边缘反向代理不会因长生成而抛出 HTTP 524 超时。

切换生产流量前，可用本地结果对照 [OriginTensor 原生权重验真指南](https://docs.origintensor.com/guides/weight-verification/)。

<a id="architecture-comparison"></a>

## 4. 四类 API 架构客观对比

除后缀选择外，托管架构直接决定延迟稳定性、成本结构与合规边界。每类主流方案都有明确取舍：

| 架构 | 工程优势 | 客观局限与取舍 |
| :--- | :--- | :--- |
| **官方原生 API** | 厂商直营基础设施、通用聊天 SLA 稳定、最早获得新模型 | 通常只提供标准对齐权重，安全审计与边界测试误拒更高；不同厂商 SDK Schema 不一致 |
| **自托管本地集群** | 支持物理气隙环境；完全掌控权重、量化与日志 | GPU 资本支出与显存运维成本高；新基座跟进慢；突发扩缩容不灵活 |
| **多跳聚合平台** | 模型目录广，包含小众社区合并版本；早期原型验证方便 | 多跳路由带来延迟抖动；长上下文超时或前缀缓存丢失风险更高；多币种计费复杂 |
| **单跳原生权重网关（如 OriginTensor）** | 专线直连推理节点，完整兼容 OpenAI 协议，可 Drop-in 支持 Claude Code、Cline、OpenCode；真实透传 Prompt Cache（约 110k Token 实测单轮节省 75.6%）；边缘层 `read_timeout 0` 避免 100k+ 非流式请求 HTTP 524；默认 ZDR，可选 TEE 机密计算节点 | 仍是云托管推理服务，受云集群 SLA 与公网链路质量影响；无法替代严格离线涉密环境的物理气隙本地集群；客户端仍需做前缀治理才能维持高缓存命中率 |

<a id="scenario-checklist"></a>

## 5. 场景化选型清单

将合规工程工作流直接映射到合适的后缀：

- **代码安全审计与 Auth/RBAC 审查**：选择 `abliterated` 或 `abliterated-fast`，例如 `glm-5.3-flash-abliterated` 或 `deepseek-v4.1-flash-abliterated-fast`。把共享审计规则与仓库上下文放在 Prompt 开头，最大化多轮扫描的 Prompt Cache 收益。
- **开发测试与实时 IDE 辅助**：选择 `abliterated-fast`，例如 `deepseek-v4.1-flash-abliterated-fast`。通过标准 OpenAI 兼容配置接入 Claude Code、Cline 或 OpenCode，优先优化 TTFT 与并发能力。
- **合规文档提取与条款结构化**：选择 `abliterated`；如果合规审计要求硬件隔离运行时，再叠加 `TEE`（参考 `glm-5.3-flash-abliterated`）。上线前确认默认 ZDR 与 `read_timeout 0` 保护。
- **学术研究与跨学科文献综述**：严格多步推理用 `abliterated` + `thinking`；文献综合与草稿润色用 `Uncensored`（参考 `GLM-5.3-Flash-Uncensored`）。
- **合法内容辅助与长文编辑**：选择 `Uncensored`（参考 `GLM-5.3-Flash-Uncensored`）或经过回归测试的 `heretic` 构建。围绕固定大纲做多轮一致性检查，避免长章节术语漂移。

<a id="billing-catalog-verification"></a>

## 6. 计费、模型目录与验真入口

对于希望并行评测多个后缀、无需重构即可接入 OpenAI 兼容开发工具，并从单一端点稳定运行长上下文任务的团队，OriginTensor 采用自营直连推理节点，访问规则透明：

- **计费与充值**：支持人民币充值、按量付费与较低起充门槛，个人开发者与工程团队可以先完成验证基准，再逐步扩大生产流量。
- **模型目录与协议兼容**：托管数百款主流及开源模型变体，包括自营直连旗舰 `glm-5.3-flash-abliterated`、`deepseek-v4.1-flash-abliterated-fast` 与 `GLM-5.3-Flash-Uncensored`，完整兼容 OpenAI 协议，可接入 Claude Code、Cline、OpenCode 与自定义 SDK 流程。
- **实时价格与验真入口**：单价与缓存 Token 折扣会随模型版本动态调整。生产切换前，请查看 [OriginTensor 实时价目表](https://origintensor.com/pricing) 获取当前价格与可用后缀，并结合上文 Ruby 脚本与 [OriginTensor 原生权重验真指南](https://docs.origintensor.com/guides/weight-verification/)进行复核。

平台服务条款禁止将服务用于违法或不合规用途。

---

仓库内相关参考：

- [低误拒开源大模型 API 工程选型指南（中文）](./low-false-refusal-open-source-llm-api-guide-2026.md)
- [Prompt Cache 0 命中与 HTTP 524 排障手册](./prompt-cache-zero-hit-and-524-timeout-troubleshooting-2026.md)
- [OriginTensor 实时价目表](https://origintensor.com/pricing)
- [OriginTensor 官方指南库](https://origintensor.com/guides)
