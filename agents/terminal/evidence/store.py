from dataclasses import dataclass
from typing import Protocol

from agents.terminal.evidence.models import EvidenceRecord

MAX_EVIDENCE_PAGE_SIZE = 500


@dataclass(frozen=True, slots=True)
class EvidenceIndexingStatus:
    thread_id: str
    evidence_id: str
    dense_status: str
    dense_error: str | None
    lexical_status: str
    lexical_error: str | None
    updated_at: str


@dataclass(frozen=True, slots=True)
class EvidencePageItem:
    store_sequence: int
    evidence: EvidenceRecord
    indexing_status: EvidenceIndexingStatus | None


@dataclass(frozen=True, slots=True)
class EvidenceThreadHighWaterMark:
    """Fixed Evidence sequence boundary captured for one thread."""

    thread_id: str
    high_water_sequence: int


class EvidenceStore(Protocol):
    """
    Thread-scoped contract for retained evidence.
    """

    async def add(
        self,
        thread_id: str,
        evidence: EvidenceRecord,
    ) -> None: ...

    async def get(
        self,
        thread_id: str,
        evidence_id: str,
    ) -> EvidenceRecord | None: ...

    async def list(
        self,
        thread_id: str,
        *,
        resource_ref: str | None = None,
        tool_name: str | None = None,
        limit: int = 100,
    ) -> list[EvidenceRecord]: ...

    async def get_page(
        self,
        thread_id: str,
        *,
        after_sequence: int = 0,
        through_sequence: int | None = None,
        resource_ref: str | None = None,
        tool_name: str | None = None,
        limit: int = 100,
    ) -> list[EvidencePageItem]: ...

    async def list_thread_high_water_marks(
        self,
    ) -> list[EvidenceThreadHighWaterMark]: ...


class InMemoryEvidenceStore:
    """
    Process-local, thread-scoped evidence store.

    Evidence is isolated by LangGraph thread_id.
    """

    def __init__(self) -> None:
        self._evidence: dict[
            str,
            dict[str, EvidenceRecord],
        ] = {}
        self._store_sequence = 0
        self._sequences: dict[str, dict[str, int]] = {}

    async def add(
        self,
        thread_id: str,
        evidence: EvidenceRecord,
    ) -> None:
        thread_evidence = self._evidence.setdefault(
            thread_id,
            {},
        )

        if evidence.evidence_id not in thread_evidence:
            self._store_sequence += 1
            self._sequences.setdefault(thread_id, {})[
                evidence.evidence_id
            ] = self._store_sequence

        thread_evidence[evidence.evidence_id] = evidence

    async def get(
        self,
        thread_id: str,
        evidence_id: str,
    ) -> EvidenceRecord | None:
        thread_evidence = self._evidence.get(
            thread_id,
            {},
        )

        return thread_evidence.get(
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

        thread_evidence = self._evidence.get(
            thread_id,
            {},
        )

        results: list[EvidenceRecord] = []

        for evidence in thread_evidence.values():

            if resource_ref is not None and resource_ref not in evidence.resource_refs:
                continue

            if tool_name is not None and evidence.provenance.tool_name != tool_name:
                continue

            results.append(
                evidence,
            )

            if len(results) >= limit:
                break

        return results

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
            raise ValueError("through_sequence must be a non-negative integer or None.")

        if not isinstance(thread_id, str) or not thread_id.strip():
            raise ValueError("thread_id cannot be empty.")

        if through_sequence is not None and through_sequence < after_sequence:
            return []

        if limit < 1 or limit > MAX_EVIDENCE_PAGE_SIZE:
            raise ValueError(f"limit must be between 1 and {MAX_EVIDENCE_PAGE_SIZE}.")

        thread_evidence = self._evidence.get(thread_id, {})
        thread_sequences = self._sequences.get(thread_id, {})

        results: list[EvidencePageItem] = []

        ordered_ids = sorted(
            thread_sequences,
            key=thread_sequences.__getitem__,
        )

        for evidence_id in ordered_ids:
            sequence = thread_sequences[evidence_id]

            if sequence <= after_sequence:
                continue

            if through_sequence is not None and sequence > through_sequence:
                continue

            evidence = thread_evidence[evidence_id]

            if resource_ref is not None and resource_ref not in evidence.resource_refs:
                continue

            if tool_name is not None and evidence.provenance.tool_name != tool_name:
                continue

            results.append(
                EvidencePageItem(
                    store_sequence=sequence,
                    evidence=evidence,
                    indexing_status=None,
                )
            )

            if len(results) >= limit:
                break

        return results

    async def list_thread_high_water_marks(
        self,
    ) -> list[EvidenceThreadHighWaterMark]:
        """Return each non-empty thread and its current maximum sequence."""

        snapshots = [
            EvidenceThreadHighWaterMark(
                thread_id=thread_id,
                high_water_sequence=max(thread_sequences.values()),
            )
            for thread_id, thread_sequences in self._sequences.items()
            if thread_sequences
        ]

        return sorted(
            snapshots,
            key=lambda snapshot: snapshot.thread_id,
        )
