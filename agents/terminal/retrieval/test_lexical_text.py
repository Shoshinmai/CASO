
import sqlite3

import pytest

from agents.terminal.retrieval.lexical_text import (
    build_fts5_query,
    normalize_lexical_text,
)


def search_fts5(documents: list[str], query: str) -> list[int]:
    connection = sqlite3.connect(":memory:")

    try:
        connection.execute(
            """
            CREATE VIRTUAL TABLE documents
            USING fts5(text, tokenize='unicode61')
            """
        )

        connection.executemany(
            "INSERT INTO documents(text) VALUES (?)",
            [(normalize_lexical_text(text),) for text in documents],
        )

        encoded_query = build_fts5_query(query)

        if not encoded_query:
            return []

        rows = connection.execute(
            """
            SELECT rowid
            FROM documents
            WHERE documents MATCH ?
            ORDER BY rank
            """,
            (encoded_query,),
        ).fetchall()

        return [row[0] for row in rows]

    finally:
        connection.close()


@pytest.mark.parametrize(
    "identifier",
    [
        "update_remaining_tasks",
        "TaskPlanManager",
        "updateRemainingTasks",
        "agents.terminal.evidence.sqlite_store",
        "runtime_critic_result_node.py",
        r"C:\workspace\src\file.py",
    ],
)
def test_normalization_preserves_searchable_identifier_components(
    identifier,
):
    normalized = normalize_lexical_text(identifier)
    print(normalized)
    assert normalized
    assert all(token.isalnum() for token in normalized.split())


def test_snake_case_identifier_is_retrievable_by_components():
    results = search_fts5(
        ["update_remaining_tasks"],
        "remaining tasks",
    )
    print(results)

    assert results == [1]


def test_camel_case_identifier_is_retrievable_by_components():
    results = search_fts5(
        ["TaskPlanManager"],
        "plan manager",
    )
    print(results)

    assert results == [1]


def test_dotted_identifier_is_retrievable_by_components():
    results = search_fts5(
        ["agents.terminal.evidence.sqlite_store"],
        "sqlite store",
    )
    print(results)

    assert results == [1]


def test_error_identifier_and_message_are_retrievable():
    results = search_fts5(
        [
            "EvidenceIndexConsistencyError: "
            "missing authoritative record"
        ],
        "authoritative EvidenceIndexConsistencyError",
    )
    print(results)

    assert results == [1]


@pytest.mark.parametrize(
    "query",
    [
        '"authoritative EvidenceRecord"',
        "foo::bar()",
        "--flag=value",
        "OR NOT NEAR",
        "unmatched \"quote",
        "parentheses ((( test",
        "* wildcard",
    ],
)
def test_punctuation_and_operator_like_queries_do_not_break_fts5(query):
    # An empty result is acceptable; parser errors are not.
    print(search_fts5(
        ["ordinary technical evidence"],
        query,
    ))
    search_fts5(
        ["ordinary technical evidence"],
        query,
    )


def test_empty_or_punctuation_only_query_is_empty():
    print(build_fts5_query(""))
    print(build_fts5_query("   "))
    print(build_fts5_query("::**()"))
    assert build_fts5_query("") == ""
    assert build_fts5_query("   ") == ""
    assert build_fts5_query("::**()") == ""


def test_query_encoder_quotes_terms_and_does_not_pass_operators():
    encoded = build_fts5_query("alpha OR beta")
    print(encoded)

    assert '"or"' in encoded
    assert " OR " in encoded
    assert encoded.startswith('"')
    assert encoded.endswith('"')
