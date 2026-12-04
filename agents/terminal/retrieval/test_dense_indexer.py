
import pytest

from agents.terminal.evidence.models import (
    EvidenceProvenance,
    EvidenceRecord,
    EvidenceSourceType,
)
from agents.terminal.retrieval.dense_indexer import (
    DenseIndexer,
    DenseIndexerError,
)
from agents.terminal.retrieval.models import SearchDocument


def make_evidence(evidence_id: str = "evidence-1") -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        content="Evidence content",
        provenance=EvidenceProvenance(
            source_type=EvidenceSourceType.TOOL_RESULT,
            tool_name="run_terminal",
        ),
    )


class FakeDocumentBuilder:
    def build(self, *, thread_id, evidence):
        return [
            SearchDocument(
                document_id=f"{evidence.evidence_id}-chunk-0",
                evidence_id=evidence.evidence_id,
                chunk_id="0",
                text=f"{evidence.content} — chunk 0",
                thread_id=thread_id,
                tool_name=evidence.provenance.tool_name,
            ),
            SearchDocument(
                document_id=f"{evidence.evidence_id}-chunk-1",
                evidence_id=evidence.evidence_id,
                chunk_id="1",
                text=f"{evidence.content} — chunk 1",
                thread_id=thread_id,
                tool_name=evidence.provenance.tool_name,
            ),
        ]


class FakeEmbeddingProvider:
    dimension = 2

    def __init__(self, vectors=None):
        self.vectors = vectors or [
            [1.0, 0.0],
            [0.0, 1.0],
        ]
        self.received_texts = None

    async def embed_documents(self, texts):
        self.received_texts = texts
        return self.vectors

    async def embed_queries(self, texts):
        raise AssertionError("Query embedding is outside R1.3-D.")


class FakeDenseIndex:
    def __init__(self):
        self.documents = None
        self.vectors = None
        self.upsert_calls = 0

    async def upsert(self, *, documents, vectors):
        self.documents = documents
        self.vectors = vectors
        self.upsert_calls += 1

    async def search(self, **kwargs):
        raise AssertionError("Search is outside R1.3-D.")


def make_indexer(*, vectors=None, factory=None):
    provider = FakeEmbeddingProvider(vectors=vectors)
    dense_index = FakeDenseIndex()

    factory_calls = []

    def dense_index_factory(workspace_root, *, vector_dimension):
        factory_calls.append(
            (workspace_root, vector_dimension)
        )
        return (
            factory(dense_index)
            if factory is not None
            else dense_index
        )

    indexer = DenseIndexer(
        document_builder=FakeDocumentBuilder(),
        embedding_provider=provider,
        vector_dimension=2,
        dense_index_factory=dense_index_factory,
    )

    return indexer, provider, dense_index, factory_calls


@pytest.mark.asyncio
async def test_indexes_all_chunks_in_one_embedding_batch():
    indexer, provider, dense_index, factory_calls = make_indexer()

    result = await indexer.index_evidence(
        evidence_records=[
            make_evidence(),
        ],
        thread_id="thread-1",
        workspace_root="/workspace/repo",
    )

    assert result.evidence_count == 1
    assert result.document_count == 2

    assert provider.received_texts == [
        "Evidence content — chunk 0",
        "Evidence content — chunk 1",
    ]

    assert len(dense_index.documents) == 2
    assert len(dense_index.vectors) == 2
    assert dense_index.upsert_calls == 1

    assert factory_calls == [
        ("/workspace/repo", 2),
    ]


@pytest.mark.asyncio
async def test_indexes_multiple_evidence_records():
    indexer, provider, dense_index, _ = make_indexer(
        vectors=[
            [1.0, 0.0],
            [0.0, 1.0],
            [0.5, 0.5],
            [0.2, 0.8],
        ],
    )

    result = await indexer.index_evidence(
        evidence_records=[
            make_evidence("evidence-1"),
            make_evidence("evidence-2"),
        ],
        thread_id="thread-1",
        workspace_root="/workspace/repo",
    )

    assert result.evidence_count == 2
    assert result.document_count == 4
    assert len(provider.received_texts) == 4
    assert len(dense_index.documents) == 4
    assert len(dense_index.vectors) == 4


@pytest.mark.asyncio
async def test_empty_evidence_does_not_create_index():
    indexer, provider, dense_index, factory_calls = make_indexer()

    result = await indexer.index_evidence(
        evidence_records=[],
        thread_id="thread-1",
        workspace_root="/workspace/repo",
    )

    assert result.evidence_count == 0
    assert result.document_count == 0
    assert provider.received_texts is None
    assert factory_calls == []
    assert dense_index.upsert_calls == 0


@pytest.mark.asyncio
async def test_embedding_count_mismatch_prevents_upsert():
    indexer, _, dense_index, _ = make_indexer(
        vectors=[
            [1.0, 0.0],
        ],
    )

    with pytest.raises(
        DenseIndexerError,
        match="Embedding count mismatch",
    ):
        await indexer.index_evidence(
            evidence_records=[
                make_evidence(),
            ],
            thread_id="thread-1",
            workspace_root="/workspace/repo",
        )

    assert dense_index.upsert_calls == 0


@pytest.mark.asyncio
async def test_invalid_embedding_dimension_prevents_upsert():
    indexer, _, dense_index, _ = make_indexer(
        vectors=[
            [1.0, 0.0, 0.5],
            [0.0, 1.0],
        ],
    )

    with pytest.raises(
        DenseIndexerError,
        match="must contain 2 values",
    ):
        await indexer.index_evidence(
            evidence_records=[
                make_evidence(),
            ],
            thread_id="thread-1",
            workspace_root="/workspace/repo",
        )

    assert dense_index.upsert_calls == 0


@pytest.mark.asyncio
async def test_invalid_thread_scope_is_rejected_before_embedding():
    indexer, provider, dense_index, factory_calls = make_indexer()

    with pytest.raises(ValueError, match="thread_id"):
        await indexer.index_evidence(
            evidence_records=[
                make_evidence(),
            ],
            thread_id="   ",
            workspace_root="/workspace/repo",
        )

    assert provider.received_texts is None
    assert factory_calls == []
    assert dense_index.upsert_calls == 0


@pytest.mark.asyncio
async def test_index_failure_does_not_mutate_evidence():
    class FailingDenseIndex(FakeDenseIndex):
        async def upsert(self, *, documents, vectors):
            raise RuntimeError("simulated LanceDB failure")

    evidence = make_evidence()
    original_content = evidence.content
    original_data = evidence.model_dump()

    indexer, _, _, _ = make_indexer(
        factory=lambda _: FailingDenseIndex(),
    )

    with pytest.raises(
        RuntimeError,
        match="simulated LanceDB failure",
    ):
        await indexer.index_evidence(
            evidence_records=[evidence],
            thread_id="thread-1",
            workspace_root="/workspace/repo",
        )

    assert evidence.content == original_content
    assert evidence.model_dump() == original_data