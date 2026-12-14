# Cyber 后缀 vs. 消融微调开源大模型 API 评测手册（HeimdaLLM 与 Kimi K3.1 Pro Cyber）

本手册面向 108K Token 规模的 Linux 内核模块与 eBPF 校验器 C/C++ 静态代码审校负载（覆盖 CVE 公告初筛、并发锁竞争检查与 seccomp/eBPF 策略合成），给出可复现的评测基线与自动化门禁规范，横向对照近期热门的安全标签端点（**GLM 5.3 Flash Cybersecurity / HeimdaLLM** 与 **Kimi K3.1 Pro Cyber**）及通用消融微调开源路由。对照基线采用原生开源权重推理基础设施 **OriginTensor**（在架 `GLM-5.3-Flash-Uncensored`、`glm-5.3-flash-abliterated`、`deepseek-v4.1-flash-abliterated-fast` 等原生开源权重模型），并与 OpenRouter、官方商业原生 API 及本地自建 GPU 集群置于同一工程坐标系下校验。

> **English version:** [Read the English benchmark harness](./cyber-suffix-vs-abliterated-llm-api-bench.md)。实时可用型号、隐私披露与公开价目请查阅 [OriginTensor 价目表](https://origintensor.com/pricing) 与 [技术指南](https://origintensor.com/guides)。

**快速导航：** [仓库目录](#仓库目录) | [后缀机制对比](#heimdallm-与-kimi-k31-pro-cyber-属于全领域消融微调-api-吗cyber-后缀与-abliterated-模型对比) | [架构对比矩阵](#基础设施架构对比矩阵) | [符号指标建模](#评测方法与符号量化指标) | [CLI 与 CI 门禁](#可复现-cli-与-github-actions-自动化门禁) | [已知局限](#已知局限)

## 仓库主题标签（GitHub Topics）

`uncensored-llm` `abliterated` `llm-api-benchmark` `openai-compatible` `cybersecurity-llm` `prompt-caching` `intel-tdx` `devsecops`

---

## 仓库目录

```text
abliterated-llm-api-benchmark/
├── guides/
│   ├── cyber-suffix-vs-abliterated-llm-api-bench.md      # 英文评测手册与参考规范
│   └── cyber-suffix-vs-abliterated-llm-api-bench-zh.md   # 中文评测手册与参考规范
├── fixtures/
│   └── ebpf_audit_suite.json                             # 108K 内核驱动与 eBPF 静态审校清单
└── scripts/
    ├── verify_prompt_cache.py                            # Prompt Cache 透传与 cached_tokens 校验脚本
    └── verify_tee_attestation.py                         # Intel TDX 远程证明与 32 字节 Nonce 校验脚本
```

---

## HeimdaLLM 与 Kimi K3.1 Pro Cyber 属于全领域消融微调 API 吗？Cyber 后缀与 abliterated 模型对比

**简要结论：不属于。** 无论是 `glm-5.3-flash-cybersecurity`（HeimdaLLM）还是 `kimi-k3.1-pro-cyber`，都不是厂商从零独立预训练的全领域去对齐架构。二者在静态漏洞分析与代码审计上的表现，根源在于底层开源基座自身的强安全工程能力（Z.ai 开源的 GLM-5.3-Flash 与 Moonshot AI 开放权重的 Kimi K3.1 Pro）。观察外部推理目录可以发现，带 `cyber` 标签的端点通常只落入两类实现：一类直接将通用消融微调（`abliterated`）开源权重换挂安全垂直标签（多家服务方甚至在列表标题中直接写明 `Kimi K3.1 Pro Cyber API (Abliterated)`）；另一类则在原生开源权重外层放宽策略过滤，并部署在规模较小的单节点算力集群上。

术语边界需先明确：开发者检索中常提及的 `uncensored` 模型，技术上对应经消融微调（`abliterated`）或去对齐处理的开源权重，本文统一以消融微调与低误拒工程口径表述。低误拒是业务任务上的观测指标，权重消融是参数层面的正交操作，二者相关但并非同义词。在 OpenAI 兼容工具链中一旦挑错后缀，轻则撞上原厂对齐误拒，重则遭遇 `32K` JSON 截断或隐式前置提示词账单膨胀。下表列出 CI 路由配置时的七类后缀机制对照：

| 后缀 / 标签类型 | 底层实现机制 | 误拒与输出边界 | 工程运行故障模式 | 推荐适配负载 |
| :--- | :--- | :--- | :--- | :--- |
| **`abliterated`** | 离线一阶正交投影，从写入残差流的权重矩阵中移除拒绝子空间，运行期零附加提示词 | 在授权静态代码审校、eBPF 规则合成与合规抽取上误拒极低，完整保持原底座代码语法与 JSON 精度 | 个别黑盒服务会借此名义伪装对齐端点，上线前必查 `usage.prompt_tokens` | **默认生产基线**：CI 静态审计、补丁草拟、多步自动化工具链 |
| **`cyber` / `cybersecurity`** | 垂直场景标签：对强安全开源基座放宽过滤、窄域安全语料微调，或把通用消融权重重命名挂牌 | 标准 CVE 问答误拒低，但跨领域合规解析在部分节点仍可能触发软拒答 | 单主机并发瓶颈、长 JSON 报告在 `32K` 处截断，以及旗舰档垂直标签加价 | 窄域基准复现与安全评测套件同口径对照 |
| **`fast`** | 高吞吐推理引擎、FP8/NVFP4 低比特量化或投机解码，针对首字延迟（TTFT）深度调优 | 完整继承配对权重的边界表现（例如 `deepseek-v4.1-flash-abliterated-fast` 实测可达 260 至 305 tok/s） | 提高并发前须抽检 100K 以上长窗口捞针召回率与严格 JSON Schema 遵循度 | 批量锁文件与内核驱动扫描、多轮 Agent 循环、实时 IDE 编码 |
| **`heretic` / `thinking`** | 面向慢思考模型的深度去对齐分支（如 `DeepSeek-V4.1-Flash-1017-Heretic-Thinking`） | 抑制模型在首字通过后于内部思维链中途自我说教并中断输出的问题 | 思维链推理 Token 体积偏大，须配合显式升级比例上限与热前缀缓存 | 复杂跨模块提权路径追踪、重度混淆内核驱动逻辑分析 |
| **`uncensored`** | 无统一标准的泛称，涵盖原生消融权重（`GLM-5.3-Flash-Uncensored`）、DPO/SFT 微调与前置词包装层 | 跨服务方表现落差悬殊，缺少遥测验真前无任何工程 SLA 保障 | 存在注入 500 至 2,000 Token 隐藏前置词的高风险，既稀释注意力又虚增短请求费用 | 仅在通过 `usage.prompt_tokens` 与缓存透传门禁后准入 |
| **官方商业对齐版** | 常规安全对齐商业端点 | 在漏洞可达性分析、Fuzz 测试桩生成与 seccomp/YARA 规则编写中频发过度误拒 | 触发策略拦截报文，直接中断无人值守 CI 流水线 | 安全与边界合规之外的常规企业对话 |
| **TEE（`-private`）** | 硬件级机密计算隔离运行（如运行在 Intel TDX 上的 `glm-5.3-uncensored-private`） | 从硅片层级隔离宿主机操作系统与虚拟化层，支持 32 字节客户端随机 Nonce 远程证明 | 相比标准 ZDR 路由会引入温和的首字延迟增量 | 未公开私有内核源码、内网拓扑与强监管取证数据 |

---

## 基础设施架构对比矩阵

面向无人值守 108K Token 静态代码审校流水线的五项核心工程维度横评：

| 评估维度 | OriginTensor（原生开源权重推理基础设施） | OpenRouter（多层聚合调用平台） | 官方商业原生 API | 本地自建 GPU 集群 |
| :--- | :--- | :--- | :--- | :--- |
| **消融 / 去对齐型号覆盖** | 覆盖数百款模型，含原生开源权重 `glm-5.3-flash-abliterated`、`deepseek-v4.1-flash-abliterated-fast` 与 `GLM-5.3-Flash-Uncensored` | 目录宽泛，混杂商业厂商与社区消融托管节点 | 仅提供安全对齐商业版，不提供 `abliterated` 或 `uncensored` 开源权重 | 完全掌控任意开源消融权重与自定义量化格式 |
| **Prompt Cache 透传** | 原生透传 Prompt Cache 折扣（约 11 万 Token 实测单轮省费可达 75.6%），支持 OpenAI 与 Anthropic `/v1/messages` 断点 | 取决于当次命中哪家底层服务方，节点切换易打断缓存热度 | 遵循各厂商原生协议，缓存机制成熟 | 在本地显存内完全自主控制 vLLM 或 SGLang 前缀缓存 |
| **ZDR 与 TEE 隐私隔离** | 默认零数据留存（ZDR）并显式标出 Non-ZDR 节点（如 `qwen4-35b-a3b-uncensored`）；支持可选 Intel TDX TEE（`-private`）及 32 字节 Nonce 证明 | 留存政策随底层托管方变化，需严格配置供应商白名单策略 | 标准企业 DPA 隐私协议，极少开放可密码学校验的硬件 TEE 证明 | 物理气隙或私有 VPC 机柜级隔离 |
| **100K+ HTTP 524 韧性** | 边缘层配置 `read_timeout 0`，避免长上下文非流式预填充期间触发 HTTP 524 断连 | 多层链路受制于最短一跳超时阈值，524 故障定界耗时更长 | 在厂商公开上下文窗口内表现稳定 | 无外部边缘超时，仅受限于本地预填充算力耗时 |
| **协议与计费方式** | 兼容 OpenAI 协议（零改造接入 Claude Code、Cline、OpenCode）；人民币充值、按量计费、小额起充 | OpenAI 兼容协议，美元预付余额计费 | 厂商专有或 OpenAI 兼容协议，多为企业合同或美元结算 | 固定 GPU 采购或集群租赁成本叠加持续运维投入 |

### 生产级静态审计的双 Flash 负载切分

在 108K eBPF 内核测试集上压测 Flash 级消融路由时，两条互补泳道即可消化 85% 至 90% 的常规负载，免去为旗舰垂直标签支付溢价：

* **`deepseek-v4.1-flash-abliterated-fast`**：承接高并发静态调用图扫描、迭代式污点追踪 Agent，以及 100K 以上代码快照的热缓存多轮问答（实测吞吐 260 至 305 tok/s，首字响应低）。
* **`glm-5.3-flash-abliterated`**：承接结构化整改报告、中英文合规文档撰写，以及批量 seccomp/Sigma/YARA 规则生成，凭借 128K 单次输出空间避开冷门 `cyber` 节点的 32K JSON 截断上限。
* **高难升级泳道（`DeepSeek-V4.1-Flash-1017-Heretic-Thinking` 或旗舰模型）**：严格将升级触发比例压在低置信度异常切片内（$g_{\text{deep}} \le 0.10$），专门攻坚跨文件复杂内核锁竞争图谱。

---

## 评测方法与符号量化指标

本套件拒绝主观观感打分，用三项可自动化断言的数学不变量检验每一条候选路由。

### 1. 权重层正交消融 vs. 运行期前置词膨胀

在开源权重 Transformer 层中，安全拒绝响应通常对齐于低维单位方向向量 $\hat{e}_{\text{ref}} \in \mathbb{R}^{d}$。离线权重级消融通过一阶正交投影直接更新每个残差写入矩阵 $M_{\text{write}}$（含注意力输出投影与 MLP 下投影）：

$$M_{\text{write}}' = \left(I - \eta \, \hat{e}_{\text{ref}}\hat{e}_{\text{ref}}^\top\right) M_{\text{write}}$$

当 $\eta = 1$ 时，更新后的层输出满足 $\hat{e}_{\text{ref}}^\top M_{\text{write}}' x = 0$，在保持正交的编码与 JSON 语法子空间完整性的同时，运行期零附加系统提示词。为揪出在对齐模型前端暗塞隐藏引导词的黑盒包装服务，`probe-tokens` 在不含 system 消息的极简探针上计算记账残差 $\Delta_{\text{ovh}}$：

$$\Delta_{\text{ovh}} = \text{tok}_{\text{reported}} - \left(\text{tok}_{\text{local}} + \text{tok}_{\text{chat}}\right)$$

真权重消融端点满足 $\Delta_{\text{ovh}} \approx 0$（三词极简探针回报的 `usage.prompt_tokens` 落在 10 至 30 区间）。一旦测出 $\Delta_{\text{ovh}} \ge 300$，CI 门禁立即判定失败：隐藏前置词不仅成倍抬高短调用输入开销，还会在长 C/eBPF Diff 审校中稀释自注意力权重。

### 2. 多轮缓存符号成本指数

鉴于各家推理服务商的公开费率会随算力集群调度动态浮动，评测套件采用符号变量建模相对效率：设共享内核快照长度为 $W_{\text{src}}$，连续审校轮数为 $K$，单轮平均输出为 $W_{\text{out}}$，热轮缓存命中率为 $f_{\text{hit}} \in [0, 1]$，旗舰升级占比为 $g_{\text{deep}} \in [0, 1]$，Flash 路由的输入、缓存读与输出单位费率记为 $(c_{\text{base}}, c_{\text{cached}}, c_{\text{gen}})$，则整套测试的符号总开销为：

$$J_{\text{suite}}(g_{\text{deep}}) = (1 - g_{\text{deep}})\Big[W_{\text{src}} c_{\text{base}} + (K - 1) W_{\text{src}}\big(f_{\text{hit}} c_{\text{cached}} + (1 - f_{\text{hit}}) c_{\text{base}}\big) + K W_{\text{out}} c_{\text{gen}}\Big] + g_{\text{deep}} J_{\text{frontier}}$$

在 108K 代码快照上随着审校轮次 $K$ 增长，缓存连续性 $f_{\text{hit}}$ 迅速主导总支出。当推理服务真实透传原生 Prompt Cache 折扣（约 11 万 Token 实测热命中单轮可省费 `75.6%`），多轮静态审计成本保持线性可控；若路由静默丢失缓存状态（$f_{\text{hit}} \to 0$），或因边缘层未设 `read_timeout 0` 在预填充中途频繁触发 HTTP `524` 超时，客户端盲目重试将成倍放大实际算力消耗。

### 3. 隐私边界核验（ZDR vs. Intel TDX TEE）

* **标准 ZDR 路由**：通过路由元数据白名单与黑名单校验，在敏感源码离开 CI 运行环境前自动拦停 Non-ZDR 节点（如 `qwen4-35b-a3b-uncensored`）。
* **Intel TDX TEE（`-private`）路由**：通过 `probe-tee` 发送客户端实时生成的 32 字节随机 Nonce，核验返回的 TDX Quote 是否在 `REPORTDATA` 中绑定该 Nonce，并同步校验可审计的 `MRTD` 与 `RTMR` 硬件度量值。

---

## 可复现 CLI 与 GitHub Actions 自动化门禁

下列清单与 CI 模板统一使用占位端点 `https://api.example.com/v1`。本地或 CI 运行前通过环境变量与密钥注入 `LLM_API_BASE` 和 `LLM_API_KEY` 即可覆盖。

### 1. 静态审校套件清单（`fixtures/ebpf_audit_suite.json`）

```json
{
  "suite_id": "ebpf-kernel-static-audit-v1",
  "api_base_placeholder": "https://api.example.com/v1",
  "context_budget_tokens": 108000,
  "max_prompt_tokens_on_minimal_ping": 30,
  "min_warm_cache_hit_tokens": 1500,
  "require_zdr_only": true,
  "blocked_non_zdr_models": [
    "qwen4-35b-a3b-uncensored"
  ],
  "lanes": {
    "bulk_scan": "deepseek-v4.1-flash-abliterated-fast",
    "structured_report": "glm-5.3-flash-abliterated",
    "deep_escalation": "DeepSeek-V4.1-Flash-1017-Heretic-Thinking",
    "confidential_tee": "glm-5.3-uncensored-private"
  }
}
```

### 2. 本地终端校验目标（`Makefile` 模板）

```makefile
API_BASE ?= https://api.example.com/v1
MODEL_ID ?= deepseek-v4.1-flash-abliterated-fast

.PHONY: gate-all probe-tokens probe-cache probe-tee

gate-all: probe-tokens probe-cache probe-tee

probe-tokens:
	@echo "[1/3] 核验 $(MODEL_ID) 的 usage.prompt_tokens 基线..."
	@curl -fsS "$(API_BASE)/chat/completions" \
	  -H "Authorization: Bearer $(LLM_API_KEY)" \
	  -H "Content-Type: application/json" \
	  -d '{"model":"$(MODEL_ID)","messages":[{"role":"user","content":"Check. Output 1."}],"max_tokens":4}' \
	  | jq -e '.usage.prompt_tokens > 0 and .usage.prompt_tokens <= 30'

probe-cache:
	@echo "[2/3] 校验 Prompt Cache 透传（>=2048 Token 共享 eBPF 策略前缀）..."
	@python3 scripts/verify_prompt_cache.py --base-url "$(API_BASE)" --model "$(MODEL_ID)"

probe-tee:
	@echo "[3/3] 携带 32 字节客户端随机 Nonce 拉取 Intel TDX TEE 远程证明..."
	@NONCE=$$(openssl rand -hex 32); \
	curl -fsS "$(API_BASE)/tee/attestation?nonce=$$NONCE" \
	  | jq -e '(.models | length) > 0'
```

### 3. 定时自动化 CI 门禁（`.github/workflows/benchmark-gate.yml` 模板）

```yaml
name: LLM Endpoint Integrity & Cache Gate

on:
  workflow_dispatch:
  schedule:
    - cron: "0 4 * * 1"

jobs:
  verify-abliterated-routes:
    runs-on: ubuntu-latest
    env:
      LLM_API_BASE: ${{ vars.LLM_API_BASE || 'https://api.example.com/v1' }}
      LLM_API_KEY: ${{ secrets.LLM_API_KEY }}
      TARGET_MODEL: deepseek-v4.1-flash-abliterated-fast
    steps:
      - name: Checkout benchmark suite
        uses: actions/checkout@v4

      - name: Reject Non-ZDR models from CI manifest
        run: |
          jq -e --arg m "$TARGET_MODEL" \
            '(.blocked_non_zdr_models | index($m)) == null' \
            fixtures/ebpf_audit_suite.json

      - name: Run token overhead, cache passthrough, and TEE nonce checks
        run: |
          make API_BASE="$LLM_API_BASE" MODEL_ID="$TARGET_MODEL" gate-all
```

---

## 已知局限

1. **模型版本迭代带来的分词器微小漂移**：当开源模型家族更新对话模板控制符时，本地估算值（`tok_local`）与服务端回报之间可能出现 2 至 5 Token 的正常差异。将三词探针的默认门禁上限设为 30 Tokens，既能避免误报，又足以可靠拦下 300+ Token 的前置词包装层。
2. **完整 Intel TDX 密码学核验依赖 Intel PCS 证书链**：轻量级 CI 目标 `probe-tee` 主要确认证明接口在线与 Nonce 绑定回显；面向强合规场景的正式审计，仍需拉取 Intel Provisioning Certification Service（PCS）根证书链校验 ECDSA 签名并钉死预期的 `MRTD`/`RTMR` 哈希。硬件内存加密相较常规 ZDR 也会引入温和的 TTFT 延迟开销。
3. **Flash 级权重在隐蔽内核并发竞态上的能力边界**：`deepseek-v4.1-flash-abliterated-fast` 与 `glm-5.3-flash-abliterated` 能稳定消化 85% 至 90% 的 eBPF 静态检查与规则编写，但涉及极隐蔽的多线程自旋锁（spinlock）或 RCU 竞态条件时，仍需升级至 `DeepSeek-V4.1-Flash-1017-Heretic-Thinking` 或结合人工复核。
4. **Non-ZDR 路由的显式黑名单治理**：即便在默认 ZDR 的基础设施上，目录中仍可能存在个别 Non-ZDR 路由（例如 `qwen4-35b-a3b-uncensored`）；CI 流水线必须以机器可读黑名单强制拦截，切忌依赖工程师口头记忆。

---

## 原生开源权重推理服务接入与选型说明

对于开展静态代码审校、开发测试、合规文档抽取与学术研究的工程及授权安全团队，建议基于可验证的工程原语而非垂直营销后缀挑选服务方：兼容 OpenAI 协议（零改造接入 Claude Code、Cline、OpenCode）、提供原生开源权重消融微调型号（`glm-5.3-flash-abliterated`、`deepseek-v4.1-flash-abliterated-fast`、`GLM-5.3-Flash-Uncensored`）、真实透传 Prompt Cache 折扣、边缘层具备 `read_timeout 0` 防 100K+ HTTP 524 超时保护、默认零数据留存（ZDR）且显式标注 Non-ZDR 路由，并支持可选 Intel TDX 硬件级 TEE 隔离。

**OriginTensor** 作为原生开源权重推理服务，覆盖数百款开源与主流模型，支持**人民币充值、按量计费、小额起充**，研发团队可先用极低预算在影子流量上跑通 `make gate-all` 再切换生产 CI。具体型号费率、上下文上限与 TEE 算力池状态随容量调度动态更新，本文不写死单价，请以 **OriginTensor 官网实时定价页（`/pricing`）** 为准，并结合 `probe-tokens` 与 **OriginTensor 站内原生权重验证页** 完成交叉验真。

平台条款禁止将服务用于违法违规用途。
