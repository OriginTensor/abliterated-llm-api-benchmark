# OriginTensor Stateless ZDR Architecture & Billing Schema Blueprint

This document explains the **static architectural design** behind OriginTensor's Zero Data Retention (ZDR) inference gateway (`https://api.origintensor.com/v1`).

> **Scope note**: This file documents static system design, redaction rules, and data-model schemas only. It contains no production logs, no user data, no traffic metrics, and no internal host/port details.

---

## 1. Stateless Streaming Request Path (0-Byte Content Persistence)

Every OpenAI (`/v1/chat/completions`) and Anthropic (`/v1/messages`) inference request flows through a stateless memory-only streaming pipeline:

```text
Client (TLS 1.3 / HSTS)
  │
  ▼
Edge Reverse Proxy (Zero body logging; strips Authorization / cookies / query tokens)
  │  Adds response header: X-OriginTensor-Privacy: zdr-stateless
  ▼
Stateless Billing & Protocol Gateway (In-memory SSE passthrough, flush_interval = -1)
  │  Extracts ONLY numeric usage counters from final usage chunk
  ▼
Inference Compute Cluster (ZDR stateless nodes or Intel TDX -private enclaves)
```

- **Prompt & completion payloads are never written to disk**: `messages`, `system`, `tools`, image payloads, `reasoning_content`, and completion text remain strictly transient in volatile RAM during the HTTP/SSE lifecycle and are garbage-collected once the stream closes.
- **No secondary training or dataset retention**: OriginTensor never trains models on customer traffic and never resells prompt/response corpora.

---

## 2. Edge Access-Log Redaction Pattern

The edge proxy is configured to avoid capturing request/response bodies and to strip sensitive query parameters and redirect tokens at log-serialization time:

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

- Standard reverse-proxy access logs contain **zero** HTTP request bodies and **zero** HTTP response bodies.
- `Authorization` and `Cookie` headers are automatically redacted before serialization.
- Any request/response inspection in operational troubleshooting uses numeric status codes, model IDs, and latencies only.

---

## 3. Billing Ledger Schema (Why Even Users Cannot Read Past Prompts)

When an authenticated user inspects their own usage history in the OriginTensor Console (`GET /api/log/self`), the ledger record schema consists strictly of **accounting & latency metadata** — there are **no `prompt`, `messages`, or `completion` text columns** in the usage-log data model:

```json
{
  "id": "integer (ledger entry ID)",
  "created_at": "integer (unix timestamp in seconds)",
  "model_name": "string (requested OriginTensor model ID)",
  "prompt_tokens": "integer (total input tokens billed)",
  "cached_tokens": "integer (prefix cache read tokens billed at discounted rate)",
  "completion_tokens": "integer (output + reasoning tokens billed)",
  "use_time": "integer (end-to-end request duration in seconds)",
  "is_stream": "boolean (whether SSE streaming was enabled)",
  "quota": "integer (internal billing units deducted for reconciliation)"
}
```

Because conversation text is never stored in the billing database in the first place, neither support staff nor logged-in console sessions can retrieve historical prompt or response bodies.

---

## 4. Verifiable Privacy Headers & Hardware TEE Attestation

### A. Response Header on `/v1/*`

All `/v1/*` inference endpoints return:

```http
X-OriginTensor-Privacy: zdr-stateless
```

This header signals that the request was handled through OriginTensor's stateless ZDR streaming gateway.

### B. Cryptographic Intel TDX Verification for `-private` Models

For workloads requiring hardware-enforced memory encryption in addition to stateless ZDR routing, 12 `-private` models expose live, nonce-bound Intel TDX `aci/1` hardware attestation reports:

```bash
# List all 12 live Intel TDX verifiable -private models (no API key required)
python3 scripts/verify_tee_attestation.py --list

# Generate a fresh 32-byte random nonce and verify TDX quote[568:632] locally
python3 scripts/verify_tee_attestation.py --model glm-5.3-uncensored-private
```

- Browser one-click Web Crypto verifier: https://origintensor.com/privacy#verifiable-zdr-tee
- Security contact & RFC 9116 disclosure policy: https://origintensor.com/.well-known/security.txt
