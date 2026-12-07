from agents.terminal.retrieval.dense_retriever.dense_lancedb import (
    LanceDBConfig,
    LanceDBDenseIndex,
)


class FakeArrowResult:
    def __init__(self, rows):
        self.rows = rows

    def to_pylist(self):
        return self.rows


class FakeSearchQuery:
    def __init__(self, rows):
        self.rows = rows
        self.filter_expression = None
        self.prefilter = None
        self.limit_value = None

    def metric(self, value):
        assert value == "cosine"
        return self

    def where(self, expression, *, prefilter):
        self.filter_expression = expression
        self.prefilter = prefilter
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    def to_arrow(self):
        return FakeArrowResult(self.rows)


class FakeTable:
    def __init__(self, rows):
        self.rows = rows
        self.query = None

    def search(self, vector, *, vector_column_name):
        assert vector_column_name == "vector"
        self.query = FakeSearchQuery(self.rows)
        return self.query


def test_search_applies_thread_resource_and_tool_filters_before_limit(tmp_path):
    table = FakeTable(
        rows=[
            {
                "document_id": "document-1",
                "evidence_id": "evidence-1",
                "_distance": 0.15,
            }
        ]
    )

    index = object.__new__(LanceDBDenseIndex)
    index.config = LanceDBConfig(
        db_path=tmp_path,
        vector_dimension=2,
    )
    index._get_table = lambda: table

    hits = index._search_sync(
        thread_id="thread-1",
        query_vector=[0.6, 0.8],
        limit=5,
        resource_refs=["resource-a", "resource-b"],
        tool_name="run_terminal",
    )

    assert table.query.filter_expression == (
        "thread_id = 'thread-1' "
        "AND array_has_all(resource_refs, ['resource-a', 'resource-b']) "
        "AND tool_name = 'run_terminal'"
    )
    assert table.query.prefilter is True
    assert table.query.limit_value == 5

    assert len(hits) == 1
    assert hits[0].document_id == "document-1"
    assert hits[0].evidence_id == "evidence-1"
    assert hits[0].score == 0.85
    assert hits[0].rank == 1
