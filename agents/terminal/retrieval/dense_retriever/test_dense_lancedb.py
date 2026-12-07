import pytest

import agents.terminal.retrieval.dense_retriever.dense_lancedb as lancedb_module

from agents.terminal.retrieval.dense_retriever.dense_lancedb import (
    LanceDBConfig,
    LanceDBDenseIndex,
    get_workspace_dense_index,
    resolve_workspace_lancedb_db_path,
)
from agents.terminal.retrieval.models import (
    SearchDocument,
)


def make_document(
    *,
    document_id: str,
    thread_id: str,
    text: str,
) -> SearchDocument:
    return SearchDocument(
        document_id=document_id,
        evidence_id=f"evidence-{document_id}",
        chunk_id="0",
        thread_id=thread_id,
        text=text,
        resource_refs=[
            "repo/file.py",
        ],
        tool_name="run_terminal",
    )


@pytest.mark.asyncio
async def test_search_returns_dense_hits(
    tmp_path,
):
    index = LanceDBDenseIndex(
    LanceDBConfig(
        db_path=tmp_path,
        vector_dimension=2,
    ),
)

    documents = [
        make_document(
            document_id="relevant",
            thread_id="thread-a",
            text="runtime execution",
        ),
        make_document(
            document_id="unrelated",
            thread_id="thread-a",
            text="database configuration",
        ),
    ]

    await index.upsert(
        documents=documents,
        vectors=[
            [1.0, 0.0],
            [0.0, 1.0],
        ],
    )

    results = await index.search(
        thread_id="thread-a",
        query_vector=[1.0, 0.0],
        limit=2,
    )

    assert len(results) == 2

    assert results[0].document_id == (
        "relevant"
    )

    assert results[0].rank == 1
    assert results[0].score > results[1].score


@pytest.mark.asyncio
async def test_search_respects_limit(tmp_path):
    index = LanceDBDenseIndex(
        LanceDBConfig(
            db_path=tmp_path,
            vector_dimension=2,
        ),
    )

    documents = [
        make_document(
            document_id=f"doc-{index}",
            thread_id="thread-a",
            text=f"document {index}",
        )
        for index in range(5)
    ]

    await index.upsert(
        documents=documents,
        vectors=[
            [1.0, 0.0],
            [0.9, 0.1],
            [0.8, 0.2],
            [0.7, 0.3],
            [0.6, 0.4],
        ],
    )

    results = await index.search(
        thread_id="thread-a",
        query_vector=[1.0, 0.0],
        limit=2,
    )

    assert len(results) == 2
    assert [result.rank for result in results] == [
        1,
        2,
    ]


@pytest.mark.asyncio
async def test_search_isolated_by_thread(tmp_path):
    index = LanceDBDenseIndex(
        LanceDBConfig(
            db_path=tmp_path,
            vector_dimension=2,
        ),
    )

    await index.upsert(
        documents=[
            make_document(
                document_id="thread-a-doc",
                thread_id="thread-a",
                text="thread A evidence",
            ),
            make_document(
                document_id="thread-b-doc",
                thread_id="thread-b",
                text="thread B evidence",
            ),
        ],
        vectors=[
            [1.0, 0.0],
            [1.0, 0.0],
        ],
    )

    results = await index.search(
        thread_id="thread-a",
        query_vector=[1.0, 0.0],
        limit=10,
    )

    assert len(results) == 1

    assert results[0].document_id == (
        "thread-a-doc"
    )


@pytest.mark.asyncio
async def test_upsert_is_idempotent(tmp_path):
    index = LanceDBDenseIndex(
        LanceDBConfig(
            db_path=tmp_path,
            vector_dimension=2,
        ),
    )

    document = make_document(
        document_id="doc-1",
        thread_id="thread-a",
        text="original",
    )

    await index.upsert(
        documents=[document],
        vectors=[
            [1.0, 0.0],
        ],
    )

    updated = make_document(
        document_id="doc-1",
        thread_id="thread-a",
        text="updated",
    )

    await index.upsert(
        documents=[updated],
        vectors=[
            [0.0, 1.0],
        ],
    )

    results = await index.search(
        thread_id="thread-a",
        query_vector=[0.0, 1.0],
        limit=10,
    )

    assert len(results) == 1

    assert results[0].document_id == (
        "doc-1"
    )


@pytest.mark.asyncio
async def test_persistence_survives_new_index_instance(
    tmp_path,
):
    config = LanceDBConfig(
        db_path=tmp_path,
        vector_dimension=2,
    )

    first_index = LanceDBDenseIndex(
        config,
    )

    await first_index.upsert(
        documents=[
            make_document(
                document_id="persistent",
                thread_id="thread-a",
                text="persistent evidence",
            ),
        ],
        vectors=[
            [1.0, 0.0],
        ],
    )

    second_index = LanceDBDenseIndex(
        config,
    )

    results = await second_index.search(
        thread_id="thread-a",
        query_vector=[1.0, 0.0],
        limit=5,
    )

    assert len(results) == 1
    assert results[0].document_id == (
        "persistent"
    )


@pytest.mark.asyncio
async def test_search_before_index_exists_returns_empty(
    tmp_path,
):
    index = LanceDBDenseIndex(
        LanceDBConfig(
            db_path=tmp_path,
            vector_dimension=2,
        ),
    )

    results = await index.search(
        thread_id="thread-a",
        query_vector=[1.0, 0.0],
        limit=5,
    )

    assert results == []


@pytest.mark.asyncio
async def test_dimension_mismatch_is_rejected(
    tmp_path,
):
    index = LanceDBDenseIndex(
        LanceDBConfig(
            db_path=tmp_path,
            vector_dimension=2,
        ),
    )

    document = make_document(
        document_id="doc-1",
        thread_id="thread-a",
        text="evidence",
    )

    with pytest.raises(ValueError):
        await index.upsert(
            documents=[document],
            vectors=[
                [1.0, 0.0, 0.0],
            ],
        )


@pytest.mark.asyncio
async def test_document_vector_count_must_match(
    tmp_path,
):
    index = LanceDBDenseIndex(
        LanceDBConfig(
            db_path=tmp_path,
            vector_dimension=2,
        ),
    )

    document = make_document(
        document_id="doc-1",
        thread_id="thread-a",
        text="evidence",
    )

    with pytest.raises(ValueError):
        await index.upsert(
            documents=[document],
            vectors=[],
        )


@pytest.mark.asyncio
async def test_invalid_search_limit_is_rejected(
    tmp_path,
):
    index = LanceDBDenseIndex(
        LanceDBConfig(
            db_path=tmp_path,
            vector_dimension=2,
        ),
    )

    with pytest.raises(ValueError):
        await index.search(
            thread_id="thread-a",
            query_vector=[1.0, 0.0],
            limit=0,
        )


@pytest.mark.asyncio
async def test_empty_thread_id_is_rejected(
    tmp_path,
):
    index = LanceDBDenseIndex(
        LanceDBConfig(
            db_path=tmp_path,
            vector_dimension=2,
        ),
    )

    with pytest.raises(ValueError):
        await index.search(
            thread_id="   ",
            query_vector=[1.0, 0.0],
            limit=5,
        )


@pytest.mark.asyncio
async def test_invalid_vector_values_are_rejected(
    tmp_path,
):
    index = LanceDBDenseIndex(
        LanceDBConfig(
            db_path=tmp_path,
            vector_dimension=2,
        ),
    )

    document = make_document(
        document_id="doc-1",
        thread_id="thread-a",
        text="evidence",
    )

    with pytest.raises(ValueError):
        await index.upsert(
            documents=[document],
            vectors=[
                [float("nan"), 0.0],
            ],
        )
        
def test_workspace_lancedb_path_is_deterministic_and_scoped(
    tmp_path,
):
    workspace_a = tmp_path / "repository-a"
    workspace_b = tmp_path / "repository-b"

    workspace_a.mkdir()
    workspace_b.mkdir()

    first_resolution = resolve_workspace_lancedb_db_path(
        workspace_a
    )

    second_resolution = resolve_workspace_lancedb_db_path(
        workspace_a
    )

    other_workspace_resolution = resolve_workspace_lancedb_db_path(
        workspace_b
    )

    assert first_resolution == second_resolution

    assert first_resolution != other_workspace_resolution

    assert first_resolution.name == "lancedb"
    assert other_workspace_resolution.name == "lancedb"

    assert first_resolution.parent != other_workspace_resolution.parent


@pytest.mark.asyncio
async def test_workspace_dense_indexes_are_isolated(
    tmp_path,
    monkeypatch,
):
    user_data_root = tmp_path / "caso-user-data"

    monkeypatch.setattr(
        lancedb_module,
        "user_data_dir",
        lambda *_args: str(user_data_root),
    )

    workspace_a = tmp_path / "repository-a"
    workspace_b = tmp_path / "repository-b"

    workspace_a.mkdir()
    workspace_b.mkdir()

    index_a = get_workspace_dense_index(
        workspace_a,
        vector_dimension=2,
    )

    index_b = get_workspace_dense_index(
        workspace_b,
        vector_dimension=2,
    )

    # Both workspaces deliberately use the same thread ID.
    # Their indexes must still remain physically isolated.

    await index_a.upsert(
        documents=[
            make_document(
                document_id="workspace-a-document",
                thread_id="shared-thread",
                text="Evidence belonging to repository A",
            ),
        ],
        vectors=[
            [1.0, 0.0],
        ],
    )

    await index_b.upsert(
        documents=[
            make_document(
                document_id="workspace-b-document",
                thread_id="shared-thread",
                text="Evidence belonging to repository B",
            ),
        ],
        vectors=[
            [1.0, 0.0],
        ],
    )

    results_a = await index_a.search(
        thread_id="shared-thread",
        query_vector=[1.0, 0.0],
        limit=10,
    )

    results_b = await index_b.search(
        thread_id="shared-thread",
        query_vector=[1.0, 0.0],
        limit=10,
    )

    result_ids_a = {
        result.document_id
        for result in results_a
    }

    result_ids_b = {
        result.document_id
        for result in results_b
    }

    assert result_ids_a == {
        "workspace-a-document",
    }

    assert result_ids_b == {
        "workspace-b-document",
    }