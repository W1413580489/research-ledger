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
        # Read-only labels are separate from writable enum domains.
        self.display_terms: dict[str, dict[str, dict[str, str]]] = data.get("display_terms", {})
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

    def display_label(self, domain: str, key: str, *, lang: str = "zh") -> str:
        if lang not in self.languages:
            raise ValidationError(f"Unsupported language {lang!r}")
        try:
            return self.display_terms[domain][key][lang]
        except KeyError as exc:
            raise ValidationError(f"Unknown display term or translation: {domain}.{key} ({lang})") from exc

    def export_glossary_markdown(self) -> str:
        """Deterministically generate a bilingual reference glossary for humans and agents."""
        lines = [
            "# Vocabulary & State Glossary / 权威状态与术语双语对照表",
            "",
            f"> 词典结构版本 / Vocabulary schema `{self.version}` · `lab glossary` · `vocab.json`",
            "",
            "运行结束、工件校验通过与结论可引用分别判断。 / Track execution, verification and citability separately.",
            "",
            "| 判断 / Question | 字段 / Field | 示例 / Example |",
            "| --- | --- | --- |",
            "| 是否运行结束？ / Did the run finish? | `execution_status` | `finished` |",
            "| 是否已核验？ / Are artifacts verified? | `verification_status` | `pending_verify` → `verified` |",
            "| 能否正式引用？ / Can I cite the claim? | `claim_status` | `unapproved` → `citable` / `citable_restricted` |",
            "",
            "箭头仅示意可能的变化。受限引用须附限制说明。 / Changes require review. Include the boundary note for restricted citations.",
            "",
            "## 状态与枚举 / Machine enums",
            "",
            "按字段选择合法值，写入仍受角色和审批限制。 / Allowed values depend on the field, role and approval.",
            "",
        ]
        for domain, entries in self.enums.items():
            lines.extend([
                f"### `{domain}`",
                "",
                "| Machine Enum | 中文展示 (ZH) | English Display (EN) |",
                "| --- | --- | --- |",
            ])
            for key in entries:
                lines.append(
                    f"| `{key}` | {self.label(domain, key, lang='zh')} | {self.label(domain, key, lang='en')} |"
                )
            lines.append("")
        if self.display_terms:
            lines.extend([
                "## 档案、工作流与复盘术语 / Archive, workflow and review terms", "",
                "以下是界面、字段与工具的说明。请勿作为状态枚举提交。 / These labels describe fields, controls and tools. Do not submit them as status values.", "",
            ])
            for domain, entries in self.display_terms.items():
                lines.extend([f"### `{domain}`", "", "| Display Key | 中文 | English | 适用范围 |", "| --- | --- | --- | --- |"])
                for key, entry in entries.items():
                    lines.append(f"| `{key}` | {entry['zh']} | {entry['en']} | {entry['note']} |")
                lines.append("")
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"version": self.version, "languages": list(self.languages), "enums": self.enums}
        if self.display_terms:
            data["display_terms"] = self.display_terms
        return data


DEFAULT_VOCAB = Vocabulary.load()
