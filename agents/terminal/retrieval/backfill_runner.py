
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from agents.terminal.evidence.store import (
    EvidenceStore,
    EvidenceBackfillCheckpoint,
    EvidencePageItem,
    MAX_EVIDENCE_PAGE_SIZE,
)
from agents.terminal.retrieval.indexing_coordinator import (
    EvidenceIndexingCoordinator,
    ProjectionState,
)


TERMINAL_PROJECTION_STATES = frozenset(
    {
        ProjectionState.INDEXED,
        ProjectionState.SKIPPED,
    }
)


@dataclass(frozen=True, slots=True)
class BackfillThreadResult:
    thread_id: str
    status: str
    pages_processed: int = 0
    evidence_processed: int = 0
    error: str | None = None


@dataclass(frozen=True, slots=True)
class EvidenceBackfillReport:
    thread_results: tuple[BackfillThreadResult, ...]

    @property
    def successful(self) -> bool:
        return all(
            result.status == "completed"
            for result in self.thread_results
        )


class EvidenceBackfillRunner:
    """
    Runs bounded, resumable indexing backfill over authoritative Evidence.

    EvidenceStore remains the source of truth. Dense and lexical indexes
    are rebuildable projections.

    The runner does not mutate EvidenceRecords or runtime state.
    """

    def __init__(
        self,
        *,
        evidence_store: EvidenceStore,
        indexing_coordinator: EvidenceIndexingCoordinator,
        workspace_root: str | Path,
        page_size: int = 100,
    ) -> None:
        if workspace_root is None or not str(workspace_root).strip():
            raise ValueError("workspace_root cannot be empty.")

        if (
            not isinstance(page_size, int)
            or isinstance(page_size, bool)
            or page_size < 1
            or page_size > MAX_EVIDENCE_PAGE_SIZE
        ):
            raise ValueError(
                f"page_size must be between 1 and {MAX_EVIDENCE_PAGE_SIZE}."
            )

        if indexing_coordinator.status_store is not evidence_store:
            raise ValueError(
                "The indexing coordinator must persist indexing status "
                "to the same EvidenceStore used by the backfill runner."
            )

        if not callable(
            getattr(evidence_store, "update_indexing_status", None)
        ):
            raise TypeError(
                "The EvidenceStore must implement update_indexing_status()."
            )

        self.evidence_store = evidence_store
        self.indexing_coordinator = indexing_coordinator
        self.workspace_root = workspace_root
        self.page_size = page_size

    async def run(self) -> EvidenceBackfillReport:
        """
        Capture thread boundaries and process each thread sequentially.

        A failure in one thread does not prevent other threads from
        being processed.
        """

        high_water_marks = (
            await self.evidence_store.list_thread_high_water_marks()
        )

        results: list[BackfillThreadResult] = []

        for high_water_mark in high_water_marks:
            result = await self._run_thread(
                thread_id=high_water_mark.thread_id,
                high_water_sequence=high_water_mark.high_water_sequence,
            )

            results.append(result)

        return EvidenceBackfillReport(
            thread_results=tuple(results),
        )

    async def _run_thread(
        self,
        *,
        thread_id: str,
        high_water_sequence: int,
    ) -> BackfillThreadResult:
        pages_processed = 0
        evidence_processed = 0
        checkpoint: EvidenceBackfillCheckpoint | None = None

        try:
            checkpoint = (
                await self.evidence_store.get_or_create_backfill_checkpoint(
                    thread_id,
                    high_water_sequence=high_water_sequence,
                )
            )

            if checkpoint.thread_id != thread_id:
                raise RuntimeError(
                    "The checkpoint thread_id does not match the requested thread."
                )

            if checkpoint.status == "completed":
                return BackfillThreadResult(
                    thread_id=thread_id,
                    status="completed",
                )

            checkpoint = await self.evidence_store.save_backfill_checkpoint(
                replace(
                    checkpoint,
                    status="in_progress",
                )
            )

            while True:
                page = await self.evidence_store.get_page(
                    thread_id,
                    after_sequence=checkpoint.last_processed_sequence,
                    through_sequence=checkpoint.high_water_sequence,
                    limit=self.page_size,
                )

                if not page:
                    if (
                        checkpoint.last_processed_sequence
                        != checkpoint.high_water_sequence
                    ):
                        raise RuntimeError(
                            "The backfill page is empty before the "
                            "checkpoint reaches its high-water sequence."
                        )

                    checkpoint = (
                        await self.evidence_store.save_backfill_checkpoint(
                            replace(
                                checkpoint,
                                status="completed",
                            )
                        )
                    )

                    return BackfillThreadResult(
                        thread_id=thread_id,
                        status="completed",
                        pages_processed=pages_processed,
                        evidence_processed=evidence_processed,
                    )

                self._validate_page(
                    page,
                    after_sequence=checkpoint.last_processed_sequence,
                    high_water_sequence=checkpoint.high_water_sequence,
                    page_size=self.page_size,
                )

                await self._process_page(
                    thread_id=thread_id,
                    page=page,
                )

                # Advance only after every item in the page has reached
                # terminal projection outcomes and status persistence succeeded.
                checkpoint = (
                    await self.evidence_store.save_backfill_checkpoint(
                        replace(
                            checkpoint,
                            last_processed_sequence=page[-1].store_sequence,
                            status="in_progress",
                        )
                    )
                )

                pages_processed += 1
                evidence_processed += len(page)

        except Exception as exc:
            error = self._error(exc)

            # Reload the latest durable checkpoint before marking failure.
            # This avoids using a stale cursor if a previous save committed
            # before an exception was surfaced.
            try:
                latest_checkpoint = (
                    await self.evidence_store.get_backfill_checkpoint(
                        thread_id
                    )
                )

                if (
                    latest_checkpoint is not None
                    and latest_checkpoint.status != "completed"
                ):
                    await self.evidence_store.save_backfill_checkpoint(
                        replace(
                            latest_checkpoint,
                            status="failed",
                        )
                    )

            except Exception as checkpoint_error:
                error = (
                    f"{error}; failed to persist failure status: "
                    f"{self._error(checkpoint_error)}"
                )

            return BackfillThreadResult(
                thread_id=thread_id,
                status="failed",
                pages_processed=pages_processed,
                evidence_processed=evidence_processed,
                error=error,
            )

    async def _process_page(
        self,
        *,
        thread_id: str,
        page: list[EvidencePageItem],
    ) -> None:
        """
        Index only Evidence whose projections are not already terminal.

        The coordinator persists each outcome to the same EvidenceStore.
        """

        evidence_to_index = [
            item.evidence
            for item in page
            if not self._has_terminal_status(item)
        ]

        if not evidence_to_index:
            return

        report = await self.indexing_coordinator.index_evidence(
            evidence_records=evidence_to_index,
            thread_id=thread_id,
            workspace_root=self.workspace_root,
        )

        if report.status_persistence_errors:
            raise RuntimeError(
                "Indexing status persistence failed: "
                + "; ".join(report.status_persistence_errors)
            )

        expected_ids = {
            evidence.evidence_id
            for evidence in evidence_to_index
        }

        actual_ids = [
            outcome.evidence_id
            for outcome in report.outcomes
        ]

        if (
            len(actual_ids) != len(expected_ids)
            or set(actual_ids) != expected_ids
        ):
            raise RuntimeError(
                "The indexing coordinator did not return exactly one "
                "outcome for every submitted EvidenceRecord."
            )

        for outcome in report.outcomes:
            if (
                outcome.dense.state not in TERMINAL_PROJECTION_STATES
                or outcome.lexical.state not in TERMINAL_PROJECTION_STATES
            ):
                raise RuntimeError(
                    f"Evidence {outcome.evidence_id!r} did not reach "
                    "terminal dense and lexical projection states."
                )

    @staticmethod
    def _has_terminal_status(
        item: EvidencePageItem,
    ) -> bool:
        status = item.indexing_status

        if status is None:
            return False

        return (
            status.dense_status in {"indexed", "skipped"}
            and status.lexical_status in {"indexed", "skipped"}
        )

    @staticmethod
    def _validate_page(
        page: list[EvidencePageItem],
        *,
        after_sequence: int,
        high_water_sequence: int,
        page_size: int,
    ) -> None:
        if len(page) > page_size:
            raise RuntimeError(
                "EvidenceStore returned a page larger than the configured page size."
            )

        if len(page) > MAX_EVIDENCE_PAGE_SIZE:
            raise RuntimeError(
                "EvidenceStore returned a page larger than the maximum page size."
            )

        previous_sequence = after_sequence

        for item in page:
            sequence = item.store_sequence

            if (
                not isinstance(sequence, int)
                or isinstance(sequence, bool)
                or sequence <= previous_sequence
                or sequence > high_water_sequence
            ):
                raise RuntimeError(
                    "EvidenceStore returned an invalid or unordered "
                    "backfill sequence."
                )

            previous_sequence = sequence

    @staticmethod
    def _error(exc: Exception) -> str:
        return f"{type(exc).__name__}: {exc}"[:2_000]
