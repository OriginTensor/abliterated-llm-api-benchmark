# OriginTensor Stateless ZDR Privacy Architecture & Billing Schema Blueprint

> Language / 语言：[中文](./zdr-architecture.md) | **English**

This document outlines the **static architectural design** behind OriginTensor's Zero Data Retention (ZDR) streaming inference gateway (`https://api.origintensor.com/v1`), including its request data flow, edge log-redaction pattern, and usage-ledger schema.

> **Disclosure scope**: This blueprint contains static architecture design, redaction rules, and field-type schemas only. It includes **no production logs, no customer traffic, no concurrency metrics, and no internal host/port information**.

---

## 1. Stateless Memory-Only Streaming Path (0-Byte Content Persistence)

Every OpenAI (`/v1/chat/completions`) and Anthropic (`/v1/messages`) inference request traverses a stateless in-memory streaming pipeline:

```text
Client (Enforced TLS 1.3 / HSTS)
  │
  ▼
Edge Reverse Proxy (Zero body logging; strips Authorization / cookies / query tokens)
  │  Injects response header: X-OriginTensor-Privacy: zdr-stateless
  ▼
Stateless Dual-Protocol & Billing Gateway (In-memory SSE passthrough, flush_interval = -1)
  │  Extracts numeric token counts from the terminal usage chunk only
  ▼
Compute Cluster (Stateless ZDR inference nodes or Intel TDX -private enclaves)
```

- **Zero disk persistence for prompt/response bodies**: `messages`, `system`, `tools`, image inputs, `reasoning_content`, and completion text reside solely in volatile RAM for the lifetime of the HTTP/SSE stream and are immediately discarded upon stream termination.
- **No model training**: Customer payloads are never stored for fine-tuning, evaluation, or third-party dataset sharing.

---

## 2. Edge Access-Log Redaction Pattern

The edge proxy never captures HTTP request or response bodies and explicitly deletes sensitive query arguments and redirect headers during JSON log serialization:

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

- Operational access logs retain only status codes and paths required for DDoS mitigation and availability diagnostics.
- `Authorization` and `Cookie` credentials are automatically redacted and never written in plaintext.

---

## 3. Billing Ledger Schema (Why Even Users Cannot Query Past Prompts)

When an authenticated user queries their usage history in the OriginTensor Console (`GET /api/log/self`), the ledger record schema consists strictly of **accounting and latency metadata** — the underlying usage table contains **no `prompt`, `messages`, or `completion` text columns**:

```json
{
  "id": "integer (ledger record ID)",
  "created_at": "integer (unix timestamp in seconds)",
  "model_name": "string (OriginTensor model ID requested)",
  "prompt_tokens": "integer (total input tokens billed)",
  "cached_tokens": "integer (prefix cache read tokens billed at discounted rate)",
  "completion_tokens": "integer (output + reasoning tokens billed)",
  "use_time": "integer (end-to-end duration in seconds)",
  "is_stream": "boolean (whether SSE streaming was enabled)",
  "quota": "integer (billing units deducted for reconciliation)"
}
```

Because conversation content is structurally excluded from the billing schema, neither platform operators nor logged-in console users can retrieve historical prompts or completions.

---

## 4. Verifiable Privacy Headers & Live Intel TDX Hardware Attestation

### 1. `/v1/*` Privacy Response Header
All `/v1/*` inference endpoints emit the following static response header:

```http
X-OriginTensor-Privacy: zdr-stateless
```

### 2. Live Nonce-Bound Intel TDX Verification for `-private` Models
For sensitive workloads requiring hardware-enforced memory encryption, 12 `-private` models expose live, nonce-bound Intel TDX `aci/1` attestation quotes:

```bash
# List all 12 live Intel TDX verifiable -private models (no API key required)
python3 scripts/verify_tee_attestation.py --list

# Generate a fresh 32-byte random nonce and verify Intel TDX quote[568:632] locally
python3 scripts/verify_tee_attestation.py --model glm-5.3-uncensored-private
```

- **One-click browser Web Crypto verifier**: https://origintensor.com/privacy#verifiable-zdr-tee
- **Security contact & RFC 9116 policy**: https://origintensor.com/.well-known/security.txt
