
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from agents.terminal.evidence.models import EvidenceRecord
from agents.terminal.retrieval.contracts import SearchDocumentBuilder
from agents.terminal.retrieval.dense_retriever.dense_indexer import DenseIndexer
from agents.terminal.retrieval.lexical_retriever.lexical_indexer import LexicalIndexer


class ProjectionState(StrEnum):
    INDEXED = "indexed"
    SKIPPED = "skipped"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class ProjectionOutcome:
    state: ProjectionState
    document_count: int = 0
    error: str | None = None


@dataclass(frozen=True, slots=True)
class EvidenceProjectionOutcome:
    evidence_id: str
    dense: ProjectionOutcome
    lexical: ProjectionOutcome


@dataclass(frozen=True, slots=True)
class EvidenceIndexingReport:
    outcomes: tuple[EvidenceProjectionOutcome, ...]

    @property
    def successful(self) -> bool:
        return all(
            outcome.dense.state != ProjectionState.FAILED
            and outcome.lexical.state != ProjectionState.FAILED
            for outcome in self.outcomes
        )


class EvidenceIndexingCoordinator:
    """Coordinates independent projections of authoritative Evidence."""

    def __init__(
        self,
        *,
        document_builder: SearchDocumentBuilder,
        dense_indexer: DenseIndexer,
        lexical_indexer: LexicalIndexer,
    ) -> None:
        self.document_builder = document_builder
        self.dense_indexer = dense_indexer
        self.lexical_indexer = lexical_indexer

    async def index_evidence(
        self,
        *,
        evidence_records: list[EvidenceRecord],
        thread_id: str,
        workspace_root: str | Path,
    ) -> EvidenceIndexingReport:
        if not isinstance(evidence_records, list):
            raise TypeError("evidence_records must be a list.")

        if not thread_id or not thread_id.strip():
            raise ValueError("thread_id cannot be empty.")

        if workspace_root is None or not str(workspace_root).strip():
            raise ValueError("workspace_root cannot be empty.")

        outcomes: dict[str, dict[str, ProjectionOutcome]] = {}
        eligible: list[EvidenceRecord] = []
        expected_documents: dict[str, int] = {}

        for evidence in evidence_records:
            if not isinstance(evidence, EvidenceRecord):
                raise TypeError("Every item must be an EvidenceRecord.")

            try:
                documents = self.document_builder.build(
                    thread_id=thread_id,
                    evidence=evidence,
                )
            except Exception as exc:
                failure = ProjectionOutcome(
                    state=ProjectionState.FAILED,
                    error=self._error(exc),
                )
                outcomes[evidence.evidence_id] = {
                    "dense": failure,
                    "lexical": failure,
                }
                continue

            if not documents:
                skipped = ProjectionOutcome(
                    state=ProjectionState.SKIPPED,
                )
                outcomes[evidence.evidence_id] = {
                    "dense": skipped,
                    "lexical": skipped,
                }
                continue

            eligible.append(evidence)
            expected_documents[evidence.evidence_id] = len(documents)

        if eligible:
            dense_result = None
            dense_error = None

            try:
                dense_result = await self.dense_indexer.index_evidence(
                    evidence_records=eligible,
                    thread_id=thread_id,
                    workspace_root=workspace_root,
                )
                expected_total = sum(expected_documents.values())
                if dense_result.document_count != expected_total:
                    raise RuntimeError(
                        "Dense indexer document count does not match "
                        "the deterministic projection."
                    )
            except Exception as exc:
                dense_error = self._error(exc)

            # This attempt is deliberately independent of dense indexing.
            lexical_result = None
            lexical_error = None

            try:
                lexical_result = await self.lexical_indexer.index_evidence(
                    evidence_records=eligible,
                    thread_id=thread_id,
                    workspace_root=workspace_root,
                )
                expected_total = sum(expected_documents.values())
                if lexical_result.document_count != expected_total:
                    raise RuntimeError(
                        "Lexical indexer document count does not match "
                        "the deterministic projection."
                    )
            except Exception as exc:
                lexical_error = self._error(exc)

            for evidence in eligible:
                evidence_id = evidence.evidence_id
                document_count = expected_documents[evidence_id]

                outcomes[evidence_id] = {
                    "dense": ProjectionOutcome(
                        state=(
                            ProjectionState.FAILED
                            if dense_error
                            else ProjectionState.INDEXED
                        ),
                        document_count=(
                            0 if dense_error else document_count
                        ),
                        error=dense_error,
                    ),
                    "lexical": ProjectionOutcome(
                        state=(
                            ProjectionState.FAILED
                            if lexical_error
                            else ProjectionState.INDEXED
                        ),
                        document_count=(
                            0 if lexical_error else document_count
                        ),
                        error=lexical_error,
                    ),
                }

        return EvidenceIndexingReport(
            outcomes=tuple(
                EvidenceProjectionOutcome(
                    evidence_id=evidence_id,
                    dense=result["dense"],
                    lexical=result["lexical"],
                )
                for evidence_id, result in outcomes.items()
            )
        )

    @staticmethod
    def _error(exc: Exception) -> str:
        return f"{type(exc).__name__}: {exc}"[:2_000]
