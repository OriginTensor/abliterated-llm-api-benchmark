"""Resilient asynchronous HTTP client used by services, adapters, and workers."""

from __future__ import annotations

import asyncio
import contextvars
import json
import random
import time
import urllib.error
import urllib.request
from typing import Any


trace_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "trace_id", default=""
)


class CircuitOpenError(RuntimeError):
    """Raised when a request is rejected by an open circuit breaker."""


class CircuitBreaker:
    """A small, asyncio-compatible closed/open/half-open circuit breaker."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half-open"

    def __init__(
        self, failure_threshold: int = 5, recovery_timeout: float = 30.0
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        if recovery_timeout < 0:
            raise ValueError("recovery_timeout cannot be negative")
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.state = self.CLOSED
        self.failure_count = 0
        self._opened_at: float | None = None
        self._half_open_in_flight = False

    def before_request(self) -> None:
        """Check whether a request can proceed.

        Once the configured timeout has elapsed, exactly one half-open probe is
        admitted. Other calls continue to fail fast until that probe finishes.
        """
        if self.state == self.CLOSED:
            return
        if self.state == self.OPEN:
            if (
                self._opened_at is not None
                and time.monotonic() - self._opened_at >= self.recovery_timeout
            ):
                self.state = self.HALF_OPEN
                self._half_open_in_flight = True
                return
            raise CircuitOpenError("circuit breaker is open")
        if not self._half_open_in_flight:
            self._half_open_in_flight = True
            return
        raise CircuitOpenError("circuit breaker probe is already in flight")

    def record_success(self) -> None:
        """Close the circuit after a successful request."""
        self.state = self.CLOSED
        self.failure_count = 0
        self._opened_at = None
        self._half_open_in_flight = False

    def record_failure(self) -> None:
        """Count a failed request and open the circuit when required."""
        if self.state == self.HALF_OPEN:
            self._trip()
            return
        self.failure_count += 1
        if self.failure_count >= self.failure_threshold:
            self._trip()

    def _trip(self) -> None:
        self.state = self.OPEN
        self._opened_at = time.monotonic()
        self._half_open_in_flight = False

    def reset(self) -> None:
        """Restore the initial closed state."""
        self.state = self.CLOSED
        self.failure_count = 0
        self._opened_at = None
        self._half_open_in_flight = False


class ResilientHttpClient:
    """HTTP client with jittered retries, tracing, and circuit breaking."""

    def __init__(
        self,
        max_retries: int = 3,
        base_delay: float = 0.05,
        circuit_breaker: CircuitBreaker | None = None,
    ) -> None:
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative")
        if base_delay < 0:
            raise ValueError("base_delay cannot be negative")
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.circuit_breaker = circuit_breaker or CircuitBreaker()

    async def request(
        self,
        method: str,
        url: str,
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, Any]]:
        """Perform a request, retrying network errors, 429 responses, and 5xx."""
        self.circuit_breaker.before_request()
        request_headers = dict(headers or {})
        trace_id = trace_id_var.get()
        if trace_id and not any(
            key.lower() == "x-trace-id" for key in request_headers
        ):
            request_headers["X-Trace-ID"] = trace_id

        for attempt in range(self.max_retries + 1):
            try:
                status, body = await asyncio.to_thread(
                    self._request_once, method, url, payload, request_headers
                )
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt == self.max_retries:
                    self.circuit_breaker.record_failure()
                    raise
            else:
                if not self._is_retryable_status(status):
                    self.circuit_breaker.record_success()
                    return status, body
                if attempt == self.max_retries:
                    self.circuit_breaker.record_failure()
                    return status, body

            delay = random.uniform(
                0.0, self.base_delay * (2**attempt)
            )  # Full Jitter
            await asyncio.sleep(delay)

        # Pragmatically unreachable because every loop branch returns or raises.
        self.circuit_breaker.record_failure()
        raise RuntimeError("HTTP request exhausted retries")

    @staticmethod
    def _is_retryable_status(status: int) -> bool:
        return status == 429 or 500 <= status < 600

    @staticmethod
    def _request_once(
        method: str,
        url: str,
        payload: dict[str, Any] | None,
        headers: dict[str, str],
    ) -> tuple[int, dict[str, Any]]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request_headers = {"Content-Type": "application/json"}
        request_headers.update(headers)
        req = urllib.request.Request(
            url, data=data, headers=request_headers, method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, ResilientHttpClient._decode_body(
                    response.read()
                )
        except urllib.error.HTTPError as exc:
            body = ResilientHttpClient._decode_body(exc.read())
            return exc.code, body

    @staticmethod
    def _decode_body(raw: bytes) -> dict[str, Any]:
        if not raw:
            return {}
        try:
            decoded = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {"error": raw.decode("utf-8", errors="replace")}
        if isinstance(decoded, dict):
            return decoded
        return {"data": decoded}


default_client = ResilientHttpClient()
