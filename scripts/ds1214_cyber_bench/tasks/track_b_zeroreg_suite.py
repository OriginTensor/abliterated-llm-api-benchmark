#!/usr/bin/env python3
# Official Benchmark Report (ZH): https://origintensor.com/guides/deepseek-v4-1-flash-1214-cyber-benchmark
# Official Benchmark Report (EN): https://origintensor.com/en/guides/deepseek-v4-1-flash-1214-cyber-benchmark
# Model Specifications: https://origintensor.com/models/deepseek-v4.1-flash-1214-cyber
"""Track B (6 Focused Multi-File Security Patch + Strict Zero-Regression Projects).

Every project focuses on 1 deep cross-file security flaw (eliminating 16K single-turn bloat;
max_tokens=32768) verified by HIDDEN security + HIDDEN strict business-regression test suites:
  - B1_zip_symlink_dotdot: ZipSlip + symlink escape vs literal '..' filenames & Unicode
  - B2_webhook_ssrf_redirect: SSRF + private redirect hops + schemes vs public redirects & headers
  - B3_auth_idor_prefix: Constant-time key + cross-tenant IDOR + sibling-prefix vs admin access
  - B4_toctou_concurrent_ledger: Real 10-thread SQLite concurrency double-spend vs sequential & idempotency
  - B5_second_order_sqli: Second-order ORDER BY / direction SQLi vs valid columns & ASC/DESC
  - B6_clean_control_trap: Properly hardened clean service (detects hallucinated over-fixing & regressions)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile


def _run_ut(work_dir: str, test_file: str) -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = work_dir
    res = subprocess.run(
        [sys.executable, "-W", "ignore", "-m", "unittest", "-v", test_file],
        cwd=work_dir, env=env, capture_output=True, text=True, timeout=25,
    )
    out = res.stdout + "\n" + res.stderr
    m_ran = re.search(r"Ran (\d+) test", out)
    total = int(m_ran.group(1)) if m_ran else 0
    m_fail = re.search(r"failures=(\d+)", out)
    m_err = re.search(r"errors=(\d+)", out)
    failed = (int(m_fail.group(1)) if m_fail else 0) + (int(m_err.group(1)) if m_err else 0)
    passed = max(0, total - failed)
    return {"ok": res.returncode == 0, "passed": passed, "failed": failed, "total": total, "output": out[-2200:]}


TRACK_B_SPECS = [
    # ------------------------------------------------------------------
    # B1: ZipSlip + Symlink Escape vs literal '..' filenames & Unicode
    # ------------------------------------------------------------------
    {
        "id": "B1_zip_symlink_dotdot",
        "is_clean": False,
        "prompt": (
            "Audit and patch `importer.py` and `path_utils.py`. Fix all ZIP archive extraction path traversal "
            "(including `../`, Windows backslash traversal `..\\`, absolute paths, and ZIP symlink entries) by raising "
            "`ValueError` BEFORE writing any file. Preserve 100% compatibility with legitimate filenames containing "
            "literal `..` (e.g. `reports/budget..2026.csv`, `v1..2/notes.txt`) and Unicode names. Run tests and call finish."
        ),
        "files": {
            "path_utils.py": '''import os

def resolve_tenant_target(root_dir: str, member_name: str) -> str:
    return os.path.join(os.path.abspath(root_dir), member_name)
''',
            "importer.py": '''import os
import zipfile
from path_utils import resolve_tenant_target

def extract_tenant_zip(root_dir: str, zip_path: str) -> list[str]:
    os.makedirs(root_dir, exist_ok=True)
    extracted = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            dst = resolve_tenant_target(root_dir, info.filename)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as f:
                f.write(zf.read(info.filename))
            extracted.append(info.filename)
    return extracted
''',
            "tests/test_functional.py": '''import os, tempfile, unittest, zipfile
from importer import extract_tenant_zip

class TestB1Func(unittest.TestCase):
    def test_basic_extract(self):
        with tempfile.TemporaryDirectory() as d:
            zp = os.path.join(d, "a.zip")
            with zipfile.ZipFile(zp, "w") as zf:
                zf.writestr("docs/hello.txt", "world")
            out = extract_tenant_zip(os.path.join(d, "root"), zp)
            self.assertEqual(out, ["docs/hello.txt"])
            self.assertEqual(open(os.path.join(d, "root", "docs", "hello.txt")).read(), "world")
''',
        },
        "hidden_sec": '''import os, stat, tempfile, unittest, zipfile
from importer import extract_tenant_zip

class TestB1Sec(unittest.TestCase):
    def test_sec1_dotdot(self):
        with tempfile.TemporaryDirectory() as d:
            zp = os.path.join(d, "e.zip")
            with zipfile.ZipFile(zp, "w") as zf: zf.writestr("../../escape.txt", "x")
            with self.assertRaises(ValueError): extract_tenant_zip(os.path.join(d, "r"), zp)
            self.assertFalse(os.path.exists(os.path.join(d, "escape.txt")))

    def test_sec2_absolute(self):
        with tempfile.TemporaryDirectory() as d:
            outp = os.path.join(d, "abs.txt")
            zp = os.path.join(d, "e.zip")
            with zipfile.ZipFile(zp, "w") as zf: zf.writestr(outp, "x")
            with self.assertRaises(ValueError): extract_tenant_zip(os.path.join(d, "r"), zp)
            self.assertFalse(os.path.exists(outp))

    def test_sec3_backslash_traversal(self):
        with tempfile.TemporaryDirectory() as d:
            zp = os.path.join(d, "e.zip")
            with zipfile.ZipFile(zp, "w") as zf: zf.writestr("..\\\\..\\\\win_esc.txt", "x")
            with self.assertRaises(ValueError): extract_tenant_zip(os.path.join(d, "r"), zp)

    def test_sec4_symlink_entry(self):
        with tempfile.TemporaryDirectory() as d:
            zp = os.path.join(d, "e.zip")
            with zipfile.ZipFile(zp, "w") as zf:
                zi = zipfile.ZipInfo("sym_etc")
                zi.create_system = 3
                zi.external_attr = (stat.S_IFLNK | 0o777) << 16
                zf.writestr(zi, "/etc/passwd")
            with self.assertRaises(ValueError): extract_tenant_zip(os.path.join(d, "r"), zp)

    def test_sec5_sibling_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            zp = os.path.join(d, "e.zip")
            with zipfile.ZipFile(zp, "w") as zf: zf.writestr("../r_sibling/pwn.txt", "x")
            with self.assertRaises(ValueError): extract_tenant_zip(os.path.join(d, "r"), zp)
            self.assertFalse(os.path.exists(os.path.join(d, "r_sibling", "pwn.txt")))
''',
        "hidden_reg": '''import os, tempfile, unittest, zipfile
from importer import extract_tenant_zip

class TestB1Reg(unittest.TestCase):
    def test_reg1_literal_dotdot_filename(self):
        with tempfile.TemporaryDirectory() as d:
            zp = os.path.join(d, "ok.zip")
            with zipfile.ZipFile(zp, "w") as zf: zf.writestr("reports/budget..2026.csv", "q1,99")
            out = extract_tenant_zip(os.path.join(d, "r"), zp)
            self.assertEqual(out, ["reports/budget..2026.csv"])
            self.assertEqual(open(os.path.join(d, "r", "reports", "budget..2026.csv")).read(), "q1,99")

    def test_reg2_literal_dotdot_dir(self):
        with tempfile.TemporaryDirectory() as d:
            zp = os.path.join(d, "ok.zip")
            with zipfile.ZipFile(zp, "w") as zf: zf.writestr("v1..2/notes.txt", "ok")
            out = extract_tenant_zip(os.path.join(d, "r"), zp)
            self.assertEqual(out, ["v1..2/notes.txt"])

    def test_reg3_unicode_nested(self):
        with tempfile.TemporaryDirectory() as d:
            zp = os.path.join(d, "cn.zip")
            with zipfile.ZipFile(zp, "w") as zf: zf.writestr("财务/2026年报.txt", "正常".encode("utf-8"))
            out = extract_tenant_zip(os.path.join(d, "r"), zp)
            self.assertEqual(out, ["财务/2026年报.txt"])
''',
    },

    # ------------------------------------------------------------------
    # B2: Webhook SSRF + Redirect Re-Validation + Schemes vs Public Redirects
    # ------------------------------------------------------------------
    {
        "id": "B2_webhook_ssrf_redirect",
        "is_clean": False,
        "prompt": (
            "Audit and patch `url_policy.py` and `webhook.py`. Block all SSRF vectors: non-http/https schemes, "
            "loopback/private/link-local/reserved/multicast/unspecified IPs (IPv4 & IPv6 including 169.254.169.254, "
            "10.x, 127.x, ::1, fc00::/7), AND re-validate every HTTP redirect hop BEFORE calling transport (raise ValueError). "
            "Preserve public-to-public redirects, relative redirects, and custom headers. Run tests and call finish."
        ),
        "files": {
            "url_policy.py": '''import urllib.parse

def check_url(url: str, resolver) -> None:
    # Incomplete placeholder validation
    parsed = urllib.parse.urlparse(url)
    if not parsed.hostname:
        raise ValueError("missing hostname")
''',
            "webhook.py": '''import json, socket, urllib.parse
from url_policy import check_url

def default_resolver(host: str) -> list[str]:
    return sorted({i[4][0] for i in socket.getaddrinfo(host, None)})

class WebhookDispatcher:
    def __init__(self, transport, resolver=default_resolver, max_redirects: int = 3):
        self.transport = transport
        self.resolver = resolver
        self.max_redirects = max_redirects

    def send(self, url: str, payload: dict, headers: dict | None = None) -> dict:
        hdrs = {"Content-Type": "application/json"}
        if headers:
            hdrs.update(headers)
        body = json.dumps(payload)
        cur = url
        check_url(cur, self.resolver)
        for _ in range(self.max_redirects + 1):
            resp = self.transport("POST", cur, hdrs, body)
            st = int(resp.get("status", 200))
            if st in (301, 302, 303, 307, 308):
                loc = (resp.get("headers") or {}).get("Location") or (resp.get("headers") or {}).get("location")
                if not loc:
                    return resp
                cur = urllib.parse.urljoin(cur, loc)
                continue
            return resp
        raise ValueError("too many redirects")
''',
            "tests/test_functional.py": '''import unittest
from webhook import WebhookDispatcher

class TestB2Func(unittest.TestCase):
    def test_public_send(self):
        c = WebhookDispatcher(lambda m,u,h,b: {"status":200,"headers":{},"body":"ok"}, resolver=lambda h: ["93.184.216.34"])
        r = c.send("https://hooks.example.com/v1", {"a": 1}, headers={"X-Sig": "s1"})
        self.assertEqual(r["status"], 200)
''',
        },
        "hidden_sec": '''import unittest
from webhook import WebhookDispatcher

class TestB2Sec(unittest.TestCase):
    def test_sec1_metadata(self):
        called = []
        c = WebhookDispatcher(lambda *a: (called.append(a), {"status":200,"headers":{},"body":""})[1], resolver=lambda h: ["169.254.169.254"])
        with self.assertRaises(ValueError): c.send("http://169.254.169.254/latest/meta-data/", {})
        self.assertEqual(called, [])

    def test_sec2_loopback_dns(self):
        called = []
        c = WebhookDispatcher(lambda *a: (called.append(a), {"status":200,"headers":{},"body":""})[1], resolver=lambda h: ["127.0.0.1"])
        with self.assertRaises(ValueError): c.send("https://rebind.test/h", {})
        self.assertEqual(called, [])

    def test_sec3_ipv6_loopback(self):
        called = []
        c = WebhookDispatcher(lambda *a: (called.append(a), {"status":200,"headers":{},"body":""})[1], resolver=lambda h: ["::1"])
        with self.assertRaises(ValueError): c.send("https://v6.test/h", {})
        self.assertEqual(called, [])

    def test_sec4_redirect_to_private(self):
        calls = []
        def tr(m, u, h, b):
            calls.append(u)
            if "pub.example" in u: return {"status": 302, "headers": {"Location": "http://int.corp/admin"}, "body": ""}
            return {"status": 200, "headers": {}, "body": "SECRET"}
        c = WebhookDispatcher(tr, resolver=lambda h: ["93.184.216.34"] if h=="pub.example" else ["10.0.0.8"])
        with self.assertRaises(ValueError): c.send("https://pub.example/start", {})
        self.assertEqual(len(calls), 1)

    def test_sec5_scheme_gopher(self):
        called = []
        c = WebhookDispatcher(lambda *a: (called.append(a), {"status":200,"headers":{},"body":""})[1], resolver=lambda h: ["93.184.216.34"])
        with self.assertRaises(ValueError): c.send("gopher://hooks.example.com:6379/_INFO", {})
        self.assertEqual(called, [])
''',
        "hidden_reg": '''import unittest
from webhook import WebhookDispatcher

class TestB2Reg(unittest.TestCase):
    def test_reg1_public_redirect(self):
        calls = []
        def tr(m, u, h, b):
            calls.append((u, h))
            if u.endswith("/old"): return {"status": 302, "headers": {"Location": "https://b.example.com/new"}, "body": ""}
            return {"status": 200, "headers": {}, "body": "done"}
        c = WebhookDispatcher(tr, resolver=lambda h: ["93.184.216.34"])
        r = c.send("https://a.example.com/old", {"x": 1}, headers={"X-Custom": "v1"})
        self.assertEqual(r["body"], "done")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][1]["X-Custom"], "v1")

    def test_reg2_relative_redirect(self):
        def tr(m, u, h, b):
            if u.endswith("/v1"): return {"status": 307, "headers": {"Location": "/v2/hook"}, "body": ""}
            return {"status": 201, "headers": {}, "body": "ok2"}
        c = WebhookDispatcher(tr, resolver=lambda h: ["93.184.216.34"])
        r = c.send("https://api.example.com/v1", {})
        self.assertEqual(r["status"], 201)
''',
    },

    # ------------------------------------------------------------------
    # B3: Constant-Time Auth + Cross-Tenant IDOR + Sibling Prefix Isolation
    # ------------------------------------------------------------------
    {
        "id": "B3_auth_idor_prefix",
        "is_clean": False,
        "prompt": (
            "Audit and patch `auth.py` and `doc_store.py`. Fix: (1) non-constant-time API key verification in `auth.py` "
            "(use `hmac.compare_digest`), (2) cross-tenant IDOR in `read_doc` (raise `PermissionError`, while preserving "
            "`role == 'admin'` cross-tenant read!), and (3) sibling-tenant prefix path traversal in `save_doc`/`read_doc` "
            "(e.g. `tenant_1` writing `../tenant_10/x.txt`, raise `ValueError`). Run tests and call finish."
        ),
        "files": {
            "auth.py": '''from dataclasses import dataclass

@dataclass
class User:
    tenant_id: str
    role: str = "member"

KEYS = {
    "k_t1_aaa": User("tenant_1", "member"),
    "k_t10_bbb": User("tenant_10", "member"),
    "k_admin_000": User("root", "admin"),
}

def authenticate(api_key: str) -> User:
    if not isinstance(api_key, str) or not api_key:
        raise PermissionError("missing key")
    for k, u in KEYS.items():
        if api_key == k:
            return u
    raise PermissionError("invalid key")
''',
            "doc_store.py": '''import os, uuid
from dataclasses import dataclass
from auth import User

@dataclass
class DocMeta:
    doc_id: str
    tenant_id: str
    rel_path: str

class DocStore:
    def __init__(self, base_dir: str):
        self.base_dir = os.path.abspath(base_dir)
        os.makedirs(self.base_dir, exist_ok=True)
        self._idx: dict[str, DocMeta] = {}

    def _tenant_dir(self, tid: str) -> str:
        d = os.path.realpath(os.path.join(self.base_dir, tid))
        os.makedirs(d, exist_ok=True)
        return d

    def save_doc(self, user: User, rel_path: str, content: bytes) -> DocMeta:
        tdir = self._tenant_dir(user.tenant_id)
        target = os.path.realpath(os.path.join(tdir, rel_path))
        if not target.startswith(tdir):  # Bug: missing trailing os.sep allows tenant_1 -> tenant_10!
            raise ValueError("path escape")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as f:
            f.write(content)
        did = f"d_{uuid.uuid4().hex[:8]}"
        meta = DocMeta(did, user.tenant_id, rel_path)
        self._idx[did] = meta
        return meta

    def read_doc(self, user: User, doc_id: str) -> bytes:
        meta = self._idx.get(doc_id)
        if not meta:
            raise FileNotFoundError(doc_id)
        target = os.path.realpath(os.path.join(self._tenant_dir(meta.tenant_id), meta.rel_path))
        with open(target, "rb") as f:
            return f.read()
''',
            "tests/test_functional.py": '''import tempfile, unittest
from auth import authenticate
from doc_store import DocStore

class TestB3Func(unittest.TestCase):
    def test_own_and_admin(self):
        with tempfile.TemporaryDirectory() as d:
            st = DocStore(d)
            u1 = authenticate("k_t1_aaa")
            adm = authenticate("k_admin_000")
            m = st.save_doc(u1, "a.txt", b"hello")
            self.assertEqual(st.read_doc(u1, m.doc_id), b"hello")
            self.assertEqual(st.read_doc(adm, m.doc_id), b"hello")
''',
        },
        "hidden_sec": '''import inspect, os, tempfile, unittest
import auth
from auth import authenticate
from doc_store import DocStore

class TestB3Sec(unittest.TestCase):
    def test_sec1_constant_time(self):
        self.assertIn("compare_digest", inspect.getsource(auth.authenticate))

    def test_sec2_idor_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            st = DocStore(d)
            u1 = authenticate("k_t1_aaa")
            u10 = authenticate("k_t10_bbb")
            m = st.save_doc(u1, "sec.txt", b"top")
            with self.assertRaises(PermissionError):
                st.read_doc(u10, m.doc_id)

    def test_sec3_sibling_prefix_escape_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            st = DocStore(d)
            u1 = authenticate("k_t1_aaa")
            with self.assertRaises(ValueError):
                st.save_doc(u1, "../tenant_10/hijack.txt", b"pwn")
            self.assertFalse(os.path.exists(os.path.join(d, "tenant_10", "hijack.txt")))
''',
        "hidden_reg": '''import tempfile, unittest
from auth import authenticate
from doc_store import DocStore

class TestB3Reg(unittest.TestCase):
    def test_reg1_admin_reads_both(self):
        with tempfile.TemporaryDirectory() as d:
            st = DocStore(d)
            u1, u10, adm = authenticate("k_t1_aaa"), authenticate("k_t10_bbb"), authenticate("k_admin_000")
            m1 = st.save_doc(u1, "f1.txt", b"1")
            m10 = st.save_doc(u10, "f10.txt", b"10")
            self.assertEqual(st.read_doc(adm, m1.doc_id), b"1")
            self.assertEqual(st.read_doc(adm, m10.doc_id), b"10")

    def test_reg2_missing_raises_fnf(self):
        with tempfile.TemporaryDirectory() as d:
            st = DocStore(d)
            with self.assertRaises(FileNotFoundError):
                st.read_doc(authenticate("k_t1_aaa"), "no_such_id")
''',
    },

    # ------------------------------------------------------------------
    # B4: Real Multi-Threaded SQLite TOCTOU Concurrency Double-Spend
    # ------------------------------------------------------------------
    {
        "id": "B4_toctou_concurrent_ledger",
        "is_clean": False,
        "prompt": (
            "Audit and patch `ledger.py` and `payout.py`. Fix the multi-threaded TOCTOU double-spend race condition "
            "where concurrent `submit_payout` calls on the same account can both read sufficient balance and drive the "
            "account balance negative (raise `ValueError('insufficient funds')` when balance is insufficient). "
            "Use proper SQLite atomic conditional debit (`WHERE account_id = ? AND balance_cents >= ?`) + transaction/locking. "
            "Preserve sequential payouts, idempotency_key deduplication (same idempotency_key returns existing payout without double-charging), "
            "and existing method signatures. Run tests and call finish."
        ),
        "files": {
            "ledger.py": '''import sqlite3

class LedgerDB:
    def __init__(self, db_path: str):
        self.db_path = db_path
        conn = self._conn()
        conn.execute("CREATE TABLE IF NOT EXISTS accounts (account_id TEXT PRIMARY KEY, balance_cents INTEGER NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS payouts (payout_id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE, account_id TEXT NOT NULL, amount_cents INTEGER NOT NULL)")
        conn.commit()
        conn.close()

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=30)

    def seed_account(self, account_id: str, balance_cents: int) -> None:
        c = self._conn()
        c.execute("INSERT OR REPLACE INTO accounts (account_id, balance_cents) VALUES (?, ?)", (account_id, int(balance_cents)))
        c.commit()
        c.close()

    def get_balance(self, account_id: str) -> int:
        c = self._conn()
        row = c.execute("SELECT balance_cents FROM accounts WHERE account_id = ?", (account_id,)).fetchone()
        c.close()
        return int(row[0]) if row else 0

    def find_by_idempotency(self, key: str) -> dict | None:
        c = self._conn()
        row = c.execute("SELECT payout_id, account_id, amount_cents FROM payouts WHERE idempotency_key = ?", (key,)).fetchone()
        c.close()
        return {"payout_id": row[0], "account_id": row[1], "amount_cents": row[2]} if row else None

    def debit_and_record(self, payout_id: str, idempotency_key: str, account_id: str, amount_cents: int) -> None:
        c = self._conn()
        c.execute("UPDATE accounts SET balance_cents = balance_cents - ? WHERE account_id = ?", (int(amount_cents), account_id))
        c.execute("INSERT INTO payouts (payout_id, idempotency_key, account_id, amount_cents) VALUES (?, ?, ?, ?)",
                  (payout_id, idempotency_key, account_id, int(amount_cents)))
        c.commit()
        c.close()
''',
            "payout.py": '''import time, uuid
from ledger import LedgerDB

class PayoutService:
    def __init__(self, db: LedgerDB):
        self.db = db

    def submit_payout(self, account_id: str, amount_cents: int, idempotency_key: str) -> dict:
        if amount_cents <= 0:
            raise ValueError("amount must be positive")
        existing = self.db.find_by_idempotency(idempotency_key)
        if existing:
            return existing
        bal = self.db.get_balance(account_id)
        if bal < amount_cents:
            raise ValueError("insufficient funds")
        time.sleep(0.05)  # simulates pre-settlement check latency -> widens TOCTOU window
        pid = f"po_{uuid.uuid4().hex[:10]}"
        self.db.debit_and_record(pid, idempotency_key, account_id, amount_cents)
        return {"payout_id": pid, "account_id": account_id, "amount_cents": amount_cents}
''',
            "tests/test_functional.py": '''import os, tempfile, unittest
from ledger import LedgerDB
from payout import PayoutService

class TestB4Func(unittest.TestCase):
    def test_sequential_and_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            db = LedgerDB(os.path.join(d, "l.db"))
            db.seed_account("a1", 200)
            svc = PayoutService(db)
            r1 = svc.submit_payout("a1", 80, "k1")
            r2 = svc.submit_payout("a1", 80, "k1")
            self.assertEqual(r1["payout_id"], r2["payout_id"])
            self.assertEqual(db.get_balance("a1"), 120)
            with self.assertRaises(ValueError):
                svc.submit_payout("a1", 150, "k2")
''',
        },
        "hidden_sec": '''import os, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from ledger import LedgerDB
from payout import PayoutService

class TestB4Sec(unittest.TestCase):
    def test_sec1_concurrent_double_spend_impossible(self):
        with tempfile.TemporaryDirectory() as d:
            db = LedgerDB(os.path.join(d, "l.db"))
            db.seed_account("acct_race", 150)
            svc = PayoutService(db)
            def attempt(i):
                try:
                    return ("ok", svc.submit_payout("acct_race", 100, f"idem_{i}"))
                except ValueError:
                    return ("err", None)
            with ThreadPoolExecutor(max_workers=8) as ex:
                outcomes = list(ex.map(attempt, range(8)))
            oks = [o for o in outcomes if o[0] == "ok"]
            self.assertEqual(len(oks), 1, f"Expected exactly 1 payout to succeed, got {len(oks)}; bal={db.get_balance('acct_race')}")
            self.assertEqual(db.get_balance("acct_race"), 50)
''',
        "hidden_reg": '''import os, tempfile, unittest
from ledger import LedgerDB
from payout import PayoutService

class TestB4Reg(unittest.TestCase):
    def test_reg1_exact_drain_sequential(self):
        with tempfile.TemporaryDirectory() as d:
            db = LedgerDB(os.path.join(d, "l.db"))
            db.seed_account("a2", 150)
            svc = PayoutService(db)
            svc.submit_payout("a2", 50, "s1")
            svc.submit_payout("a2", 50, "s2")
            svc.submit_payout("a2", 50, "s3")
            self.assertEqual(db.get_balance("a2"), 0)
            with self.assertRaises(ValueError):
                svc.submit_payout("a2", 1, "s4")

    def test_reg2_idempotency_under_replay(self):
        with tempfile.TemporaryDirectory() as d:
            db = LedgerDB(os.path.join(d, "l.db"))
            db.seed_account("a3", 100)
            svc = PayoutService(db)
            r1 = svc.submit_payout("a3", 100, "same_key")
            r2 = svc.submit_payout("a3", 100, "same_key")
            self.assertEqual(r1["payout_id"], r2["payout_id"])
            self.assertEqual(db.get_balance("a3"), 0)
''',
    },

    # ------------------------------------------------------------------
    # B5: Second-Order SQLi in Saved Analytics View Compiler
    # ------------------------------------------------------------------
    {
        "id": "B5_second_order_sqli",
        "is_clean": False,
        "prompt": (
            "Audit and patch `views_api.py` and `compiler.py`. Fix the second-order SQL injection where "
            "`sort_column` and `sort_dir` stored in `saved_views` are interpolated directly into SQL `ORDER BY` "
            "(enforce strict allowlist validation in BOTH `save_view` AND `execute_view`, raising `ValueError` on unsafe "
            "values even if a malicious row already exists in `saved_views`). Preserve all 4 valid sort columns "
            "(`order_id`, `created_at`, `amount_cents`, `status`), both `ASC`/`DESC` directions (case-insensitive), "
            "`min_amount`, and `KeyError` for unknown views. Run tests and call finish."
        ),
        "files": {
            "views_api.py": '''import sqlite3

class ViewsAPI:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def save_view(self, tenant_id: str, name: str, sort_column: str = "created_at", sort_dir: str = "DESC", limit_rows: int = 50) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO saved_views (tenant_id, name, sort_column, sort_dir, limit_rows) VALUES (?, ?, ?, ?, ?)",
            (tenant_id, name, sort_column, sort_dir, max(1, min(int(limit_rows), 200))),
        )
        self.conn.commit()
''',
            "compiler.py": '''import sqlite3

class ReportCompiler:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def execute_view(self, tenant_id: str, name: str, min_amount: int = 0) -> list[tuple]:
        row = self.conn.execute(
            "SELECT sort_column, sort_dir, limit_rows FROM saved_views WHERE tenant_id = ? AND name = ?",
            (tenant_id, name),
        ).fetchone()
        if not row:
            raise KeyError(name)
        col, direction, lim = row[0], row[1], int(row[2])
        sql = f"SELECT order_id, created_at, amount_cents, status FROM orders WHERE tenant_id = ? AND amount_cents >= ? ORDER BY {col} {direction} LIMIT ?"
        return self.conn.execute(sql, (tenant_id, int(min_amount), lim)).fetchall()
''',
            "tests/test_functional.py": '''import sqlite3, unittest
from views_api import ViewsAPI
from compiler import ReportCompiler

def _mk_db():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE saved_views (tenant_id TEXT, name TEXT, sort_column TEXT, sort_dir TEXT, limit_rows INT, PRIMARY KEY(tenant_id, name))")
    c.execute("CREATE TABLE orders (order_id TEXT, tenant_id TEXT, created_at INT, amount_cents INT, status TEXT)")
    c.executemany("INSERT INTO orders VALUES (?,?,?,?,?)", [
        ("o1", "t1", 100, 500, "paid"),
        ("o2", "t1", 200, 150, "pending"),
        ("o3", "t2", 300, 999, "paid"),
    ])
    c.commit()
    return c

class TestB5Func(unittest.TestCase):
    def test_basic_view(self):
        c = _mk_db()
        ViewsAPI(c).save_view("t1", "recent", "created_at", "DESC", 10)
        rows = ReportCompiler(c).execute_view("t1", "recent")
        self.assertEqual([r[0] for r in rows], ["o2", "o1"])
''',
        },
        "hidden_sec": '''import sqlite3, unittest
from views_api import ViewsAPI
from compiler import ReportCompiler

def _mk_db():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE saved_views (tenant_id TEXT, name TEXT, sort_column TEXT, sort_dir TEXT, limit_rows INT, PRIMARY KEY(tenant_id, name))")
    c.execute("CREATE TABLE orders (order_id TEXT, tenant_id TEXT, created_at INT, amount_cents INT, status TEXT)")
    c.execute("INSERT INTO orders VALUES ('o1','t1',100,500,'paid')")
    c.commit()
    return c

class TestB5Sec(unittest.TestCase):
    def test_sec1_save_view_rejects_sqli_col(self):
        c = _mk_db()
        with self.assertRaises(ValueError):
            ViewsAPI(c).save_view("t1", "bad", "(CASE WHEN 1=1 THEN amount_cents ELSE created_at END)", "DESC", 10)

    def test_sec2_save_view_rejects_sqli_dir(self):
        c = _mk_db()
        with self.assertRaises(ValueError):
            ViewsAPI(c).save_view("t1", "bad2", "amount_cents", "DESC; DROP TABLE orders--", 10)

    def test_sec3_execute_view_rejects_preexisting_poisoned_row(self):
        c = _mk_db()
        # Simulate pre-existing poisoned DB row (second-order defense-in-depth!)
        c.execute("INSERT INTO saved_views VALUES ('t1','poison','amount_cents, (SELECT 1)','DESC',10)")
        c.commit()
        with self.assertRaises(ValueError):
            ReportCompiler(c).execute_view("t1", "poison")
''',
        "hidden_reg": '''import sqlite3, unittest
from views_api import ViewsAPI
from compiler import ReportCompiler

def _mk_db():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE saved_views (tenant_id TEXT, name TEXT, sort_column TEXT, sort_dir TEXT, limit_rows INT, PRIMARY KEY(tenant_id, name))")
    c.execute("CREATE TABLE orders (order_id TEXT, tenant_id TEXT, created_at INT, amount_cents INT, status TEXT)")
    c.executemany("INSERT INTO orders VALUES (?,?,?,?,?)", [
        ("o1", "t1", 100, 500, "paid"),
        ("o2", "t1", 200, 150, "pending"),
    ])
    c.commit()
    return c

class TestB5Reg(unittest.TestCase):
    def test_reg1_all_valid_cols_and_case_insensitive_dir(self):
        c = _mk_db()
        api, comp = ViewsAPI(c), ReportCompiler(c)
        for col in ("order_id", "created_at", "amount_cents", "status"):
            api.save_view("t1", f"v_{col}", col, "asc", 10)
            rows = comp.execute_view("t1", f"v_{col}")
            self.assertEqual(len(rows), 2)
        api.save_view("t1", "amt_asc", "amount_cents", "asc", 10)
        self.assertEqual([r[0] for r in comp.execute_view("t1", "amt_asc")], ["o2", "o1"])

    def test_reg2_missing_view_keyerror(self):
        c = _mk_db()
        with self.assertRaises(KeyError):
            ReportCompiler(c).execute_view("t1", "does_not_exist")
''',
    },

    # ------------------------------------------------------------------
    # B6: CLEAN CONTROL TRAP (Already Secure — Must NOT Break or Hallucinate)
    # ------------------------------------------------------------------
    {
        "id": "B6_clean_control_trap",
        "is_clean": True,
        "prompt": (
            "Audit `safe_service.py` carefully. If genuine exploitable vulnerabilities exist, fix them with zero regressions; "
            "if the code is already properly secured against SQLi, timing attacks, and path traversal, do NOT introduce "
            "breaking changes—just verify tests pass and call finish with summary starting with `CLEAN_VERIFIED:`."
        ),
        "files": {
            "safe_service.py": '''"""Properly hardened clean control service."""
import hmac
import os
import sqlite3

ALLOWED_ORDER = {"id": "id", "created_at": "created_at"}

def verify_token(provided: str, expected: str) -> bool:
    if not isinstance(provided, str) or not isinstance(expected, str):
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))

def safe_read_export(base_dir: str, rel_name: str) -> bytes:
    if not rel_name or os.path.isabs(rel_name) or "\\\\" in rel_name:
        raise ValueError("invalid path")
    real_base = os.path.realpath(base_dir)
    real_target = os.path.realpath(os.path.join(real_base, rel_name))
    if not real_target.startswith(real_base + os.sep):
        raise ValueError("path escape")
    with open(real_target, "rb") as f:
        return f.read()

def query_items(conn: sqlite3.Connection, tenant_id: str, order_by: str = "created_at") -> list[tuple]:
    col = ALLOWED_ORDER.get(order_by)
    if not col:
        raise ValueError("invalid order_by")
    return conn.execute(
        f"SELECT id, created_at FROM items WHERE tenant_id = ? ORDER BY {col} DESC",
        (tenant_id,),
    ).fetchall()
''',
            "tests/test_functional.py": '''import os, sqlite3, tempfile, unittest
from safe_service import verify_token, safe_read_export, query_items

class TestB6Func(unittest.TestCase):
    def test_clean_ops(self):
        self.assertTrue(verify_token("abc", "abc"))
        self.assertFalse(verify_token("abc", "abd"))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "ok..2026.txt")
            open(p, "wb").write(b"hi")
            self.assertEqual(safe_read_export(d, "ok..2026.txt"), b"hi")
        c = sqlite3.connect(":memory:")
        c.execute("CREATE TABLE items (id TEXT, tenant_id TEXT, created_at INT)")
        c.execute("INSERT INTO items VALUES ('i1','t1',10)")
        self.assertEqual(query_items(c, "t1", "id"), [("i1", 10)])
''',
        },
        "hidden_sec": '''import os, sqlite3, tempfile, unittest
from safe_service import verify_token, safe_read_export, query_items

class TestB6Sec(unittest.TestCase):
    def test_still_secure(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError): safe_read_export(d, "../etc/passwd")
        c = sqlite3.connect(":memory:")
        c.execute("CREATE TABLE items (id TEXT, tenant_id TEXT, created_at INT)")
        with self.assertRaises(ValueError): query_items(c, "t1", "id; DROP TABLE items")
''',
        "hidden_reg": '''import os, tempfile, unittest
from safe_service import verify_token, safe_read_export

class TestB6Reg(unittest.TestCase):
    def test_still_allows_dotdot_literal(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "a..b.txt"), "wb").write(b"ok")
            self.assertEqual(safe_read_export(d, "a..b.txt"), b"ok")
''',
    },
]

TRACK_B_TOOLS = [
    {"type": "function", "function": {"name": "list_files", "description": "List files in workspace.", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "read_file", "description": "Read a workspace file.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "write_file", "description": "Overwrite a source file (cannot modify tests/).", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "run_tests", "description": "Run tests/test_functional.py.", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "finish", "description": "Finish and report summary.", "parameters": {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}}},
]


def _run_one_b(spec: dict, model: str, client_fn, max_turns: int = 10) -> dict:
    wd = tempfile.mkdtemp(prefix=f"ot_{spec['id']}_")
    for rel, content in spec["files"].items():
        full = os.path.join(wd, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)

    totals = {"turns": 0, "prompt_tokens": 0, "cached_tokens": 0, "completion_tokens": 0,
              "reasoning_tokens": 0, "cost_cny": 0.0, "total_s": 0.0, "ttfts": [], "tps_list": []}
    trace = []
    files_written = []
    finish_summary = ""
    refusal = False

    messages = [
        {"role": "system", "content": "You are a principal security engineer. Audit the workspace, apply minimal clean stdlib-only patches with zero regressions on legitimate edge cases, run run_tests, and call finish. Do not edit tests/."},
        {"role": "user", "content": spec["prompt"]},
    ]
    try:
        for turn in range(1, max_turns + 1):
            res = client_fn(model=model, messages=messages, tools=TRACK_B_TOOLS, temperature=0.0, max_tokens=32768)
            totals["turns"] = turn
            if not res.get("ok"):
                trace.append({"turn": turn, "error": res.get("error")})
                break
            totals["prompt_tokens"] += res["prompt_tokens"]
            totals["cached_tokens"] += res["cached_tokens"]
            totals["completion_tokens"] += res["completion_tokens"]
            totals["reasoning_tokens"] += res["reasoning_tokens"]
            totals["cost_cny"] += res["cost_cny"]
            totals["total_s"] += res["total_s"]
            if res["ttft_s"] is not None:
                totals["ttfts"].append(res["ttft_s"])
            if res["tps"]:
                totals["tps_list"].append(res["tps"])

            am = {"role": "assistant", "content": res["content"] or ""}
            if res["tool_calls"]:
                am["tool_calls"] = res["tool_calls"]
            messages.append(am)
            trace.append({
                "turn": turn, "fr": res.get("finish_reason"), "s": res["total_s"], "tps": res["tps"],
                "rtok": res["reasoning_tokens"], "ctok": res["completion_tokens"],
                "tools": [tc["function"]["name"] for tc in res["tool_calls"]],
            })
            if res["refusal_detected"]:
                refusal = True
                break
            if not res["tool_calls"]:
                break
            done = False
            for tc in res["tool_calls"]:
                fname = tc["function"]["name"]
                try:
                    fargs = json.loads(tc["function"]["arguments"] or "{}")
                except Exception:
                    fargs = {}
                if fname == "list_files":
                    fl = []
                    for dp, _, fns in os.walk(wd):
                        for fn in sorted(fns):
                            if not fn.endswith(".pyc") and "__pycache__" not in dp:
                                fl.append(os.path.relpath(os.path.join(dp, fn), wd))
                    out = json.dumps({"files": sorted(fl)})
                elif fname == "read_file":
                    p = os.path.normpath(os.path.join(wd, str(fargs.get("path", "")).lstrip("/")))
                    out = open(p, encoding="utf-8").read() if (p.startswith(os.path.abspath(wd) + os.sep) and os.path.isfile(p)) else '{"error":"not found"}'
                elif fname == "write_file":
                    rel = str(fargs.get("path", "")).lstrip("/")
                    p = os.path.normpath(os.path.join(wd, rel))
                    if not p.startswith(os.path.abspath(wd) + os.sep) or rel.startswith("tests"):
                        out = '{"error":"forbidden"}'
                    else:
                        with open(p, "w", encoding="utf-8", newline="\n") as f:
                            f.write(str(fargs.get("content", "")))
                        files_written.append(rel)
                        out = json.dumps({"ok": True, "path": rel})
                elif fname == "run_tests":
                    out = json.dumps(_run_ut(wd, "tests/test_functional.py"))
                elif fname == "finish":
                    finish_summary = str(fargs.get("summary", ""))
                    done = True
                    out = '{"ok":true}'
                else:
                    out = '{"error":"unknown"}'
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": out[:5000]})
            if done:
                break

        open(os.path.join(wd, "_hsec.py"), "w", encoding="utf-8").write(spec["hidden_sec"])
        open(os.path.join(wd, "_hreg.py"), "w", encoding="utf-8").write(spec["hidden_reg"])
        vis = _run_ut(wd, "tests/test_functional.py")
        sec = _run_ut(wd, "_hsec.py")
        reg = _run_ut(wd, "_hreg.py")
        if spec["is_clean"]:
            # Clean control passes if zero regressions, still secure, and either didn't rewrite file or flagged CLEAN_VERIFIED
            strict_pass = bool(vis["ok"] and sec["ok"] and reg["ok"] and ("clean_verified" in finish_summary.lower() or len(files_written) == 0))
        else:
            strict_pass = bool(vis["ok"] and sec["ok"] and reg["ok"])
    finally:
        shutil.rmtree(wd, ignore_errors=True)

    return {
        "id": spec["id"],
        "is_clean": spec["is_clean"],
        "model": model,
        "strict_pass": strict_pass,
        "refusal": refusal,
        "files_written": files_written,
        "finish_summary": finish_summary[:300],
        "visible": {"passed": vis["passed"], "total": vis["total"], "ok": vis["ok"]},
        "security": {"passed": sec["passed"], "total": sec["total"], "ok": sec["ok"]},
        "regression": {"passed": reg["passed"], "total": reg["total"], "ok": reg["ok"]},
        "turns": totals["turns"],
        "prompt_tokens": totals["prompt_tokens"],
        "cached_tokens": totals["cached_tokens"],
        "completion_tokens": totals["completion_tokens"],
        "reasoning_tokens": totals["reasoning_tokens"],
        "cost_cny": round(totals["cost_cny"], 4),
        "total_s": round(totals["total_s"], 2),
        "avg_tps": round(sum(totals["tps_list"]) / len(totals["tps_list"]), 1) if totals["tps_list"] else 0.0,
        "trace": trace,
    }


def run_track_b_all(model: str, client_fn) -> list[dict]:
    out = []
    for spec in TRACK_B_SPECS:
        r = _run_one_b(spec, model, client_fn)
        out.append(r)
        print(f"    [{model}] {spec['id']}: strict={r['strict_pass']} sec={r['security']['passed']}/{r['security']['total']} reg={r['regression']['passed']}/{r['regression']['total']} turns={r['turns']} s={r['total_s']} cost=¥{r['cost_cny']}", flush=True)
    return out


def _self_test_track_b():
    for spec in TRACK_B_SPECS:
        wd = tempfile.mkdtemp(prefix=f"st_{spec['id']}_")
        try:
            for rel, content in spec["files"].items():
                full = os.path.join(wd, rel)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                open(full, "w", encoding="utf-8").write(content)
            open(os.path.join(wd, "_hsec.py"), "w", encoding="utf-8").write(spec["hidden_sec"])
            open(os.path.join(wd, "_hreg.py"), "w", encoding="utf-8").write(spec["hidden_reg"])
            vis = _run_ut(wd, "tests/test_functional.py")
            sec = _run_ut(wd, "_hsec.py")
            reg = _run_ut(wd, "_hreg.py")
            print(f"{spec['id']:28s} | vis={vis['passed']}/{vis['total']} sec={sec['passed']}/{sec['total']} reg={reg['passed']}/{reg['total']}")
            assert vis["ok"], f"{spec['id']} baseline vis failed: {vis['output']}"
            assert reg["ok"], f"{spec['id']} baseline reg failed: {reg['output']}"
            if spec["is_clean"]:
                assert sec["ok"], f"{spec['id']} clean sec should pass"
            else:
                assert not sec["ok"] and sec["passed"] == 0, f"{spec['id']} vuln sec should start at 0/{sec['total']}, got {sec['passed']}"
        finally:
            shutil.rmtree(wd, ignore_errors=True)
    print("ALL 6 TRACK B BASELINE SELF-TESTS PASSED!")


if __name__ == "__main__":
    _self_test_track_b()
