from __future__ import annotations

import math
from pathlib import Path
from typing import Callable

from agents.terminal.evidence.models import EvidenceRecord, EvidenceRetrievalQuery
from agents.terminal.evidence.store import EvidenceStore
from agents.terminal.retrieval.dense_retriever.dense_lancedb import get_workspace_dense_index

from ..contracts import DenseIndex, EmbeddingProvider
from ..models import (
    DenseSearchHit,
    EvidenceRetrievalResult,
    RetrievedEvidence,
)


class DenseSemanticRetrieverError(RuntimeError):
    """Raised when dense semantic retrieval cannot be completed."""


class EvidenceIndexConsistencyError(DenseSemanticRetrieverError):
    """Raised when a dense-index hit cannot be reconciled with EvidenceStore."""


DenseIndexFactory = Callable[..., DenseIndex]


class DenseSemanticRetriever:
    """
    Retrieves semantically relevant, authoritative EvidenceRecords.

    DenseIndex supplies ranked document hits. EvidenceStore remains
    authoritative and is used to resolve each hit into an EvidenceRecord.
    """

    def __init__(
        self,
        *,
        embedding_provider: EmbeddingProvider,
        evidence_store: EvidenceStore,
        workspace_root: str | Path,
        vector_dimension: int | None = None,
        dense_index_factory: DenseIndexFactory | None = None,
    ) -> None:
        if workspace_root is None or not str(workspace_root).strip():
            raise ValueError("workspace_root cannot be empty.")

        provider_dimension = getattr(
            embedding_provider,
            "dimension",
            None,
        )

        resolved_dimension = (
            vector_dimension
            if vector_dimension is not None
            else provider_dimension
        )

        if (
            isinstance(resolved_dimension, bool)
            or not isinstance(resolved_dimension, int)
            or resolved_dimension < 1
        ):
            raise ValueError(
                "A valid vector_dimension is required, either explicitly "
                "or through embedding_provider.dimension."
            )

        if (
            provider_dimension is not None
            and provider_dimension != resolved_dimension
        ):
            raise ValueError(
                "Embedding provider dimension does not match "
                "DenseSemanticRetriever vector_dimension."
            )

        self.embedding_provider = embedding_provider
        self.evidence_store = evidence_store
        self.workspace_root = workspace_root
        self.vector_dimension = resolved_dimension
        self.dense_index_factory = (
            dense_index_factory or get_workspace_dense_index
        )

    async def retrieve(
        self,
        *,
        thread_id: str,
        query: EvidenceRetrievalQuery,
    ) -> EvidenceRetrievalResult:
        self._validate_query(
            thread_id=thread_id,
            query=query,
        )

        vectors = await self.embedding_provider.embed_queries(
            [query.query]
        )

        query_vector = self._validate_query_vector(vectors)

        dense_index = self.dense_index_factory(
            self.workspace_root,
            vector_dimension=self.vector_dimension,
        )

        hits = await dense_index.search(
            thread_id=thread_id,
            query_vector=query_vector,
            limit=query.limit,
            resource_refs=query.resource_refs,
            tool_name=query.tool_name,
        )

        if not hits:
            return EvidenceRetrievalResult(
                query=query,
                results=[],
                total_candidates=0,
            )

        resolved_records: dict[str, EvidenceRecord] = {}
        results: list[RetrievedEvidence] = []

        for hit in hits:
            if not isinstance(hit, DenseSearchHit):
                raise DenseSemanticRetrieverError(
                    "DenseIndex returned an invalid search-hit type."
                )

            evidence = resolved_records.get(hit.evidence_id)

            if evidence is None:
                evidence = await self.evidence_store.get(
                    thread_id,
                    hit.evidence_id,
                )

                if evidence is None:
                    raise EvidenceIndexConsistencyError(
                        "Dense index returned evidence_id "
                        f"{hit.evidence_id!r}, but no authoritative "
                        "EvidenceRecord exists for that thread."
                    )

                if evidence.evidence_id != hit.evidence_id:
                    raise EvidenceIndexConsistencyError(
                        "EvidenceStore returned an EvidenceRecord whose "
                        "evidence_id does not match the dense-index hit."
                    )

                self._validate_authoritative_filters(
                    evidence=evidence,
                    query=query,
                    hit=hit,
                )

                resolved_records[hit.evidence_id] = evidence

            results.append(
                RetrievedEvidence(
                    evidence=evidence,
                    score=hit.score,
                    rank=hit.rank,
                    source="dense",
                )
            )

        return EvidenceRetrievalResult(
            query=query,
            results=results,
            total_candidates=len(hits),
        )

    @staticmethod
    def _validate_query(
        *,
        thread_id: str,
        query: EvidenceRetrievalQuery,
    ) -> None:
        if not isinstance(thread_id, str) or not thread_id.strip():
            raise ValueError("thread_id cannot be empty.")

        if not isinstance(query, EvidenceRetrievalQuery):
            raise TypeError("query must be an EvidenceRetrievalQuery.")

        if not query.query.strip():
            raise ValueError("query cannot be empty.")

        for index, ref in enumerate(query.resource_refs):
            if not isinstance(ref, str) or not ref.strip():
                raise ValueError(
                    f"resource_refs[{index}] cannot be empty."
                )

        if query.tool_name is not None and not query.tool_name.strip():
            raise ValueError("tool_name cannot be empty.")

    def _validate_query_vector(
        self,
        vectors: list[list[float]],
    ) -> list[float]:
        if not isinstance(vectors, list) or len(vectors) != 1:
            raise DenseSemanticRetrieverError(
                "Query embedding must return exactly one vector."
            )

        vector = vectors[0]

        if not isinstance(vector, list):
            raise DenseSemanticRetrieverError(
                "Query embedding must be a list of numeric values."
            )

        if len(vector) != self.vector_dimension:
            raise DenseSemanticRetrieverError(
                "Query embedding dimension mismatch: "
                f"expected {self.vector_dimension}, received {len(vector)}."
            )

        for index, value in enumerate(vector):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
            ):
                raise DenseSemanticRetrieverError(
                    f"Query vector value at index {index} is not numeric."
                )

            if not math.isfinite(float(value)):
                raise DenseSemanticRetrieverError(
                    f"Query vector value at index {index} is not finite."
                )

        return [float(value) for value in vector]

    @staticmethod
    def _validate_authoritative_filters(
        *,
        evidence: EvidenceRecord,
        query: EvidenceRetrievalQuery,
        hit: DenseSearchHit,
    ) -> None:
        if not all(
            ref in evidence.resource_refs
            for ref in query.resource_refs
        ):
            raise EvidenceIndexConsistencyError(
                "Dense index returned evidence that does not satisfy "
                f"the requested resource_refs: {hit.evidence_id!r}."
            )

        if (
            query.tool_name is not None
            and evidence.provenance.tool_name != query.tool_name
        ):
            raise EvidenceIndexConsistencyError(
                "Dense index returned evidence that does not satisfy "
                f"the requested tool_name: {hit.evidence_id!r}."
            )