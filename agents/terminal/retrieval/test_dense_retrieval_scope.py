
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
from agents.terminal.retrieval.dense_lancedb import (
    get_workspace_dense_index,
    resolve_workspace_lancedb_db_path,
)
from agents.terminal.retrieval.dense_semantic_retriever import (
    DenseSemanticRetriever,
)
from agents.terminal.retrieval.models import SearchDocument
from agents.terminal.retrieval.search_document import (
    DeterministicSearchDocumentBuilder,
)


class FixedEmbeddingProvider:
    dimension = 2

    async def embed_documents(self, texts):
        raise AssertionError("Document embedding is not under test.")

    async def embed_queries(self, texts):
        assert len(texts) == 1
        return [[1.0, 0.0]]


def make_evidence(
    evidence_id,
    content,
    *,
    resource_refs=None,
    tool_name="run_terminal",
):
    return EvidenceRecord(
        evidence_id=evidence_id,
        content=content,
        resource_refs=resource_refs or [],
        provenance=EvidenceProvenance(
            source_type=EvidenceSourceType.TOOL_RESULT,
            tool_name=tool_name,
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


async def index_evidence(
    index,
    entries,
):
    builder = DeterministicSearchDocumentBuilder()

    documents = []
    vectors = []

    for thread_id, evidence, vector in entries:
        projected = builder.build(
            thread_id=thread_id,
            evidence=evidence,
        )

        documents.extend(projected)
        vectors.extend(
            [vector] * len(projected)
        )

    await index.upsert(
        documents=documents,
        vectors=vectors,
    )


def make_retriever(store, workspace):
    return DenseSemanticRetriever(
        embedding_provider=FixedEmbeddingProvider(),
        evidence_store=store,
        workspace_root=workspace,
        vector_dimension=2,
    )


@pytest.mark.asyncio
async def test_retrieval_isolated_between_threads(
    tmp_path,
    monkeypatch,
):
    patch_workspace_data_roots(monkeypatch, tmp_path)

    workspace = tmp_path / "workspace"
    workspace.mkdir()

    store = get_workspace_evidence_store(workspace)
    index = get_workspace_dense_index(
        workspace,
        vector_dimension=2,
    )

    # Same evidence ID in two threads is valid because
    # authoritative storage is keyed by (thread_id, evidence_id).
    evidence_a = make_evidence(
        "shared-evidence",
        "Evidence belonging to thread A",
    )
    evidence_b = make_evidence(
        "shared-evidence",
        "Evidence belonging to thread B",
    )

    await store.add("thread-a", evidence_a)
    await store.add("thread-b", evidence_b)

    await index_evidence(
        index,
        [
            ("thread-a", evidence_a, [1.0, 0.0]),
            ("thread-b", evidence_b, [1.0, 0.0]),
        ],
    )

    retriever = make_retriever(store, workspace)

    result_a = await retriever.retrieve(
        thread_id="thread-a",
        query=EvidenceRetrievalQuery(query="find evidence"),
    )

    result_b = await retriever.retrieve(
        thread_id="thread-b",
        query=EvidenceRetrievalQuery(query="find evidence"),
    )

    result_unknown = await retriever.retrieve(
        thread_id="thread-c",
        query=EvidenceRetrievalQuery(query="find evidence"),
    )

    assert len(result_a.results) == 1
    assert result_a.results[0].evidence.content == (
        "Evidence belonging to thread A"
    )

    assert len(result_b.results) == 1
    assert result_b.results[0].evidence.content == (
        "Evidence belonging to thread B"
    )

    assert result_unknown.results == []


@pytest.mark.asyncio
async def test_retrieval_isolated_between_workspaces(
    tmp_path,
    monkeypatch,
):
    patch_workspace_data_roots(monkeypatch, tmp_path)

    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"

    workspace_a.mkdir()
    workspace_b.mkdir()

    store_a = get_workspace_evidence_store(workspace_a)
    store_b = get_workspace_evidence_store(workspace_b)

    index_a = get_workspace_dense_index(
        workspace_a,
        vector_dimension=2,
    )
    index_b = get_workspace_dense_index(
        workspace_b,
        vector_dimension=2,
    )

    # Deliberately reuse the same thread, evidence, and document
    # identities. Workspace isolation must still hold.
    evidence_a = make_evidence(
        "shared-evidence",
        "Content from workspace A",
    )
    evidence_b = make_evidence(
        "shared-evidence",
        "Content from workspace B",
    )

    await store_a.add("shared-thread", evidence_a)
    await store_b.add("shared-thread", evidence_b)

    await index_evidence(
        index_a,
        [("shared-thread", evidence_a, [1.0, 0.0])],
    )
    await index_evidence(
        index_b,
        [("shared-thread", evidence_b, [1.0, 0.0])],
    )

    assert store_a.path != store_b.path

    assert (
        resolve_workspace_lancedb_db_path(workspace_a)
        != resolve_workspace_lancedb_db_path(workspace_b)
    )

    retriever_a = make_retriever(store_a, workspace_a)
    retriever_b = make_retriever(store_b, workspace_b)

    query = EvidenceRetrievalQuery(query="find evidence")

    result_a = await retriever_a.retrieve(
        thread_id="shared-thread",
        query=query,
    )
    result_b = await retriever_b.retrieve(
        thread_id="shared-thread",
        query=query,
    )

    assert result_a.results[0].evidence.content == (
        "Content from workspace A"
    )
    assert result_b.results[0].evidence.content == (
        "Content from workspace B"
    )


@pytest.mark.asyncio
async def test_real_lancedb_applies_resource_and_tool_filters_before_limit(
    tmp_path,
    monkeypatch,
):
    patch_workspace_data_roots(monkeypatch, tmp_path)

    workspace = tmp_path / "workspace"
    workspace.mkdir()

    store = get_workspace_evidence_store(workspace)
    index = get_workspace_dense_index(
        workspace,
        vector_dimension=2,
    )

    entries = [
        (
            make_evidence(
                "resource-partial",
                "Only resource A",
                resource_refs=["resource-a"],
            ),
            [1.0, 0.0],
        ),
        (
            make_evidence(
                "wrong-tool",
                "Both resources but wrong tool",
                resource_refs=["resource-a", "resource-b"],
                tool_name="read_file",
            ),
            [0.99, 0.1],
        ),
        (
            make_evidence(
                "eligible",
                "Matches every requested constraint",
                resource_refs=["resource-a", "resource-b"],
                tool_name="run_terminal",
            ),
            [0.98, 0.2],
        ),
    ]

    await index_evidence(
        index,
        [
            ("thread-a", evidence, vector)
            for evidence, vector in entries
        ],
    )

    for evidence, _vector in entries:
        await store.add("thread-a", evidence)

    retriever = make_retriever(store, workspace)

    result = await retriever.retrieve(
        thread_id="thread-a",
        query=EvidenceRetrievalQuery(
            query="find matching evidence",
            resource_refs=["resource-a", "resource-b"],
            tool_name="run_terminal",
            limit=1,
        ),
    )

    assert len(result.results) == 1
    assert result.results[0].evidence.evidence_id == "eligible"
    assert result.results[0].evidence.resource_refs == [
        "resource-a",
        "resource-b",
    ]
    assert result.results[0].evidence.provenance.tool_name == (
        "run_terminal"
    )