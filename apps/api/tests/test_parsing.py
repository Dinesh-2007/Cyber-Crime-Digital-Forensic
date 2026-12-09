from io import BytesIO

from openpyxl import Workbook

from app.services.parsing import extract_timestamps, parse_evidence


def test_text_parser_preserves_line_source_pointer_and_timestamp():
    parsed = parse_evidence("events.log", b"2025-03-18T09:03:00+05:30 event from 192.0.2.15\nsecond line\n")
    assert parsed.parser_name == "plain-text"
    assert parsed.chunks[0].line_start == 1
    assert parsed.chunks[0].observed_at is not None
    assert parsed.chunks[0].observed_at.isoformat() == "2025-03-18T03:33:00+00:00"


def test_csv_parser_preserves_row_and_header_mapping():
    parsed = parse_evidence("records.csv", b"time,email\n2025-03-18T09:03:00Z,user@example.test\n")
    assert parsed.chunks[0].row_number == 2
    assert "email: user@example.test" in parsed.chunks[0].text


def test_json_parser_retains_json_path():
    parsed = parse_evidence("records.json", b'{"events":[{"email":"user@example.test"}]}')
    assert any(item.metadata.get("json_path") == "$.events[0]" for item in parsed.chunks)


def test_xlsx_parser_preserves_sheet_and_row():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Transfers"
    sheet.append(["transaction", "email"])
    sheet.append(["TXN1001", "user@example.test"])
    stream = BytesIO()
    workbook.save(stream)
    parsed = parse_evidence("records.xlsx", stream.getvalue())
    assert parsed.chunks[0].row_number == 2
    assert parsed.chunks[0].metadata["sheet"] == "Transfers"


def test_eml_parser_extracts_headers_and_safe_plain_body():
    message = (
        b"From: Sender <sender@example.test>\r\nTo: user@example.test\r\n"
        b"Date: Tue, 18 Mar 2025 08:55:00 +0000\r\nSubject: Notice\r\n"
        b"Content-Type: text/plain; charset=utf-8\r\n\r\nReference TXN1001\r\n"
    )
    parsed = parse_evidence("message.eml", message)
    assert parsed.chunks[0].chunk_type == "EMAIL_HEADERS"
    assert parsed.chunks[0].observed_at is not None
    assert "Reference TXN1001" in parsed.chunks[1].text


def test_pdf_parser_keeps_page_pointer():
    import fitz

    document = fitz.open()
    page = document.new_page()
    page.insert_text((50, 50), "TXN1001 2025-03-18 09:03:00")
    data = document.tobytes()
    document.close()
    parsed = parse_evidence("record.pdf", data)
    assert parsed.chunks[0].page_number == 1
    assert parsed.warning


def test_timestamp_order_and_date_only_precision():
    events = extract_timestamps("2025-03-18 09:03:00 then 2025-03-19")
    assert [item[2] for item in events] == ["EXACT", "DATE_ONLY"]
    assert events[0][0] < events[1][0]
