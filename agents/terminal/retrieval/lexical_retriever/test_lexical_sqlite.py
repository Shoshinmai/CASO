
import math

import pytest

import agents.terminal.retrieval.lexical_retriever.lexical_sqlite as lexical_module

from agents.terminal.retrieval.lexical_retriever.lexical_sqlite import (
    SQLiteFTS5LexicalIndex,
    SQLiteLexicalIndexConfig,
    get_workspace_lexical_index,
    resolve_workspace_lexical_db_path,
)
from agents.terminal.retrieval.models import SearchDocument


def make_document(
    document_id,
    evidence_id,
    text,
    *,
    thread_id="thread-a",
    resource_refs=None,
    tool_name="run_terminal",
):
    return SearchDocument(
        document_id=document_id,
        evidence_id=evidence_id,
        text=text,
        thread_id=thread_id,
        resource_refs=resource_refs or [],
        tool_name=tool_name,
    )


def make_index(tmp_path):
    return SQLiteFTS5LexicalIndex(
        SQLiteLexicalIndexConfig(
            db_path=tmp_path / "lexical.sqlite3"
        )
    )


@pytest.mark.asyncio
async def test_upsert_and_search_persist_across_index_instances(tmp_path):
    index = make_index(tmp_path)

    await index.upsert(
        documents=[
            make_document(
                "doc-1",
                "evidence-1",
                "TaskPlanManager updates remaining tasks",
            )
        ]
    )

    reopened_index = make_index(tmp_path)

    hits = await reopened_index.search(
        thread_id="thread-a",
        query="remaining tasks",
        limit=10,
    )

    assert len(hits) == 1
    assert hits[0].document_id == "doc-1"
    assert hits[0].evidence_id == "evidence-1"
    assert hits[0].rank == 1


@pytest.mark.asyncio
async def test_upsert_replaces_existing_document_instead_of_duplicating(
    tmp_path,
):
    index = make_index(tmp_path)

    await index.upsert(
        documents=[
            make_document(
                "doc-1",
                "evidence-1",
                "obsolete_quasar_xylophone",
            )
        ]
    )

    await index.upsert(
        documents=[
            make_document(
                "doc-1",
                "evidence-1",
                "replacement_nebula_accordion",
            )
        ]
    )

    old_hits = await index.search(
        thread_id="thread-a",
        query="obsolete_quasar_xylophone",
        limit=10,
    )
    new_hits = await index.search(
        thread_id="thread-a",
        query="replacement_nebula_accordion",
        limit=10,
    )
    from agents.terminal.retrieval.lexical_retriever.lexical_text import (
    normalize_lexical_text,
    build_fts5_query,
)

    print("NEW DOCUMENT TEXT:", normalize_lexical_text("replacement_nebula_accordion"))
    print("NEW QUERY:", build_fts5_query("replacement_nebula_accordion"))
    print("OLD DOCUMENT TEXT:", normalize_lexical_text("obsolete_quasar_xylophone"))
    print("OLD QUERY:", build_fts5_query("obsolete_quasar_xylophone"))
    print("NEW HITS:", new_hits)

    assert old_hits == []
    assert len(new_hits) == 1
    assert new_hits[0].document_id == "doc-1"


@pytest.mark.asyncio
async def test_search_isolated_between_threads(tmp_path):
    index = make_index(tmp_path)

    await index.upsert(
        documents=[
            make_document(
                "doc-a",
                "evidence-a",
                "shared searchable evidence",
                thread_id="thread-a",
            ),
            make_document(
                "doc-b",
                "evidence-b",
                "shared searchable evidence",
                thread_id="thread-b",
            ),
        ]
    )

    hits_a = await index.search(
        thread_id="thread-a",
        query="searchable evidence",
        limit=10,
    )
    hits_b = await index.search(
        thread_id="thread-b",
        query="searchable evidence",
        limit=10,
    )

    assert [hit.document_id for hit in hits_a] == ["doc-a"]
    assert [hit.document_id for hit in hits_b] == ["doc-b"]


@pytest.mark.asyncio
async def test_resource_and_tool_filters_apply_before_limit(tmp_path):
    index = make_index(tmp_path)

    await index.upsert(
        documents=[
            make_document(
                "wrong-resource",
                "evidence-1",
                "distinctive target retrieval phrase",
                resource_refs=["resource-a"],
            ),
            make_document(
                "wrong-tool",
                "evidence-2",
                "distinctive target retrieval phrase",
                resource_refs=["resource-a", "resource-b"],
                tool_name="read_file",
            ),
            make_document(
                "eligible",
                "evidence-3",
                "distinctive target retrieval phrase",
                resource_refs=["resource-a", "resource-b"],
                tool_name="run_terminal",
            ),
        ]
    )

    hits = await index.search(
        thread_id="thread-a",
        query="distinctive target retrieval phrase",
        limit=1,
        resource_refs=["resource-a", "resource-b"],
        tool_name="run_terminal",
    )

    assert len(hits) == 1
    assert hits[0].document_id == "eligible"


@pytest.mark.asyncio
async def test_resource_filter_requires_all_requested_references(tmp_path):
    index = make_index(tmp_path)

    await index.upsert(
        documents=[
            make_document(
                "partial",
                "evidence-1",
                "resource filtering test",
                resource_refs=["resource-a"],
            ),
            make_document(
                "complete",
                "evidence-2",
                "resource filtering test",
                resource_refs=["resource-a", "resource-b"],
            ),
        ]
    )

    hits = await index.search(
        thread_id="thread-a",
        query="resource filtering",
        limit=10,
        resource_refs=["resource-a", "resource-b"],
    )

    assert [hit.document_id for hit in hits] == ["complete"]


@pytest.mark.asyncio
async def test_bm25_scores_are_higher_is_better_and_ranks_match_order(
    tmp_path,
):
    index = make_index(tmp_path)

    await index.upsert(
        documents=[
            make_document(
                "doc-1",
                "evidence-1",
                "python interpreter runtime environment",
            ),
            make_document(
                "doc-2",
                "evidence-2",
                "python interpreter runtime environment python",
            ),
        ]
    )

    hits = await index.search(
        thread_id="thread-a",
        query="python interpreter",
        limit=10,
    )

    assert len(hits) == 2
    assert [hit.rank for hit in hits] == [1, 2]

    scores = [hit.score for hit in hits]

    assert all(math.isfinite(score) for score in scores)
    assert scores == sorted(scores, reverse=True)


@pytest.mark.asyncio
async def test_empty_or_punctuation_only_query_returns_no_hits(tmp_path):
    index = make_index(tmp_path)

    await index.upsert(
        documents=[
            make_document(
                "doc-1",
                "evidence-1",
                "ordinary searchable evidence",
            )
        ]
    )

    assert await index.search(
        thread_id="thread-a",
        query="",
        limit=10,
    ) == []

    assert await index.search(
        thread_id="thread-a",
        query="::**()",
        limit=10,
    ) == []


@pytest.mark.asyncio
async def test_duplicate_document_ids_in_one_upsert_are_rejected(tmp_path):
    index = make_index(tmp_path)

    with pytest.raises(ValueError, match="duplicate document_id"):
        await index.upsert(
            documents=[
                make_document("same", "evidence-1", "first"),
                make_document("same", "evidence-2", "second"),
            ]
        )


@pytest.mark.asyncio
async def test_invalid_search_scope_and_limit_are_rejected(tmp_path):
    index = make_index(tmp_path)

    with pytest.raises(ValueError, match="thread_id"):
        await index.search(
            thread_id=" ",
            query="search",
            limit=10,
        )

    with pytest.raises(ValueError, match="limit"):
        await index.search(
            thread_id="thread-a",
            query="search",
            limit=0,
        )


def test_workspace_lexical_database_path_is_deterministic(
    tmp_path,
    monkeypatch,
):
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    data_root = tmp_path / "caso-data"

    monkeypatch.setattr(
        lexical_module,
        "user_data_dir",
        lambda *_args: str(data_root),
    )

    first = resolve_workspace_lexical_db_path(workspace)
    second = resolve_workspace_lexical_db_path(workspace)

    assert first == second
    assert first.name == "lexical.sqlite3"
    assert first != tmp_path / "evidence.sqlite3"


def test_workspace_factory_uses_resolved_lexical_database(
    tmp_path,
    monkeypatch,
):
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    data_root = tmp_path / "caso-data"

    monkeypatch.setattr(
        lexical_module,
        "user_data_dir",
        lambda *_args: str(data_root),
    )

    index = get_workspace_lexical_index(workspace)

    assert isinstance(index, SQLiteFTS5LexicalIndex)
    assert index.path == resolve_workspace_lexical_db_path(workspace)


@pytest.mark.asyncio
async def test_workspace_factory_isolates_index_data(
    tmp_path,
    monkeypatch,
):
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()

    data_root = tmp_path / "caso-data"

    monkeypatch.setattr(
        lexical_module,
        "user_data_dir",
        lambda *_args: str(data_root),
    )

    index_a = get_workspace_lexical_index(workspace_a)
    index_b = get_workspace_lexical_index(workspace_b)

    # Different workspaces must resolve to different databases.
    assert index_a.path != index_b.path

    # Deliberately reuse the same document identity in both workspaces.
    await index_a.upsert(
        documents=[
            make_document(
                "shared-document",
                "shared-evidence",
                "quasar zephyr",
            )
        ]
    )

    await index_b.upsert(
        documents=[
            make_document(
                "shared-document",
                "shared-evidence",
                "nebula orion",
            )
        ]
    )

    # Each workspace sees only its own indexed content.
    hits_a = await index_a.search(
        thread_id="thread-a",
        query="quasar zephyr",
        limit=10,
    )
    hits_b = await index_b.search(
        thread_id="thread-a",
        query="nebula orion",
        limit=10,
    )

    cross_hits_a = await index_a.search(
        thread_id="thread-a",
        query="nebula orion",
        limit=10,
    )
    cross_hits_b = await index_b.search(
        thread_id="thread-a",
        query="quasar zephyr",
        limit=10,
    )

    assert [hit.document_id for hit in hits_a] == [
        "shared-document"
    ]
    assert [hit.document_id for hit in hits_b] == [
        "shared-document"
    ]

    assert cross_hits_a == []
    assert cross_hits_b == []
