
import pytest

import agents.terminal.evidence.sqlite_store as evidence_store_module
import agents.terminal.retrieval.dense_lancedb as dense_index_module

from agents.terminal.evidence.models import (
    EvidenceProvenance,
    EvidenceRecord,
    EvidenceRetrievalQuery,
    EvidenceSourceType,
)
from agents.terminal.evidence.sqlite_store import (
    get_workspace_evidence_store,
)
from agents.terminal.retrieval.dense_indexer import DenseIndexer
from agents.terminal.retrieval.dense_lancedb import (
    get_workspace_dense_index,
)
from agents.terminal.retrieval.dense_semantic_retriever import (
    DenseSemanticRetriever,
)
from agents.terminal.retrieval.search_document import (
    DeterministicSearchDocumentBuilder,
)


class FixedEmbeddingProvider:
    """Deterministic embeddings for integration tests."""

    dimension = 2

    async def embed_documents(self, texts):
        vectors = []

        for text in texts:
            if "python runtime execution" in text.lower():
                vectors.append([1.0, 0.0])
            else:
                vectors.append([0.0, 1.0])

        return vectors

    async def embed_queries(self, texts):
        assert len(texts) == 1
        return [[1.0, 0.0]]


def make_evidence(evidence_id, content):
    return EvidenceRecord(
        evidence_id=evidence_id,
        content=content,
        provenance=EvidenceProvenance(
            source_type=EvidenceSourceType.TOOL_RESULT,
            tool_name="run_terminal",
        ),
    )


def patch_workspace_data_roots(monkeypatch, tmp_path):
    data_root = tmp_path / "caso-user-data"

    monkeypatch.setattr(
        dense_index_module,
        "user_data_dir",
        lambda *_args: str(data_root),
    )

    monkeypatch.setattr(
        evidence_store_module,
        "user_data_dir",
        lambda *_args: str(data_root),
    )


@pytest.mark.asyncio
async def test_complete_dense_indexing_and_retrieval_pipeline(
    tmp_path,
    monkeypatch,
):
    patch_workspace_data_roots(monkeypatch, tmp_path)

    workspace = tmp_path / "workspace"
    workspace.mkdir()

    store = get_workspace_evidence_store(workspace)

    embedding_provider = FixedEmbeddingProvider()

    relevant_evidence = make_evidence(
        "python-evidence",
        "Python runtime execution and interpreter discovery.",
    )

    unrelated_evidence = make_evidence(
        "database-evidence",
        "Database schema design and relational storage.",
    )

    # Persist authoritative Evidence before indexing.
    await store.add("thread-1", relevant_evidence)
    await store.add("thread-1", unrelated_evidence)

    indexer = DenseIndexer(
        document_builder=DeterministicSearchDocumentBuilder(),
        embedding_provider=embedding_provider,
        vector_dimension=2,
    )

    indexing_result = await indexer.index_evidence(
        evidence_records=[
            relevant_evidence,
            unrelated_evidence,
        ],
        thread_id="thread-1",
        workspace_root=workspace,
    )

    assert indexing_result.evidence_count == 2
    assert indexing_result.document_count == 2

    retriever = DenseSemanticRetriever(
        embedding_provider=embedding_provider,
        evidence_store=store,
        workspace_root=workspace,
        vector_dimension=2,
    )

    retrieval_result = await retriever.retrieve(
        thread_id="thread-1",
        query=EvidenceRetrievalQuery(
            query="Find Python runtime execution evidence.",
            limit=2,
        ),
    )

    assert len(retrieval_result.results) == 2

    # The semantically relevant Evidence must rank first.
    assert (
        retrieval_result.results[0].evidence.evidence_id
        == "python-evidence"
    )

    assert (
        retrieval_result.results[1].evidence.evidence_id
        == "database-evidence"
    )

    # Results must resolve to authoritative SQLite records.
    assert (
        retrieval_result.results[0].evidence.content
        == relevant_evidence.content
    )

    assert (
        retrieval_result.results[1].evidence.content
        == unrelated_evidence.content
    )

    assert retrieval_result.results[0].rank == 1
    assert retrieval_result.results[1].rank == 2

    assert (
        retrieval_result.total_candidates == 2
    )


@pytest.mark.asyncio
async def test_dense_index_failure_preserves_persisted_evidence(
    tmp_path,
    monkeypatch,
):
    patch_workspace_data_roots(monkeypatch, tmp_path)

    workspace = tmp_path / "workspace"
    workspace.mkdir()

    store = get_workspace_evidence_store(workspace)

    evidence = make_evidence(
        "evidence-1",
        "Original retained evidence content.",
    )

    await store.add("thread-1", evidence)

    original_record = await store.get(
        "thread-1",
        "evidence-1",
    )

    assert original_record is not None

    original_data = original_record.model_dump()

    class FailingDenseIndex:
        async def upsert(self, *, documents, vectors):
            raise RuntimeError(
                "simulated LanceDB failure"
            )

    def failing_index_factory(
        workspace_root,
        *,
        vector_dimension,
    ):
        return FailingDenseIndex()

    indexer = DenseIndexer(
        document_builder=DeterministicSearchDocumentBuilder(),
        embedding_provider=FixedEmbeddingProvider(),
        vector_dimension=2,
        dense_index_factory=failing_index_factory,
    )

    with pytest.raises(
        RuntimeError,
        match="simulated LanceDB failure",
    ):
        await indexer.index_evidence(
            evidence_records=[evidence],
            thread_id="thread-1",
            workspace_root=workspace,
        )

    # Read again from authoritative SQLite storage.
    persisted_after_failure = await store.get(
        "thread-1",
        "evidence-1",
    )

    assert persisted_after_failure is not None

    assert (
        persisted_after_failure.model_dump()
        == original_data
    )
