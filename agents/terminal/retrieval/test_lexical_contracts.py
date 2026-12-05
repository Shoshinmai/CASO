from typing import get_type_hints

import pytest
from pydantic import ValidationError

from agents.terminal.retrieval.contracts import LexicalIndex
from agents.terminal.retrieval.models import (
    LexicalSearchHit,
    SearchDocument,
)


def test_lexical_search_hit_preserves_identity_and_ranking():
    hit = LexicalSearchHit(
        document_id="document-17",
        evidence_id="evidence-4",
        score=0.73,
        rank=2,
    )

    assert hit.document_id == "document-17"
    assert hit.evidence_id == "evidence-4"
    assert hit.score == pytest.approx(0.73)
    assert hit.rank == 2


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("document_id", ""),
        ("evidence_id", ""),
        ("rank", 0),
    ],
)
def test_lexical_search_hit_rejects_invalid_identity_or_rank(
    field,
    value,
):
    payload = {
        "document_id": "document-1",
        "evidence_id": "evidence-1",
        "score": 0.5,
        "rank": 1,
    }
    payload[field] = value

    with pytest.raises(ValidationError):
        LexicalSearchHit(**payload)


def test_lexical_index_upsert_accepts_search_documents():
    hints = get_type_hints(LexicalIndex.upsert)

    assert hints["documents"] == list[SearchDocument]
    assert hints["return"] is type(None)


def test_lexical_index_search_returns_hits_and_supports_filters():
    hints = get_type_hints(LexicalIndex.search)

    assert hints["thread_id"] is str
    assert hints["query"] is str
    assert hints["limit"] is int
    assert hints["resource_refs"] == list[str] | None
    assert hints["tool_name"] is str | None
    assert hints["return"] == list[LexicalSearchHit]