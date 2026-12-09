from app.services.extraction import extract_entities


def test_extracts_required_entity_types_and_nested_transaction():
    text = "Email victim@example.test called +91 98765 43210 at 2025-03-18T09:03:00+05:30; IP 192.0.2.15; https://shop.example/pay?id=TXN1001"
    found = extract_entities(text)
    actual = {(item.entity_type, item.canonical_value) for item in found}
    assert ("EMAIL", "victim@example.test") in actual
    assert ("PHONE", "+919876543210") in actual
    assert ("IPV4", "192.0.2.15") in actual
    assert ("URL", "https://shop.example/pay?id=TXN1001") in actual
    assert ("TRANSACTION_ID", "TXN1001") in actual
    assert not any(item.entity_type == "PHONE" and item.raw_value.startswith("2025-") for item in found)


def test_invalid_ip_is_not_emitted_and_duplicate_occurrences_keep_offsets():
    found = extract_entities("bad 999.0.0.1; user@example.test then user@example.test")
    assert not any(item.entity_type == "IPV4" for item in found)
    emails = [item for item in found if item.entity_type == "EMAIL"]
    assert len(emails) == 2
    assert emails[0].start != emails[1].start


def test_all_six_types_preserve_offsets_and_ignore_non_id_words():
    text = (
        "2025-03-18 09:00:00 +05:30 reference: TXN1001 from 2001:0db8::1 "
        "via 192.0.2.15 email a@example.test phone +91 98765 43210 url https://example.test/p"
    )
    found = extract_entities(text)
    types = {item.entity_type for item in found}
    assert types == {"EMAIL", "PHONE", "IPV4", "IPV6", "URL", "TRANSACTION_ID"}
    assert not any(item.entity_type == "TRANSACTION_ID" and item.canonical_value == "REFERENCE" for item in found)
    for item in found:
        assert 0 <= item.start < item.end <= len(text)
        assert text[item.start : item.end] == item.raw_value
