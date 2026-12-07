import asyncio
import hashlib
import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import lancedb
from platformdirs import user_data_dir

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

def resolve_workspace_lancedb_db_path(
    workspace_root: str | Path | None,
) -> Path:
    """
    Resolve a deterministic LanceDB database directory for a workspace.

    The workspace root is canonicalized before hashing so different
    references to the same resolved directory share the same database.

    The LanceDB database is stored separately from the authoritative
    SQLite Evidence database.
    """
    if workspace_root is None or not str(workspace_root).strip():
        raise ValueError(
            "A workspace root is required for LanceDB storage."
        )

    raw_workspace = str(workspace_root).strip()

    if raw_workspace == "workspace:unavailable":
        raise ValueError(
            "Cannot create a LanceDB index without an available workspace."
        )

    try:
        workspace = Path(raw_workspace).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError(
            f"Cannot resolve workspace root: {workspace_root!r}"
        ) from exc

    if not workspace.is_dir():
        raise ValueError(
            f"Workspace is not a directory: {workspace}"
        )

    identity = os.path.normcase(str(workspace))

    workspace_key = hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()

    data_root = Path(
        user_data_dir("CASO", "Shoshinmai")
    )

    return (
        data_root
        / "terminal-agent"
        / "workspaces"
        / workspace_key
        / "lancedb"
    )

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
        resource_refs: list[str] | None = None,
        tool_name: str | None = None,
    ) -> list[DenseSearchHit]:
        self._validate_search_inputs(
            thread_id=thread_id,
            query_vector=query_vector,
            limit=limit,
            resource_refs=resource_refs,
            tool_name=tool_name,
        )

        return await asyncio.to_thread(
            self._search_sync,
            thread_id,
            query_vector,
            limit,
            resource_refs or [],
            tool_name,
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
        resource_refs: list[str],
        tool_name: str | None,
    ) -> list[DenseSearchHit]:
        table = self._get_table()

        if table is None:
            return []

        filters = [
            f"thread_id = {self._sql_string_literal(thread_id)}"
        ]

        if resource_refs:
            resource_literals = ", ".join(
                self._sql_string_literal(ref)
                for ref in resource_refs
            )
            filters.append(
                f"array_has_all(resource_refs, [{resource_literals}])"
            )

        if tool_name is not None:
            filters.append(
                f"tool_name = {self._sql_string_literal(tool_name)}"
            )

        filter_expression = " AND ".join(filters)

        try:
            rows = (
                table.search(
                    query_vector,
                    vector_column_name="vector",
                )
                .metric("cosine")
                .where(
                    filter_expression,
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

        for rank, row in enumerate(rows, start=1):
            document_id = row.get("document_id")
            evidence_id = row.get("evidence_id")
            distance = row.get("_distance")

            if not isinstance(document_id, str):
                raise DenseIndexError(
                    "LanceDB returned a search result "
                    "without a valid document_id."
                )

            if not isinstance(evidence_id, str):
                raise DenseIndexError(
                    "LanceDB returned a search result "
                    "without a valid evidence_id."
                )

            if (
                not isinstance(distance, (int, float))
                or not math.isfinite(float(distance))
            ):
                raise DenseIndexError(
                    "LanceDB returned an invalid vector distance."
                )

            hits.append(
                DenseSearchHit(
                    document_id=document_id,
                    evidence_id=evidence_id,
                    score=1.0 - float(distance),
                    rank=rank,
                )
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
        resource_refs: list[str] | None,
        tool_name: str | None,
    ) -> None:
        if not isinstance(thread_id, str) or not thread_id.strip():
            raise ValueError("thread_id cannot be empty.")

        self._validate_vector(
            query_vector,
            name="query_vector",
        )

        if limit < 1:
            raise ValueError("limit must be at least 1.")

        if resource_refs is not None:
            if not isinstance(resource_refs, list):
                raise TypeError("resource_refs must be a list.")

            for index, ref in enumerate(resource_refs):
                if not isinstance(ref, str) or not ref.strip():
                    raise ValueError(
                        f"resource_refs[{index}] cannot be empty."
                    )

        if tool_name is not None:
            if not isinstance(tool_name, str) or not tool_name.strip():
                raise ValueError("tool_name cannot be empty.")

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
        
def get_workspace_dense_index(
    workspace_root: str | Path | None,
    *,
    table_name: str = "terminal_agent_evidence",
    vector_dimension: int = 1024,
) -> LanceDBDenseIndex:
    """
    Construct the standard workspace-scoped LanceDB DenseIndex.

    Application code should use this factory instead of supplying
    arbitrary database paths directly.
    """
    db_path = resolve_workspace_lancedb_db_path(
        workspace_root
    )

    config = LanceDBConfig(
        db_path=db_path,
        table_name=table_name,
        vector_dimension=vector_dimension,
    )

    return LanceDBDenseIndex(config)