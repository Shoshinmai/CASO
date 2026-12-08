
from __future__ import annotations

import asyncio

from agents.terminal.evidence.models import EvidenceRetrievalQuery
from agents.terminal.retrieval.contracts import EvidenceRetriever
from agents.terminal.retrieval.models import EvidenceRetrievalResult
from agents.terminal.retrieval.reciprocal_rank_fusion import (
    ReciprocalRankFusion,
)


class HybridEvidenceRetriever:
    """
    Runs dense and lexical evidence retrieval concurrently and
    combines their results using Reciprocal Rank Fusion.

    Both retrievers receive the same thread scope and query.
    Each retriever remains responsible for its own index access,
    authoritative EvidenceStore resolution, and filtering.

    This class owns orchestration only. It does not own indexes,
    embeddings, EvidenceStore access, or fusion logic.
    """

    def __init__(
        self,
        *,
        dense_retriever: EvidenceRetriever,
        lexical_retriever: EvidenceRetriever,
        fusion: ReciprocalRankFusion | None = None,
    ) -> None:
        self.dense_retriever = dense_retriever
        self.lexical_retriever = lexical_retriever
        self.fusion = (
            fusion if fusion is not None else ReciprocalRankFusion()
        )

    async def retrieve(
        self,
        *,
        thread_id: str,
        query: EvidenceRetrievalQuery,
    ) -> EvidenceRetrievalResult:
        """
        Retrieve candidates from both sources and fuse their rankings.

        If either retrieval operation fails, cancel the unfinished
        sibling operation and propagate the original exception.
        """

        dense_task = asyncio.create_task(
            self.dense_retriever.retrieve(
                thread_id=thread_id,
                query=query,
            )
        )

        lexical_task = asyncio.create_task(
            self.lexical_retriever.retrieve(
                thread_id=thread_id,
                query=query,
            )
        )

        try:
            dense_result, lexical_result = await asyncio.gather(
                dense_task,
                lexical_task,
            )
        except BaseException:
            for task in (dense_task, lexical_task):
                if not task.done():
                    task.cancel()

            await asyncio.gather(
                dense_task,
                lexical_task,
                return_exceptions=True,
            )
            raise

        return self.fusion.fuse(
            dense_result=dense_result,
            lexical_result=lexical_result,
        )
