from __future__ import annotations

import asyncio
import hashlib
import os
import sqlite3
from pathlib import Path

from platformdirs import user_data_dir

from agents.terminal.evidence.models import EvidenceRecord

from agents.terminal.evidence.store import (
    BACKFILL_CHECKPOINT_STATES,
    MAX_EVIDENCE_PAGE_SIZE,
    EvidenceBackfillCheckpoint,
    EvidenceIndexingStatus,
    EvidencePageItem,
    EvidenceThreadHighWaterMark,
)

MAX_INDEXING_ERROR_CHARS = 2_000
STORE_SEQUENCE_METADATA_KEY = "next_store_sequence"

INDEXING_STATES = frozenset(
    {
        "pending",
        "indexed",
        "skipped",
        "failed",
    }
)

def resolve_workspace_evidence_db_path(
    workspace_root: str | Path | None,
) -> Path:
    """Resolve a deterministic Evidence database path for a workspace."""

    if workspace_root is None or not str(workspace_root).strip():
        raise ValueError("A workspace root is required for Evidence storage.")

    if str(workspace_root).strip() == "workspace:unavailable":
        raise ValueError("Cannot store Evidence without an available workspace.")

    try:
        workspace = Path(workspace_root).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"Cannot resolve workspace root: {workspace_root!r}") from exc

    if not workspace.is_dir():
        raise ValueError(f"Workspace is not a directory: {workspace}")

    identity = os.path.normcase(str(workspace))
    workspace_key = hashlib.sha256(identity.encode("utf-8")).hexdigest()

    data_root = Path(user_data_dir("CASO", "Shoshinmai"))

    return (
        data_root / "terminal-agent" / "workspaces" / workspace_key / "evidence.sqlite3"
    )


def get_workspace_evidence_store(
    workspace_root: str | Path | None,
) -> "SQLiteEvidenceStore":
    return SQLiteEvidenceStore(resolve_workspace_evidence_db_path(workspace_root))


class SQLiteEvidenceStore:
    """Persistent, workspace-scoped implementation of EvidenceStore."""

    def __init__(self, db_path: str | Path) -> None:
        self.path = Path(db_path).expanduser()
        
    def _ensure_store_sequence_schema(
        self,
        connection: sqlite3.Connection,
    ) -> None:
        """Migrate Evidence storage to use a persisted monotonic sequence."""

        columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(evidence_records)"
            ).fetchall()
        }

        metadata_table_exists = connection.execute(
            """
            SELECT 1
            FROM sqlite_master
            WHERE type = 'table'
              AND name = 'evidence_store_metadata'
            """
        ).fetchone() is not None

        sequence_index_exists = connection.execute(
            """
            SELECT 1
            FROM sqlite_master
            WHERE type = 'index'
              AND name = 'idx_evidence_records_store_sequence'
            """
        ).fetchone() is not None

        counter_exists = False

        if metadata_table_exists:
            counter_exists = connection.execute(
                """
                SELECT 1
                FROM evidence_store_metadata
                WHERE metadata_key = ?
                """,
                (STORE_SEQUENCE_METADATA_KEY,),
            ).fetchone() is not None

        if (
            "store_sequence" in columns
            and metadata_table_exists
            and sequence_index_exists
            and counter_exists
        ):
            return

        connection.execute("BEGIN IMMEDIATE")

        try:
            columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(evidence_records)"
                ).fetchall()
            }

            # Migrate existing databases without relying on implicit rowid.
            if "store_sequence" not in columns:
                connection.execute(
                    """
                    CREATE TABLE evidence_records_migrated (
                        thread_id TEXT NOT NULL,
                        evidence_id TEXT NOT NULL,
                        tool_name TEXT NOT NULL,
                        record_json TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        store_sequence INTEGER NOT NULL UNIQUE,
                        PRIMARY KEY (thread_id, evidence_id)
                    )
                    """
                )

                connection.execute(
                    """
                    INSERT INTO evidence_records_migrated (
                        thread_id,
                        evidence_id,
                        tool_name,
                        record_json,
                        created_at,
                        store_sequence
                    )
                    SELECT
                        thread_id,
                        evidence_id,
                        tool_name,
                        record_json,
                        created_at,
                        ROW_NUMBER() OVER (
                            ORDER BY
                                created_at ASC,
                                thread_id ASC,
                                evidence_id ASC
                        )
                    FROM evidence_records
                    """
                )

                connection.execute(
                    "DROP TABLE evidence_records"
                )

                connection.execute(
                    """
                    ALTER TABLE evidence_records_migrated
                    RENAME TO evidence_records
                    """
                )

            # Repair NULL sequence values if a partially migrated database
            # is encountered.
            null_count = connection.execute(
                """
                SELECT COUNT(*)
                FROM evidence_records
                WHERE store_sequence IS NULL
                """
            ).fetchone()[0]

            if null_count:
                max_sequence = connection.execute(
                    """
                    SELECT COALESCE(MAX(store_sequence), 0)
                    FROM evidence_records
                    """
                ).fetchone()[0]

                connection.execute(
                    """
                    WITH ranked AS (
                        SELECT
                            thread_id,
                            evidence_id,
                            ROW_NUMBER() OVER (
                                ORDER BY
                                    created_at ASC,
                                    thread_id ASC,
                                    evidence_id ASC
                            ) AS row_number
                        FROM evidence_records
                        WHERE store_sequence IS NULL
                    )
                    UPDATE evidence_records
                    SET store_sequence = (
                        SELECT ? + ranked.row_number
                        FROM ranked
                        WHERE ranked.thread_id = evidence_records.thread_id
                          AND ranked.evidence_id = evidence_records.evidence_id
                    )
                    WHERE store_sequence IS NULL
                    """,
                    (max_sequence,),
                )

            connection.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS
                idx_evidence_records_store_sequence
                ON evidence_records (store_sequence)
                """
            )

            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                idx_evidence_records_thread_tool
                ON evidence_records (thread_id, tool_name)
                """
            )

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS evidence_store_metadata (
                    metadata_key TEXT PRIMARY KEY,
                    integer_value INTEGER NOT NULL
                )
                """
            )

            max_sequence = connection.execute(
                """
                SELECT COALESCE(MAX(store_sequence), 0)
                FROM evidence_records
                """
            ).fetchone()[0]

            connection.execute(
                """
                INSERT INTO evidence_store_metadata (
                    metadata_key,
                    integer_value
                )
                VALUES (?, ?)
                ON CONFLICT (metadata_key)
                DO UPDATE SET
                    integer_value = MAX(
                        evidence_store_metadata.integer_value,
                        excluded.integer_value
                    )
                """,
                (
                    STORE_SEQUENCE_METADATA_KEY,
                    max_sequence + 1,
                ),
            )

            connection.commit()

        except Exception:
            connection.rollback()
            raise

    async def add(
        self,
        thread_id: str,
        evidence: EvidenceRecord,
    ) -> None:
        self._validate_thread_id(thread_id)

        await asyncio.to_thread(
            self._add_sync,
            thread_id,
            evidence,
        )

    async def get(
        self,
        thread_id: str,
        evidence_id: str,
    ) -> EvidenceRecord | None:
        self._validate_thread_id(thread_id)

        return await asyncio.to_thread(
            self._get_sync,
            thread_id,
            evidence_id,
        )

    async def list(
        self,
        thread_id: str,
        *,
        resource_ref: str | None = None,
        tool_name: str | None = None,
        limit: int = 100,
    ) -> list[EvidenceRecord]:
        self._validate_thread_id(thread_id)

        if limit < 1:
            raise ValueError("limit must be at least 1.")

        return await asyncio.to_thread(
            self._list_sync,
            thread_id,
            resource_ref,
            tool_name,
            limit,
        )
        
    async def get_page(
        self,
        thread_id: str,
        *,
        after_sequence: int = 0,
        through_sequence: int | None = None,
        resource_ref: str | None = None,
        tool_name: str | None = None,
        limit: int = 100,
    ) -> list[EvidencePageItem]:
        self._validate_thread_id(thread_id)

        if (
            not isinstance(after_sequence, int)
            or isinstance(after_sequence, bool)
            or after_sequence < 0
        ):
            raise ValueError("after_sequence must be a non-negative integer.")

        if through_sequence is not None and (
            not isinstance(through_sequence, int)
            or isinstance(through_sequence, bool)
            or through_sequence < 0
        ):
            raise ValueError(
                "through_sequence must be a non-negative integer or None."
            )

        if limit < 1 or limit > MAX_EVIDENCE_PAGE_SIZE:
            raise ValueError(
                f"limit must be between 1 and {MAX_EVIDENCE_PAGE_SIZE}."
            )

        if (
            through_sequence is not None
            and through_sequence < after_sequence
        ):
            return []

        return await asyncio.to_thread(
            self._get_page_sync,
            thread_id,
            after_sequence,
            through_sequence,
            resource_ref,
            tool_name,
            limit,
        )

    async def list_thread_high_water_marks(
        self,
    ) -> list[EvidenceThreadHighWaterMark]:
        """Capture the current high-water sequence for every non-empty thread."""

        return await asyncio.to_thread(
            self._list_thread_high_water_marks_sync,
        )
        
    async def get_backfill_checkpoint(
        self,
        thread_id: str,
    ) -> EvidenceBackfillCheckpoint | None:
        self._validate_thread_id(thread_id)

        return await asyncio.to_thread(
            self._get_backfill_checkpoint_sync,
            thread_id,
        )

    async def get_or_create_backfill_checkpoint(
        self,
        thread_id: str,
        *,
        high_water_sequence: int,
    ) -> EvidenceBackfillCheckpoint:
        self._validate_thread_id(thread_id)
        self._validate_checkpoint_sequence(
            high_water_sequence,
            field_name="high_water_sequence",
        )

        return await asyncio.to_thread(
            self._get_or_create_backfill_checkpoint_sync,
            thread_id,
            high_water_sequence,
        )

    async def save_backfill_checkpoint(
        self,
        checkpoint: EvidenceBackfillCheckpoint,
    ) -> EvidenceBackfillCheckpoint:
        self._validate_checkpoint(checkpoint)

        return await asyncio.to_thread(
            self._save_backfill_checkpoint_sync,
            checkpoint,
        )

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)

        connection = sqlite3.connect(
            str(self.path),
            timeout=30,
        )

        try:
            connection.execute("PRAGMA busy_timeout = 30000")
            connection.execute("PRAGMA journal_mode = WAL")

            connection.execute("""
                CREATE TABLE IF NOT EXISTS evidence_records (
                    thread_id TEXT NOT NULL,
                    evidence_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    record_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (thread_id, evidence_id)
                )
                """)

            connection.execute("""
                CREATE INDEX IF NOT EXISTS
                idx_evidence_records_thread_tool
                ON evidence_records (thread_id, tool_name)
                """)

            connection.execute("""
                CREATE TABLE IF NOT EXISTS evidence_indexing_status (
                    thread_id TEXT NOT NULL,
                    evidence_id TEXT NOT NULL,

                    dense_status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (
                            dense_status IN (
                                'pending', 'indexed', 'skipped', 'failed'
                            )
                        ),
                    dense_error TEXT,

                    lexical_status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (
                            lexical_status IN (
                                'pending', 'indexed', 'skipped', 'failed'
                            )
                        ),
                    lexical_error TEXT,

                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                    PRIMARY KEY (thread_id, evidence_id)
                )
            """)
            
            connection.execute("""
                CREATE TABLE IF NOT EXISTS evidence_backfill_checkpoints (
                    thread_id TEXT PRIMARY KEY,

                    high_water_sequence INTEGER NOT NULL
                        CHECK (high_water_sequence >= 0),

                    last_processed_sequence INTEGER NOT NULL DEFAULT 0
                        CHECK (last_processed_sequence >= 0),

                    status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (
                            status IN (
                                'pending',
                                'in_progress',
                                'failed',
                                'completed'
                            )
                        ),

                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

                    CHECK (
                        last_processed_sequence <= high_water_sequence
                    )
                )
            """)
            self._ensure_store_sequence_schema(connection)

            return connection

        except Exception:
            connection.close()
            raise
        
    @staticmethod
    def _allocate_store_sequence(
        connection: sqlite3.Connection,
    ) -> int:
        """Allocate the next workspace-wide Evidence sequence."""

        row = connection.execute(
            """
            SELECT integer_value
            FROM evidence_store_metadata
            WHERE metadata_key = ?
            """,
            (STORE_SEQUENCE_METADATA_KEY,),
        ).fetchone()

        max_sequence = connection.execute(
            """
            SELECT COALESCE(MAX(store_sequence), 0)
            FROM evidence_records
            """
        ).fetchone()[0]

        next_sequence = max(
            row[0] if row is not None else 1,
            max_sequence + 1,
        )

        connection.execute(
            """
            INSERT INTO evidence_store_metadata (
                metadata_key,
                integer_value
            )
            VALUES (?, ?)
            ON CONFLICT (metadata_key)
            DO UPDATE SET
                integer_value = excluded.integer_value
            """,
            (
                STORE_SEQUENCE_METADATA_KEY,
                next_sequence + 1,
            ),
        )

        return next_sequence

    def _add_sync(
        self,
        thread_id: str,
        evidence: EvidenceRecord,
    ) -> None:
        connection = self._connect()

        try:
            with connection:
                # Serialize sequence allocation across concurrent writers.
                connection.execute("BEGIN IMMEDIATE")

                existing = connection.execute(
                    """
                    SELECT store_sequence
                    FROM evidence_records
                    WHERE thread_id = ? AND evidence_id = ?
                    """,
                    (thread_id, evidence.evidence_id),
                ).fetchone()

                if existing is None:
                    store_sequence = self._allocate_store_sequence(
                        connection
                    )
                else:
                    # Preserve the original ordering position on upsert.
                    store_sequence = existing[0]

                connection.execute(
                    """
                    INSERT INTO evidence_records (
                        thread_id,
                        evidence_id,
                        tool_name,
                        record_json,
                        store_sequence
                    )
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT (thread_id, evidence_id)
                    DO UPDATE SET
                        tool_name = excluded.tool_name,
                        record_json = excluded.record_json
                    """,
                    (
                        thread_id,
                        evidence.evidence_id,
                        evidence.provenance.tool_name,
                        evidence.model_dump_json(),
                        store_sequence,
                    ),
                )

                connection.execute(
                    """
                    INSERT INTO evidence_indexing_status (
                        thread_id,
                        evidence_id
                    )
                    VALUES (?, ?)
                    ON CONFLICT (thread_id, evidence_id)
                    DO NOTHING
                    """,
                    (thread_id, evidence.evidence_id),
                )

        finally:
            connection.close()

    def _get_sync(
        self,
        thread_id: str,
        evidence_id: str,
    ) -> EvidenceRecord | None:
        connection = self._connect()

        try:
            row = connection.execute(
                """
                SELECT record_json
                FROM evidence_records
                WHERE thread_id = ? AND evidence_id = ?
                """,
                (thread_id, evidence_id),
            ).fetchone()
        finally:
            connection.close()

        if row is None:
            return None

        return EvidenceRecord.model_validate_json(row[0])

    def _list_sync(
        self,
        thread_id: str,
        resource_ref: str | None,
        tool_name: str | None,
        limit: int,
    ) -> list[EvidenceRecord]:
        connection = self._connect()

        try:
            if tool_name is None:
                rows = connection.execute(
                    """
                    SELECT record_json
                    FROM evidence_records
                    WHERE thread_id = ?
                    ORDER BY rowid DESC
                    """,
                    (thread_id,),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT record_json
                    FROM evidence_records
                    WHERE thread_id = ? AND tool_name = ?
                    ORDER BY rowid DESC
                    """,
                    (thread_id, tool_name),
                ).fetchall()
        finally:
            connection.close()

        results: list[EvidenceRecord] = []

        for (record_json,) in rows:
            evidence = EvidenceRecord.model_validate_json(record_json)

            if resource_ref is not None and resource_ref not in evidence.resource_refs:
                continue

            results.append(evidence)

            if len(results) >= limit:
                break

        return results
    
    def _get_page_sync(
        self,
        thread_id: str,
        after_sequence: int,
        through_sequence: int | None,
        resource_ref: str | None,
        tool_name: str | None,
        limit: int,
    ) -> list[EvidencePageItem]:
        connection = self._connect()

        try:
            conditions = [
                "e.thread_id = ?",
                "e.store_sequence > ?",
            ]

            params: list[object] = [
                thread_id,
                after_sequence,
            ]

            if through_sequence is not None:
                conditions.append("e.store_sequence <= ?")
                params.append(through_sequence)

            if tool_name is not None:
                conditions.append("e.tool_name = ?")
                params.append(tool_name)

            if resource_ref is not None:
                conditions.append(
                    """
                    EXISTS (
                        SELECT 1
                        FROM json_each(
                            e.record_json,
                            '$.resource_refs'
                        ) AS resource
                        WHERE resource.value = ?
                    )
                    """
                )
                params.append(resource_ref)

            params.append(limit)

            rows = connection.execute(
                f"""
                SELECT
                    e.store_sequence,
                    e.record_json,

                    s.thread_id,
                    s.evidence_id,
                    s.dense_status,
                    s.dense_error,
                    s.lexical_status,
                    s.lexical_error,
                    s.updated_at

                FROM evidence_records AS e

                LEFT JOIN evidence_indexing_status AS s
                    ON s.thread_id = e.thread_id
                   AND s.evidence_id = e.evidence_id

                WHERE {" AND ".join(conditions)}

                ORDER BY e.store_sequence ASC
                LIMIT ?
                """,
                params,
            ).fetchall()

        finally:
            connection.close()

        results: list[EvidencePageItem] = []

        for row in rows:
            indexing_status = (
                EvidenceIndexingStatus(*row[2:])
                if row[2] is not None
                else None
            )

            results.append(
                EvidencePageItem(
                    store_sequence=row[0],
                    evidence=EvidenceRecord.model_validate_json(row[1]),
                    indexing_status=indexing_status,
                )
            )

        return results

    def _list_thread_high_water_marks_sync(
        self,
    ) -> list[EvidenceThreadHighWaterMark]:
        """Read thread IDs and their high-water marks in one SQL snapshot."""

        connection = self._connect()

        try:
            rows = connection.execute(
                """
                SELECT
                    thread_id,
                    MAX(store_sequence) AS high_water_sequence
                FROM evidence_records
                GROUP BY thread_id
                ORDER BY thread_id ASC
                """
            ).fetchall()
        finally:
            connection.close()

        return [
            EvidenceThreadHighWaterMark(
                thread_id=row[0],
                high_water_sequence=row[1],
            )
            for row in rows
        ]
        
    def _get_backfill_checkpoint_sync(
        self,
        thread_id: str,
    ) -> EvidenceBackfillCheckpoint | None:
        connection = self._connect()

        try:
            row = connection.execute(
                """
                SELECT
                    thread_id,
                    high_water_sequence,
                    last_processed_sequence,
                    status,
                    created_at,
                    updated_at
                FROM evidence_backfill_checkpoints
                WHERE thread_id = ?
                """,
                (thread_id,),
            ).fetchone()
        finally:
            connection.close()

        if row is None:
            return None

        return EvidenceBackfillCheckpoint(*row)

    def _get_or_create_backfill_checkpoint_sync(
        self,
        thread_id: str,
        high_water_sequence: int,
    ) -> EvidenceBackfillCheckpoint:
        connection = self._connect()

        try:
            with connection:
                connection.execute("BEGIN IMMEDIATE")

                connection.execute(
                    """
                    INSERT INTO evidence_backfill_checkpoints (
                        thread_id,
                        high_water_sequence,
                        last_processed_sequence,
                        status
                    )
                    VALUES (?, ?, 0, 'pending')
                    ON CONFLICT (thread_id)
                    DO NOTHING
                    """,
                    (thread_id, high_water_sequence),
                )

                row = connection.execute(
                    """
                    SELECT
                        thread_id,
                        high_water_sequence,
                        last_processed_sequence,
                        status,
                        created_at,
                        updated_at
                    FROM evidence_backfill_checkpoints
                    WHERE thread_id = ?
                    """,
                    (thread_id,),
                ).fetchone()

                if row is None:
                    raise RuntimeError(
                        "Failed to initialize the backfill checkpoint."
                    )

        finally:
            connection.close()

        # An existing checkpoint retains its original high-water boundary.
        return EvidenceBackfillCheckpoint(*row)

    def _save_backfill_checkpoint_sync(
        self,
        checkpoint: EvidenceBackfillCheckpoint,
    ) -> EvidenceBackfillCheckpoint:
        connection = self._connect()

        try:
            with connection:
                connection.execute("BEGIN IMMEDIATE")

                existing = connection.execute(
                    """
                    SELECT
                        high_water_sequence,
                        last_processed_sequence,
                        status
                    FROM evidence_backfill_checkpoints
                    WHERE thread_id = ?
                    """,
                    (checkpoint.thread_id,),
                ).fetchone()

                if existing is None:
                    raise LookupError(
                        "Cannot save a checkpoint that has not been initialized."
                    )

                existing_high_water = existing[0]
                existing_cursor = existing[1]
                existing_status = existing[2]

                if checkpoint.high_water_sequence != existing_high_water:
                    raise ValueError(
                        "The checkpoint high-water sequence cannot be changed."
                    )

                if checkpoint.last_processed_sequence < existing_cursor:
                    raise ValueError(
                        "last_processed_sequence cannot move backwards."
                    )

                if (
                    existing_status == "completed"
                    and checkpoint.status != "completed"
                ):
                    raise ValueError(
                        "A completed checkpoint cannot return to an unfinished state."
                    )

                connection.execute(
                    """
                    UPDATE evidence_backfill_checkpoints
                    SET
                        last_processed_sequence = ?,
                        status = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE thread_id = ?
                    """,
                    (
                        checkpoint.last_processed_sequence,
                        checkpoint.status,
                        checkpoint.thread_id,
                    ),
                )

                row = connection.execute(
                    """
                    SELECT
                        thread_id,
                        high_water_sequence,
                        last_processed_sequence,
                        status,
                        created_at,
                        updated_at
                    FROM evidence_backfill_checkpoints
                    WHERE thread_id = ?
                    """,
                    (checkpoint.thread_id,),
                ).fetchone()

                if row is None:
                    raise RuntimeError(
                        "Failed to retrieve the updated backfill checkpoint."
                    )

        finally:
            connection.close()

        return EvidenceBackfillCheckpoint(*row)

    async def get_indexing_status(
        self,
        thread_id: str,
        evidence_id: str,
    ) -> EvidenceIndexingStatus | None:
        self._validate_thread_id(thread_id)

        if not isinstance(evidence_id, str) or not evidence_id.strip():
            raise ValueError("evidence_id cannot be empty.")

        return await asyncio.to_thread(
            self._get_indexing_status_sync,
            thread_id,
            evidence_id,
        )

    def _get_indexing_status_sync(
        self,
        thread_id: str,
        evidence_id: str,
    ) -> EvidenceIndexingStatus | None:
        connection = self._connect()

        try:
            row = connection.execute(
                """
                SELECT
                    thread_id,
                    evidence_id,
                    dense_status,
                    dense_error,
                    lexical_status,
                    lexical_error,
                    updated_at
                FROM evidence_indexing_status
                WHERE thread_id = ? AND evidence_id = ?
                """,
                (thread_id, evidence_id),
            ).fetchone()
        finally:
            connection.close()

        if row is None:
            return None

        return EvidenceIndexingStatus(*row)

    async def list_indexing_status(
        self,
        thread_id: str,
        *,
        pending_or_failed_only: bool = False,
        limit: int = 100,
    ) -> list[EvidenceIndexingStatus]:
        self._validate_thread_id(thread_id)

        if limit < 1:
            raise ValueError("limit must be at least 1.")

        return await asyncio.to_thread(
            self._list_indexing_status_sync,
            thread_id,
            pending_or_failed_only,
            limit,
        )

    def _list_indexing_status_sync(
        self,
        thread_id: str,
        pending_or_failed_only: bool,
        limit: int,
    ) -> list[EvidenceIndexingStatus]:
        connection = self._connect()

        try:
            if pending_or_failed_only:
                rows = connection.execute(
                    """
                    SELECT
                        thread_id,
                        evidence_id,
                        dense_status,
                        dense_error,
                        lexical_status,
                        lexical_error,
                        updated_at
                    FROM evidence_indexing_status
                    WHERE thread_id = ?
                      AND (
                          dense_status IN ('pending', 'failed')
                          OR lexical_status IN ('pending', 'failed')
                      )
                    ORDER BY updated_at ASC, evidence_id ASC
                    LIMIT ?
                    """,
                    (thread_id, limit),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT
                        thread_id,
                        evidence_id,
                        dense_status,
                        dense_error,
                        lexical_status,
                        lexical_error,
                        updated_at
                    FROM evidence_indexing_status
                    WHERE thread_id = ?
                    ORDER BY updated_at ASC, evidence_id ASC
                    LIMIT ?
                    """,
                    (thread_id, limit),
                ).fetchall()
        finally:
            connection.close()

        return [EvidenceIndexingStatus(*row) for row in rows]

    async def update_indexing_status(
        self,
        thread_id: str,
        evidence_id: str,
        *,
        dense_status: str | None = None,
        dense_error: str | None = None,
        lexical_status: str | None = None,
        lexical_error: str | None = None,
    ) -> None:
        self._validate_thread_id(thread_id)

        if not isinstance(evidence_id, str) or not evidence_id.strip():
            raise ValueError("evidence_id cannot be empty.")

        if dense_status is None and lexical_status is None:
            raise ValueError(
                "At least one of dense_status or lexical_status is required."
            )

        if dense_status is not None and dense_status not in INDEXING_STATES:
            raise ValueError(f"Invalid dense_status: {dense_status!r}")

        if lexical_status is not None and lexical_status not in INDEXING_STATES:
            raise ValueError(f"Invalid lexical_status: {lexical_status!r}")

        dense_error = self._bound_indexing_error(
            dense_error,
            field_name="dense_error",
        )
        lexical_error = self._bound_indexing_error(
            lexical_error,
            field_name="lexical_error",
        )

        await asyncio.to_thread(
            self._update_indexing_status_sync,
            thread_id,
            evidence_id,
            dense_status,
            dense_error,
            lexical_status,
            lexical_error,
        )

    def _update_indexing_status_sync(
        self,
        thread_id: str,
        evidence_id: str,
        dense_status: str | None,
        dense_error: str | None,
        lexical_status: str | None,
        lexical_error: str | None,
    ) -> None:
        connection = self._connect()

        try:
            with connection:
                # A status row may be created only for an existing
                # authoritative EvidenceRecord. This also supports
                # older EvidenceRecords that predate the status table.
                evidence_exists = connection.execute(
                    """
                    SELECT 1
                    FROM evidence_records
                    WHERE thread_id = ? AND evidence_id = ?
                    """,
                    (thread_id, evidence_id),
                ).fetchone()

                if evidence_exists is None:
                    raise LookupError(
                        "Cannot update indexing status: "
                        "the corresponding EvidenceRecord does not exist."
                    )

                # Create a missing status row without resetting existing state.
                connection.execute(
                    """
                    INSERT INTO evidence_indexing_status (
                        thread_id,
                        evidence_id
                    )
                    VALUES (?, ?)
                    ON CONFLICT (thread_id, evidence_id)
                    DO NOTHING
                    """,
                    (thread_id, evidence_id),
                )

                if dense_status is not None:
                    connection.execute(
                        """
                        UPDATE evidence_indexing_status
                        SET
                            dense_status = ?,
                            dense_error = ?,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE thread_id = ? AND evidence_id = ?
                        """,
                        (
                            dense_status,
                            dense_error,
                            thread_id,
                            evidence_id,
                        ),
                    )

                if lexical_status is not None:
                    connection.execute(
                        """
                        UPDATE evidence_indexing_status
                        SET
                            lexical_status = ?,
                            lexical_error = ?,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE thread_id = ? AND evidence_id = ?
                        """,
                        (
                            lexical_status,
                            lexical_error,
                            thread_id,
                            evidence_id,
                        ),
                    )
        finally:
            connection.close()

    @staticmethod
    def _bound_indexing_error(
        error: str | None,
        *,
        field_name: str,
    ) -> str | None:
        if error is None:
            return None

        if not isinstance(error, str):
            raise TypeError(f"{field_name} must be a string or None.")

        return error[:MAX_INDEXING_ERROR_CHARS]
    
    @staticmethod
    def _validate_checkpoint_sequence(
        value: int,
        *,
        field_name: str,
    ) -> None:
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or value < 0
        ):
            raise ValueError(
                f"{field_name} must be a non-negative integer."
            )

    @classmethod
    def _validate_checkpoint(
        cls,
        checkpoint: EvidenceBackfillCheckpoint,
    ) -> None:
        if not isinstance(checkpoint, EvidenceBackfillCheckpoint):
            raise TypeError(
                "checkpoint must be an EvidenceBackfillCheckpoint."
            )

        cls._validate_thread_id(checkpoint.thread_id)

        cls._validate_checkpoint_sequence(
            checkpoint.high_water_sequence,
            field_name="high_water_sequence",
        )

        cls._validate_checkpoint_sequence(
            checkpoint.last_processed_sequence,
            field_name="last_processed_sequence",
        )

        if checkpoint.last_processed_sequence > checkpoint.high_water_sequence:
            raise ValueError(
                "last_processed_sequence cannot exceed high_water_sequence."
            )

        if checkpoint.status not in BACKFILL_CHECKPOINT_STATES:
            raise ValueError(
                f"Invalid backfill checkpoint status: {checkpoint.status!r}"
            )

        if (
            checkpoint.status == "completed"
            and checkpoint.last_processed_sequence < checkpoint.high_water_sequence
        ):
            raise ValueError(
                "A checkpoint cannot be completed before reaching its high-water sequence."
            )

    @staticmethod
    def _validate_thread_id(thread_id: str) -> None:
        if not isinstance(thread_id, str) or not thread_id.strip():
            raise ValueError("thread_id cannot be empty.")
