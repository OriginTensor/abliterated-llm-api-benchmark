# 安全策略与可验证隐私架构（Security Policy & Verifiable Privacy）

OriginTensor（`https://origintensor.com`）采用无状态、**严格零数据留存（ZDR, Zero Data Retention）**流式推理网关，并为 `-private` 机密计算模型提供公开可验签的 **Intel TDX 硬件级可信执行环境（TEE）**远程证明。

---

## 一、安全漏洞通报通道

如发现任何安全隐患、隐私边界异常或鉴权问题，欢迎通过以下官方渠道负责任地向我们通报：

- **安全响应邮箱**：`security@origintensor.com`
- **RFC 9116 标准安全声明**：https://origintensor.com/.well-known/security.txt
- **隐私政策与在线验签页**：https://origintensor.com/privacy#verifiable-zdr-tee
- **无正文 ZDR 架构与账本 Schema 说明**：[docs/zdr-architecture.md](./docs/zdr-architecture.md)

我们通常会在 **24 小时内**确认收到安全报告并第一时间响应修复。

---

## 二、字段级零数据留存（ZDR）规范

| 数据类别 | 磁盘持久化存储 | 处理范围与技术边界 |
| :--- | :---: | :--- |
| **对话与补全正文**（`messages`、`system`、`tools`、图片输入、`reasoning_content`、输出文本） | **0 Byte** | 仅在易失性内存中瞬时流式透传，绝不写入磁盘、绝不用于模型训练；用户控制台「调用日志」同样不存储、不展示任何历史聊天正文。 |
| **边缘反向代理日志** | **仅脱敏元数据** | 仅记录用于防攻击与可用性排障的 HTTP 状态码与路径；强制剔除 `Authorization`、Cookie 与 URL `token`/`code` 参数，绝不采集请求体或响应体。 |
| **计费对账账本** | **仅记数值字段** | 仅留存时间戳、模型 ID、`prompt_tokens`、`cached_tokens`、`completion_tokens`、耗时与扣费金额，用于透明按量核账。 |

---

## 三、实时 Intel TDX 硬件 TEE 远程证明

OriginTensor 为 12 款由开源 Intel TDX 机密计算基础设施承载的 `-private` 模型开放了**免登录公开硬件远程证明端点**：

- **实时验签端点**：`GET https://api.origintensor.com/v1/tee/attestation?model=<model_id>&nonce=<64位小写hex>`
- **查看支持模型目录**：`GET https://api.origintensor.com/v1/tee/attestation`
- **零依赖本地验签脚本**：

```bash
python3 scripts/verify_tee_attestation.py --model glm-5.3-uncensored-private
```

### 信任边界透明说明
- `GET /v1/tee/attestation` 通过调用方自行生成的 32 字节随机 Nonce 绑定至 Intel TDX `quote[568:632]`，从密码学上证明底层推理集群运行于经硬件签名的可信飞地之中。
- OriginTensor 边缘与计费网关执行无状态流式透传（0 Byte 正文落盘），负责 OpenAI / Anthropic `/v1/messages` 双协议兼容与按量结算。
- 如企业需要物理隔离与独占 GPU 裸机托管，请参阅 https://origintensor.com/compute 。

---

> **English Summary**: OriginTensor operates a stateless Zero Data Retention (ZDR) streaming API gateway (`0 bytes` prompt/completion disk storage; billing ledger records numeric token counters only) and exposes a public, nonce-bound Intel TDX hardware attestation endpoint (`GET https://api.origintensor.com/v1/tee/attestation`) covering 12 `-private` models. Report vulnerabilities to `security@origintensor.com` (RFC 9116: `https://origintensor.com/.well-known/security.txt`).
