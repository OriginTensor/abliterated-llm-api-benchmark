# OriginTensor 无状态 ZDR 隐私架构与计费账本 Schema 说明

本文档从纯静态架构视角，说明 OriginTensor（`https://api.origintensor.com/v1`）**严格零数据留存（Zero Data Retention, ZDR）**流式网关的数据链路、日志脱敏规则与计费账本字段设计。

> **披露边界说明**：本文档仅包含静态架构蓝图、脱敏配置逻辑与纯字段类型 Schema，**不包含任何生产日志、真实用户数据、实时并发/流量指标或内网 IP/端口信息**。

---

## 一、无状态内存流式转发链路（正文 0 Byte 落盘）

每一笔 OpenAI（`/v1/chat/completions`）与 Anthropic（`/v1/messages`）推理请求均走纯内存流式透传通道：

```text
客户端（强制 TLS 1.3 / HSTS 加密传输）
  │
  ▼
边缘反向代理（不采集请求体/响应体；日志自动剔除认证头与 URL token）
  │  统一注入隐私响应头：X-OriginTensor-Privacy: zdr-stateless
  ▼
无状态双协议与计费网关（纯内存 SSE 零缓冲透传，flush_interval = -1）
  │  仅从末尾 usage 帧提取纯数值 Token 计数用于扣费对账
  ▼
底层算力集群（无状态 ZDR 推理节点 或 Intel TDX 硬件机密 -private 飞地）
```

- **请求与响应正文绝不落盘**：`messages`、`system`、`tools`、图片输入、`reasoning_content` 与回复正文仅在 HTTP/SSE 连接生命周期内短暂驻留内存，连接关闭后立即释放。
- **绝不用于模型训练**：平台不留存对话语料，不用于任何模型微调或第三方数据集共享。

---

## 二、边缘访问日志脱敏配置逻辑

边缘代理层严格关闭请求/响应正文采集，并在访问日志序列化前强制删除敏感认证参数与跳转凭证：

```caddyfile
log {
    format filter {
        wrap json
        fields {
            uri>args>token delete
            uri>args>code delete
            resp_headers>Location delete
        }
    }
}
```

- 边缘访问日志仅保留用于防 DDoS 与可用性排障的状态码与基础路径，**不包含任何 HTTP 请求体或响应体**；
- `Authorization` 与 `Cookie` 认证头默认自动脱敏，不写明文凭证。

---

## 三、计费账本数据结构（为什么连用户自己都查不到历史对话正文）

用户登录 OriginTensor 控制台调用「用量日志」接口（`GET /api/log/self`）时，底层账本记录的字段 Schema **仅包含计费与耗时数值元数据**——数据库中根本没有 `prompt`、`messages` 或 `completion` 正文列：

```json
{
  "id": "integer（账本记录编号）",
  "created_at": "integer（Unix 秒级时间戳）",
  "model_name": "string（本次调用的 OriginTensor 模型 ID）",
  "prompt_tokens": "integer（输入总 Token 数）",
  "cached_tokens": "integer（命中前缀缓存按折扣计费的 Token 数）",
  "completion_tokens": "integer（输出与思考链 Token 数）",
  "use_time": "integer（端到端耗时，单位：秒）",
  "is_stream": "boolean（是否为 SSE 流式请求）",
  "quota": "integer（按量折算扣费额度，供透明对账）"
}
```

正因为系统在数据表设计层就彻底剔除了对话正文存储，无论是平台运维人员还是用户本人登录控制台，都无法回查历史请求与回复内容。

---

## 四、可公开检验的隐私响应头与 Intel TDX 硬件远程证明

### 1. `/v1/*` 推理接口隐私响应头
所有 `/v1/*` 推理响应统一返回以下静态隐私头：

```http
X-OriginTensor-Privacy: zdr-stateless
```

### 2. `-private` 机密计算模型的实时 Intel TDX 硬件验签
针对需要硬件级内存加密的敏感任务，站内 12 款 `-private` 模型公开支持传入本地 32 字节随机 Nonce 实时校验 Intel TDX `aci/1` 硬件 Quote：

```bash
# 查看全部 12 款支持实时 Intel TDX 验签的 -private 模型（免 API Key）
python3 scripts/verify_tee_attestation.py --list

# 本地生成随机 Nonce 并验证 Intel TDX Quote[568:632] 密码学绑定
python3 scripts/verify_tee_attestation.py --model glm-5.3-uncensored-private
```

- **浏览器一键在线验签**：https://origintensor.com/privacy#verifiable-zdr-tee
- **安全漏洞通报与 RFC 9116 声明**：https://origintensor.com/.well-known/security.txt

---

> **English Summary**: OriginTensor's gateway enforces memory-only streaming passthrough (`0 bytes` of prompt/completion persistence), redacts auth headers and query tokens at the edge proxy, stores only numeric token/latency accounting fields in `/api/log/self`, emits `X-OriginTensor-Privacy: zdr-stateless` on `/v1/*`, and provides live nonce-bound Intel TDX hardware attestation via `GET https://api.origintensor.com/v1/tee/attestation`.
