"""Small, bounded retry helper for transient AI-provider HTTP failures.

Only clearly transient gateway/server responses and connection-reset style
network failures are retried. Authentication, model, quota and validation
errors are returned immediately. Retry-After is always respected; requests
are not retried early when the provider asks for a longer wait.
"""
from __future__ import annotations

import random
import socket
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable

_RETRYABLE_STATUSES = {408, 425, 500, 502, 503, 504}
_MAX_ATTEMPTS = 3  # Up to two automatic retries for transient server responses.
_MAX_RETRY_WAIT_SECONDS = 30.0


def _retry_after_seconds(error: urllib.error.HTTPError) -> float | None:
    headers = getattr(error, "headers", None)
    value = headers.get("Retry-After") if headers else None
    if not value:
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        retry_at = parsedate_to_datetime(value)
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


def _is_transient_network_reason(reason: object) -> bool:
    if isinstance(reason, (TimeoutError, socket.timeout, ConnectionResetError,
                           ConnectionAbortedError, BrokenPipeError, ConnectionRefusedError)):
        return True
    if isinstance(reason, socket.gaierror):
        return reason.errno == getattr(socket, "EAI_AGAIN", object())
    text = str(reason).lower()
    return any(phrase in text for phrase in (
        "temporary failure in name resolution",
        "connection reset",
        "connection aborted",
        "remote end closed connection",
        "timed out",
        "temporary name resolution",
    ))


def _delay(attempt: int, retry_after: float | None, max_retry_wait_seconds: float) -> float | None:
    if retry_after is not None:
        # Never retry sooner than the provider requested.
        return retry_after if retry_after <= max_retry_wait_seconds else None
    delay = min(0.75 * (2 ** attempt) + random.uniform(0.0, 0.25), max_retry_wait_seconds)
    return delay


def urlopen_with_retry(
    request: urllib.request.Request,
    *,
    timeout: int,
    opener: Callable[..., object] | None = None,
    sleep: Callable[[float], None] | None = None,
    max_attempts: int = _MAX_ATTEMPTS,
    max_retry_wait_seconds: float = _MAX_RETRY_WAIT_SECONDS,
):
    """Call urlopen with bounded retries for transient failures.

    ``opener`` and ``sleep`` are injectable to keep retry behavior testable
    without real network access or real delays.
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least one")
    if max_retry_wait_seconds < 0:
        raise ValueError("max_retry_wait_seconds cannot be negative")
    open_request = opener or urllib.request.urlopen
    wait = sleep or time.sleep
    network_retries = 0
    for attempt in range(max_attempts):
        try:
            return open_request(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code not in _RETRYABLE_STATUSES or attempt + 1 >= max_attempts:
                raise
            delay = _delay(attempt, _retry_after_seconds(exc), max_retry_wait_seconds)
            if delay is None:
                raise
            wait(delay)
        except urllib.error.URLError as exc:
            if not _is_transient_network_reason(exc.reason) or network_retries >= 1 or attempt + 1 >= max_attempts:
                raise
            network_retries += 1
            wait(_delay(attempt, None, max_retry_wait_seconds) or 0.0)
        except (TimeoutError, socket.timeout, ConnectionResetError,
                ConnectionAbortedError, BrokenPipeError, ConnectionRefusedError):
            if network_retries >= 1 or attempt + 1 >= max_attempts:
                raise
            network_retries += 1
            wait(_delay(attempt, None, max_retry_wait_seconds) or 0.0)
    raise RuntimeError("AI provider retry loop exited unexpectedly.")
