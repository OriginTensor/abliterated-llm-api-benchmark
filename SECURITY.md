# Security Policy & Verifiable Privacy Architecture

OriginTensor (`https://origintensor.com`) operates a stateless, Zero Data Retention (ZDR) AI inference gateway and provides verifiable hardware Trusted Execution Environment (TEE) routing for `-private` confidential models.

## 1. Reporting a Vulnerability

If you discover a security issue, privacy leak, or authentication bug, please report it responsibly:

- **Security Contact**: `security@origintensor.com`
- **RFC 9116 Policy File**: https://origintensor.com/.well-known/security.txt
- **Privacy & Field-Level Retention Policy**: https://origintensor.com/privacy#verifiable-zdr-tee
- **Stateless ZDR Architecture & Billing Schema Blueprint**: [docs/zdr-architecture.md](./docs/zdr-architecture.md)

We acknowledge security reports within 24 hours and coordinate remediation promptly.

## 2. Field-Level Zero Data Retention (ZDR) Specification

| Data Category | Persistent Disk Storage | Scope & Enforcement |
| :--- | :---: | :--- |
| Prompt & Completion Content (`messages`, `system`, `tools`, images, `reasoning_content`, output text) | **0 Bytes** | Processed transiently in memory via streaming passthrough; never written to disk and never used for training. The user console usage log does not store or display prompt/response text. |
| Edge Reverse-Proxy Logs | **Redacted Metadata Only** | Records only HTTP status/path for DDoS and availability diagnostics; strips `Authorization`, cookies, and query `token`/`code` fields; never captures request or response bodies. |
| Billing Ledger | **Numeric Counters Only** | Stores `timestamp`, `model_name`, `prompt_tokens`, `cached_tokens`, `completion_tokens`, `latency_ms`, and charge amount for transparent pay-as-you-go reconciliation. |

## 3. Live Intel TDX Hardware TEE Attestation

OriginTensor exposes a public, login-free hardware attestation endpoint covering 12 `-private` confidential models backed by open-source Intel TDX confidential computing infrastructure:

- **Endpoint**: `GET https://api.origintensor.com/v1/tee/attestation?model=<model_id>&nonce=<64_lowercase_hex>`
- **Model Directory**: `GET https://api.origintensor.com/v1/tee/attestation`
- **Zero-Dependency Verifier**:

```bash
python3 scripts/verify_tee_attestation.py --model glm-5.3-uncensored-private
```

### Trust Boundary Disclosure

- `GET /v1/tee/attestation` proves cryptographically (via fresh caller-supplied 32-byte nonce bound inside Intel TDX `quote[568:632]`) that the underlying inference cluster runs inside an attested hardware enclave.
- OriginTensor's edge and billing gateway performs stateless streaming passthrough (0-byte content retention) to provide OpenAI/Anthropic dual-protocol compatibility and pay-as-you-go metering.
- Dedicated single-tenant GPU clusters for organizations requiring physical isolation and direct bare-metal enclave custody are available via https://origintensor.com/compute.
