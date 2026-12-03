import asyncio
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import lancedb

from agents.terminal.retrieval.models import DenseSearchHit, SearchDocument


class DenseIndexError(RuntimeError):
    """Raised when the dense-index boundary cannot be satisfied."""


@dataclass(frozen=True)
class LanceDBConfig:
    """
    Configuration for the persistent local LanceDB dense index.

    `db_path` is expected to point to the repository/workspace-scoped
    retrieval database.
    """

    db_path: str | Path

    table_name: str = "terminal_agent_evidence"

    vector_dimension: int = 1024


class LanceDBDenseIndex:
    """
    Persistent local LanceDB implementation of DenseIndex.

    This class owns only the derived dense-search representation.

    It does not:
    - access EvidenceStore,
    - construct RetrievedEvidence,
    - generate embeddings,
    - perform lexical retrieval,
    - perform reranking.
    """

    def __init__(
        self,
        config: LanceDBConfig,
    ) -> None:
        self.config = config

        self._validate_config()

        self._db_path = Path(
            config.db_path,
        )

        self._db_path.mkdir(
            parents=True,
            exist_ok=True,
        )

        self._db = lancedb.connect(
            str(self._db_path),
        )

        self._table = None

    # ------------------------------------------------------------------
    # DenseIndex public API
    # ------------------------------------------------------------------

    async def upsert(
        self,
        *,
        documents: list[SearchDocument],
        vectors: list[list[float]],
    ) -> None:
        self._validate_upsert_inputs(
            documents=documents,
            vectors=vectors,
        )

        if not documents:
            return

        await asyncio.to_thread(
            self._upsert_sync,
            documents,
            vectors,
        )

    async def search(
        self,
        *,
        thread_id: str,
        query_vector: list[float],
        limit: int,
    ) -> list[DenseSearchHit]:
        self._validate_search_inputs(
            thread_id=thread_id,
            query_vector=query_vector,
            limit=limit,
        )

        return await asyncio.to_thread(
            self._search_sync,
            thread_id,
            query_vector,
            limit,
        )

    # ------------------------------------------------------------------
    # Synchronous LanceDB operations
    # ------------------------------------------------------------------

    def _upsert_sync(
        self,
        documents: list[SearchDocument],
        vectors: list[list[float]],
    ) -> None:
        table = self._ensure_table(
            documents=documents,
            vectors=vectors,
        )

        rows = [
            self._build_row(
                document=document,
                vector=vector,
            )
            for document, vector in zip(
                documents,
                vectors,
                strict=True,
            )
        ]

        try:
            (
                table.merge_insert(
                    "document_id",
                )
                .when_matched_update_all()
                .when_not_matched_insert_all()
                .execute(rows)
            )
        except Exception as exc:
            raise DenseIndexError(
                "Failed to upsert documents into "
                f"LanceDB table '{self.config.table_name}'.",
            ) from exc

    def _search_sync(
        self,
        thread_id: str,
        query_vector: list[float],
        limit: int,
    ) -> list[DenseSearchHit]:
        table = self._get_table()

        if table is None:
            return []

        thread_literal = (
            self._sql_string_literal(
                thread_id,
            )
        )

        try:
            rows = (
                table.search(
                    query_vector,
                    vector_column_name="vector",
                )
                .metric("cosine")
                .where(
                    f"thread_id = {thread_literal}",
                    prefilter=True,
                )
                .limit(limit)
                .to_arrow()
                .to_pylist()
            )
        except Exception as exc:
            raise DenseIndexError(
                "Failed to search LanceDB table "
                f"'{self.config.table_name}'.",
            ) from exc

        hits: list[DenseSearchHit] = []

        for rank, row in enumerate(
            rows,
            start=1,
        ):
            document_id = row.get(
                "document_id",
            )

            distance = row.get(
                "_distance",
            )

            if not isinstance(
                document_id,
                str,
            ):
                raise DenseIndexError(
                    "LanceDB returned a search result "
                    "without a valid document_id.",
                )

            if not isinstance(
                distance,
                (int, float),
            ) or not math.isfinite(
                float(distance),
            ):
                raise DenseIndexError(
                    "LanceDB returned an invalid "
                    "vector distance.",
                )

            # LanceDB reports cosine distance:
            #
            #     distance = 1 - cosine_similarity
            #
            # DenseSearchHit exposes a higher-is-better score.
            score = 1.0 - float(
                distance,
            )

            hits.append(
                DenseSearchHit(
                    document_id=document_id,
                    score=score,
                    rank=rank,
                ),
            )

        return hits

    # ------------------------------------------------------------------
    # Table lifecycle
    # ------------------------------------------------------------------

    def _ensure_table(
        self,
        *,
        documents: list[SearchDocument],
        vectors: list[list[float]],
    ) -> Any:
        if self._table is not None:
            return self._table

        existing_names = list(
            self._db.list_tables().tables,
        )

        if self.config.table_name in existing_names:
            try:
                self._table = self._db.open_table(
                    self.config.table_name,
                )
            except Exception as exc:
                raise DenseIndexError(
                    "LanceDB table exists but could not "
                    f"be opened: '{self.config.table_name}'.",
                ) from exc

            return self._table

        first_row = self._build_row(
            document=documents[0],
            vector=vectors[0],
        )

        try:
            self._table = self._db.create_table(
                self.config.table_name,
                data=[first_row],
            )
        except Exception as exc:
            raise DenseIndexError(
                "Failed to create LanceDB table "
                f"'{self.config.table_name}'.",
            ) from exc

        return self._table

    def _get_table(self) -> Any | None:
        if self._table is not None:
            return self._table

        existing_names = list(
            self._db.list_tables().tables,
        )

        if self.config.table_name not in existing_names:
            return None

        try:
            self._table = self._db.open_table(
                self.config.table_name,
            )
        except Exception as exc:
            raise DenseIndexError(
                "Failed to open LanceDB table "
                f"'{self.config.table_name}'.",
            ) from exc

        return self._table

    # ------------------------------------------------------------------
    # Row representation
    # ------------------------------------------------------------------

    @staticmethod
    def _build_row(
        *,
        document: SearchDocument,
        vector: list[float],
    ) -> dict[str, Any]:
        return {
            "document_id": document.document_id,
            "evidence_id": document.evidence_id,
            "chunk_id": document.chunk_id,
            "thread_id": document.thread_id,
            "text": document.text,
            "resource_refs": list(
                document.resource_refs,
            ),
            "tool_name": document.tool_name,
            "vector": list(vector),
                        "metadata_json": json.dumps(
                document.metadata,
                ensure_ascii=False,
                sort_keys=True,
                default=str,
            ),
        }

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def _validate_upsert_inputs(
        self,
        *,
        documents: list[SearchDocument],
        vectors: list[list[float]],
    ) -> None:
        if len(documents) != len(vectors):
            raise ValueError(
                "documents and vectors must have "
                "the same length.",
            )

        for index, vector in enumerate(
            vectors,
        ):
            self._validate_vector(
                vector,
                name=f"vectors[{index}]",
            )

        document_ids = [
            document.document_id
            for document in documents
        ]

        if len(document_ids) != len(
            set(document_ids),
        ):
            raise ValueError(
                "documents must not contain duplicate "
                "document_id values in one upsert.",
            )

    def _validate_search_inputs(
        self,
        *,
        thread_id: str,
        query_vector: list[float],
        limit: int,
    ) -> None:
        if not thread_id.strip():
            raise ValueError(
                "thread_id cannot be empty.",
            )

        self._validate_vector(
            query_vector,
            name="query_vector",
        )

        if limit < 1:
            raise ValueError(
                "limit must be at least 1.",
            )

    def _validate_vector(
        self,
        vector: list[float],
        *,
        name: str,
    ) -> None:
        if not isinstance(
            vector,
            list,
        ):
            raise TypeError(
                f"{name} must be a list of floats.",
            )

        if len(vector) != (
            self.config.vector_dimension
        ):
            raise ValueError(
                f"{name} must contain "
                f"{self.config.vector_dimension} values; "
                f"received {len(vector)}.",
            )

        for index, value in enumerate(
            vector,
        ):
            if not isinstance(
                value,
                (int, float),
            ):
                raise TypeError(
                    f"{name}[{index}] must be numeric.",
                )

            if not math.isfinite(
                float(value),
            ):
                raise ValueError(
                    f"{name}[{index}] must be finite.",
                )

    def _validate_config(self) -> None:
        if not str(
            self.config.db_path,
        ).strip():
            raise ValueError(
                "db_path cannot be empty.",
            )

        if not self.config.table_name.strip():
            raise ValueError(
                "table_name cannot be empty.",
            )

        if self.config.vector_dimension < 1:
            raise ValueError(
                "vector_dimension must be at least 1.",
            )

    # ------------------------------------------------------------------
    # SQL helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _sql_string_literal(
        value: str,
    ) -> str:
        """
        Safely encode an application-controlled string
        as a SQL string literal.
        """

        return (
            "'"
            + value.replace(
                "'",
                "''",
            )
            + "'"
        )