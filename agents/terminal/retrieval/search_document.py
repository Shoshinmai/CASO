import hashlib
import json
from typing import Any

from agents.terminal.evidence.models import EvidenceRecord

from .models import SearchDocument


class DeterministicSearchDocumentBuilder:
    """
    Deterministically converts retained EvidenceRecord objects into
    retrieval-oriented SearchDocuments.

    The builder does not:
    - call an LLM,
    - generate embeddings,
    - access an index,
    - mutate EvidenceRecord.
    """

    def __init__(
        self,
        *,
        max_chunk_chars: int = 6_000,
        max_total_searchable_chars: int = 48_000,
    ) -> None:
        if max_chunk_chars < 128:
            raise ValueError("max_chunk_chars must be at least 128.")

        if max_total_searchable_chars < max_chunk_chars:
            raise ValueError(
                "max_total_searchable_chars must be at least max_chunk_chars."
            )

        self.max_chunk_chars = max_chunk_chars
        self.max_total_searchable_chars = max_total_searchable_chars

    def build(
        self,
        *,
        thread_id: str,
        evidence: EvidenceRecord,
    ) -> list[SearchDocument]:
        if not thread_id:
            raise ValueError("thread_id cannot be empty.")

        if evidence.provenance.metadata.get("result_state") == "empty":
            return []

        prefix, body = self._build_search_text(evidence)

        if not body.strip():
            return []

        prefix_overhead = len(prefix) + 2
        available_body_chars = self.max_chunk_chars - prefix_overhead

        if available_body_chars < 1:
            raise ValueError("The source-tool prefix exceeds max_chunk_chars.")

        chunks = self._split_text(
            body,
            max_chars=available_body_chars,
        )

        selected_chunks: list[str] = []
        remaining_chars = self.max_total_searchable_chars
        truncated = False

        for chunk in chunks:
            body_budget = min(
                available_body_chars,
                remaining_chars - prefix_overhead,
            )

            if body_budget <= 0:
                truncated = True
                break

            selected = chunk[:body_budget]

            if not selected.strip():
                truncated = True
                break

            selected_chunks.append(selected)
            remaining_chars -= len(prefix) + 2 + len(selected)

            if len(selected) < len(chunk):
                truncated = True
                break

        if len(selected_chunks) < len(chunks):
            truncated = True

        base_metadata = self._build_metadata(evidence)
        documents: list[SearchDocument] = []

        for index, chunk in enumerate(selected_chunks):
            chunk_id = str(index)

            document_id = self._build_document_id(
                thread_id=thread_id,
                evidence_id=evidence.evidence_id,
                chunk_id=chunk_id,
            )

            metadata = {
                **base_metadata,
                "chunk_index": index,
                "chunk_count": len(selected_chunks),
                "search_projection": {
                    "max_total_searchable_chars": (self.max_total_searchable_chars),
                    "truncated": truncated,
                },
            }

            documents.append(
                SearchDocument(
                    document_id=document_id,
                    evidence_id=evidence.evidence_id,
                    chunk_id=chunk_id,
                    text=f"{prefix}\n\n{chunk}",
                    thread_id=thread_id,
                    resource_refs=list(evidence.resource_refs),
                    tool_name=evidence.provenance.tool_name,
                    metadata=metadata,
                )
            )

        return documents

    @staticmethod
    def _build_document_id(
        *,
        thread_id: str,
        evidence_id: str,
        chunk_id: str,
    ) -> str:
        canonical = f"{thread_id}:" f"{evidence_id}:" f"{chunk_id}"

        return hashlib.sha256(
            canonical.encode("utf-8"),
        ).hexdigest()

    @staticmethod
    def _build_metadata(
        evidence: EvidenceRecord,
    ) -> dict[str, Any]:
        provenance = evidence.provenance

        return {
            "source_type": provenance.source_type.value,
            "attempt": provenance.attempt,
            "source_identifier": provenance.source_identifier,
            "artifact_ref": evidence.artifact_ref,
            "provenance_metadata": dict(
                provenance.metadata,
            ),
        }

    def _build_search_text(
        self,
        evidence: EvidenceRecord,
    ) -> tuple[str, str]:
        prefix = f"Source Tool:\n{evidence.provenance.tool_name}"

        sections: list[str] = []

        if evidence.resource_refs:
            sections.append(
                self._format_resource_refs(
                    evidence.resource_refs,
                )
            )

        structured = evidence.structured_data

        if self._is_canonical_structured_content(
            evidence.content,
            structured,
        ):
            structured_text = self._format_structured_data(
                structured,
            )

            if not structured_text:
                structured_text = json.dumps(
                    structured,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                    default=str,
                )

            if structured_text:
                sections.append(structured_text)

        else:
            content = evidence.content.strip()

            if content:
                sections.append(f"Evidence:\n{content}")

        body = "\n\n".join(section for section in sections if section.strip())
        return prefix, body

    @staticmethod
    def _is_canonical_structured_content(
        content: str,
        structured_data: dict[str, Any],
    ) -> bool:
        try:
            parsed = json.loads(content)
        except (TypeError, ValueError):
            return False

        return parsed == structured_data

    def _format_structured_data(
        self,
        data: dict[str, Any],
    ) -> str:
        sections: list[str] = []

        self._append_facts(
            sections,
            data.get("facts"),
        )

        self._append_resources(
            sections,
            data.get("resources"),
        )

        self._append_execution(
            sections,
            data.get("execution"),
        )

        self._append_artifact(
            sections,
            data.get("artifact"),
        )

        return "\n\n".join(
            sections,
        )

    @staticmethod
    def _format_resource_refs(
        resource_refs: list[str],
    ) -> str:
        lines = [
            "Resources:",
        ]

        lines.extend(f"- {resource}" for resource in resource_refs if resource.strip())

        return "\n".join(lines)

    @staticmethod
    def _append_facts(
        sections: list[str],
        facts: Any,
    ) -> None:
        if not isinstance(facts, list):
            return

        lines: list[str] = [
            "Facts:",
        ]

        for fact in facts:
            if not isinstance(fact, dict):
                continue

            statement = str(
                fact.get(
                    "statement",
                    "",
                )
            ).strip()

            source = str(
                fact.get(
                    "source",
                    "",
                )
            ).strip()

            if not statement:
                continue

            if source:
                lines.append(
                    f"- {statement} (source: {source})",
                )
            else:
                lines.append(
                    f"- {statement}",
                )

        if len(lines) > 1:
            sections.append(
                "\n".join(lines),
            )

    @staticmethod
    def _append_resources(
        sections: list[str],
        resources: Any,
    ) -> None:
        if not isinstance(resources, list):
            return

        lines: list[str] = [
            "Discovered Resources:",
        ]

        for resource in resources:
            if not isinstance(resource, dict):
                continue

            resource_type = str(
                resource.get(
                    "type",
                    "",
                )
            ).strip()

            identifier = str(
                resource.get(
                    "identifier",
                    "",
                )
            ).strip()

            if not identifier:
                continue

            if resource_type:
                lines.append(
                    f"- {resource_type}: {identifier}",
                )
            else:
                lines.append(
                    f"- {identifier}",
                )

        if len(lines) > 1:
            sections.append(
                "\n".join(lines),
            )

    @staticmethod
    def _append_execution(
        sections: list[str],
        execution: Any,
    ) -> None:
        if not isinstance(execution, dict):
            return

        lines: list[str] = [
            "Execution:",
        ]

        ordered_fields = (
            "success",
            "progress_made",
            "message",
            "return_code",
            "stdout",
            "stderr",
        )

        for field_name in ordered_fields:
            if field_name not in execution:
                continue

            value = execution[field_name]

            if value in (
                None,
                "",
            ):
                continue

            label = field_name.replace(
                "_",
                " ",
            ).title()

            lines.append(
                f"{label}: {value}",
            )

        if len(lines) > 1:
            sections.append(
                "\n".join(lines),
            )

    @staticmethod
    def _append_artifact(
        sections: list[str],
        artifact: Any,
    ) -> None:
        if not isinstance(artifact, dict):
            return

        artifact_type = str(
            artifact.get(
                "artifact_type",
                "",
            )
        ).strip()

        summary = str(
            artifact.get(
                "summary",
                "",
            )
        ).strip()

        lines = [
            "Artifact:",
        ]

        if artifact_type:
            lines.append(
                f"Type: {artifact_type}",
            )

        if summary:
            lines.append(
                f"Summary: {summary}",
            )

        if len(lines) > 1:
            sections.append(
                "\n".join(lines),
            )

    def _split_text(
        self,
        text: str,
        *,
        max_chars: int,
    ) -> list[str]:
        """Split by paragraphs first, then by lines and bounded text."""

        chunks: list[str] = []
        current: list[str] = []

        def flush() -> None:
            if current:
                chunks.append("\n\n".join(current))
                current.clear()

        for paragraph in text.split("\n\n"):
            if not paragraph:
                continue

            if len(paragraph) > max_chars:
                flush()
                chunks.extend(
                    self._split_long_paragraph(
                        paragraph,
                        max_chars=max_chars,
                    )
                )
                continue

            candidate = "\n\n".join([*current, paragraph])

            if len(candidate) <= max_chars:
                current.append(paragraph)
            else:
                flush()
                current.append(paragraph)

        flush()
        return chunks

    def _split_long_paragraph(
        self,
        paragraph: str,
        *,
        max_chars: int,
    ) -> list[str]:
        chunks: list[str] = []
        current: list[str] = []

        def flush() -> None:
            if current:
                chunks.append("\n".join(current))
                current.clear()

        for line in paragraph.splitlines() or [paragraph]:
            if len(line) > max_chars:
                flush()
                chunks.extend(
                    self._split_long_line(
                        line,
                        max_chars=max_chars,
                    )
                )
                continue

            candidate = "\n".join([*current, line])

            if len(candidate) <= max_chars:
                current.append(line)
            else:
                flush()
                current.append(line)

        flush()
        return chunks

    @staticmethod
    def _split_long_line(
        line: str,
        *,
        max_chars: int,
    ) -> list[str]:
        """Split oversized lines without discarding their original characters."""

        chunks: list[str] = []
        start = 0

        while start < len(line):
            end = min(start + max_chars, len(line))

            if end < len(line):
                boundary = line.rfind(" ", start + 1, end)

                if boundary > start:
                    end = boundary + 1

            chunks.append(line[start:end])
            start = end

        return chunks
