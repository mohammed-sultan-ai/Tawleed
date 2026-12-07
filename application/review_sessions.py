"""In-memory storage for local AI design-review sessions.

Sessions deliberately exclude API credentials. They are process-local and expire
on inactivity so that abandoned review context is not retained indefinitely.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Literal

from domain.errors import ReviewSessionStateError


ReviewStatus = Literal["ready_for_approval"]
DEFAULT_SESSION_TTL_SECONDS = 60 * 60



@dataclass(frozen=True)
class ReviewSession:
    review_id: str
    description: str
    ddl: str
    provider: str
    model: str | None
    workflow_mode: str | None
    selected_suggestion_ids: tuple[str, ...]
    input_fingerprint: str
    review_status: ReviewStatus
    analysis: dict[str, Any]
    metadata: dict[str, Any]
    created_at: float
    updated_at: float
    approval_id: str | None = None
    approved_fingerprint: str | None = None
    approved_ddl: str | None = None
    approved_schema: dict[str, Any] | None = None
    approved_generation_rules: dict[str, Any] = field(default_factory=dict)
    approved_compilation: dict[str, Any] | None = None
    approved_at: float | None = None

    @property
    def is_approved(self) -> bool:
        return bool(
            self.review_status == "ready_for_approval"
            and self.approval_id
            and self.approved_fingerprint
            and self.approved_fingerprint == self.input_fingerprint
            and self.approved_ddl is not None
            and self.approved_schema is not None
            and self.workflow_mode in {"as_is", "improve"}
        )


def fingerprint_review_input(
    *,
    description: str,
    ddl: str,
    provider: str,
    model: str | None,
    workflow_mode: str | None = None,
    selected_suggestion_ids: tuple[str, ...] | list[str] = (),
) -> str:
    """Return a stable SHA-256 fingerprint for all reviewed inputs and user choices."""
    normalized = {
        "description": description,
        "ddl": ddl,
        "provider": provider,
        "model": model,
        "workflow_mode": workflow_mode,
        "selected_suggestion_ids": list(selected_suggestion_ids),
    }
    serialized = json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


class ReviewSessionStore:
    """Thread-safe, process-local review-session store with idle expiration."""

    def __init__(self, ttl_seconds: float = DEFAULT_SESSION_TTL_SECONDS) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        self._ttl_seconds = ttl_seconds
        self._sessions: dict[str, ReviewSession] = {}
        self._lock = threading.RLock()

    def create(
        self,
        *,
        description: str,
        ddl: str,
        provider: str,
        model: str | None,
        analysis: dict[str, Any],
        metadata: dict[str, Any],
    ) -> ReviewSession:
        now = time.monotonic()
        review_status: ReviewStatus = "ready_for_approval"
        session = ReviewSession(
            review_id=secrets.token_urlsafe(32),
            description=description,
            ddl=ddl,
            provider=provider,
            model=model,
            workflow_mode=None,
            selected_suggestion_ids=(),
            input_fingerprint=fingerprint_review_input(
                description=description,
                ddl=ddl,
                provider=provider,
                model=model,
            ),
            review_status=review_status,
            analysis=copy.deepcopy(analysis),
            metadata=copy.deepcopy(metadata),
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._purge_expired(now)
            self._sessions[session.review_id] = session
        return copy.deepcopy(session)

    def get(self, review_id: str) -> ReviewSession | None:
        """Return a defensive copy, or None when absent or expired."""
        if not review_id:
            return None
        now = time.monotonic()
        with self._lock:
            self._purge_expired(now)
            session = self._sessions.get(review_id)
            if session is None:
                return None
            refreshed = ReviewSession(
                **{
                    **session.__dict__,
                    "updated_at": now,
                }
            )
            self._sessions[review_id] = refreshed
            return copy.deepcopy(refreshed)

    def select_workflow_mode(
        self,
        review_id: str,
        *,
        mode: str,
        selected_suggestion_ids: list[str] | tuple[str, ...] = (),
    ) -> ReviewSession | None:
        """Persist the user's explicit keep-as-is or improve decision."""
        if mode not in {"as_is", "improve"}:
            raise ValueError("وضع المراجعة غير صالح.")
        now = time.monotonic()
        with self._lock:
            self._purge_expired(now)
            current = self._sessions.get(review_id)
            if current is None:
                return None
            if current.is_approved:
                raise ReviewSessionStateError("لا يمكن تغيير مسار جلسة تم اعتمادها بالفعل.")
            available = {
                item.get("suggestion_id")
                for item in current.analysis.get("improvement_suggestions", [])
                if isinstance(item, dict)
            }
            selected = tuple(dict.fromkeys(selected_suggestion_ids))
            if any(item not in available for item in selected):
                raise ReviewSessionStateError("يتضمن الاختيار اقتراح تحسين غير موجود في نتيجة المراجعة الحالية.")
            if mode == "as_is" and selected:
                raise ReviewSessionStateError("لا يمكن تحديد اقتراحات تحسين عند اختيار استخدام SQL كما هو.")
            if mode == "improve" and not selected:
                raise ReviewSessionStateError("اختر اقتراح تحسين واحداً على الأقل، أو اختر استخدام SQL كما هو.")
            updated = ReviewSession(
                **{
                    **current.__dict__,
                    "workflow_mode": mode,
                    "selected_suggestion_ids": selected,
                    "input_fingerprint": fingerprint_review_input(
                        description=current.description,
                        ddl=current.ddl,
                        provider=current.provider,
                        model=current.model,
                        workflow_mode=mode,
                        selected_suggestion_ids=selected,
                    ),
                    "updated_at": now,
                    "approval_id": None,
                    "approved_fingerprint": None,
                    "approved_ddl": None,
                    "approved_schema": None,
                    "approved_generation_rules": {},
                    "approved_compilation": None,
                    "approved_at": None,
                }
            )
            self._sessions[review_id] = updated
            return copy.deepcopy(updated)

    def mark_approved(
        self,
        review_id: str,
        *,
        expected_fingerprint: str,
        ddl: str,
        schema: dict[str, Any],
        generation_rules: dict[str, Any],
        compilation: dict[str, Any] | None,
    ) -> ReviewSession | None:
        """Record explicit approval for the exact current review fingerprint.

        The comparison and update happen under the store lock so an approval
        cannot be attached to a different session revision between validation
        and persistence. Repeated approval of the same revision is idempotent.
        """
        now = time.monotonic()
        with self._lock:
            self._purge_expired(now)
            current = self._sessions.get(review_id)
            if current is None:
                return None
            if current.review_status != "ready_for_approval":
                raise ReviewSessionStateError("جلسة المراجعة غير جاهزة للاعتماد.")
            if current.workflow_mode not in {"as_is", "improve"}:
                raise ReviewSessionStateError("اختر أولاً استخدام التصميم كما هو أو تطبيق تحسينات الذكاء الاصطناعي.")
            if current.workflow_mode == "improve":
                raise ReviewSessionStateError(
                    "يجب قبول مسودة SQL المحسّنة وإعادة مراجعتها قبل اعتماد هذه النسخة."
                )
            if current.input_fingerprint != expected_fingerprint:
                raise ReviewSessionStateError("بصمة المدخلات لا تطابق النسخة التي تمت مراجعتها. أعد المراجعة قبل الاعتماد.")
            if current.is_approved:
                return copy.deepcopy(current)

            approved = ReviewSession(
                **{
                    **current.__dict__,
                    "approval_id": secrets.token_urlsafe(32),
                    "approved_fingerprint": current.input_fingerprint,
                    "approved_ddl": ddl,
                    "approved_schema": copy.deepcopy(schema),
                    "approved_generation_rules": copy.deepcopy(generation_rules),
                    "approved_compilation": copy.deepcopy(compilation),
                    "approved_at": now,
                    "updated_at": now,
                }
            )
            self._sessions[review_id] = approved
            return copy.deepcopy(approved)

    def get_approved_for_generation(
        self,
        review_id: str,
        *,
        approval_id: str,
        expected_fingerprint: str,
    ) -> ReviewSession | None:
        """Return a session only when its exact current revision is approved.

        The approval token, approved fingerprint, and current fingerprint are
        checked together while holding the store lock. This prevents a caller
        from pairing an old approval with a newer review revision.
        """
        if not review_id:
            return None
        now = time.monotonic()
        with self._lock:
            self._purge_expired(now)
            current = self._sessions.get(review_id)
            if current is None:
                return None
            if not current.is_approved:
                raise ReviewSessionStateError(
                    "لا يمكن التوليد دون مراجعة مكتملة وموافقة صريحة صالحة."
                )
            if not hmac.compare_digest(current.approval_id or "", approval_id or ""):
                raise ReviewSessionStateError("معرّف الاعتماد غير صحيح لهذه الجلسة.")
            if not hmac.compare_digest(
                current.approved_fingerprint or "", expected_fingerprint or ""
            ):
                raise ReviewSessionStateError(
                    "بصمة الاعتماد لا تطابق النسخة المعتمدة من التصميم."
                )
            refreshed = ReviewSession(
                **{**current.__dict__, "updated_at": now}
            )
            self._sessions[review_id] = refreshed
            return copy.deepcopy(refreshed)

    def delete(self, review_id: str) -> None:
        """Invalidate one session after a failed or structurally inconsistent review."""
        if not review_id:
            return
        with self._lock:
            self._sessions.pop(review_id, None)

    def clear(self) -> None:
        """Clear all sessions; intended for deterministic tests and app shutdown."""
        with self._lock:
            self._sessions.clear()

    def _purge_expired(self, now: float) -> None:
        expired = [
            review_id
            for review_id, session in self._sessions.items()
            if now - session.updated_at >= self._ttl_seconds
        ]
        for review_id in expired:
            self._sessions.pop(review_id, None)


review_session_store = ReviewSessionStore()
