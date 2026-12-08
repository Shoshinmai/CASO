import asyncio
from sys import exc_info

import pytest

from agents.terminal.evidence.models import (
    EvidenceProvenance,
    EvidenceRecord,
    EvidenceRetrievalQuery,
    EvidenceSourceType,
)
from agents.terminal.retrieval.error import ReciprocalRankFusionError
from agents.terminal.retrieval.models import (
    EvidenceRetrievalResult,
    RetrievedEvidence,
)
from agents.terminal.retrieval.hybrid_retriever import (
    HybridEvidenceRetriever,
)
from agents.terminal.retrieval.reciprocal_rank_fusion import (
    ReciprocalRankFusion,
)


def make_evidence(evidence_id: str) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        content=f"Content for {evidence_id}",
        provenance=EvidenceProvenance(
            source_type=EvidenceSourceType.TOOL_RESULT,
            tool_name="run_terminal",
        ),
    )


def make_result(
    query: EvidenceRetrievalQuery,
    evidence: list[tuple[EvidenceRecord, int, str]],
) -> EvidenceRetrievalResult:
    return EvidenceRetrievalResult(
        query=query,
        results=[
            RetrievedEvidence(
                evidence=record,
                score=0.5,
                rank=rank,
                source=source,
            )
            for record, rank, source in evidence
        ],
        total_candidates=len(evidence),
    )


class FakeRetriever:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    async def retrieve(self, *, thread_id, query):
        self.calls.append(
            {
                "thread_id": thread_id,
                "query": query,
            }
        )

        await asyncio.sleep(0)

        if self.error is not None:
            raise self.error

        return self.result


def make_hybrid(dense_result, lexical_result):
    dense = FakeRetriever(result=dense_result)
    lexical = FakeRetriever(result=lexical_result)

    hybrid = HybridEvidenceRetriever(
        dense_retriever=dense,
        lexical_retriever=lexical,
        fusion=ReciprocalRankFusion(),
    )

    return hybrid, dense, lexical


@pytest.mark.asyncio
async def test_runs_both_retrievers_with_same_query_and_thread():
    query = EvidenceRetrievalQuery(
        query="find terminal output",
        resource_refs=["resource-a"],
        tool_name="run_terminal",
        limit=5,
    )

    dense_result = make_result(query, [])
    lexical_result = make_result(query, [])

    hybrid, dense, lexical = make_hybrid(
        dense_result,
        lexical_result,
    )

    await hybrid.retrieve(
        thread_id="thread-1",
        query=query,
    )

    assert len(dense.calls) == 1
    assert len(lexical.calls) == 1

    assert dense.calls[0]["thread_id"] == "thread-1"
    assert lexical.calls[0]["thread_id"] == "thread-1"

    assert dense.calls[0]["query"] is query
    assert lexical.calls[0]["query"] is query


@pytest.mark.asyncio
async def test_runs_both_retrievers_concurrently():
    query = EvidenceRetrievalQuery(query="find evidence")

    both_started = asyncio.Event()
    started_count = 0

    async def wait_for_both():
        nonlocal started_count
        started_count += 1

        if started_count == 2:
            both_started.set()

        await asyncio.wait_for(
            both_started.wait(),
            timeout=1,
        )

        return make_result(query, [])

    class ConcurrentFakeRetriever:
        async def retrieve(self, *, thread_id, query):
            return await wait_for_both()

    hybrid = HybridEvidenceRetriever(
        dense_retriever=ConcurrentFakeRetriever(),
        lexical_retriever=ConcurrentFakeRetriever(),
    )

    result = await hybrid.retrieve(
        thread_id="thread-1",
        query=query,
    )

    assert result.results == []
    assert result.total_candidates == 0


@pytest.mark.asyncio
async def test_fuses_dense_only_lexical_only_and_shared_candidates():
    query = EvidenceRetrievalQuery(query="find relevant evidence")

    shared = make_evidence("shared")
    dense_only = make_evidence("dense-only")
    lexical_only = make_evidence("lexical-only")

    dense_result = make_result(
        query,
        [
            (shared, 1, "dense"),
            (dense_only, 2, "dense"),
        ],
    )

    lexical_result = make_result(
        query,
        [
            (shared, 2, "lexical"),
            (lexical_only, 1, "lexical"),
        ],
    )

    hybrid, _, _ = make_hybrid(
        dense_result,
        lexical_result,
    )

    result = await hybrid.retrieve(
        thread_id="thread-1",
        query=query,
    )

    by_id = {item.evidence.evidence_id: item for item in result.results}

    assert set(by_id) == {
        "shared",
        "dense-only",
        "lexical-only",
    }

    assert by_id["shared"].source == "hybrid"
    assert by_id["dense-only"].source == "dense"
    assert by_id["lexical-only"].source == "lexical"

    assert by_id["shared"].score == pytest.approx((1 / 61) + (1 / 62))

    assert result.total_candidates == 3


@pytest.mark.asyncio
async def test_empty_results_from_both_sources_return_empty_result():
    query = EvidenceRetrievalQuery(query="find missing evidence")

    hybrid, _, _ = make_hybrid(
        make_result(query, []),
        make_result(query, []),
    )

    result = await hybrid.retrieve(
        thread_id="thread-1",
        query=query,
    )

    assert result.query == query
    assert result.results == []
    assert result.total_candidates == 0


@pytest.mark.asyncio
async def test_dense_failure_propagates_unchanged():
    query = EvidenceRetrievalQuery(query="find evidence")
    error = RuntimeError("Dense retrieval failed")

    dense = FakeRetriever(error=error)
    lexical = FakeRetriever(
        result=make_result(query, []),
    )

    hybrid = HybridEvidenceRetriever(
        dense_retriever=dense,
        lexical_retriever=lexical,
    )

    with pytest.raises(
        RuntimeError,
        match="Dense retrieval failed",
    ) as exc_info:
        await hybrid.retrieve(
            thread_id="thread-1",
            query=query,
        )

    assert exc_info.value is error
    assert len(dense.calls) == 1
    assert len(lexical.calls) == 1


@pytest.mark.asyncio
async def test_lexical_failure_propagates_unchanged():
    query = EvidenceRetrievalQuery(query="find evidence")
    error = RuntimeError("Lexical retrieval failed")

    dense = FakeRetriever(
        result=make_result(query, []),
    )
    lexical = FakeRetriever(error=error)

    hybrid = HybridEvidenceRetriever(
        dense_retriever=dense,
        lexical_retriever=lexical,
    )

    with pytest.raises(
        RuntimeError,
        match="Lexical retrieval failed",
    ) as exc_info:
        await hybrid.retrieve(
            thread_id="thread-1",
            query=query,
        )

    assert exc_info.value is error


@pytest.mark.asyncio
async def test_failed_retrieval_cancels_unfinished_sibling():
    query = EvidenceRetrievalQuery(query="find evidence")
    sibling_cancelled = asyncio.Event()

    class FailingRetriever:
        async def retrieve(self, *, thread_id, query):
            await asyncio.sleep(0)
            raise RuntimeError("Retrieval failed")

    class WaitingRetriever:
        async def retrieve(self, *, thread_id, query):
            try:
                await asyncio.Event().wait()
            finally:
                sibling_cancelled.set()

    hybrid = HybridEvidenceRetriever(
        dense_retriever=FailingRetriever(),
        lexical_retriever=WaitingRetriever(),
    )

    with pytest.raises(
        RuntimeError,
        match="Retrieval failed",
    ):
        await hybrid.retrieve(
            thread_id="thread-1",
            query=query,
        )

    assert sibling_cancelled.is_set()


@pytest.mark.asyncio
async def test_fusion_rejects_results_from_different_queries():
    query = EvidenceRetrievalQuery(query="find evidence")
    different_query = EvidenceRetrievalQuery(
        query="find unrelated evidence",
    )

    hybrid, _, _ = make_hybrid(
        make_result(query, []),
        make_result(different_query, []),
    )

    with pytest.raises(
        ReciprocalRankFusionError,
        match="same query",
    ):
        await hybrid.retrieve(
            thread_id="thread-1",
            query=query,
        )


@pytest.mark.asyncio
async def test_final_result_respects_query_limit_after_fusion():
    query = EvidenceRetrievalQuery(
        query="find evidence",
        limit=2,
    )

    evidence_a = make_evidence("evidence-a")
    evidence_b = make_evidence("evidence-b")
    evidence_c = make_evidence("evidence-c")

    dense_result = make_result(
        query,
        [
            (evidence_a, 1, "dense"),
            (evidence_b, 2, "dense"),
            (evidence_c, 3, "dense"),
        ],
    )

    lexical_result = make_result(
        query,
        [
            (evidence_c, 1, "lexical"),
        ],
    )

    hybrid, _, _ = make_hybrid(
        dense_result,
        lexical_result,
    )

    result = await hybrid.retrieve(
        thread_id="thread-1",
        query=query,
    )

    assert len(result.results) == 2
    assert result.results[0].evidence.evidence_id == "evidence-c"
    assert result.total_candidates == 3
