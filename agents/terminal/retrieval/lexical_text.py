
import re


# Keep common code-identifier separators together during extraction.
_IDENTIFIER_PATTERN = re.compile(
    r"[^\W_]+(?:[_.$/\\:-][^\W_]+)*",
    flags=re.UNICODE,
)

_SEPARATOR_PATTERN = re.compile(r"[_.$/\\:-]+")
_CAMEL_BOUNDARY_PATTERN = re.compile(
    r"(?<=[a-z0-9])(?=[A-Z])"
)
_ACRONYM_BOUNDARY_PATTERN = re.compile(
    r"(?<=[A-Z])(?=[A-Z][a-z])"
)


def _identifier_parts(identifier: str) -> list[str]:
    """Split an identifier into searchable natural components."""
    parts: list[str] = []

    for segment in _SEPARATOR_PATTERN.split(identifier):
        if not segment:
            continue

        segment = _ACRONYM_BOUNDARY_PATTERN.sub(" ", segment)
        segment = _CAMEL_BOUNDARY_PATTERN.sub(" ", segment)

        parts.extend(
            part.casefold()
            for part in segment.split()
            if part
        )

    return parts


def normalize_lexical_text(text: str) -> str:
    """
    Produce a derived, FTS5-friendly representation of technical text.

    Original SearchDocument.text must remain unchanged.

    Identifiers containing separators or camel-case boundaries receive
    an additional compact token so both the complete identifier and
    its individual components can be searched.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string.")

    normalized_tokens: list[str] = []

    for match in _IDENTIFIER_PATTERN.finditer(text):
        identifier = match.group(0)
        parts = _identifier_parts(identifier)

        if not parts:
            continue

        has_identifier_structure = (
            bool(_SEPARATOR_PATTERN.search(identifier))
            or len(parts) > 1
        )

        if has_identifier_structure:
            compact = "".join(parts)
            if compact:
                normalized_tokens.append(f"id{compact}")

        normalized_tokens.extend(parts)

    return " ".join(normalized_tokens)


def build_fts5_query(query: str) -> str:
    """
    Encode user input as literal FTS5 terms.

    Terms are OR-combined for recall. User-provided FTS5 operators,
    quotes, parentheses, wildcards, and punctuation are never copied
    into the MATCH expression.

    Quotation marks delimit input; they do not request phrase search.
    An empty or punctuation-only query produces an empty string.
    """
    if not isinstance(query, str):
        raise TypeError("query must be a string.")

    normalized = normalize_lexical_text(query)
    tokens = normalized.split()

    if not tokens:
        return ""

    # Normalization emits only alphanumeric tokens. Quoting each term
    # prevents FTS5 operators from being interpreted as query syntax.
    return " OR ".join(f'"{token}"' for token in tokens)