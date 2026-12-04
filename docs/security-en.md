# Security Policy & Verifiable Privacy Architecture

> Language / 语言：[中文](../SECURITY.md) | **English**

OriginTensor (`https://origintensor.com`) operates a stateless, **Zero Data Retention (ZDR)** streaming AI inference gateway and exposes public, cryptographically verifiable **Intel TDX hardware Trusted Execution Environment (TEE)** attestation for `-private` confidential models.

---

## 1. Reporting a Vulnerability

If you discover a security issue, privacy boundary defect, or authentication vulnerability, please report it responsibly through our official channels:

- **Security Contact**: `security@origintensor.com`
- **RFC 9116 Policy File**: https://origintensor.com/.well-known/security.txt
- **Privacy Policy & Live Browser Verifier**: https://origintensor.com/privacy#verifiable-zdr-tee
- **Stateless ZDR Architecture & Billing Schema Blueprint**: [zdr-architecture-en.md](./zdr-architecture-en.md)

We acknowledge security reports within **24 hours** and coordinate remediation promptly.

---

## 2. Field-Level Zero Data Retention (ZDR) Specification

| Data Category | Persistent Disk Storage | Scope & Technical Enforcement |
| :--- | :---: | :--- |
| **Prompt & Completion Content** (`messages`, `system`, `tools`, image inputs, `reasoning_content`, output text) | **0 Bytes** | Processed transiently in volatile memory via streaming passthrough; never written to disk and never used for training. The user console usage log neither stores nor displays historical prompt/response text. |
| **Edge Reverse-Proxy Logs** | **Redacted Metadata Only** | Records only HTTP status codes and paths for DDoS protection and availability diagnostics; strips `Authorization`, cookies, and query `token`/`code` parameters; never captures request or response bodies. |
| **Billing Ledger** | **Numeric Counters Only** | Stores timestamp, model ID, `prompt_tokens`, `cached_tokens`, `completion_tokens`, latency, and charge amount strictly for transparent pay-as-you-go reconciliation. |

---

## 3. Live Intel TDX Hardware TEE Attestation

OriginTensor exposes a public, login-free hardware attestation endpoint covering 12 `-private` models backed by open-source Intel TDX confidential computing infrastructure:

- **Live Attestation Endpoint**: `GET https://api.origintensor.com/v1/tee/attestation?model=<model_id>&nonce=<64_lowercase_hex>`
- **Supported Model Directory**: `GET https://api.origintensor.com/v1/tee/attestation`
- **Zero-Dependency Local Verifier**:

```bash
python3 scripts/verify_tee_attestation.py --model glm-5.3-uncensored-private
```

### Transparent Trust Boundary Disclosure
- `GET /v1/tee/attestation` cryptographically binds a caller-generated 32-byte random nonce into Intel TDX `quote[568:632]`, proving that the underlying inference cluster runs inside a hardware-attested enclave.
- OriginTensor's edge and billing gateway executes stateless streaming passthrough (0-byte content persistence) to deliver OpenAI & Anthropic `/v1/messages` dual-protocol compatibility and pay-as-you-go metering.
- Dedicated single-tenant GPU clusters for organizations requiring physical isolation and bare-metal custody are available at https://origintensor.com/compute.
