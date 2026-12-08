from __future__ import annotations

from agents.terminal.retrieval.error import ReciprocalRankFusionError
from agents.terminal.retrieval.models import (
    EvidenceRetrievalResult,
    RetrievedEvidence,
)


class ReciprocalRankFusion:
    """
    Combines dense and lexical retrieval results using
    Reciprocal Rank Fusion (RRF).

    Candidate identity is evidence_id, not document_id.

    Multiple chunk hits for the same evidence record contribute only
    their best (lowest) rank within each retrieval source. Dense and
    lexical ranks are combined independently; raw retrieval scores
    are never compared.

    The component is intentionally independent of indexes,
    embeddings, EvidenceStore, and runtime orchestration.
    """

    def __init__(self, *, k: int = 60) -> None:
        if isinstance(k, bool) or not isinstance(k, int) or k < 1:
            raise ValueError("k must be a positive integer.")

        self.k = k

    def fuse(
        self,
        *,
        dense_result: EvidenceRetrievalResult,
        lexical_result: EvidenceRetrievalResult,
    ) -> EvidenceRetrievalResult:
        """
        Fuse dense and lexical results into one evidence-level ranking.

        The returned total_candidates is the number of unique evidence
        records before applying the query's final result limit.
        """

        self._validate_results(
            dense_result=dense_result,
            lexical_result=lexical_result,
        )

        # evidence_id -> candidate state
        candidates: dict[str, dict] = {}

        self._collect_source(
            candidates=candidates,
            result=dense_result,
            source="dense",
        )

        self._collect_source(
            candidates=candidates,
            result=lexical_result,
            source="lexical",
        )

        ranked_results: list[tuple[float, int, str, RetrievedEvidence]] = []

        for evidence_id, candidate in candidates.items():
            dense_rank = candidate["dense_rank"]
            lexical_rank = candidate["lexical_rank"]

            fused_score = 0.0

            if dense_rank is not None:
                fused_score += 1.0 / (self.k + dense_rank)

            if lexical_rank is not None:
                fused_score += 1.0 / (self.k + lexical_rank)

            best_source_rank = min(
                rank
                for rank in (dense_rank, lexical_rank)
                if rank is not None
            )

            if dense_rank is not None and lexical_rank is not None:
                source = "hybrid"
            elif dense_rank is not None:
                source = "dense"
            else:
                source = "lexical"

            ranked_results.append(
                (
                    fused_score,
                    best_source_rank,
                    evidence_id,
                    RetrievedEvidence(
                        evidence=candidate["evidence"],
                        score=fused_score,
                        rank=1,  # Reassigned after deterministic sorting.
                        source=source,
                    ),
                )
            )

        # Deterministic order:
        # 1. Higher fused score first.
        # 2. Better (lower) source rank first.
        # 3. evidence_id lexicographically ascending.
        ranked_results.sort(
            key=lambda item: (
                -item[0],
                item[1],
                item[2],
            )
        )

        total_candidates = len(ranked_results)

        # Apply the requested limit only after fusion and sorting.
        limited_results: list[RetrievedEvidence] = []

        for final_rank, (_, _, _, result) in enumerate(
            ranked_results[: dense_result.query.limit],
            start=1,
        ):
            limited_results.append(
                result.model_copy(
                    update={"rank": final_rank},
                )
            )

        return EvidenceRetrievalResult(
            query=dense_result.query,
            results=limited_results,
            total_candidates=total_candidates,
        )

    @staticmethod
    def _validate_results(
        *,
        dense_result: EvidenceRetrievalResult,
        lexical_result: EvidenceRetrievalResult,
    ) -> None:
        if not isinstance(dense_result, EvidenceRetrievalResult):
            raise TypeError(
                "dense_result must be an EvidenceRetrievalResult."
            )

        if not isinstance(lexical_result, EvidenceRetrievalResult):
            raise TypeError(
                "lexical_result must be an EvidenceRetrievalResult."
            )

        if dense_result.query != lexical_result.query:
            raise ReciprocalRankFusionError(
                "Dense and lexical results must belong to the same query."
            )

    @staticmethod
    def _collect_source(
        *,
        candidates: dict[str, dict],
        result: EvidenceRetrievalResult,
        source: str,
    ) -> None:
        """
        Collect one source's candidates.

        Repeated chunk hits for an evidence_id are collapsed using
        the best (lowest) rank from that source.
        """

        for item in result.results:
            evidence_id = item.evidence.evidence_id

            candidate = candidates.get(evidence_id)

            if candidate is None:
                candidate = {
                    "evidence": item.evidence,
                    "dense_rank": None,
                    "lexical_rank": None,
                }
                candidates[evidence_id] = candidate

            elif candidate["evidence"] != item.evidence:
                raise ReciprocalRankFusionError(
                    "Conflicting authoritative EvidenceRecords share "
                    f"evidence_id {evidence_id!r}."
                )

            current_rank = candidate[f"{source}_rank"]

            if current_rank is None or item.rank < current_rank:
                candidate[f"{source}_rank"] = item.rank