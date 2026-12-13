"""Typed domain exceptions for research-ledger."""

from __future__ import annotations

from typing import Any


class LedgerError(Exception):
    """Base error for ledger operations."""


class ValidationError(LedgerError):
    """Raised when an enum value or schema payload is invalid."""


class AuthorityModeError(LedgerError):
    """Raised on illegal cross-authority operations."""


class PrerequisiteError(LedgerError):
    """Raised when a hard prerequisite is not satisfied."""

    def __init__(self, message: str, missing: list[str] | None = None) -> None:
        super().__init__(message)
        self.missing = missing or []


class ProposalStaleError(LedgerError):
    """Raised when an approval receipt does not match the current proposal content hash."""

    def __init__(
        self,
        message: str,
        *,
        proposal_id: str,
        expected_sha256: str,
        current_sha256: str,
        diff: dict[str, dict[str, Any]],
    ) -> None:
        super().__init__(message)
        self.proposal_id = proposal_id
        self.expected_sha256 = expected_sha256
        self.current_sha256 = current_sha256
        self.diff = diff


class PermissionDeniedError(LedgerError):
    """Raised when an actor/role attempts an unauthorized operation (HTTP 403)."""

    status_code = 403


class AuthenticationError(PermissionDeniedError):
    """Raised when client credentials are missing or invalid (HTTP 401)."""

    status_code = 401


class EvidenceSecurityError(LedgerError):
    """Raised when an evidence upload or read violates one of the 5 hard defenses."""


class ConflictBlockedError(LedgerError):
    """Raised when a formal export is blocked by open conflicts within its referenced scope."""

    def __init__(self, message: str, conflicts: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.conflicts = conflicts


class LedgerUnboundError(LedgerError):
    """Raised in multi-project mode when a read/write request has no explicit ledger binding."""

    def __init__(self, message: str, *, binding_info: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.binding_info = binding_info or {}
