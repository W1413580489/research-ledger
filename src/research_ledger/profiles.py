"""Domain profile loader (academic-research, personal-dev, or custom profile.json) with ZH / EN language support."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import ValidationError
from .vocab import DEFAULT_VOCAB

_DATA_DIR = Path(__file__).resolve().parent / "data"

BUILTIN_PROFILES = {
    "academic-research": _DATA_DIR / "profile_academic_research.json",
    "personal-dev": _DATA_DIR / "profile_personal_dev.json",
}


@dataclass(frozen=True)
class DocumentSpec:
    id: str
    filename: str
    title: str
    write_rule: str
    numbered: bool
    sections: dict[str, str] | None = None


@dataclass(frozen=True)
class Profile:
    profile_name: str
    display_name: str
    version: str
    authority_mode: str
    lang: str
    evidence_auto_host_max_bytes: int
    evidence_slice_max_bytes: int
    enable_blinding: bool
    require_preregistered_threshold_for_formal: bool
    documents: tuple[DocumentSpec, ...]
    optional_appendices: tuple[str, ...]

    def doc_by_id(self, doc_id: str) -> DocumentSpec | None:
        for doc in self.documents:
            if doc.id == doc_id:
                return doc
        return None

    def doc_by_filename(self, filename: str) -> DocumentSpec | None:
        for doc in self.documents:
            if doc.filename == filename:
                return doc
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile_name": self.profile_name,
            "display_name": self.display_name,
            "version": self.version,
            "authority_mode": self.authority_mode,
            "lang": self.lang,
            "evidence_auto_host_max_bytes": self.evidence_auto_host_max_bytes,
            "evidence_slice_max_bytes": self.evidence_slice_max_bytes,
            "enable_blinding": self.enable_blinding,
            "require_preregistered_threshold_for_formal": self.require_preregistered_threshold_for_formal,
            "documents": [
                {
                    "id": d.id,
                    "filename": d.filename,
                    "title": d.title,
                    "write_rule": d.write_rule,
                    "numbered": d.numbered,
                    **({"sections": d.sections} if d.sections else {}),
                }
                for d in self.documents
            ],
            "optional_appendices": list(self.optional_appendices),
        }


def load_profile(
    name_or_path: str | Path = "academic-research",
    *,
    authority_mode: str | None = None,
    lang: str | None = None,
) -> Profile:
    path = Path(name_or_path)
    if str(name_or_path) in BUILTIN_PROFILES:
        path = BUILTIN_PROFILES[str(name_or_path)]
    if not path.exists():
        raise ValidationError(f"Unknown profile or missing profile file: {name_or_path}")

    with path.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)

    mode = authority_mode or raw.get("authority_mode") or raw.get("default_authority_mode", "git_main_authority")
    DEFAULT_VOCAB.validate("authority_mode", mode)

    resolved_lang = lang or raw.get("lang", "zh")
    if resolved_lang not in ("zh", "en"):
        raise ValidationError(f"Unsupported language {resolved_lang!r}; allowed: zh, en")

    use_en = resolved_lang == "en"
    display_name = raw.get("display_name_en", raw["display_name"]) if use_en else raw["display_name"]

    docs = []
    for d in raw["documents"]:
        DEFAULT_VOCAB.validate("doc_write_rule", d["write_rule"])
        sections = d.get("sections")
        if sections:
            for sec_rule in sections.values():
                DEFAULT_VOCAB.validate("doc_write_rule", sec_rule)
        docs.append(
            DocumentSpec(
                id=d["id"],
                filename=d.get("filename_en", d["filename"]) if use_en else d["filename"],
                title=d.get("title_en", d["title"]) if use_en else d["title"],
                write_rule=d["write_rule"],
                numbered=bool(d.get("numbered", False)),
                sections=sections,
            )
        )

    return Profile(
        profile_name=raw["profile_name"],
        display_name=display_name,
        version=raw["version"],
        authority_mode=mode,
        lang=resolved_lang,
        evidence_auto_host_max_bytes=int(raw.get("evidence_auto_host_max_bytes", 20 * 1024 * 1024)),
        evidence_slice_max_bytes=int(raw.get("evidence_slice_max_bytes", 32 * 1024)),
        enable_blinding=bool(raw.get("enable_blinding", True)),
        require_preregistered_threshold_for_formal=bool(
            raw.get("require_preregistered_threshold_for_formal", True)
        ),
        documents=tuple(docs),
        optional_appendices=tuple(raw.get("optional_appendices", [])),
    )
