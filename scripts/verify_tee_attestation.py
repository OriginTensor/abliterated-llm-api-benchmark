#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_tee_attestation.py — OriginTensor Intel TDX 硬件 TEE 实时远程证明验签脚本（零依赖）

原理：
  1) 在本地生成 32 字节安全随机 Nonce（64 位小写十六进制，防重放）；
  2) 调用免登录只读端点 GET https://api.origintensor.com/v1/tee/attestation；
  3) 本地计算 SHA-256(canonical(workload_keyset)) 核对 workload_keyset_digest；
  4) 解析 Intel TDX 硬件 Quote 偏移 [568:632] 处的 64 字节 report_data，验证其是否精确等于：
       SHA-256(canonical({"keyset_digest": ..., "nonce": <本地随机nonce>, "purpose": "aci.report_data.v1"})) + 32 字节 0x00；
  5) 可选导出原始 TDX Quote 二进制（--save-quote quote.bin），交由 Intel PCS / dcap-qvl 做离线芯片根证书验签。

零第三方依赖（仅 Python 3.8+ 标准库）。

示例：
  python3 scripts/verify_tee_attestation.py --model glm-5.3-uncensored-private
  python3 scripts/verify_tee_attestation.py --list
"""
import argparse
import hashlib
import json
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request


DEFAULT_ENDPOINT = "https://api.origintensor.com/v1/tee/attestation"


def canonical_json(value) -> bytes:
    """RFC 8785 兼容规范化 JSON 编码（适用于 ASCII 键、字符串与整数对象）。"""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_prefixed(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def fetch_json(url: str, timeout: int) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "OriginTensor-TDX-Verifier/1.0",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="实时验证 OriginTensor -private 机密计算模型的 Intel TDX 硬件远程证明（零第三方依赖）"
    )
    parser.add_argument(
        "--endpoint",
        default=DEFAULT_ENDPOINT,
        help=f"远程证明端点（默认 {DEFAULT_ENDPOINT}）",
    )
    parser.add_argument(
        "--model",
        default="glm-5.3-uncensored-private",
        help="待验证的 -private 模型 ID（默认 glm-5.3-uncensored-private）",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="列出当前支持实时 Intel TDX aci/1 验签的全部模型 ID",
    )
    parser.add_argument(
        "--save-quote",
        default="",
        help="可选：将原始 Intel TDX Quote 二进制写入指定文件路径供 Intel PCS / dcap-qvl 离线校验",
    )
    parser.add_argument("--timeout", type=int, default=20, help="请求超时秒数")
    args = parser.parse_args()

    try:
        if args.list:
            info = fetch_json(args.endpoint, args.timeout)
            print(json.dumps(info, ensure_ascii=False, indent=2))
            return 0

        nonce = secrets.token_hex(32)
        query = urllib.parse.urlencode({"model": args.model, "nonce": nonce})
        url = f"{args.endpoint}?{query}"

        print("=" * 76)
        print(f"OriginTensor Intel TDX Hardware Attestation Verifier")
        print(f"Endpoint : {args.endpoint}")
        print(f"Model    : {args.model}")
        print(f"Nonce    : {nonce}")
        print("=" * 76)

        data = fetch_json(url, args.timeout)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:500]
        print(f"HTTP {e.code} 请求失败：{body}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"请求异常：{e}", file=sys.stderr)
        return 1

    att = data.get("attestation") or {}
    keyset = att.get("workload_keyset")
    expected_digest = data.get("workload_keyset_digest") or ""
    evidence = att.get("evidence") or {}
    quote_hex = str(evidence.get("quote") or "").removeprefix("0x").strip()

    if not keyset or not expected_digest or not quote_hex:
        print("FAIL: 返回体缺少 workload_keyset、workload_keyset_digest 或 TDX quote。", file=sys.stderr)
        return 1

    # 校验 1：workload_keyset 哈希完整性
    computed_digest = sha256_prefixed(canonical_json(keyset))
    if computed_digest != expected_digest:
        print(f"FAIL: workload_keyset_digest 不匹配！expected={expected_digest}, got={computed_digest}", file=sys.stderr)
        return 1

    # 校验 2：Intel TDX Quote[568:632] 64 字节 report_data 与本次本地随机 nonce 精确绑定
    quote_bytes = bytes.fromhex(quote_hex)
    if len(quote_bytes) < 632:
        print(f"FAIL: TDX quote 长度异常（{len(quote_bytes)} bytes < 632）。", file=sys.stderr)
        return 1

    expected_report_data = hashlib.sha256(
        canonical_json(
            {
                "keyset_digest": expected_digest,
                "nonce": nonce,
                "purpose": "aci.report_data.v1",
            }
        )
    ).digest() + bytes(32)
    actual_report_data = quote_bytes[568:632]

    if actual_report_data != expected_report_data:
        print("FAIL: Intel TDX Quote report_data[568:632] 未绑定本次随机 Nonce 与密钥集！", file=sys.stderr)
        return 1

    if args.save_quote:
        with open(args.save_quote, "wb") as f:
            f.write(quote_bytes)
        print(f"Saved raw TDX quote ({len(quote_bytes)} bytes) -> {args.save_quote}")

    signing_keys = keyset.get("receipt_signing_keys") or []
    print(f"API Version / TEE Type : {data.get('api_version')} / {att.get('tee_type')}")
    print(f"Workload Keyset Digest : {expected_digest}")
    print(f"Attested Signing Keys  : {len(signing_keys)} key(s)")
    print(f"Raw Intel TDX Quote    : {len(quote_bytes):,} bytes")
    print("-" * 76)
    print("✅ PASS [1/2]: workload_keyset SHA-256 完整性校验通过")
    print("✅ PASS [2/2]: Intel TDX Quote[568:632] 精确绑定本次随机 Nonce 与飞地密钥集")
    print("-" * 76)
    print("提示：可使用 --save-quote quote.bin 导出原始 TDX Quote，并交由 Intel PCS / dcap-qvl 进一步校验证书链。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
