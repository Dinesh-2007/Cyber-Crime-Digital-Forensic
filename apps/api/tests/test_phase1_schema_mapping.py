from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from rapidfuzz import fuzz

from app.services.field_mapping import (
    DEFAULT_REGISTRY,
    apply_mapping_template,
    build_mapping_template_dict,
    match_mapping_template,
    suggest_field_mapping,
    suggest_schema_mappings,
)
from app.services.parsing import (
    CATEGORY_CDR,
    CATEGORY_FINANCIAL_RECORD,
    CATEGORY_NETWORK_AUTH_LOG,
    CATEGORY_STRUCTURED_COMMUNICATION,
    EvidenceParseError,
    OcrUnavailableError,
    decode_text,
    detect_encoding,
    detect_evidence_category,
    extract_structured_records,
    parse_evidence,
    parse_image_ocr,
    validate_file_signature,
)
from app.services.schema_discovery import DiscoveredField, discover_schema

REPO_ROOT = Path(__file__).resolve().parents[3]
SYNTH_DIR = REPO_ROOT / "data" / "phase1_synthetic"


def _load_synth(name: str) -> bytes:
    path = SYNTH_DIR / name
    assert path.exists(), f"Missing synthetic dataset: {path}"
    return path.read_bytes()


def test_encoding_detection_and_category_classification():
    utf8_bytes = "timestamp,email\n2026-01-01T00:00:00Z,a@example.test\n".encode("utf-8")
    enc, conf = detect_encoding(utf8_bytes)
    assert enc == "utf-8"
    assert conf == 1.0

    bom_bytes = "\ufeffcol1,col2\nval1,val2\n".encode("utf-8-sig")
    text, enc_bom, _ = decode_text(bom_bytes)
    assert enc_bom == "utf-8-sig"
    assert text.startswith("col1,col2")

    latin_bytes = "note,city\nCaf\xe9 transfer,M\xfcnchen\n".encode("latin-1")
    decoded, enc_lat, _ = decode_text(latin_bytes)
    assert "Caf" in decoded
    assert enc_lat != ""

    assert detect_evidence_category("cdr_export.xlsx", columns=["calling_number", "called_number", "cell_tower_id"]) == CATEGORY_CDR
    assert detect_evidence_category("lanl_auth.csv", columns=["source_user", "dest_computer", "logon_type", "src_ip"]) == CATEGORY_NETWORK_AUTH_LOG
    assert detect_evidence_category("paysim.csv", columns=["txn_id", "amount", "currency", "bank_account"]) == CATEGORY_FINANCIAL_RECORD
    assert detect_evidence_category("chat.csv", columns=["conversation_id", "message_id", "message_text", "sender"]) == CATEGORY_STRUCTURED_COMMUNICATION


def test_xml_parsing_preserves_tags_attributes_and_blocks_xxe():
    xml_bytes = _load_synth("incident_records.xml")
    parsed = parse_evidence("incident_records.xml", xml_bytes)
    assert parsed.parser_name == "xml"
    assert len(parsed.chunks) == 2
    assert len(parsed.structured_records) == 2

    rec0 = parsed.structured_records[0]
    assert rec0["@id"] == "REC-XML-1"
    assert rec0["@channel"] == "WHATSAPP"
    assert rec0["Actor.@email"] == "xml.sender@example.test"
    assert rec0["Network.@src_ip"] == "198.51.100.120"
    assert rec0["Financial.@txn_id"] == "TXN-XML-7001"
    assert rec0["CustomMeta.@xml_audit_tag"] == "forensic-xml-attr-check"

    xxe_payload = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><root>&xxe;</root>'
    with pytest.raises(EvidenceParseError):
        parse_evidence("xxe.xml", xxe_payload)


def test_schema_discovery_scales_across_5_20_50_105_fields_json_and_xml():
    for filename, expected_fields, expected_rows in [
        ("csv_5_fields.csv", 5, 4),
        ("xlsx_20_fields.xlsx", 20, 3),
        ("csv_50_fields.csv", 50, 4),
        ("csv_105_fields.csv", 105, 5),
        ("xlsx_105_fields.xlsx", 105, 5),
    ]:
        schema = discover_schema(filename, _load_synth(filename))
        assert schema.field_count == expected_fields, filename
        assert schema.record_count == expected_rows, filename
        assert len(schema.fields) == expected_fields, filename
        assert len(schema.sample_records) <= 5
        assert len(schema.schema_fingerprint) == 64

    # Deterministic schema fingerprint across repeated calls
    s1 = discover_schema("csv_105_fields.csv", _load_synth("csv_105_fields.csv"))
    s2 = discover_schema("csv_105_fields.csv", _load_synth("csv_105_fields.csv"))
    assert s1.schema_fingerprint == s2.schema_fingerprint
    assert "telemetry_dim_001" in s1.unknown_fields
    assert "telemetry_dim_090" in s1.unknown_fields

    # Deeply nested JSON preserves nested dot paths
    json_schema = discover_schema("nested_telemetry.json", _load_synth("nested_telemetry.json"))
    json_paths = {f.field_path for f in json_schema.fields}
    assert "actor.identity.email" in json_paths
    assert "actor.device.hardware.mac_address" in json_paths
    assert "network.source.ip" in json_paths
    assert "geo.coordinates.lat" in json_paths
    assert "custom_extensions.risk_band" in json_paths
    assert all(f.source_kind == "JSON_FIELD" for f in json_schema.fields)

    # XML with attributes preserves XML_ATTRIBUTE & XML_TAG kinds
    xml_schema = discover_schema("incident_records.xml", _load_synth("incident_records.xml"))
    attr_paths = {f.field_path for f in xml_schema.fields if f.source_kind == "XML_ATTRIBUTE"}
    assert "@id" in attr_paths
    assert "Network.@src_ip" in attr_paths
    assert "CustomMeta.@xml_audit_tag" in attr_paths
    assert "ISO_8601_Z" in xml_schema.detected_timestamp_formats


def test_field_mapping_rapidfuzz_ambiguity_never_auto_approves_and_preserves_unknowns():
    # RapidFuzz similarity alone must suggest with PENDING_REVIEW, never auto-approve
    fuzzy_field = DiscoveredField(
        field_name="calling_numbr",
        field_path="calling_numbr",
        source_format="csv",
        inferred_type="phone",
        sample_values=["+919876510001", "+919876520002"],
        missing_count=0,
        unique_count=2,
        total_count=2,
        identifier_hints=["PHONE"],
    )
    assert 72 < fuzz.ratio("calling_numbr", "calling_number") < 100
    suggestion = suggest_field_mapping(fuzzy_field, evidence_category=CATEGORY_CDR)
    assert suggestion.suggested_canonical_field == "CALLER"
    assert suggestion.status == "PENDING_REVIEW"
    assert suggestion.ambiguous is True
    assert suggestion.requires_confirmation is True
    assert suggestion.canonical_field is None  # not auto-approved

    # Inherently ambiguous headers in edge_cases_ambiguous.csv must NEVER auto-approve
    ambiguous_schema = discover_schema("edge_cases_ambiguous.csv", _load_synth("edge_cases_ambiguous.csv"))
    suggestions = suggest_schema_mappings(ambiguous_schema)
    by_name = {item.source_field: item for item in suggestions}

    assert by_name["address"].status == "PENDING_REVIEW"
    assert by_name["address"].requires_confirmation is True
    assert by_name["address"].canonical_field is None

    for generic_col in ["id", "address", "source", "target", "code", "date"]:
        item = by_name[generic_col]
        assert item.status in {"PENDING_REVIEW", "UNMAPPED", "SUGGESTED"}, generic_col
        assert item.status not in {"APPROVED", "CONFIRMED"}, generic_col
        if item.status == "PENDING_REVIEW":
            assert item.requires_confirmation is True
            assert item.ambiguous is True
            assert item.canonical_field is None

    # Unknown custom fields stay UNMAPPED and preserved as raw attributes
    for unknown_col in ["x_analyst_bucket", "x_model_score"]:
        item = by_name[unknown_col]
        assert item.status == "UNMAPPED"
        assert item.is_unknown is True
        assert item.preserve_as_raw_attribute is True
        assert item.canonical_field is None

    # Context-sensitive group_id outside communication context should require confirmation
    group_field = DiscoveredField(
        field_name="group_id",
        field_path="group_id",
        source_format="csv",
        inferred_type="string",
        sample_values=["GRP-100"],
        missing_count=0,
        unique_count=1,
        total_count=1,
    )
    group_sugg = suggest_field_mapping(group_field, evidence_category=CATEGORY_FINANCIAL_RECORD)
    assert group_sugg.status == "PENDING_REVIEW"
    assert group_sugg.requires_confirmation is True


def test_reusable_mapping_template_creation_matching_and_application():
    schema = discover_schema("csv_5_fields.csv", _load_synth("csv_5_fields.csv"))
    suggestions = suggest_schema_mappings(schema)
    approved_entries = [
        {
            "source_field": s.source_field,
            "canonical_field": s.suggested_canonical_field or "STATUS",
            "status": "APPROVED",
        }
        for s in suggestions
    ]
    tpl = build_mapping_template_dict(
        "5-Field Standard",
        approved_entries,
        source_format="csv",
        evidence_category=schema.evidence_category,
        schema_fingerprint=schema.schema_fingerprint,
    )
    best, score = match_mapping_template(schema, [tpl])
    assert best is not None
    assert score == 1.0

    applied = apply_mapping_template(schema, tpl["field_mappings"])
    assert all(item.status == "APPROVED" for item in applied)
    assert all(item.template_applied is True for item in applied)
    assert DEFAULT_REGISTRY.get("SOURCE_IP") is not None


def test_benchmark_subsets_parse_and_discover_without_data_loss():
    for fname in [
        "cert_insider_threat_subset.csv",
        "lanl_auth_flows_subset.csv",
        "paysim_transfers_subset.csv",
        "unsw_nb15_flows_subset.csv",
    ]:
        data = _load_synth(fname)
        records, meta = extract_structured_records(fname, data)
        assert len(records) >= 3, fname
        assert meta["encoding"]
        schema = discover_schema(fname, data)
        assert schema.field_count == len(records[0]), fname


def test_local_image_ocr_validation_and_structured_unavailable_error(monkeypatch):
    img = Image.new("RGB", (420, 120), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 40), "TXN-OCR-9001 victim@ocr.test 192.0.2.55", fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    sig = validate_file_signature("receipt_ocr.png", png_bytes)
    assert sig["valid"] is True

    spoofed = validate_file_signature("fake.png", b"not a png")
    assert spoofed["valid"] is False
    assert spoofed["code"] == "EVIDENCE_SIGNATURE_MISMATCH"

    # Run actual RapidOCR / PaddleOCR path (or verify structured warning if engine unavailable in env)
    parsed = parse_image_ocr("receipt_ocr.png", png_bytes, strict=False)
    assert parsed.evidence_category == "IMAGE_OCR"

    # When OCR engine is forced unavailable, strict=True raises OcrUnavailableError
    import app.services.parsing as parsing_mod

    def _unavailable(_arr):
        raise OcrUnavailableError("OCR_ENGINE_UNAVAILABLE", "Local OCR unavailable in test.")

    monkeypatch.setattr(parsing_mod, "_run_local_ppocr", _unavailable)
    with pytest.raises(OcrUnavailableError) as exc_info:
        parse_image_ocr("receipt_ocr.png", png_bytes, strict=True)
    assert exc_info.value.code == "OCR_ENGINE_UNAVAILABLE"

    graceful = parse_image_ocr("receipt_ocr.png", png_bytes, strict=False)
    assert graceful.chunks == []
    assert graceful.warning
