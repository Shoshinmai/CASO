from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from agents.terminal.evidence.models import EvidenceRecord

from ..contracts import LexicalIndex, SearchDocumentBuilder
from .lexical_sqlite import get_workspace_lexical_index
from ..models import SearchDocument


class LexicalIndexerError(RuntimeError):
    """Raised when the Evidence-to-lexical-index write path fails."""


@dataclass(frozen=True)
class LexicalIndexingResult:
    """Summary of one successful LexicalIndexer operation."""

    evidence_count: int
    document_count: int


LexicalIndexFactory = Callable[..., LexicalIndex]


class LexicalIndexer:
    """
    Orchestrates the deterministic Evidence-to-lexical-index write path.

    EvidenceRecord remains authoritative. SearchDocuments are derived
    representations and are written only to LexicalIndex.

    This class does not:
    - query or mutate EvidenceStore;
    - generate embeddings;
    - perform retrieval;
    - decide when indexing should run.
    """

    def __init__(
        self,
        *,
        document_builder: SearchDocumentBuilder,
        lexical_index_factory: LexicalIndexFactory | None = None,
    ) -> None:
        self.document_builder = document_builder
        self.lexical_index_factory = (
            lexical_index_factory or get_workspace_lexical_index
        )

    async def index_evidence(
        self,
        *,
        evidence_records: list[EvidenceRecord],
        thread_id: str,
        workspace_root: str | Path,
    ) -> LexicalIndexingResult:
        """
        Project the supplied authoritative Evidence and upsert its
        SearchDocuments into the workspace-scoped lexical index.

        The caller supplies EvidenceRecords; this method deliberately
        does not query EvidenceStore or decide when indexing should run.
        """

        self._validate_scope(
            thread_id=thread_id,
            workspace_root=workspace_root,
        )

        if not isinstance(evidence_records, list):
            raise TypeError(
                "evidence_records must be a list."
            )  # pyright: ignore[reportUnreachable]

        if not evidence_records:
            return LexicalIndexingResult(
                evidence_count=0,
                document_count=0,
            )

        for index, evidence in enumerate(evidence_records):
            if not isinstance(evidence, EvidenceRecord):
                raise TypeError(f"evidence_records[{index}] must be an EvidenceRecord.")

        documents: list[SearchDocument] = []

        for evidence in evidence_records:
            projected_documents = self.document_builder.build(
                thread_id=thread_id,
                evidence=evidence,
            )

            if not isinstance(projected_documents, list):
                raise LexicalIndexerError(
                    "SearchDocumentBuilder.build() must return a list."
                )

            if not projected_documents:
                raise LexicalIndexerError(
                    "Document builder produced no SearchDocuments "
                    f"for evidence_id '{evidence.evidence_id}'."
                )

            for document in projected_documents:
                if not isinstance(document, SearchDocument):
                    raise LexicalIndexerError(
                        "SearchDocumentBuilder returned an invalid " "document type."
                    )

                if document.evidence_id != evidence.evidence_id:
                    raise LexicalIndexerError(
                        "SearchDocument evidence_id does not match "
                        "the EvidenceRecord being projected."
                    )

                if document.thread_id != thread_id:
                    raise LexicalIndexerError(
                        "SearchDocument thread_id does not match "
                        "the requested indexing thread."
                    )

                documents.append(document)

        self._validate_document_ids(documents)

        if not documents:
            return LexicalIndexingResult(
                evidence_count=len(evidence_records),
                document_count=0,
            )

        lexical_index = self.lexical_index_factory(workspace_root)

        await lexical_index.upsert(
            documents=documents,
        )

        return LexicalIndexingResult(
            evidence_count=len(evidence_records),
            document_count=len(documents),
        )

    @staticmethod
    def _validate_scope(
        *,
        thread_id: str,
        workspace_root: str | Path,
    ) -> None:
        if not isinstance(thread_id, str) or not thread_id.strip():
            raise ValueError("thread_id cannot be empty.")

        if workspace_root is None or not str(workspace_root).strip():
            raise ValueError("workspace_root cannot be empty.")

    @staticmethod
    def _validate_document_ids(
        documents: list[SearchDocument],
    ) -> None:
        document_ids = [document.document_id for document in documents]

        if len(document_ids) != len(set(document_ids)):
            raise LexicalIndexerError(
                "SearchDocument batch contains duplicate document_id values."
            )

    async def index_documents(
        self,
        *,
        documents: list[SearchDocument],
        evidence_count: int,
        thread_id: str,
        workspace_root: str | Path,
    ) -> LexicalIndexingResult:

        self._validate_scope(
            thread_id=thread_id,
            workspace_root=workspace_root,
        )

        if not isinstance(documents, list):
            raise TypeError("documents must be a list.")

        if evidence_count < 0:
            raise ValueError("evidence_count cannot be negative.")

        if not documents:
            return LexicalIndexingResult(
                evidence_count=evidence_count,
                document_count=0,
            )

        for index, document in enumerate(documents):
            if not isinstance(document, SearchDocument):
                raise TypeError(f"documents[{index}] must be a SearchDocument.")

            if document.thread_id != thread_id:
                raise LexicalIndexerError(
                    "SearchDocument thread_id does not match "
                    "the requested indexing thread."
                )

        self._validate_document_ids(documents)

        lexical_index = self.lexical_index_factory(workspace_root)

        await lexical_index.upsert(
            documents=documents,
        )

        return LexicalIndexingResult(
            evidence_count=evidence_count,
            document_count=len(documents),
        )
