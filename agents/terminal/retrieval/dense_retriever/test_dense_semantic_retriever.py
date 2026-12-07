import pytest

from agents.terminal.evidence.models import (
    EvidenceProvenance,
    EvidenceRecord,
    EvidenceRetrievalQuery,
    EvidenceSourceType,
)
from agents.terminal.retrieval.dense_retriever.dense_semantic_retriever import (
    DenseSemanticRetriever,
    EvidenceIndexConsistencyError,
)
from agents.terminal.retrieval.models import DenseSearchHit


def make_evidence(
    evidence_id="evidence-1",
    *,
    resource_refs=None,
    tool_name="run_terminal",
):
    return EvidenceRecord(
        evidence_id=evidence_id,
        content=f"Content for {evidence_id}",
        resource_refs=resource_refs or [],
        provenance=EvidenceProvenance(
            source_type=EvidenceSourceType.TOOL_RESULT,
            tool_name=tool_name,
        ),
    )


class FakeEmbeddingProvider:
    dimension = 2

    def __init__(self, vectors=None):
        self.vectors = vectors or [[0.6, 0.8]]
        self.received_texts = None

    async def embed_documents(self, texts):
        raise AssertionError("Document embedding is outside retrieval.")

    async def embed_queries(self, texts):
        self.received_texts = texts
        return self.vectors


class FakeDenseIndex:
    def __init__(self, hits=None):
        self.hits = hits or []
        self.search_kwargs = None

    async def upsert(self, *, documents, vectors):
        raise AssertionError("Upsert is outside retrieval.")

    async def search(self, **kwargs):
        self.search_kwargs = kwargs
        return self.hits


class FakeEvidenceStore:
    def __init__(self, records=None):
        self.records = records or {}
        self.get_calls = []

    async def add(self, thread_id, evidence):
        raise AssertionError("Add is outside retrieval.")

    async def get(self, thread_id, evidence_id):
        self.get_calls.append((thread_id, evidence_id))
        return self.records.get(evidence_id)

    async def list(self, thread_id, **kwargs):
        raise AssertionError("List is outside retrieval.")


def make_hit(
    evidence_id="evidence-1",
    document_id="document-1",
    score=0.91,
    rank=1,
):
    return DenseSearchHit(
        document_id=document_id,
        evidence_id=evidence_id,
        score=score,
        rank=rank,
    )


def make_retriever(
    *,
    hits=None,
    records=None,
    vectors=None,
):
    provider = FakeEmbeddingProvider(vectors=vectors)
    index = FakeDenseIndex(hits=hits)
    store = FakeEvidenceStore(records=records)

    factory_calls = []

    def index_factory(workspace_root, *, vector_dimension):
        factory_calls.append((workspace_root, vector_dimension))
        return index

    retriever = DenseSemanticRetriever(
        embedding_provider=provider,
        evidence_store=store,
        workspace_root="/workspace/repo",
        dense_index_factory=index_factory,
    )

    return retriever, provider, index, store, factory_calls


@pytest.mark.asyncio
async def test_retrieves_and_resolves_authoritative_evidence():
    evidence = make_evidence()
    retriever, provider, index, store, factory_calls = make_retriever(
        hits=[make_hit()],
        records={"evidence-1": evidence},
    )

    query = EvidenceRetrievalQuery(query="find terminal output")

    result = await retriever.retrieve(
        thread_id="thread-1",
        query=query,
    )

    assert provider.received_texts == ["find terminal output"]

    assert factory_calls == [
        ("/workspace/repo", 2),
    ]

    assert index.search_kwargs["thread_id"] == "thread-1"
    assert index.search_kwargs["query_vector"] == [0.6, 0.8]
    assert index.search_kwargs["limit"] == query.limit

    assert len(result.results) == 1
    assert result.results[0].evidence == evidence
    assert result.results[0].score == 0.91
    assert result.results[0].rank == 1
    assert result.results[0].source == "dense"
    assert result.total_candidates == 1

    assert store.get_calls == [
        ("thread-1", "evidence-1"),
    ]


@pytest.mark.asyncio
async def test_forwards_all_deterministic_filters_to_dense_index():
    evidence = make_evidence(
        resource_refs=["resource-a", "resource-b"],
    )

    retriever, _, index, _, _ = make_retriever(
        hits=[make_hit()],
        records={"evidence-1": evidence},
    )

    query = EvidenceRetrievalQuery(
        query="find related evidence",
        resource_refs=["resource-a", "resource-b"],
        tool_name="run_terminal",
    )

    await retriever.retrieve(
        thread_id="thread-1",
        query=query,
    )

    assert index.search_kwargs["resource_refs"] == [
        "resource-a",
        "resource-b",
    ]
    assert index.search_kwargs["tool_name"] == "run_terminal"


@pytest.mark.asyncio
async def test_preserves_multiple_chunk_hits_without_deduplication():
    evidence = make_evidence()

    retriever, _, _, store, _ = make_retriever(
        hits=[
            make_hit(
                document_id="chunk-1",
                score=0.95,
                rank=1,
            ),
            make_hit(
                document_id="chunk-2",
                score=0.88,
                rank=2,
            ),
        ],
        records={"evidence-1": evidence},
    )

    result = await retriever.retrieve(
        thread_id="thread-1",
        query=EvidenceRetrievalQuery(query="find evidence"),
    )

    assert len(result.results) == 2
    assert [item.rank for item in result.results] == [1, 2]
    assert [item.score for item in result.results] == [0.95, 0.88]

    # Resolve the same authoritative EvidenceRecord only once.
    assert store.get_calls == [
        ("thread-1", "evidence-1"),
    ]


@pytest.mark.asyncio
async def test_empty_dense_results_return_empty_retrieval_result():
    retriever, _, _, store, _ = make_retriever(hits=[])

    result = await retriever.retrieve(
        thread_id="thread-1",
        query=EvidenceRetrievalQuery(query="find evidence"),
    )

    assert result.results == []
    assert result.total_candidates == 0
    assert store.get_calls == []


@pytest.mark.asyncio
async def test_missing_authoritative_evidence_raises_consistency_error():
    retriever, _, _, _, _ = make_retriever(
        hits=[make_hit()],
        records={},
    )

    with pytest.raises(
        EvidenceIndexConsistencyError,
        match="no authoritative EvidenceRecord exists",
    ):
        await retriever.retrieve(
            thread_id="thread-1",
            query=EvidenceRetrievalQuery(query="find evidence"),
        )


@pytest.mark.asyncio
async def test_authoritative_resource_filter_mismatch_raises():
    evidence = make_evidence(
        resource_refs=["resource-a"],
    )

    retriever, _, _, _, _ = make_retriever(
        hits=[make_hit()],
        records={"evidence-1": evidence},
    )

    query = EvidenceRetrievalQuery(
        query="find evidence",
        resource_refs=["resource-a", "resource-b"],
    )

    with pytest.raises(
        EvidenceIndexConsistencyError,
        match="does not satisfy the requested resource_refs",
    ):
        await retriever.retrieve(
            thread_id="thread-1",
            query=query,
        )


@pytest.mark.asyncio
async def test_authoritative_tool_filter_mismatch_raises():
    evidence = make_evidence(tool_name="read_file")

    retriever, _, _, _, _ = make_retriever(
        hits=[make_hit()],
        records={"evidence-1": evidence},
    )

    query = EvidenceRetrievalQuery(
        query="find evidence",
        tool_name="run_terminal",
    )

    with pytest.raises(
        EvidenceIndexConsistencyError,
        match="does not satisfy the requested tool_name",
    ):
        await retriever.retrieve(
            thread_id="thread-1",
            query=query,
        )


@pytest.mark.asyncio
async def test_query_embedding_count_mismatch_is_rejected():
    retriever, _, _, _, _ = make_retriever(
        vectors=[
            [0.6, 0.8],
            [0.2, 0.9],
        ],
    )

    with pytest.raises(
        Exception,
        match="exactly one vector",
    ):
        await retriever.retrieve(
            thread_id="thread-1",
            query=EvidenceRetrievalQuery(query="find evidence"),
        )


@pytest.mark.asyncio
async def test_invalid_thread_scope_is_rejected_before_embedding():
    retriever, provider, index, store, factory_calls = make_retriever()

    with pytest.raises(ValueError, match="thread_id"):
        await retriever.retrieve(
            thread_id=" ",
            query=EvidenceRetrievalQuery(query="find evidence"),
        )

    assert provider.received_texts is None
    assert index.search_kwargs is None
    assert store.get_calls == []
    assert factory_calls == []

@pytest.mark.asyncio
async def test_mismatched_authoritative_evidence_id_raises():
    mismatched_evidence = make_evidence(
        evidence_id="different-evidence",
    )

    retriever, _, _, _, _ = make_retriever(
        hits=[make_hit(evidence_id="evidence-1")],
        records={"evidence-1": mismatched_evidence},
    )

    with pytest.raises(
        EvidenceIndexConsistencyError,
        match="does not match the dense-index hit",
    ):
        await retriever.retrieve(
            thread_id="thread-1",
            query=EvidenceRetrievalQuery(query="find evidence"),
        )


@pytest.mark.asyncio
async def test_evidence_store_failure_is_not_treated_as_missing_evidence():
    retriever, _, _, store, _ = make_retriever(
        hits=[make_hit()],
    )

    async def fail_get(_thread_id, _evidence_id):
        raise OSError("Evidence database unavailable")

    store.get = fail_get

    with pytest.raises(
        OSError,
        match="Evidence database unavailable",
    ):
        await retriever.retrieve(
            thread_id="thread-1",
            query=EvidenceRetrievalQuery(query="find evidence"),
        )


@pytest.mark.asyncio
async def test_orphaned_hit_fails_entire_retrieval_instead_of_returning_partial_results():
    valid_evidence = make_evidence(
        evidence_id="evidence-1",
    )

    retriever, _, _, store, _ = make_retriever(
        hits=[
            make_hit(
                evidence_id="evidence-1",
                document_id="document-1",
                rank=1,
            ),
            make_hit(
                evidence_id="orphaned-evidence",
                document_id="document-2",
                rank=2,
            ),
        ],
        records={
            "evidence-1": valid_evidence,
        },
    )

    with pytest.raises(
        EvidenceIndexConsistencyError,
        match="no authoritative EvidenceRecord exists",
    ):
        await retriever.retrieve(
            thread_id="thread-1",
            query=EvidenceRetrievalQuery(query="find evidence"),
        )

    assert store.get_calls == [
        ("thread-1", "evidence-1"),
        ("thread-1", "orphaned-evidence"),
    ]