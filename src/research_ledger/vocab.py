"""Authoritative Bilingual (ZH / EN) <-> Machine Enum vocabulary loader and validator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .errors import ValidationError

_DATA_DIR = Path(__file__).resolve().parent / "data"


class Vocabulary:
    """Single source of truth for strict machine enums and bilingual (ZH / EN) labels."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.version: str = data["version"]
        self.languages: tuple[str, ...] = tuple(data.get("languages", ("zh", "en")))
        self.enums: dict[str, dict[str, dict[str, str]]] = data["enums"]

    @classmethod
    def load(cls, path: Path | None = None) -> "Vocabulary":
        target = path or (_DATA_DIR / "vocab.json")
        with target.open("r", encoding="utf-8") as fh:
            return cls(json.load(fh))

    def validate(self, domain: str, value: str) -> str:
        if domain not in self.enums:
            raise ValidationError(f"Unknown vocabulary domain: {domain}")
        if value not in self.enums[domain]:
            allowed = ", ".join(self.enums[domain].keys())
            raise ValidationError(
                f"Invalid value {value!r} for {domain}; allowed: {allowed}"
            )
        return value

    def label(self, domain: str, value: str, *, lang: str = "zh") -> str:
        self.validate(domain, value)
        entry = self.enums[domain][value]
        if isinstance(entry, str):
            return entry
        if lang not in entry:
            raise ValidationError(f"Unsupported language {lang!r}; supported: {self.languages}")
        return entry[lang]

    def bilingual_label(self, domain: str, value: str) -> str:
        zh = self.label(domain, value, lang="zh")
        en = self.label(domain, value, lang="en")
        return f"{zh} / {en}"

    def bilingual_options(self, domain: str) -> list[str]:
        if domain not in self.enums:
            raise ValidationError(f"Unknown vocabulary domain: {domain}")
        return [f"{k} ({self.bilingual_label(domain, k)})" for k in self.enums[domain]]

    def allowed_values(self, domain: str) -> list[str]:
        if domain not in self.enums:
            raise ValidationError(f"Unknown vocabulary domain: {domain}")
        return list(self.enums[domain].keys())

    def export_glossary_markdown(self) -> str:
        """Deterministically generate a bilingual reference glossary for humans and agents."""
        lines = [
            "# Vocabulary & State Glossary / 权威状态与术语双语对照表",
            "",
            f"> Auto-generated from `vocab.json` (version `{self.version}`). "
            "All machine schemas strictly validate the `Machine Enum` column; human views render `ZH` or `EN`.",
            "",
        ]
        for domain, entries in self.enums.items():
            lines.extend([
                f"## `{domain}`",
                "",
                "| Machine Enum | 中文展示 (ZH) | English Display (EN) |",
                "| --- | --- | --- |",
            ])
            for key in entries:
                lines.append(
                    f"| `{key}` | {self.label(domain, key, lang='zh')} | {self.label(domain, key, lang='en')} |"
                )
            lines.append("")
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {"version": self.version, "languages": list(self.languages), "enums": self.enums}


DEFAULT_VOCAB = Vocabulary.load()
