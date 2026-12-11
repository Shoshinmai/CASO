from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from agents.terminal.evidence.models import EvidenceRecord
from agents.terminal.retrieval.contracts import (
    DenseIndex,
    EmbeddingProvider,
    SearchDocumentBuilder,
)
from agents.terminal.retrieval.models import SearchDocument

from .dense_lancedb import get_workspace_dense_index


class DenseIndexerError(RuntimeError):
    """Raised when the Evidence-to-dense-index write path fails."""


@dataclass(frozen=True)
class DenseIndexingResult:
    """Summary of one successful DenseIndexer operation."""

    evidence_count: int
    document_count: int


DenseIndexFactory = Callable[..., DenseIndex]


class DenseIndexer:
    """
    Orchestrates the deterministic Evidence-to-dense-index write path.

    EvidenceRecord remains authoritative. SearchDocuments and vectors
    are derived representations and are written only to DenseIndex.

    This class does not retrieve, resolve, or mutate EvidenceRecords.
    """

    def __init__(
        self,
        *,
        document_builder: SearchDocumentBuilder,
        embedding_provider: EmbeddingProvider,
        vector_dimension: int = 1024,
        dense_index_factory: DenseIndexFactory | None = None,
    ) -> None:
        if vector_dimension < 1:
            raise ValueError("vector_dimension must be at least 1.")

        self.document_builder = document_builder
        self.embedding_provider = embedding_provider
        self.vector_dimension = vector_dimension
        self.dense_index_factory = dense_index_factory or get_workspace_dense_index

        provider_dimension = getattr(
            embedding_provider,
            "dimension",
            None,
        )

        if provider_dimension is not None and provider_dimension != vector_dimension:
            raise ValueError(
                "Embedding provider dimension does not match "
                "DenseIndexer vector_dimension."
            )

    async def index_evidence(
        self,
        *,
        evidence_records: list[EvidenceRecord],
        thread_id: str,
        workspace_root: str | Path,
    ) -> DenseIndexingResult:
        """
        Project, embed, and upsert the supplied authoritative Evidence.

        The caller supplies EvidenceRecords; this method deliberately
        does not query EvidenceStore or decide when indexing should run.
        """

        self._validate_scope(
            thread_id=thread_id,
            workspace_root=workspace_root,
        )

        if not isinstance(evidence_records, list):
            raise TypeError("evidence_records must be a list.")

        if not evidence_records:
            return DenseIndexingResult(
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
                raise DenseIndexerError(
                    "SearchDocumentBuilder.build() must return a list."
                )

            if not projected_documents:
                continue

            for document in projected_documents:
                if not isinstance(document, SearchDocument):
                    raise DenseIndexerError(
                        "SearchDocumentBuilder returned an invalid " "document type."
                    )

                if document.evidence_id != evidence.evidence_id:
                    raise DenseIndexerError(
                        "SearchDocument evidence_id does not match "
                        "the EvidenceRecord being projected."
                    )

                if document.thread_id != thread_id:
                    raise DenseIndexerError(
                        "SearchDocument thread_id does not match "
                        "the requested indexing thread."
                    )

                documents.append(document)

        self._validate_document_ids(documents)
        
        if not documents:
            return DenseIndexingResult(
                evidence_count=len(evidence_records),
                document_count=0,
            )

        texts = [document.text for document in documents]

        vectors = await self.embedding_provider.embed_documents(
            texts,
        )

        self._validate_vectors(
            vectors,
            expected_count=len(documents),
        )

        dense_index = self.dense_index_factory(
            workspace_root,
            vector_dimension=self.vector_dimension,
        )

        await dense_index.upsert(
            documents=documents,
            vectors=vectors,
        )

        return DenseIndexingResult(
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
            raise DenseIndexerError(
                "SearchDocument batch contains duplicate document_id values."
            )

    def _validate_vectors(
        self,
        vectors: list[list[float]],
        *,
        expected_count: int,
    ) -> None:
        if not isinstance(vectors, list):
            raise DenseIndexerError("EmbeddingProvider must return a list of vectors.")

        if len(vectors) != expected_count:
            raise DenseIndexerError(
                "Embedding count mismatch: "
                f"expected {expected_count}, received {len(vectors)}."
            )

        for vector_index, vector in enumerate(vectors):
            if not isinstance(vector, list):
                raise DenseIndexerError(f"vectors[{vector_index}] must be a list.")

            if len(vector) != self.vector_dimension:
                raise DenseIndexerError(
                    f"vectors[{vector_index}] must contain "
                    f"{self.vector_dimension} values; received {len(vector)}."
                )

            for value_index, value in enumerate(vector):
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise DenseIndexerError(
                        f"vectors[{vector_index}][{value_index}] " "must be numeric."
                    )

                if not math.isfinite(float(value)):
                    raise DenseIndexerError(
                        f"vectors[{vector_index}][{value_index}] " "must be finite."
                    )

    async def index_documents(
        self,
        *,
        documents: list[SearchDocument],
        evidence_count: int,
        thread_id: str,
        workspace_root: str | Path,
    ) -> DenseIndexingResult:

        self._validate_scope(
            thread_id=thread_id,
            workspace_root=workspace_root,
        )

        if not isinstance(documents, list):
            raise TypeError("documents must be a list.")

        if evidence_count < 0:
            raise ValueError("evidence_count cannot be negative.")

        if not documents:
            return DenseIndexingResult(
                evidence_count=evidence_count,
                document_count=0,
            )

        for index, document in enumerate(documents):
            if not isinstance(document, SearchDocument):
                raise TypeError(
                    f"documents[{index}] must be a SearchDocument."
                )

            if document.thread_id != thread_id:
                raise DenseIndexerError(
                    "SearchDocument thread_id does not match "
                    "the requested indexing thread."
                )

        self._validate_document_ids(documents)

        texts = [document.text for document in documents]

        vectors = await self.embedding_provider.embed_documents(texts)

        self._validate_vectors(
            vectors,
            expected_count=len(documents),
        )

        dense_index = self.dense_index_factory(
            workspace_root,
            vector_dimension=self.vector_dimension,
        )

        await dense_index.upsert(
            documents=documents,
            vectors=vectors,
        )

        return DenseIndexingResult(
            evidence_count=evidence_count,
            document_count=len(documents),
        )