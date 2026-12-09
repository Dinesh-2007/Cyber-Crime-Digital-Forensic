from app.services.normalization import normalize_email, normalize_ip, normalize_phone, normalize_transaction_id, normalize_url


def test_email_normalizes_case_and_rejects_malformed_value():
    assert normalize_email("  Analyst@Example.TEST ") == "analyst@example.test"
    assert normalize_email("not-an-address") is None


def test_indian_phone_normalizes_to_e164_when_unambiguous():
    assert normalize_phone("+91 (98765) 43210") == "+919876543210"
    assert normalize_phone("09876543210") == "+919876543210"
    assert normalize_phone("98765") is None


def test_ip_normalization_validates_and_compresses():
    assert normalize_ip("192.0.2.15") == ("IPV4", "192.0.2.15")
    assert normalize_ip("2001:0db8:0:0:0:0:0:1") == ("IPV6", "2001:db8::1")
    assert normalize_ip("999.0.0.1") is None


def test_url_keeps_query_and_removes_default_port():
    assert normalize_url("HTTPS://Example.Test:443/path?token=abc") == "https://example.test/path?token=abc"
    assert normalize_url("javascript:alert(1)") is None


def test_transaction_id_keeps_semantic_punctuation_and_normalizes_case():
    assert normalize_transaction_id("txn-1001") == "TXN-1001"
    assert normalize_transaction_id("UTR-UPI77881") == "UTR-UPI77881"
    assert normalize_transaction_id("reference") is None
    assert normalize_transaction_id("unknown") is None
