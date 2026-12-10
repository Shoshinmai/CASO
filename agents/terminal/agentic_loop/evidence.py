from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from agents.terminal.evidence.models import (
    EvidenceProvenance,
    EvidenceRecord,
    EvidenceSourceType,
)
from agents.terminal.evidence.sqlite_store import (
    get_workspace_evidence_store,
)
from agents.terminal.observer.agentic_loop_observation_models import (
    ToolExecutionOutcome,
    ToolResultRecord,
)


def build_agentic_loop_evidence(
    *,
    tool_result: ToolResultRecord,
    raw_result: Any,
) -> EvidenceRecord | None:
    """Build authoritative Evidence from an original capability result."""

    # A capability that was not executed or raised an exception
    # does not produce a successful tool-result EvidenceRecord.
    if tool_result.outcome != ToolExecutionOutcome.RETURNED:
        return None

    payload = _json_compatible(raw_result)

    result_state = (
        "empty"
        if _is_empty_payload(payload)
        else "non_empty"
    )

    if isinstance(raw_result, str):
        content = raw_result.strip()
    else:
        content = json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )

    structured_data = (
        payload
        if isinstance(payload, dict)
        else {"value": payload}
    )

    return EvidenceRecord(
        evidence_id=str(uuid4()),
        content=content,
        structured_data=structured_data,
        provenance=EvidenceProvenance(
            source_type=EvidenceSourceType.TOOL_RESULT,
            tool_name=tool_result.tool_name,
            source_identifier=(
                tool_result.action_signature
                or f"{tool_result.tool_name}:{tool_result.sequence}"
            ),
            metadata={
                "source": "agentic_loop",
                "sequence": tool_result.sequence,
                "action_signature": tool_result.action_signature,
                "outcome": tool_result.outcome.value,
                "completeness": tool_result.completeness.value,
                "artifact_storage_status": (
                    tool_result.storage_status.value
                ),
                "result_state": result_state,
            },
        ),
        resource_refs=_extract_resource_refs(
            tool_name=tool_result.tool_name,
            payload=payload,
        ),
        artifact_ref=tool_result.artifact_id,
    )


async def retain_agentic_loop_evidence(
    *,
    thread_id: str | None,
    workspace_root: str | Path | None,
    tool_result: ToolResultRecord,
    raw_result: Any,
) -> EvidenceRecord | None:
    """Create Evidence and retain it in the correct workspace/thread."""

    evidence = build_agentic_loop_evidence(
        tool_result=tool_result,
        raw_result=raw_result,
    )

    if evidence is None:
        return None

    if not isinstance(thread_id, str) or not thread_id.strip():
        raise ValueError(
            "A thread_id is required to retain agentic-loop Evidence."
        )

    evidence_store = get_workspace_evidence_store(workspace_root)

    await evidence_store.add(
        thread_id,
        evidence,
    )

    return evidence


def _json_compatible(value: Any) -> Any:
    """Convert capability output into a JSON-compatible representation."""

    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")

    try:
        rendered = json.dumps(
            value,
            ensure_ascii=False,
            default=str,
        )
        return json.loads(rendered)

    except (TypeError, ValueError, OverflowError):
        return {
            "unserializable_result": repr(value),
        }


def _extract_resource_refs(
    *,
    tool_name: str,
    payload: Any,
) -> list[str]:
    """Extract resource identifiers only from known structured fields."""

    if not isinstance(payload, dict):
        return []

    candidates: list[str] = []

    if tool_name == "search_files":
        matches = payload.get("matches", [])

        if isinstance(matches, list):
            for match in matches:
                if not isinstance(match, dict):
                    continue

                path = match.get("path")

                if isinstance(path, str) and path.strip():
                    candidates.append(path.strip())

    elif tool_name == "list_directory":
        root = payload.get("resolved_path")

        entries = [
            *payload.get("directories", []),
            *payload.get("files", []),
        ]

        if isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, str) or not entry.strip():
                    continue

                entry_path = Path(entry)

                if entry_path.is_absolute():
                    candidates.append(str(entry_path))

                elif isinstance(root, str) and root.strip():
                    candidates.append(
                        str(Path(root) / entry_path)
                    )

    else:
        explicit_refs = payload.get("resource_refs")

        if isinstance(explicit_refs, list):
            candidates.extend(
                value.strip()
                for value in explicit_refs
                if isinstance(value, str) and value.strip()
            )

    return list(dict.fromkeys(candidates))

def _is_empty_payload(value: Any) -> bool:
    """Classify genuinely empty top-level capability results."""

    if value is None:
        return True

    if isinstance(value, str):
        return not value.strip()

    if isinstance(value, (dict, list, tuple)):
        return len(value) == 0

    return False