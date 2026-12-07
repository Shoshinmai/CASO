
from __future__ import annotations

import asyncio
import hashlib
import math
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_data_dir

from agents.terminal.retrieval.models import (
    LexicalSearchHit,
    SearchDocument,
)
from agents.terminal.retrieval.lexical_retriever.lexical_text import (
    build_fts5_query,
    normalize_lexical_text,
)


class LexicalIndexError(RuntimeError):
    """Raised when the persistent lexical-index boundary fails."""


@dataclass(frozen=True)
class SQLiteLexicalIndexConfig:
    """Configuration for the workspace-scoped SQLite FTS5 index."""

    db_path: str | Path


def resolve_workspace_lexical_db_path(
    workspace_root: str | Path | None,
) -> Path:
    """Resolve a deterministic lexical-index database path for a workspace."""

    if workspace_root is None or not str(workspace_root).strip():
        raise ValueError("A workspace root is required for lexical indexing.")

    raw_workspace = str(workspace_root).strip()

    if raw_workspace == "workspace:unavailable":
        raise ValueError(
            "Cannot create a lexical index without an available workspace."
        )

    try:
        workspace = Path(raw_workspace).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError(
            f"Cannot resolve workspace root: {workspace_root!r}"
        ) from exc

    if not workspace.is_dir():
        raise ValueError(f"Workspace is not a directory: {workspace}")

    identity = os.path.normcase(str(workspace))
    workspace_key = hashlib.sha256(
        identity.encode("utf-8")
    ).hexdigest()

    data_root = Path(user_data_dir("CASO", "Shoshinmai"))

    return (
        data_root
        / "terminal-agent"
        / "workspaces"
        / workspace_key
        / "lexical.sqlite3"
    )


class SQLiteFTS5LexicalIndex:
    """
    Persistent workspace-scoped implementation of LexicalIndex.

    The index stores derived SearchDocument representations only.
    EvidenceRecord remains authoritative in SQLiteEvidenceStore.

    This class does not:
    - access EvidenceStore;
    - resolve EvidenceRecords;
    - generate SearchDocuments;
    - perform reciprocal-rank fusion;
    - perform runtime retrieval orchestration.
    """

    def __init__(
        self,
        config: SQLiteLexicalIndexConfig,
    ) -> None:
        self.config = config
        self.path = Path(config.db_path).expanduser()

        if not str(config.db_path).strip():
            raise ValueError("db_path cannot be empty.")

    async def upsert(
        self,
        *,
        documents: list[SearchDocument],
    ) -> None:
        self._validate_upsert_inputs(documents)

        if not documents:
            return

        try:
            await asyncio.to_thread(
                self._upsert_sync,
                documents,
            )
        except LexicalIndexError:
            raise
        except sqlite3.Error as exc:
            raise LexicalIndexError(
                "Failed to upsert documents into the SQLite lexical index."
            ) from exc

    async def search(
        self,
        *,
        thread_id: str,
        query: str,
        limit: int,
        resource_refs: list[str] | None = None,
        tool_name: str | None = None,
    ) -> list[LexicalSearchHit]:
        self._validate_search_inputs(
            thread_id=thread_id,
            query=query,
            limit=limit,
            resource_refs=resource_refs,
            tool_name=tool_name,
        )

        encoded_query = build_fts5_query(query)

        if not encoded_query:
            return []

        try:
            return await asyncio.to_thread(
                self._search_sync,
                thread_id,
                encoded_query,
                limit,
                resource_refs or [],
                tool_name,
            )
        except LexicalIndexError:
            raise
        except sqlite3.Error as exc:
            raise LexicalIndexError(
                "Failed to search the SQLite lexical index."
            ) from exc

    # ------------------------------------------------------------------
    # SQLite operations
    # ------------------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)

        connection = sqlite3.connect(
            str(self.path),
            timeout=30,
        )

        try:
            connection.execute("PRAGMA busy_timeout = 30000")
            connection.execute("PRAGMA journal_mode = WAL")

            connection.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS lexical_documents
                USING fts5(
                    normalized_text,
                    document_id UNINDEXED,
                    evidence_id UNINDEXED,
                    thread_id UNINDEXED,
                    tool_name UNINDEXED,
                    tokenize = 'unicode61'
                )
                """
            )

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS lexical_document_resources (
                    document_id TEXT NOT NULL,
                    resource_ref TEXT NOT NULL,
                    PRIMARY KEY (document_id, resource_ref)
                )
                """
            )

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                idx_lexical_resources_document
                ON lexical_document_resources (document_id)
                """
            )

            return connection

        except sqlite3.Error as exc:
            connection.close()

            message = str(exc).lower()

            if "fts5" in message:
                raise LexicalIndexError(
                    "SQLite FTS5 is unavailable or the lexical "
                    "index schema could not be initialized."
                ) from exc

            raise

    def _upsert_sync(
        self,
        documents: list[SearchDocument],
    ) -> None:
        connection = self._connect()

        try:
            with connection:
                for document in documents:
                    normalized_text = normalize_lexical_text(
                        document.text
                    )

                    # Remove an existing derived representation first.
                    # This also supports updates to previously indexed docs.
                    connection.execute(
                        """
                        DELETE FROM lexical_documents
                        WHERE document_id = ?
                        """,
                        (document.document_id,),
                    )

                    connection.execute(
                        """
                        DELETE FROM lexical_document_resources
                        WHERE document_id = ?
                        """,
                        (document.document_id,),
                    )

                    connection.execute(
                        """
                        INSERT INTO lexical_documents (
                            normalized_text,
                            document_id,
                            evidence_id,
                            thread_id,
                            tool_name
                        )
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            normalized_text,
                            document.document_id,
                            document.evidence_id,
                            document.thread_id,
                            document.tool_name,
                        ),
                    )

                    resource_rows = [
                        (document.document_id, resource_ref)
                        for resource_ref in sorted(
                            set(document.resource_refs)
                        )
                    ]

                    if resource_rows:
                        connection.executemany(
                            """
                            INSERT INTO lexical_document_resources (
                                document_id,
                                resource_ref
                            )
                            VALUES (?, ?)
                            """,
                            resource_rows,
                        )

        finally:
            connection.close()

    def _search_sync(
        self,
        thread_id: str,
        encoded_query: str,
        limit: int,
        resource_refs: list[str],
        tool_name: str | None,
    ) -> list[LexicalSearchHit]:
        connection = self._connect()

        try:
            conditions = [
                "lexical_documents MATCH ?",
                "thread_id = ?",
            ]

            parameters: list[object] = [
                encoded_query,
                thread_id,
            ]

            if tool_name is not None:
                conditions.append("tool_name = ?")
                parameters.append(tool_name)

            unique_refs = sorted(set(resource_refs))

            if unique_refs:
                placeholders = ", ".join(
                    "?" for _ in unique_refs
                )

                conditions.append(
                    """
                    (
                        SELECT COUNT(DISTINCT resource_ref)
                        FROM lexical_document_resources AS resources
                        WHERE resources.document_id =
                            lexical_documents.document_id
                        AND resources.resource_ref IN (
                            """
                    + placeholders
                    + """
                        )
                    ) = ?
                    """
                )

                parameters.extend(unique_refs)
                parameters.append(len(unique_refs))

            parameters.append(limit)

            rows = connection.execute(
                """
                SELECT
                    document_id,
                    evidence_id,
                    bm25(lexical_documents) AS raw_score
                FROM lexical_documents
                WHERE
                """
                + " AND ".join(conditions)
                + """
                ORDER BY raw_score ASC, rowid ASC
                LIMIT ?
                """,
                parameters,
            ).fetchall()

            hits: list[LexicalSearchHit] = []

            for rank, (document_id, evidence_id, raw_score) in enumerate(
                rows,
                start=1,
            ):
                if not isinstance(document_id, str) or not document_id:
                    raise LexicalIndexError(
                        "SQLite FTS5 returned an invalid document_id."
                    )

                if not isinstance(evidence_id, str) or not evidence_id:
                    raise LexicalIndexError(
                        "SQLite FTS5 returned an invalid evidence_id."
                    )

                if (
                    not isinstance(raw_score, (int, float))
                    or not math.isfinite(float(raw_score))
                ):
                    raise LexicalIndexError(
                        "SQLite FTS5 returned an invalid BM25 score."
                    )

                # FTS5 BM25 is lower-is-better.
                # The public retrieval contract is higher-is-better.
                public_score = -float(raw_score)

                hits.append(
                    LexicalSearchHit(
                        document_id=document_id,
                        evidence_id=evidence_id,
                        score=public_score,
                        rank=rank,
                    )
                )

            return hits

        finally:
            connection.close()

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_upsert_inputs(
        documents: list[SearchDocument],
    ) -> None:
        if not isinstance(documents, list):
            raise TypeError("documents must be a list.")

        document_ids: list[str] = []

        for index, document in enumerate(documents):
            if not isinstance(document, SearchDocument):
                raise TypeError(
                    f"documents[{index}] must be a SearchDocument."
                )

            document_ids.append(document.document_id)

        if len(document_ids) != len(set(document_ids)):
            raise ValueError(
                "documents must not contain duplicate document_id values."
            )

    @staticmethod
    def _validate_search_inputs(
        *,
        thread_id: str,
        query: str,
        limit: int,
        resource_refs: list[str] | None,
        tool_name: str | None,
    ) -> None:
        if not isinstance(thread_id, str) or not thread_id.strip():
            raise ValueError("thread_id cannot be empty.")

        if not isinstance(query, str):
            raise TypeError("query must be a string.")

        if not isinstance(limit, int) or isinstance(limit, bool):
            raise TypeError("limit must be an integer.")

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


def get_workspace_lexical_index(
    workspace_root: str | Path | None,
) -> SQLiteFTS5LexicalIndex:
    """Construct the standard workspace-scoped SQLite FTS5 index."""

    return SQLiteFTS5LexicalIndex(
        SQLiteLexicalIndexConfig(
            db_path=resolve_workspace_lexical_db_path(workspace_root)
        )
    )
