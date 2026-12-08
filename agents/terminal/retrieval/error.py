class RetrievalError(RuntimeError):
    """Base exception for retrieval subsystem failures."""


class DenseSemanticRetrieverError(RetrievalError):
    """Raised when dense semantic retrieval cannot be completed."""


class EvidenceIndexConsistencyError(RetrievalError):
    """
    Raised when a derived retrieval index cannot be reconciled
    with authoritative EvidenceStore data.
    """

class LexicalRetrieverError(RetrievalError):
    """Raised when lexical retrieval cannot be completed."""
    
class ReciprocalRankFusionError(RetrievalError):
    """Raised when retrieval results cannot be safely fused."""