from __future__ import annotations

import asyncio
import hashlib
import os
import sqlite3
from pathlib import Path

from platformdirs import user_data_dir

from agents.terminal.evidence.models import EvidenceRecord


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

            dense_status TEXT NOT NULL DEFAULT 'pending',
            dense_error TEXT,

            lexical_status TEXT NOT NULL DEFAULT 'pending',
            lexical_error TEXT,

            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

            PRIMARY KEY (thread_id, evidence_id)
            )
            """)

            return connection

        except Exception:
            connection.close()
            raise

    def _add_sync(
        self,
        thread_id: str,
        evidence: EvidenceRecord,
    ) -> None:
        connection = self._connect()

        try:
            with connection:
                connection.execute(
                    """
                    INSERT INTO evidence_records (
                        thread_id,
                        evidence_id,
                        tool_name,
                        record_json
                    )
                    VALUES (?, ?, ?, ?)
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
                    ),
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

    @staticmethod
    def _validate_thread_id(thread_id: str) -> None:
        if not isinstance(thread_id, str) or not thread_id.strip():
            raise ValueError("thread_id cannot be empty.")
