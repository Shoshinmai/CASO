
from agents.terminal.retrieval import (
    HybridEvidenceRetriever,
    ReciprocalRankFusion,
    ReciprocalRankFusionError,
)
from agents.terminal.retrieval import __all__ as retrieval_exports

from agents.terminal.retrieval.hybrid_retriever import (
    HybridEvidenceRetriever as HybridEvidenceRetrieverImpl,
)
from agents.terminal.retrieval.reciprocal_rank_fusion import (
    ReciprocalRankFusion as ReciprocalRankFusionImpl,
)
from agents.terminal.retrieval.error import (
    ReciprocalRankFusionError as ReciprocalRankFusionErrorImpl,
)


def test_hybrid_retriever_is_publicly_exported():
    assert HybridEvidenceRetriever is HybridEvidenceRetrieverImpl
    assert "HybridEvidenceRetriever" in retrieval_exports


def test_reciprocal_rank_fusion_is_publicly_exported():
    assert ReciprocalRankFusion is ReciprocalRankFusionImpl
    assert "ReciprocalRankFusion" in retrieval_exports


def test_reciprocal_rank_fusion_error_is_publicly_exported():
    assert ReciprocalRankFusionError is ReciprocalRankFusionErrorImpl
    assert "ReciprocalRankFusionError" in retrieval_exports
