from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agents.terminal.evidence.models import (
    EvidenceProvenance,
    EvidenceRecord,
    EvidenceRetrievalQuery,
    EvidenceSourceType,
)
from agents.terminal.retrieval.dense_retriever.dense_semantic_retriever import (
    DenseSemanticRetriever,
)
from agents.terminal.retrieval.error import (
    EvidenceIndexConsistencyError,
)
from agents.terminal.retrieval.hybrid_retriever import (
    HybridEvidenceRetriever,
)
from agents.terminal.retrieval.lexical_retriever.lexical_retriever import (
    LexicalRetriever,
)
from agents.terminal.retrieval.models import (
    DenseSearchHit,
    LexicalSearchHit,
)
from agents.terminal.retrieval.reciprocal_rank_fusion import (
    ReciprocalRankFusion,
)


THREAD_ID = "thread-integration"
RESOURCE_REF = "resource-terminal-session"
TOOL_NAME = "run_terminal"


def make_evidence(evidence_id: str) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        content=f"Authoritative content for {evidence_id}",
        provenance=EvidenceProvenance(
            source_type=EvidenceSourceType.TOOL_RESULT,
            tool_name=TOOL_NAME,
        ),
        resource_refs=[RESOURCE_REF],
    )


class FakeEmbeddingProvider:
    dimension = 3

    def __init__(self) -> None:
        self.query_calls: list[list[str]] = []

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        self.query_calls.append(texts)
        return [[0.1, 0.2, 0.3]]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise AssertionError("The retrieval pipeline must not embed documents.")


class FakeDenseIndex:
    def __init__(self, hits: list[DenseSearchHit] | None = None, error: Exception | None = None):
        self.hits = hits or []
        self.error = error
        self.calls: list[dict[str, Any]] = []

    async def search(
        self,
        *,
        thread_id: str,
        query_vector: list[float],
        limit: int,
        resource_refs: list[str] | None = None,
        tool_name: str | None = None,
    ) -> list[DenseSearchHit]:
        self.calls.append(
            {
                "thread_id": thread_id,
                "query_vector": query_vector,
                "limit": limit,
                "resource_refs": resource_refs,
                "tool_name": tool_name,
            }
        )
        if self.error is not None:
            raise self.error
        return self.hits


class FakeLexicalIndex:
    def __init__(self, hits: list[LexicalSearchHit] | None = None, error: Exception | None = None):
        self.hits = hits or []
        self.error = error
        self.calls: list[dict[str, Any]] = []

    async def search(
        self,
        *,
        thread_id: str,
        query: str,
        limit: int,
        resource_refs: list[str] | None = None,
        tool_name: str | None = None,
    ) -> list[LexicalSearchHit]:
        self.calls.append(
            {
                "thread_id": thread_id,
                "query": query,
                "limit": limit,
                "resource_refs": resource_refs,
                "tool_name": tool_name,
            }
        )
        if self.error is not None:
            raise self.error
        return self.hits


class FakeEvidenceStore:
    def __init__(self, records: dict[str, EvidenceRecord] | None = None) -> None:
        self.records = records or {}
        self.get_calls: list[tuple[str, str]] = []

    async def get(self, thread_id: str, evidence_id: str) -> EvidenceRecord | None:
        self.get_calls.append((thread_id, evidence_id))
        return self.records.get(evidence_id)


def dense_hit(evidence_id: str, rank: int) -> DenseSearchHit:
    return DenseSearchHit(
        document_id=f"dense-doc-{evidence_id}",
        evidence_id=evidence_id,
        score=0.9 - (rank * 0.1),
        rank=rank,
    )


def lexical_hit(evidence_id: str, rank: int) -> LexicalSearchHit:
    return LexicalSearchHit(
        document_id=f"lexical-doc-{evidence_id}",
        evidence_id=evidence_id,
        score=12.0 - rank,
        rank=rank,
    )


def build_pipeline(
    tmp_path: Path,
    *,
    evidence_store: FakeEvidenceStore,
    dense_hits: list[DenseSearchHit] | None = None,
    lexical_hits: list[LexicalSearchHit] | None = None,
    dense_error: Exception | None = None,
    lexical_error: Exception | None = None,
):
    embedding_provider = FakeEmbeddingProvider()
    dense_index = FakeDenseIndex(dense_hits, dense_error)
    lexical_index = FakeLexicalIndex(lexical_hits, lexical_error)

    dense_retriever = DenseSemanticRetriever(
        embedding_provider=embedding_provider,
        evidence_store=evidence_store,
        workspace_root=tmp_path,
        dense_index_factory=lambda _root, **_kwargs: dense_index,
    )
    lexical_retriever = LexicalRetriever(
        evidence_store=evidence_store,
        workspace_root=tmp_path,
        lexical_index_factory=lambda _root: lexical_index,
    )
    hybrid_retriever = HybridEvidenceRetriever(
        dense_retriever=dense_retriever,
        lexical_retriever=lexical_retriever,
        fusion=ReciprocalRankFusion(),
    )

    return (
        hybrid_retriever,
        embedding_provider,
        dense_index,
        lexical_index,
        evidence_store,
    )


@pytest.mark.asyncio
async def test_composed_pipeline_fuses_authoritative_dense_and_lexical_evidence(
    tmp_path: Path,
):
    shared = make_evidence("shared")
    dense_only = make_evidence("dense-only")
    lexical_only = make_evidence("lexical-only")
    store = FakeEvidenceStore(
        {
            record.evidence_id: record
            for record in (shared, dense_only, lexical_only)
        }
    )
    query = EvidenceRetrievalQuery(
        query="find the terminal execution result",
        resource_refs=[RESOURCE_REF],
        tool_name=TOOL_NAME,
        limit=10,
    )
    (
        pipeline,
        embedding_provider,
        dense_index,
        lexical_index,
        evidence_store,
    ) = build_pipeline(
        tmp_path,
        evidence_store=store,
        dense_hits=[dense_hit("shared", 1), dense_hit("dense-only", 2)],
        lexical_hits=[lexical_hit("shared", 2), lexical_hit("lexical-only", 1)],
    )

    result = await pipeline.retrieve(thread_id=THREAD_ID, query=query)

    by_id = {item.evidence.evidence_id: item for item in result.results}
    assert set(by_id) == {"shared", "dense-only", "lexical-only"}
    assert by_id["shared"].source == "hybrid"
    assert by_id["dense-only"].source == "dense"
    assert by_id["lexical-only"].source == "lexical"
    assert by_id["shared"].score == pytest.approx((1 / 61) + (1 / 62))
    assert result.query == query
    assert result.total_candidates == 3
    assert [item.rank for item in result.results] == [1, 2, 3]

    assert embedding_provider.query_calls == [[query.query]]
    assert dense_index.calls == [
        {
            "thread_id": THREAD_ID,
            "query_vector": [0.1, 0.2, 0.3],
            "limit": query.limit,
            "resource_refs": [RESOURCE_REF],
            "tool_name": TOOL_NAME,
        }
    ]
    assert lexical_index.calls == [
        {
            "thread_id": THREAD_ID,
            "query": query.query,
            "limit": query.limit,
            "resource_refs": [RESOURCE_REF],
            "tool_name": TOOL_NAME,
        }
    ]
    assert set(evidence_store.get_calls) == {
        (THREAD_ID, "shared"),
        (THREAD_ID, "dense-only"),
        (THREAD_ID, "lexical-only"),
    }
    assert all(
        item.evidence is store.records[item.evidence.evidence_id]
        for item in result.results
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("dense_hits", "lexical_hits", "expected_ids"),
    [
        ([dense_hit("dense-only", 1)], [], {"dense-only"}),
        ([], [lexical_hit("lexical-only", 1)], {"lexical-only"}),
        ([], [], set()),
    ],
)
async def test_pipeline_preserves_candidates_when_either_source_is_empty(
    tmp_path: Path,
    dense_hits: list[DenseSearchHit],
    lexical_hits: list[LexicalSearchHit],
    expected_ids: set[str],
):
    records = {
        evidence_id: make_evidence(evidence_id)
        for evidence_id in ("dense-only", "lexical-only")
    }
    pipeline, _, _, _, _ = build_pipeline(
        tmp_path,
        evidence_store=FakeEvidenceStore(records),
        dense_hits=dense_hits,
        lexical_hits=lexical_hits,
    )
    query = EvidenceRetrievalQuery(query="find evidence")

    result = await pipeline.retrieve(thread_id=THREAD_ID, query=query)

    assert {item.evidence.evidence_id for item in result.results} == expected_ids
    assert result.total_candidates == len(expected_ids)
    assert result.query == query


@pytest.mark.asyncio
async def test_pipeline_applies_query_limit_after_combining_source_candidates(
    tmp_path: Path,
):
    records = {
        evidence_id: make_evidence(evidence_id)
        for evidence_id in ("dense-first", "dense-second", "shared-third")
    }
    pipeline, _, _, _, _ = build_pipeline(
        tmp_path,
        evidence_store=FakeEvidenceStore(records),
        dense_hits=[
            dense_hit("dense-first", 1),
            dense_hit("dense-second", 2),
            dense_hit("shared-third", 3),
        ],
        lexical_hits=[lexical_hit("shared-third", 1)],
    )
    query = EvidenceRetrievalQuery(query="rank evidence", limit=2)

    result = await pipeline.retrieve(thread_id=THREAD_ID, query=query)

    assert len(result.results) == 2
    assert result.results[0].evidence.evidence_id == "shared-third"
    assert result.total_candidates == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["dense", "lexical"])
async def test_pipeline_rejects_index_hits_without_authoritative_evidence(
    tmp_path: Path,
    source: str,
):
    store = FakeEvidenceStore()
    pipeline, _, _, _, _ = build_pipeline(
        tmp_path,
        evidence_store=store,
        dense_hits=[dense_hit("missing", 1)] if source == "dense" else [],
        lexical_hits=[lexical_hit("missing", 1)] if source == "lexical" else [],
    )
    query = EvidenceRetrievalQuery(query="find missing evidence")

    with pytest.raises(EvidenceIndexConsistencyError, match="no authoritative EvidenceRecord"):
        await pipeline.retrieve(thread_id=THREAD_ID, query=query)

    assert store.get_calls == [(THREAD_ID, "missing")]


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["dense", "lexical"])
async def test_pipeline_rejects_authoritative_evidence_outside_requested_scope(
    tmp_path: Path,
    source: str,
):
    out_of_scope = EvidenceRecord(
        evidence_id="out-of-scope",
        content="This record belongs to another resource.",
        provenance=EvidenceProvenance(
            source_type=EvidenceSourceType.TOOL_RESULT,
            tool_name=TOOL_NAME,
        ),
        resource_refs=["different-resource"],
    )
    pipeline, _, _, _, _ = build_pipeline(
        tmp_path,
        evidence_store=FakeEvidenceStore({"out-of-scope": out_of_scope}),
        dense_hits=[dense_hit("out-of-scope", 1)] if source == "dense" else [],
        lexical_hits=[lexical_hit("out-of-scope", 1)] if source == "lexical" else [],
    )
    query = EvidenceRetrievalQuery(
        query="find evidence",
        resource_refs=[RESOURCE_REF],
    )

    with pytest.raises(EvidenceIndexConsistencyError, match="resource_refs"):
        await pipeline.retrieve(thread_id=THREAD_ID, query=query)


@pytest.mark.asyncio
async def test_pipeline_propagates_source_failure_without_returning_partial_fusion(
    tmp_path: Path,
):
    dense_error = RuntimeError("dense index unavailable")
    records = {"lexical-only": make_evidence("lexical-only")}
    pipeline, _, _, _, _ = build_pipeline(
        tmp_path,
        evidence_store=FakeEvidenceStore(records),
        dense_error=dense_error,
        lexical_hits=[lexical_hit("lexical-only", 1)],
    )
    query = EvidenceRetrievalQuery(query="find evidence")

    with pytest.raises(RuntimeError, match="dense index unavailable") as exc_info:
        await pipeline.retrieve(thread_id=THREAD_ID, query=query)

    assert exc_info.value is dense_error
