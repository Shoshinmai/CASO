from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Sequence

from agents.terminal.evidence.models import EvidenceRecord
from agents.terminal.evidence.sqlite_store import get_workspace_evidence_store
from agents.terminal.retrieval.dense_retriever.dense_indexer import DenseIndexer
from agents.terminal.retrieval.dense_retriever.embedding import Qwen3EmbeddingProvider
from agents.terminal.retrieval.indexing_coordinator import (
    EvidenceIndexingCoordinator,
    EvidenceIndexingReport,
    ProjectionState,
)
from agents.terminal.retrieval.lexical_retriever.lexical_indexer import LexicalIndexer
from agents.terminal.retrieval.search_document import DeterministicSearchDocumentBuilder

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _shared_indexing_components():
    """Build process-scoped, workspace-independent indexing components.

    The embedding client and indexers are safe to reuse across concurrent
    capability executions. Workspace-specific persistence is deliberately
    excluded and is bound by create_workspace_indexing_coordinator().
    """
    document_builder = DeterministicSearchDocumentBuilder()
    embedding_provider = Qwen3EmbeddingProvider()
    dense_indexer = DenseIndexer(
        document_builder=document_builder,
        embedding_provider=embedding_provider,
        vector_dimension=embedding_provider.dimension,
    )
    lexical_indexer = LexicalIndexer(
        document_builder=document_builder,
    )
    return document_builder, dense_indexer, lexical_indexer


def create_workspace_indexing_coordinator(
    workspace_root: str | Path | None,
) -> EvidenceIndexingCoordinator:
    """Create a lightweight coordinator bound to one workspace Evidence DB."""
    resolved_workspace = Path(
        workspace_root if workspace_root is not None else Path.cwd()
    ).expanduser().resolve()

    evidence_store = get_workspace_evidence_store(resolved_workspace)
    document_builder, dense_indexer, lexical_indexer = _shared_indexing_components()

    return EvidenceIndexingCoordinator(
        document_builder=document_builder,
        dense_indexer=dense_indexer,
        lexical_indexer=lexical_indexer,
        status_store=evidence_store,
    )


async def index_persisted_evidence(
    *,
    evidence_records: Sequence[EvidenceRecord],
    thread_id: str,
    workspace_root: str | Path | None,
) -> EvidenceIndexingReport:
    """Best-effort index of Evidence that has already been persisted.

    Evidence persistence remains authoritative. The coordinator owns
    projection policy and durable status updates; this function only binds
    the correct workspace store and reports incomplete indexing.
    """
    records = list(evidence_records)
    if not records:
        return EvidenceIndexingReport(outcomes=())

    workspace = Path(
        workspace_root if workspace_root is not None else Path.cwd()
    ).expanduser().resolve()

    coordinator = create_workspace_indexing_coordinator(workspace)
    report = await coordinator.index_evidence(
        evidence_records=records,
        thread_id=thread_id,
        workspace_root=workspace,
    )

    failed = [
        outcome
        for outcome in report.outcomes
        if (
            outcome.dense.state == ProjectionState.FAILED
            or outcome.lexical.state == ProjectionState.FAILED
        )
    ]

    if failed or report.status_persistence_errors:
        details: list[str] = []
        for outcome in failed:
            details.append(
                f"{outcome.evidence_id}: "
                f"dense={outcome.dense.state.value}"
                f" ({outcome.dense.error or 'no error detail'}), "
                f"lexical={outcome.lexical.state.value}"
                f" ({outcome.lexical.error or 'no error detail'})"
            )
        details.extend(report.status_persistence_errors)
        logger.warning(
            "Best-effort Evidence indexing was incomplete for thread %s: %s",
            thread_id,
            "; ".join(details),
        )

    return report
