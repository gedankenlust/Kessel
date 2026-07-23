"""Tests for privacy-safe, machine-readable evidence markers."""

from kessel.evidence import (
    EvidenceRef,
    display_source_name,
    evidence_marker,
    general_knowledge_marker,
    inventory_marker,
    is_general_knowledge,
    is_inventory_response,
    no_evidence_marker,
    parse_evidence,
    parse_no_evidence_question,
    strip_markers,
)


def test_evidence_round_trip_hides_private_path() -> None:
    ref = EvidenceRef(
        source="/documents/notes.pdf",
        index=3,
        chunk_id="chunk-4",
    )
    answer = f"Supported answer [K1]\n\n{evidence_marker(ref)}"

    assert parse_evidence(answer) == [ref]
    assert strip_markers(answer) == "Supported answer [K1]"
    assert display_source_name(ref.source) == "notes.pdf"


def test_no_evidence_and_general_markers() -> None:
    refused = f"No source answer.\n\n{no_evidence_marker('Who is Michael Jackson?')}"
    general = f"General answer.\n\n{general_knowledge_marker()}"

    assert parse_no_evidence_question(refused) == "Who is Michael Jackson?"
    assert strip_markers(refused) == "No source answer."
    assert is_general_knowledge(general)
    assert strip_markers(general) == "General answer."


def test_inventory_marker_is_internal() -> None:
    answer = f"One stored document.\n\n{inventory_marker()}"

    assert is_inventory_response(answer)
    assert strip_markers(answer) == "One stored document."
