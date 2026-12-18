"""Optional engineering evidence metadata. No additional lifecycle states."""

from __future__ import annotations

import json
from typing import Any

from .errors import ValidationError

from .vocab import DEFAULT_VOCAB


def _labels(domain: str) -> dict[str, tuple[str, str]]:
    return {key: (term["zh"], term["en"]) for key, term in DEFAULT_VOCAB.display_terms[domain].items()}


SCOPE_LABELS = _labels("validation_scope")
CLAIM_LABELS = _labels("engineering_claim")
DECISION_LABELS = _labels("engineering_decision")


def validate_summary(summary: dict[str, Any] | None) -> None:
    if summary is None:
        return
    if not isinstance(summary, dict):
        raise ValidationError("summary 必须是对象")
    scopes = summary.get("validation_scope", [])
    if not isinstance(scopes, list) or any(not isinstance(s, str) or not s.strip() for s in scopes):
        raise ValidationError("summary.validation_scope 必须是非空字符串组成的数组")
    if not isinstance(summary.get("validation_note", ""), str):
        raise ValidationError("summary.validation_note 必须是字符串")


def scope_fields(batch: dict[str, Any], lang: str) -> tuple[str, str]:
    """Tolerate old unstructured summaries without inferring scope from success."""
    raw = json.loads(batch["summary_json"])
    summary = raw if isinstance(raw, dict) else {}
    en = lang == "en"
    missing = DEFAULT_VOCAB.display_terms["engineering_fields"]["unspecified"][lang]
    scopes = summary.get("validation_scope")
    names = []
    for item in scopes if isinstance(scopes, list) else []:
        if isinstance(item, str) and item.strip():
            tag = item.strip()
            names.append(SCOPE_LABELS[tag][int(en)] if tag in SCOPE_LABELS else tag)
    note = summary.get("validation_note")
    return (", " if en else "、").join(dict.fromkeys(names)) or missing, (
        note.strip() if isinstance(note, str) and note.strip() else missing
    )
