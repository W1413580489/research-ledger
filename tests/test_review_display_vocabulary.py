"""Keep read-only Review terms separate from ledger enum validation."""

import json
from pathlib import Path

import pytest

from research_ledger.errors import ValidationError
from research_ledger.vocab import DEFAULT_VOCAB, Vocabulary


def test_review_display_dictionary_and_glossary():
    root = Path(__file__).resolve().parents[1]
    data = json.loads((root / "src/research_ledger/data/vocab.json").read_text(encoding="utf-8"))
    vocab = DEFAULT_VOCAB
    assert vocab.to_dict() == data
    assert vocab.display_terms and vocab.display_terms.keys().isdisjoint(vocab.enums)
    for domain, items in vocab.display_terms.items():
        for key, item in items.items():
            assert item["note"].strip()
            for lang in ("zh", "en"):
                assert vocab.display_label(domain, key, lang=lang).strip()
            with pytest.raises(ValidationError):
                vocab.validate(domain, key)
    assert vocab.export_glossary_markdown() == (root / "docs/GLOSSARY.md").read_text(encoding="utf-8")


def test_review_display_terms_do_not_extend_ledger_statuses():
    for key in ("no_claims", "mixed_with_hold", "mixed"):
        with pytest.raises(ValidationError):
            DEFAULT_VOCAB.validate("claim_status", key)
    with pytest.raises(ValidationError):
        DEFAULT_VOCAB.display_label("review_display", "unknown_key")
    with pytest.raises(ValidationError):
        DEFAULT_VOCAB.display_label("review_display", "unlinked", lang="xx")
    legacy = DEFAULT_VOCAB.to_dict()
    legacy.pop("display_terms")
    old = Vocabulary(legacy)
    assert old.to_dict() == legacy
    assert old.label("execution_status", "interrupted") == "中断待续"
