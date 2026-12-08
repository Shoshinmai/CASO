import pytest

from agents.terminal.evidence.models import (
    EvidenceProvenance,
    EvidenceRecord,
    EvidenceRetrievalQuery,
    EvidenceSourceType,
)
from agents.terminal.retrieval.error import (
    ReciprocalRankFusionError,
)
from agents.terminal.retrieval.models import (
    EvidenceRetrievalResult,
    RetrievedEvidence,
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


def make_retrieved(
    evidence: EvidenceRecord,
    *,
    rank: int,
    score: float = 0.5,
    source: str,
) -> RetrievedEvidence:
    return RetrievedEvidence(
        evidence=evidence,
        score=score,
        rank=rank,
        source=source,
    )


def make_result(
    query: EvidenceRetrievalQuery,
    results: list[RetrievedEvidence],
) -> EvidenceRetrievalResult:
    return EvidenceRetrievalResult(
        query=query,
        results=results,
        total_candidates=len(results),
    )


def make_query(*, limit: int = 10) -> EvidenceRetrievalQuery:
    return EvidenceRetrievalQuery(
        query="find relevant terminal evidence",
        limit=limit,
    )


def test_constructor_rejects_invalid_k():
    for invalid_k in (0, -1, True, False, 1.5, "60"):
        with pytest.raises(ValueError, match="positive integer"):
            ReciprocalRankFusion(k=invalid_k)


def test_dense_only_candidates_are_retained():
    query = make_query()
    evidence = make_evidence("evidence-dense")

    dense = make_result(
        query,
        [
            make_retrieved(
                evidence,
                rank=2,
                source="dense",
            ),
        ],
    )
    lexical = make_result(query, [])

    result = ReciprocalRankFusion().fuse(
        dense_result=dense,
        lexical_result=lexical,
    )

    assert len(result.results) == 1
    assert result.results[0].evidence == evidence
    assert result.results[0].source == "dense"
    assert result.results[0].rank == 1
    assert result.results[0].score == pytest.approx(1 / 62)
    assert result.total_candidates == 1


def test_lexical_only_candidates_are_retained():
    query = make_query()
    evidence = make_evidence("evidence-lexical")

    dense = make_result(query, [])
    lexical = make_result(
        query,
        [
            make_retrieved(
                evidence,
                rank=3,
                source="lexical",
            ),
        ],
    )

    result = ReciprocalRankFusion().fuse(
        dense_result=dense,
        lexical_result=lexical,
    )

    assert len(result.results) == 1
    assert result.results[0].evidence == evidence
    assert result.results[0].source == "lexical"
    assert result.results[0].rank == 1
    assert result.results[0].score == pytest.approx(1 / 63)
    assert result.total_candidates == 1


def test_candidate_found_by_both_sources_combines_rrf_contributions():
    query = make_query()
    evidence = make_evidence("evidence-shared")

    dense = make_result(
        query,
        [
            make_retrieved(
                evidence,
                rank=2,
                score=0.99,
                source="dense",
            ),
        ],
    )
    lexical = make_result(
        query,
        [
            make_retrieved(
                evidence,
                rank=3,
                score=0.10,
                source="lexical",
            ),
        ],
    )

    result = ReciprocalRankFusion(k=60).fuse(
        dense_result=dense,
        lexical_result=lexical,
    )

    assert len(result.results) == 1
    assert result.results[0].source == "hybrid"
    assert result.results[0].score == pytest.approx(
        (1 / 62) + (1 / 63)
    )
    assert result.total_candidates == 1


def test_duplicate_chunks_use_best_rank_per_source_only_once():
    query = make_query()
    evidence = make_evidence("evidence-1")

    dense = make_result(
        query,
        [
            make_retrieved(
                evidence,
                rank=4,
                score=0.95,
                source="dense",
            ),
            make_retrieved(
                evidence,
                rank=1,
                score=0.80,
                source="dense",
            ),
            make_retrieved(
                evidence,
                rank=3,
                score=0.85,
                source="dense",
            ),
        ],
    )
    lexical = make_result(
        query,
        [
            make_retrieved(
                evidence,
                rank=2,
                score=0.70,
                source="lexical",
            ),
            make_retrieved(
                evidence,
                rank=5,
                score=0.90,
                source="lexical",
            ),
        ],
    )

    result = ReciprocalRankFusion().fuse(
        dense_result=dense,
        lexical_result=lexical,
    )

    assert len(result.results) == 1
    assert result.results[0].score == pytest.approx(
        (1 / 61) + (1 / 62)
    )
    assert result.results[0].source == "hybrid"
    assert result.total_candidates == 1


def test_raw_dense_and_lexical_scores_do_not_affect_fusion():
    query = make_query()
    evidence_a = make_evidence("evidence-a")
    evidence_b = make_evidence("evidence-b")

    dense = make_result(
        query,
        [
            make_retrieved(
                evidence_a,
                rank=1,
                score=0.01,
                source="dense",
            ),
            make_retrieved(
                evidence_b,
                rank=2,
                score=9999.0,
                source="dense",
            ),
        ],
    )
    lexical = make_result(
        query,
        [
            make_retrieved(
                evidence_a,
                rank=2,
                score=9999.0,
                source="lexical",
            ),
            make_retrieved(
                evidence_b,
                rank=1,
                score=0.01,
                source="lexical",
            ),
        ],
    )

    result = ReciprocalRankFusion().fuse(
        dense_result=dense,
        lexical_result=lexical,
    )

    by_id = {
        item.evidence.evidence_id: item
        for item in result.results
    }

    expected_score = (1 / 61) + (1 / 62)

    assert by_id["evidence-a"].score == pytest.approx(expected_score)
    assert by_id["evidence-b"].score == pytest.approx(expected_score)


def test_final_limit_is_applied_after_fusion():
    query = make_query(limit=2)

    evidence_a = make_evidence("evidence-a")
    evidence_b = make_evidence("evidence-b")
    evidence_c = make_evidence("evidence-c")

    dense = make_result(
        query,
        [
            make_retrieved(evidence_a, rank=1, source="dense"),
            make_retrieved(evidence_b, rank=2, source="dense"),
            make_retrieved(evidence_c, rank=3, source="dense"),
        ],
    )
    lexical = make_result(
        query,
        [
            make_retrieved(evidence_c, rank=1, source="lexical"),
        ],
    )

    result = ReciprocalRankFusion().fuse(
        dense_result=dense,
        lexical_result=lexical,
    )

    assert len(result.results) == 2
    assert result.results[0].evidence.evidence_id == "evidence-c"
    assert result.results[1].evidence.evidence_id == "evidence-a"
    assert result.total_candidates == 3


def test_total_candidates_counts_unique_evidence_before_limit():
    query = make_query(limit=1)

    evidence_a = make_evidence("evidence-a")
    evidence_b = make_evidence("evidence-b")

    dense = make_result(
        query,
        [
            make_retrieved(evidence_a, rank=1, source="dense"),
            make_retrieved(evidence_a, rank=2, source="dense"),
            make_retrieved(evidence_b, rank=3, source="dense"),
        ],
    )
    lexical = make_result(
        query,
        [
            make_retrieved(evidence_a, rank=1, source="lexical"),
            make_retrieved(evidence_b, rank=2, source="lexical"),
        ],
    )

    result = ReciprocalRankFusion().fuse(
        dense_result=dense,
        lexical_result=lexical,
    )

    assert len(result.results) == 1
    assert result.total_candidates == 2


def test_final_ranks_are_one_based_and_contiguous():
    query = make_query()

    dense = make_result(
        query,
        [
            make_retrieved(
                make_evidence("evidence-a"),
                rank=1,
                source="dense",
            ),
            make_retrieved(
                make_evidence("evidence-b"),
                rank=2,
                source="dense",
            ),
            make_retrieved(
                make_evidence("evidence-c"),
                rank=3,
                source="dense",
            ),
        ],
    )
    lexical = make_result(query, [])

    result = ReciprocalRankFusion().fuse(
        dense_result=dense,
        lexical_result=lexical,
    )

    assert [item.rank for item in result.results] == [1, 2, 3]


def test_ties_are_resolved_deterministically_by_evidence_id():
    query = make_query()

    evidence_a = make_evidence("evidence-a")
    evidence_b = make_evidence("evidence-b")

    dense = make_result(
        query,
        [
            make_retrieved(
                evidence_b,
                rank=1,
                source="dense",
            ),
            make_retrieved(
                evidence_a,
                rank=1,
                source="dense",
            ),
        ],
    )
    lexical = make_result(query, [])

    result = ReciprocalRankFusion().fuse(
        dense_result=dense,
        lexical_result=lexical,
    )

    assert [
        item.evidence.evidence_id
        for item in result.results
    ] == ["evidence-a", "evidence-b"]


def test_best_source_rank_is_used_as_secondary_sort_key():
    query = make_query()

    evidence_a = make_evidence("evidence-a")
    evidence_b = make_evidence("evidence-b")

    # Both scores equal 1/62:
    # evidence-a: 1/66 + 1/1023
    # evidence-b: 1/62
    #
    # evidence-b has the better best source rank (2 vs 6).
    dense = make_result(
        query,
        [
            make_retrieved(
                evidence_a,
                rank=6,
                source="dense",
            ),
            make_retrieved(
                evidence_b,
                rank=2,
                source="dense",
            ),
        ],
    )
    lexical = make_result(
        query,
        [
            make_retrieved(
                evidence_a,
                rank=963,
                source="lexical",
            ),
        ],
    )

    result = ReciprocalRankFusion().fuse(
        dense_result=dense,
        lexical_result=lexical,
    )

    assert result.results[0].score == pytest.approx(
        result.results[1].score
    )
    assert [
        item.evidence.evidence_id
        for item in result.results
    ] == ["evidence-b", "evidence-a"]


def test_mismatched_queries_are_rejected():
    dense_query = EvidenceRetrievalQuery(
        query="find terminal output",
    )
    lexical_query = EvidenceRetrievalQuery(
        query="find source files",
    )

    dense = make_result(dense_query, [])
    lexical = make_result(lexical_query, [])

    with pytest.raises(
        ReciprocalRankFusionError,
        match="same query",
    ):
        ReciprocalRankFusion().fuse(
            dense_result=dense,
            lexical_result=lexical,
        )


def test_conflicting_evidence_records_with_same_id_are_rejected():
    query = make_query()

    dense_evidence = make_evidence("evidence-1")
    lexical_evidence = EvidenceRecord(
        evidence_id="evidence-1",
        content="Different content",
        provenance=EvidenceProvenance(
            source_type=EvidenceSourceType.TOOL_RESULT,
            tool_name="run_terminal",
        ),
    )

    dense = make_result(
        query,
        [
            make_retrieved(
                dense_evidence,
                rank=1,
                source="dense",
            ),
        ],
    )
    lexical = make_result(
        query,
        [
            make_retrieved(
                lexical_evidence,
                rank=1,
                source="lexical",
            ),
        ],
    )

    with pytest.raises(
        ReciprocalRankFusionError,
        match="Conflicting authoritative EvidenceRecords",
    ):
        ReciprocalRankFusion().fuse(
            dense_result=dense,
            lexical_result=lexical,
        )


def test_fusion_does_not_mutate_input_results():
    query = make_query()
    evidence = make_evidence("evidence-1")

    dense_item = make_retrieved(
        evidence,
        rank=2,
        source="dense",
    )
    lexical_item = make_retrieved(
        evidence,
        rank=3,
        source="lexical",
    )

    dense = make_result(query, [dense_item])
    lexical = make_result(query, [lexical_item])

    ReciprocalRankFusion().fuse(
        dense_result=dense,
        lexical_result=lexical,
    )

    assert dense.results[0].rank == 2
    assert lexical.results[0].rank == 3
    assert dense.results[0].score == 0.5
    assert lexical.results[0].score == 0.5