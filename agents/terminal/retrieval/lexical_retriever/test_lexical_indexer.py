import pytest

from agents.terminal.evidence.models import (
    EvidenceProvenance,
    EvidenceRecord,
    EvidenceSourceType,
)
from agents.terminal.retrieval.lexical_retriever.lexical_indexer import (
    LexicalIndexer,
    LexicalIndexerError,
)
from agents.terminal.retrieval.models import SearchDocument


def make_evidence(
    evidence_id: str = "evidence-1",
) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        content="Evidence content",
        provenance=EvidenceProvenance(
            source_type=EvidenceSourceType.TOOL_RESULT,
            tool_name="run_terminal",
        ),
        resource_refs=["resource-1"],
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
                resource_refs=list(evidence.resource_refs),
                tool_name=evidence.provenance.tool_name,
            ),
            SearchDocument(
                document_id=f"{evidence.evidence_id}-chunk-1",
                evidence_id=evidence.evidence_id,
                chunk_id="1",
                text=f"{evidence.content} — chunk 1",
                thread_id=thread_id,
                resource_refs=list(evidence.resource_refs),
                tool_name=evidence.provenance.tool_name,
            ),
        ]


class FakeLexicalIndex:
    def __init__(self):
        self.documents = None
        self.upsert_calls = 0

    async def upsert(self, *, documents):
        self.documents = documents
        self.upsert_calls += 1

    async def search(self, **kwargs):
        raise AssertionError("Search is outside the indexing path.")


def make_indexer(
    *,
    builder=None,
    index=None,
):
    lexical_index = index or FakeLexicalIndex()
    factory_calls = []

    def lexical_index_factory(workspace_root):
        factory_calls.append(workspace_root)
        return lexical_index

    indexer = LexicalIndexer(
        document_builder=builder or FakeDocumentBuilder(),
        lexical_index_factory=lexical_index_factory,
    )

    return indexer, lexical_index, factory_calls


@pytest.mark.asyncio
async def test_indexes_all_chunks_in_one_upsert():
    indexer, lexical_index, factory_calls = make_indexer()

    result = await indexer.index_evidence(
        evidence_records=[make_evidence()],
        thread_id="thread-1",
        workspace_root="/workspace/repo",
    )

    assert result.evidence_count == 1
    assert result.document_count == 2

    assert [
        document.document_id
        for document in lexical_index.documents
    ] == [
        "evidence-1-chunk-0",
        "evidence-1-chunk-1",
    ]

    assert [
        document.text
        for document in lexical_index.documents
    ] == [
        "Evidence content — chunk 0",
        "Evidence content — chunk 1",
    ]

    assert all(
        document.thread_id == "thread-1"
        for document in lexical_index.documents
    )

    assert lexical_index.upsert_calls == 1
    assert factory_calls == ["/workspace/repo"]


@pytest.mark.asyncio
async def test_indexes_multiple_evidence_records_in_one_batch():
    indexer, lexical_index, _ = make_indexer()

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
    assert len(lexical_index.documents) == 4
    assert lexical_index.upsert_calls == 1


@pytest.mark.asyncio
async def test_empty_evidence_does_not_create_index():
    indexer, lexical_index, factory_calls = make_indexer()

    result = await indexer.index_evidence(
        evidence_records=[],
        thread_id="thread-1",
        workspace_root="/workspace/repo",
    )

    assert result.evidence_count == 0
    assert result.document_count == 0
    assert factory_calls == []
    assert lexical_index.upsert_calls == 0


@pytest.mark.asyncio
async def test_invalid_evidence_item_is_rejected():
    indexer, lexical_index, factory_calls = make_indexer()

    with pytest.raises(TypeError, match="EvidenceRecord"):
        await indexer.index_evidence(
            evidence_records=["not-an-evidence-record"],
            thread_id="thread-1",
            workspace_root="/workspace/repo",
        )

    assert factory_calls == []
    assert lexical_index.upsert_calls == 0


@pytest.mark.asyncio
async def test_builder_returning_no_documents_is_rejected():
    class EmptyDocumentBuilder:
        def build(self, *, thread_id, evidence):
            return []

    indexer, lexical_index, factory_calls = make_indexer(
        builder=EmptyDocumentBuilder(),
    )

    with pytest.raises(
        LexicalIndexerError,
        match="produced no SearchDocuments",
    ):
        await indexer.index_evidence(
            evidence_records=[make_evidence()],
            thread_id="thread-1",
            workspace_root="/workspace/repo",
        )

    assert factory_calls == []
    assert lexical_index.upsert_calls == 0


@pytest.mark.asyncio
async def test_builder_evidence_identity_mismatch_is_rejected():
    class MismatchedDocumentBuilder:
        def build(self, *, thread_id, evidence):
            return [
                SearchDocument(
                    document_id="document-1",
                    evidence_id="different-evidence",
                    text="Evidence content",
                    thread_id=thread_id,
                    tool_name="run_terminal",
                )
            ]

    indexer, lexical_index, factory_calls = make_indexer(
        builder=MismatchedDocumentBuilder(),
    )

    with pytest.raises(
        LexicalIndexerError,
        match="evidence_id does not match",
    ):
        await indexer.index_evidence(
            evidence_records=[make_evidence()],
            thread_id="thread-1",
            workspace_root="/workspace/repo",
        )

    assert factory_calls == []
    assert lexical_index.upsert_calls == 0


@pytest.mark.asyncio
async def test_builder_thread_mismatch_is_rejected():
    class MismatchedThreadBuilder:
        def build(self, *, thread_id, evidence):
            return [
                SearchDocument(
                    document_id="document-1",
                    evidence_id=evidence.evidence_id,
                    text="Evidence content",
                    thread_id="different-thread",
                    tool_name="run_terminal",
                )
            ]

    indexer, lexical_index, factory_calls = make_indexer(
        builder=MismatchedThreadBuilder(),
    )

    with pytest.raises(
        LexicalIndexerError,
        match="thread_id does not match",
    ):
        await indexer.index_evidence(
            evidence_records=[make_evidence()],
            thread_id="thread-1",
            workspace_root="/workspace/repo",
        )

    assert factory_calls == []
    assert lexical_index.upsert_calls == 0


@pytest.mark.asyncio
async def test_duplicate_document_ids_are_rejected():
    class DuplicateDocumentBuilder:
        def build(self, *, thread_id, evidence):
            return [
                SearchDocument(
                    document_id="duplicate",
                    evidence_id=evidence.evidence_id,
                    chunk_id="0",
                    text="First chunk",
                    thread_id=thread_id,
                    tool_name="run_terminal",
                ),
                SearchDocument(
                    document_id="duplicate",
                    evidence_id=evidence.evidence_id,
                    chunk_id="1",
                    text="Second chunk",
                    thread_id=thread_id,
                    tool_name="run_terminal",
                ),
            ]

    indexer, lexical_index, factory_calls = make_indexer(
        builder=DuplicateDocumentBuilder(),
    )

    with pytest.raises(
        LexicalIndexerError,
        match="duplicate document_id",
    ):
        await indexer.index_evidence(
            evidence_records=[make_evidence()],
            thread_id="thread-1",
            workspace_root="/workspace/repo",
        )

    assert factory_calls == []
    assert lexical_index.upsert_calls == 0


@pytest.mark.asyncio
async def test_invalid_thread_scope_is_rejected_before_index_creation():
    indexer, lexical_index, factory_calls = make_indexer()

    with pytest.raises(ValueError, match="thread_id"):
        await indexer.index_evidence(
            evidence_records=[make_evidence()],
            thread_id="   ",
            workspace_root="/workspace/repo",
        )

    assert factory_calls == []
    assert lexical_index.upsert_calls == 0


@pytest.mark.asyncio
async def test_empty_workspace_scope_is_rejected():
    indexer, lexical_index, factory_calls = make_indexer()

    with pytest.raises(ValueError, match="workspace_root"):
        await indexer.index_evidence(
            evidence_records=[make_evidence()],
            thread_id="thread-1",
            workspace_root=" ",
        )

    assert factory_calls == []
    assert lexical_index.upsert_calls == 0


@pytest.mark.asyncio
async def test_index_failure_does_not_mutate_evidence():
    class FailingLexicalIndex(FakeLexicalIndex):
        async def upsert(self, *, documents):
            raise RuntimeError("simulated lexical index failure")

    evidence = make_evidence()
    original_data = evidence.model_dump()

    failing_index = FailingLexicalIndex()
    indexer, _, _ = make_indexer(index=failing_index)

    with pytest.raises(
        RuntimeError,
        match="simulated lexical index failure",
    ):
        await indexer.index_evidence(
            evidence_records=[evidence],
            thread_id="thread-1",
            workspace_root="/workspace/repo",
        )

    assert evidence.model_dump() == original_data
    assert failing_index.upsert_calls == 0