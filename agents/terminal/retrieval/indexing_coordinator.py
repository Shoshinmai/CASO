from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from agents.terminal.evidence.models import EvidenceRecord
from agents.terminal.retrieval.contracts import SearchDocumentBuilder
from agents.terminal.retrieval.models import SearchDocument
from agents.terminal.retrieval.dense_retriever.dense_indexer import DenseIndexer
from agents.terminal.retrieval.lexical_retriever.lexical_indexer import (
    LexicalIndexer,
)


class ProjectionState(StrEnum):
    INDEXED = "indexed"
    SKIPPED = "skipped"
    FAILED = "failed"


class IndexingStatusStore(Protocol):
    async def update_indexing_status(
        self,
        thread_id: str,
        evidence_id: str,
        *,
        dense_status: str | None = None,
        dense_error: str | None = None,
        lexical_status: str | None = None,
        lexical_error: str | None = None,
    ) -> None: ...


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
    status_persistence_errors: tuple[str, ...] = ()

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
        status_store: IndexingStatusStore | None = None,
    ) -> None:
        self.document_builder = document_builder
        self.dense_indexer = dense_indexer
        self.lexical_indexer = lexical_indexer
        self.status_store = status_store

    async def index_evidence(
        self,
        *,
        evidence_records: list[EvidenceRecord],
        thread_id: str,
        workspace_root: str | Path,
    ) -> EvidenceIndexingReport:
        if not isinstance(evidence_records, list):
            raise TypeError("evidence_records must be a list.")

        if not isinstance(thread_id, str) or not thread_id.strip():
            raise ValueError("thread_id cannot be empty.")

        if workspace_root is None or not str(workspace_root).strip():
            raise ValueError("workspace_root cannot be empty.")

        evidence_ids: set[str] = set()
        documents_by_evidence: dict[str, list[SearchDocument]] = {}
        outcomes: dict[str, dict[str, ProjectionOutcome]] = {}

        for evidence in evidence_records:
            if not isinstance(evidence, EvidenceRecord):
                raise TypeError("Every item must be an EvidenceRecord.")

            if evidence.evidence_id in evidence_ids:
                raise ValueError(
                    f"Duplicate evidence_id in indexing batch: "
                    f"{evidence.evidence_id}"
                )

            evidence_ids.add(evidence.evidence_id)

            try:
                documents = self.document_builder.build(
                    thread_id=thread_id,
                    evidence=evidence,
                )

                if not isinstance(documents, list):
                    raise TypeError(
                        "SearchDocumentBuilder.build() must return a list."
                    )

                for document in documents:
                    if not isinstance(document, SearchDocument):
                        raise TypeError(
                            "SearchDocumentBuilder returned an invalid document."
                        )

                    if document.evidence_id != evidence.evidence_id:
                        raise ValueError(
                            "SearchDocument evidence_id does not match "
                            "the EvidenceRecord being projected."
                        )

                    if document.thread_id != thread_id:
                        raise ValueError(
                            "SearchDocument thread_id does not match "
                            "the requested indexing thread."
                        )

                if not documents:
                    skipped = ProjectionOutcome(
                        state=ProjectionState.SKIPPED,
                    )
                    outcomes[evidence.evidence_id] = {
                        "dense": skipped,
                        "lexical": skipped,
                    }
                    continue

                documents_by_evidence[evidence.evidence_id] = documents

            except Exception as exc:
                failed = ProjectionOutcome(
                    state=ProjectionState.FAILED,
                    error=self._error(exc),
                )
                outcomes[evidence.evidence_id] = {
                    "dense": failed,
                    "lexical": failed,
                }

        eligible_documents = [
            document
            for documents in documents_by_evidence.values()
            for document in documents
        ]

        eligible_evidence_count = len(documents_by_evidence)
        expected_document_count = len(eligible_documents)

        dense_error: str | None = None
        lexical_error: str | None = None

        if eligible_documents:
            try:
                result = await self.dense_indexer.index_documents(
                    documents=eligible_documents,
                    evidence_count=eligible_evidence_count,
                    thread_id = thread_id,
                    workspace_root=workspace_root,
                )

                if result.document_count != expected_document_count:
                    raise RuntimeError(
                        "Dense indexer document count does not match "
                        "the coordinator projection."
                    )

            except Exception as exc:
                dense_error = self._error(exc)

            # This attempt is independent of dense indexing.
            try:
                result = await self.lexical_indexer.index_documents(
                    documents=eligible_documents,
                    evidence_count=eligible_evidence_count,
                    thread_id=thread_id,
                    workspace_root=workspace_root,
                )

                if result.document_count != expected_document_count:
                    raise RuntimeError(
                        "Lexical indexer document count does not match "
                        "the coordinator projection."
                    )

            except Exception as exc:
                lexical_error = self._error(exc)

            for evidence_id, documents in documents_by_evidence.items():
                count = len(documents)

                outcomes[evidence_id] = {
                    "dense": self._outcome(dense_error, count),
                    "lexical": self._outcome(lexical_error, count),
                }

        report_outcomes = tuple(
            EvidenceProjectionOutcome(
                evidence_id=evidence_id,
                dense=projection["dense"],
                lexical=projection["lexical"],
            )
            for evidence_id, projection in outcomes.items()
        )

        status_errors = await self._persist_statuses(
            thread_id=thread_id,
            outcomes=report_outcomes,
        )

        return EvidenceIndexingReport(
            outcomes=report_outcomes,
            status_persistence_errors=tuple(status_errors),
        )

    async def _persist_statuses(
        self,
        *,
        thread_id: str,
        outcomes: tuple[EvidenceProjectionOutcome, ...],
    ) -> list[str]:
        if self.status_store is None:
            return []

        errors: list[str] = []

        for outcome in outcomes:
            try:
                await self.status_store.update_indexing_status(
                    thread_id,
                    outcome.evidence_id,
                    dense_status=outcome.dense.state.value,
                    dense_error=outcome.dense.error,
                    lexical_status=outcome.lexical.state.value,
                    lexical_error=outcome.lexical.error,
                )
            except Exception as exc:
                errors.append(
                    f"{outcome.evidence_id}: {self._error(exc)}"
                )

        return errors

    @staticmethod
    def _outcome(
        error: str | None,
        document_count: int,
    ) -> ProjectionOutcome:
        if error is not None:
            return ProjectionOutcome(
                state=ProjectionState.FAILED,
                error=error,
            )

        return ProjectionOutcome(
            state=ProjectionState.INDEXED,
            document_count=document_count,
        )

    @staticmethod
    def _error(exc: Exception) -> str:
        return f"{type(exc).__name__}: {exc}"[:2_000]