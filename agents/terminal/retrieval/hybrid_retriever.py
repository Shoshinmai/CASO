from agents.terminal.evidence.models import EvidenceRetrievalQuery
from agents.terminal.retrieval.contracts import EvidenceRetriever
from agents.terminal.retrieval.models import EvidenceRetrievalResult
from agents.terminal.retrieval.reciprocal_rank_fusion import ReciprocalRankFusion


class HybridEvidenceRetriever:
    def __init__(
        self,
        *,
        dense_retriever: EvidenceRetriever,
        lexical_retriever: EvidenceRetriever,
        fusion: ReciprocalRankFusion,
    ) -> None:
        ...

    async def retrieve(
        self,
        *,
        thread_id: str,
        query: EvidenceRetrievalQuery,
    ) -> EvidenceRetrievalResult:
        ...