"""Resilient async HTTP client: retries with exponential backoff (full jitter),
trace-id propagation, and a three-state circuit breaker (CLOSED/OPEN/HALF_OPEN)."""
from __future__ import annotations

import asyncio
import json
import random
import time
import urllib.error
import urllib.request
from contextvars import ContextVar
from typing import Any

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")


class CircuitOpenError(RuntimeError):
    """Raised when a request is rejected because the circuit is open."""


class CircuitBreaker:
    """Three-state circuit breaker: CLOSED -> OPEN -> HALF_OPEN -> (CLOSED|OPEN)."""

    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"

    def __init__(self, failure_threshold: int = 5, recovery_timeout: float = 30.0) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if recovery_timeout <= 0:
            raise ValueError("recovery_timeout must be > 0")
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.state = self.CLOSED
        self._consecutive_failures = 0
        self._opened_at = 0.0
        self._lock = asyncio.Lock()

    async def before_request(self) -> None:
        async with self._lock:
            if self.state == self.OPEN:
                if time.monotonic() - self._opened_at >= self.recovery_timeout:
                    self.state = self.HALF_OPEN
                else:
                    raise CircuitOpenError(
                        f"circuit is OPEN; fast-failing for up to {self.recovery_timeout}s"
                    )
            # CLOSED or HALF_OPEN: allow the request through.

    async def record_success(self) -> None:
        async with self._lock:
            self._consecutive_failures = 0
            self.state = self.CLOSED

    async def record_failure(self) -> None:
        async with self._lock:
            if self.state == self.HALF_OPEN:
                # probe request failed: reopen the circuit
                self.state = self.OPEN
                self._opened_at = time.monotonic()
                return
            self._consecutive_failures += 1
            if self._consecutive_failures >= self.failure_threshold:
                self.state = self.OPEN
                self._opened_at = time.monotonic()

    @property
    def consecutive_failures(self) -> int:
        return self._consecutive_failures


def _is_retryable(status: int) -> bool:
    return status == 429 or status >= 500


class ResilientHttpClient:
    """HTTP client with retries (full-jitter backoff), trace-id header injection,
    and circuit-breaker integration."""

    def __init__(
        self,
        max_retries: int = 3,
        base_delay: float = 0.05,
        circuit_breaker: CircuitBreaker | None = None,
    ) -> None:
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.circuit_breaker = circuit_breaker if circuit_breaker is not None else CircuitBreaker()

    async def request(
        self,
        method: str,
        url: str,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        merged_headers: dict[str, str] = dict(headers or {})
        trace_id = trace_id_var.get()
        if trace_id and "X-Trace-ID" not in merged_headers:
            merged_headers["X-Trace-ID"] = trace_id

        attempt = 0
        while True:
            await self.circuit_breaker.before_request()
            try:
                status, body = await self._raw_call(method, url, payload, merged_headers)
            except CircuitOpenError:
                raise
            except (urllib.error.URLError, OSError, asyncio.TimeoutError, ConnectionError, TimeoutError, ValueError) as exc:
                # network-level error: update breaker, maybe retry
                await self.circuit_breaker.record_failure()
                attempt += 1
                if attempt > self.max_retries:
                    raise
                await asyncio.sleep(self._jitter_delay(attempt))
                continue

            if not _is_retryable(status):
                await self.circuit_breaker.record_success()
                return status, body

            # retryable HTTP status (429 / 5xx)
            await self.circuit_breaker.record_failure()
            attempt += 1
            if attempt > self.max_retries:
                return status, body
            await asyncio.sleep(self._jitter_delay(attempt))

    def _jitter_delay(self, attempt: int) -> float:
        # Full Jitter: uniform in [0, base_delay * 2^(attempt-1))
        ceiling = self.base_delay * (2 ** (attempt - 1))
        return random.uniform(0, ceiling)

    async def _raw_call(
        self,
        method: str,
        url: str,
        payload: dict[str, Any] | None,
        headers: dict[str, str],
    ) -> tuple[int, dict[str, Any]]:
        def _do() -> tuple[int, dict[str, Any]]:
            data = json.dumps(payload).encode("utf-8") if payload is not None else None
            req_headers = {"Content-Type": "application/json"}
            req_headers.update(headers)
            req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as http_err:
                raw = http_err.read().decode("utf-8") or "{}"
                try:
                    body = json.loads(raw)
                except ValueError:
                    body = {"error": raw}
                return http_err.code, body

        return await asyncio.to_thread(_do)


default_client = ResilientHttpClient()
