#!/usr/bin/env python3
"""Generate a cohesive multi-format synthetic test pack for CyberTrace AI manual & automated testing.

Creates 17 interconnected synthetic files across:
- images_ocr_and_ai/ (.png, .jpg, .webp, .bmp, .tiff, .svg, .gif)
- documents_and_logs/ (.eml, .txt, .log, .pdf)
- structured_datasets/ (.csv, .json, .xlsx, .xml)

All entities, accounts, devices, URLs, and events are synthetic RFC/example values.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Iterable

import openpyxl
import pymupdf
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
IMG_DIR = ROOT / "images_ocr_and_ai"
DOC_DIR = ROOT / "documents_and_logs"
DATA_DIR = ROOT / "structured_datasets"

FONT_REG_PATH = "/usr/share/fonts/TTF/DejaVuSans.ttf"
FONT_BOLD_PATH = "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"
FONT_MONO_PATH = "/usr/share/fonts/TTF/DejaVuSansMono.ttf"


def _load_fonts() -> tuple[ImageFont.FreeTypeFont, ImageFont.FreeTypeFont, ImageFont.FreeTypeFont]:
    if Path(FONT_BOLD_PATH).exists() and Path(FONT_REG_PATH).exists():
        return (
            ImageFont.truetype(FONT_BOLD_PATH, 30),
            ImageFont.truetype(FONT_REG_PATH, 24),
            ImageFont.truetype(FONT_MONO_PATH if Path(FONT_MONO_PATH).exists() else FONT_REG_PATH, 22),
        )
    default = ImageFont.load_default()
    return default, default, default  # type: ignore[return-value]


def _render_card_image(
    out_path: Path,
    *,
    header: str,
    subtitle: str,
    rows: list[tuple[str, str]],
    accent: tuple[int, int, int] = (15, 118, 110),
    footer: str = "SYNTHETIC FORENSIC TEST EVIDENCE — DO NOT USE IN PRODUCTION",
) -> None:
    bold_font, reg_font, mono_font = _load_fonts()
    width = 1280
    height = 170 + len(rows) * 58 + 90
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    # Top header banner
    draw.rectangle([(0, 0), (width, 108)], fill=accent)
    draw.text((40, 22), header, fill=(255, 255, 255), font=bold_font)
    draw.text((40, 64), subtitle, fill=(224, 247, 245), font=reg_font)

    # Key-value card container
    draw.rounded_rectangle([(32, 132), (width - 32, height - 68)], radius=14, outline=(203, 213, 225), width=2)
    y = 158
    for label, value in rows:
        draw.text((56, y), f"{label}:", fill=(51, 65, 85), font=bold_font)
        draw.text((370, y + 4), value, fill=(15, 23, 42), font=mono_font)
        draw.line([(56, y + 44), (width - 56, y + 44)], fill=(241, 245, 249), width=2)
        y += 58

    draw.text((40, height - 46), footer, fill=(100, 116, 139), font=reg_font)

    ext = out_path.suffix.lower()
    if ext == ".gif":
        img.convert("P", palette=Image.Palette.ADAPTIVE, colors=128).save(out_path, format="GIF")
    elif ext in {".jpg", ".jpeg"}:
        img.save(out_path, format="JPEG", quality=96)
    elif ext == ".webp":
        img.save(out_path, format="WEBP", quality=95)
    elif ext in {".tif", ".tiff"}:
        img.save(out_path, format="TIFF")
    elif ext == ".bmp":
        img.save(out_path, format="BMP")
    else:
        img.save(out_path, format="PNG")


def _write_csv(path: Path, fieldnames: list[str], rows: Iterable[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def generate_images() -> None:
    IMG_DIR.mkdir(parents=True, exist_ok=True)

    # 1. PNG (Standard OCR upload + Image AI upload)
    _render_card_image(
        IMG_DIR / "01_upi_payment_receipt.png",
        header="UPI PAYMENT RECEIPT — SYNTHETIC SCREENSHOT",
        subtitle="Captured from mobile banking evidence bundle (Case Test Pack)",
        rows=[
            ("Transaction ID", "TXN-2026-88914021"),
            ("Sender UPI", "victim.meera@okaxis"),
            ("Receiver UPI", "mule.rajesh99@ybl"),
            ("Amount", "INR 48500.00"),
            ("Caller / Phone", "+91 98765 43210"),
            ("Device IMEI", "359881092345612"),
            ("Source IP", "203.0.113.45"),
            ("Timestamp UTC", "2026-11-18T14:22:10Z"),
        ],
    )

    # 2. JPG (Standard OCR upload + Image AI upload)
    _render_card_image(
        IMG_DIR / "02_phishing_sms_alert.jpg",
        header="SMS PHISHING CAPTURE — SYNTHETIC EVIDENCE",
        subtitle="Reported deceptive KYC suspension alert message",
        accent=(180, 83, 9),
        rows=[
            ("Sender Phone", "+91 98765 43210"),
            ("Target Email", "meera.k@example.com"),
            ("Support Email", "support@kyc-axis-verify.example.test"),
            ("Phishing URL", "https://kyc-axis-verify.example.test/login?ref=TXN-2026-88914021"),
            ("Referenced Txn", "TXN-2026-88914021"),
            ("Received Time", "2026-11-18T14:15:02+05:30"),
        ],
    )

    # 3. WEBP (Image AI JSON upload)
    _render_card_image(
        IMG_DIR / "03_suspicious_login_alert.webp",
        header="IDENTITY PROVIDER SECURITY ALERT (WEBP)",
        subtitle="Anomalous OAuth & VPN sign-in telemetry capture",
        accent=(30, 64, 175),
        rows=[
            ("Employee ID", "EMP-4092"),
            ("Username", "meera.k@example.com"),
            ("IPv4 Address", "198.51.100.77"),
            ("IPv6 Address", "2001:db8:cafe:1::44"),
            ("MAC Address", "AA:BB:CC:11:22:33"),
            ("Session ID", "SESS-99412A"),
            ("Alert Time", "2026-11-18T14:19:44Z"),
        ],
    )

    # 4. BMP (Image AI JSON upload)
    _render_card_image(
        IMG_DIR / "04_telegram_chat_capture.bmp",
        header="TELEGRAM CASHOUT GROUP EXPORT (BMP)",
        subtitle="Captured suspect group coordination message",
        accent=(13, 148, 136),
        rows=[
            ("Platform", "Telegram"),
            ("Group ID", "grp_cashout_77"),
            ("Sender Handle", "@mule_rajesh"),
            ("Mule UPI", "mule.rajesh99@ybl"),
            ("Mule Phone", "+91 91234 56789"),
            ("Relay IP", "203.0.113.45"),
            ("Message Time", "2026-11-18T14:25:00Z"),
        ],
    )

    # 5. TIFF (Image AI JSON upload)
    _render_card_image(
        IMG_DIR / "05_sim_swap_tower_log.tiff",
        header="TELECOM CELL TOWER HANDOFF RECORD (TIFF)",
        subtitle="CDR & geolocation tower capture for +91 98765 43210",
        accent=(67, 56, 202),
        rows=[
            ("MSISDN / Caller", "+91 98765 43210"),
            ("IMSI", "404450123456789"),
            ("Cell Tower ID", "CELL-MUM-409"),
            ("Latitude", "19.0760"),
            ("Longitude", "72.8777"),
            ("Location", "Mumbai Central Sector 4, IN"),
            ("Timestamp", "2026-11-18T14:12:30Z"),
        ],
    )

    # 6. SVG (Image AI JSON upload)
    svg_content = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="520" viewBox="0 0 1200 520">
  <rect width="1200" height="520" fill="#ffffff"/>
  <rect width="1200" height="90" fill="#0f766e"/>
  <text x="36" y="42" fill="#ffffff" font-family="DejaVu Sans, Arial, sans-serif" font-size="26" font-weight="bold">INFRASTRUCTURE PIVOT DIAGRAM (SYNTHETIC SVG)</text>
  <text x="36" y="72" fill="#ccfbf1" font-family="DejaVu Sans, Arial, sans-serif" font-size="16">Observed attack relay paths and artifact hashes</text>
  <rect x="40" y="130" width="330" height="170" rx="12" fill="#f8fafc" stroke="#0f766e" stroke-width="2"/>
  <text x="60" y="165" fill="#0f172a" font-family="DejaVu Sans, Arial, sans-serif" font-size="18" font-weight="bold">Victim Account</text>
  <text x="60" y="198" fill="#334155" font-family="monospace" font-size="15">meera.k@example.com</text>
  <text x="60" y="226" fill="#334155" font-family="monospace" font-size="15">victim.meera@okaxis</text>
  <text x="60" y="254" fill="#334155" font-family="monospace" font-size="15">Device: DEV-WIN11-884</text>
  <rect x="435" y="130" width="330" height="170" rx="12" fill="#f8fafc" stroke="#0f766e" stroke-width="2"/>
  <text x="455" y="165" fill="#0f172a" font-family="DejaVu Sans, Arial, sans-serif" font-size="18" font-weight="bold">Phishing Relay</text>
  <text x="455" y="198" fill="#334155" font-family="monospace" font-size="15">kyc-axis-verify.example.test</text>
  <text x="455" y="226" fill="#334155" font-family="monospace" font-size="15">IP: 203.0.113.45</text>
  <text x="455" y="254" fill="#334155" font-family="monospace" font-size="15">Proxy: 198.51.100.77</text>
  <rect x="830" y="130" width="330" height="170" rx="12" fill="#f8fafc" stroke="#b45309" stroke-width="2"/>
  <text x="850" y="165" fill="#0f172a" font-family="DejaVu Sans, Arial, sans-serif" font-size="18" font-weight="bold">Cashout Endpoint</text>
  <text x="850" y="198" fill="#334155" font-family="monospace" font-size="15">mule.rajesh99@ybl</text>
  <text x="850" y="226" fill="#334155" font-family="monospace" font-size="15">TXN-2026-88914021</text>
  <text x="850" y="254" fill="#334155" font-family="monospace" font-size="15">+91 91234 56789</text>
  <text x="40" y="360" fill="#0f172a" font-family="monospace" font-size="15">Artifact: kyc_updater.exe | SHA256: e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855</text>
  <text x="40" y="395" fill="#475569" font-family="monospace" font-size="15">Observed Window: 2026-11-18T14:15:00Z to 2026-11-18T14:25:00Z</text>
</svg>
"""
    (IMG_DIR / "06_server_access_diagram.svg").write_text(svg_content, encoding="utf-8")

    # 7. GIF (Image AI JSON upload)
    _render_card_image(
        IMG_DIR / "07_device_forensic_banner.gif",
        header="ENDPOINT FORENSIC SUMMARY BANNER (GIF)",
        subtitle="Workstation triage snapshot collected by CERT responder",
        accent=(51, 65, 85),
        rows=[
            ("Device ID", "DEV-WIN11-884"),
            ("Hostname", "FIN-WKS-4092.corp.example.test"),
            ("Operating System", "Windows 11 24H2"),
            ("Browser", "Chrome/131.0"),
            ("Suspicious Binary", "kyc_updater.exe"),
            ("Process", "powershell.exe"),
            ("Triage Time", "2026-11-18T14:30:11Z"),
        ],
    )


def generate_documents_and_logs() -> None:
    DOC_DIR.mkdir(parents=True, exist_ok=True)

    # 8. EML
    eml_text = """From: "KYC Alert Desk" <support@kyc-axis-verify.example.test>
To: "Meera Krishnan" <meera.k@example.com>
Cc: security-audit@example.com
Subject: Urgent KYC Verification Required for Reference TXN-2026-88914021
Date: Wed, 18 Nov 2026 14:14:10 +0530
Message-ID: <msg-20261118-141410-991@kyc-axis-verify.example.test>
Received: from relay01.kyc-axis-verify.example.test ([203.0.113.45]) by mail.example.com with ESMTPS; Wed, 18 Nov 2026 14:14:12 +0530
MIME-Version: 1.0
Content-Type: multipart/mixed; boundary="BOUNDARY-CYBERTRACE-TEST"

--BOUNDARY-CYBERTRACE-TEST
Content-Type: text/plain; charset="utf-8"

Dear Meera,

Your account victim.meera@okaxis requires immediate KYC re-validation.
Please verify using https://kyc-axis-verify.example.test/login?ref=TXN-2026-88914021
or call our helpdesk at +91 98765 43210.

Fallback operator contact: +91 91234 56789

--BOUNDARY-CYBERTRACE-TEST
Content-Type: application/pdf; name="kyc_form.pdf"
Content-Disposition: attachment; filename="kyc_form.pdf"
Content-Transfer-Encoding: base64

JVBERi0xLjQKJSBTYW1wbGUgZW1wdHkgYXR0YWNobWVudCBwbGFjZWhvbGRlcgolJUVPRgo=
--BOUNDARY-CYBERTRACE-TEST--
"""
    (DOC_DIR / "08_phishing_notice.eml").write_text(eml_text, encoding="utf-8")

    # 9. TXT
    txt_text = """CASE INTAKE STATEMENT — SYNTHETIC TEST CASE
Timestamp: 2026-11-18T15:05:00+05:30
Complainant: Meera Krishnan (Employee ID: EMP-4092)
Email: meera.k@example.com
Phone: +91 98765 43210
Victim UPI: victim.meera@okaxis
Victim Bank Account: ACCT-AXIS-77889900

Summary:
At 2026-11-18T14:15:02+05:30, complainant received a spoofed email from
support@kyc-axis-verify.example.test directing her to
https://kyc-axis-verify.example.test/login?ref=TXN-2026-88914021.
Shortly after entering OTP, INR 48500.00 was debited via transaction TXN-2026-88914021
to beneficiary UPI mule.rajesh99@ybl (+91 91234 56789).
Endpoint triage on workstation DEV-WIN11-884 (IP 198.51.100.77) observed a connection
to relay server 203.0.113.45 and binary kyc_updater.exe.
"""
    (DOC_DIR / "09_investigator_intake_notes.txt").write_text(txt_text, encoding="utf-8")

    # 10. LOG
    log_text = "\n".join([
        "2026-11-18T14:14:12Z host=mail-gw01 service=postfix src_ip=203.0.113.45 dst_ip=10.20.4.15 port=25 protocol=ESMTP user=meera.k@example.com action=DELIVERED session_id=SESS-99412A bytes=4280 packets=14 ttl=61 msg=Delivered phishing mail",
        "2026-11-18T14:16:05Z host=proxy-02 service=squid src_ip=198.51.100.77 dst_ip=203.0.113.45 port=443 protocol=TLSv1.3 user=EMP-4092 device_id=DEV-WIN11-884 url=https://kyc-axis-verify.example.test/login?ref=TXN-2026-88914021 action=ALLOWED session_id=SESS-99412A bytes=18420 packets=42 ttl=64",
        "2026-11-18T14:19:44Z host=idp-01 service=sso src_ip=203.0.113.45 dst_ip=10.20.4.20 port=443 protocol=HTTPS user=meera.k@example.com ipv6=2001:db8:cafe:1::44 mac=AA:BB:CC:11:22:33 login_status=LOGIN_FAILED action=AUTH_CHALLENGE session_id=SESS-99412B bytes=2150 packets=9 ttl=58",
        "2026-11-18T14:20:09Z host=idp-01 service=sso src_ip=203.0.113.45 dst_ip=10.20.4.20 port=443 protocol=HTTPS user=meera.k@example.com login_status=LOGIN_SUCCESS action=TOKEN_ISSUED session_id=SESS-99412B bytes=3120 packets=11 ttl=58",
        "2026-11-18T14:23:18Z host=edr-01 service=endpoint device_id=DEV-WIN11-884 hostname=FIN-WKS-4092.corp.example.test process=powershell.exe filename=kyc_updater.exe file_hash=e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 action=EXECUTION_BLOCKED",
    ]) + "\n"
    (DOC_DIR / "10_firewall_auth.log").write_text(log_text, encoding="utf-8")

    # 11. PDF
    pdf_doc = pymupdf.open()
    page = pdf_doc.new_page(width=612, height=792)
    lines = [
        "CYBERCRIME PRELIMINARY INCIDENT BRIEF (SYNTHETIC)",
        "Case Reference: CT-TEST-2026-PHISH-01",
        "Date Filed: 2026-11-18T16:00:00Z",
        "",
        "1. Complainant & Account Details",
        "   Name: Meera Krishnan (EMP-4092)",
        "   Email: meera.k@example.com",
        "   Registered Phone: +91 98765 43210",
        "   Source UPI: victim.meera@okaxis",
        "",
        "2. Fraudulent Transfer & Beneficiary",
        "   Transaction ID: TXN-2026-88914021",
        "   Second Hop Txn: TXN-2026-88914099",
        "   Amount: INR 48500.00",
        "   Beneficiary UPI: mule.rajesh99@ybl",
        "   Beneficiary Account: ACCT-MULE-33445566",
        "   Suspect Contact: +91 91234 56789 (@mule_rajesh)",
        "",
        "3. Network & Endpoint Indicators",
        "   Phishing Domain: kyc-axis-verify.example.test",
        "   Phishing URL: https://kyc-axis-verify.example.test/login?ref=TXN-2026-88914021",
        "   Relay IPv4: 203.0.113.45 | Proxy IPv4: 198.51.100.77",
        "   Relay IPv6: 2001:db8:cafe:1::44",
        "   Workstation: DEV-WIN11-884 (MAC AA:BB:CC:11:22:33)",
        "   File Artifact: kyc_updater.exe (SHA256 e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855)",
    ]
    y = 54
    for idx, line in enumerate(lines):
        fontsize = 14 if idx == 0 else 10.5
        page.insert_text((44, y), line, fontsize=fontsize, fontname="helv")
        y += 22 if idx == 0 else 18
    pdf_doc.save(DOC_DIR / "11_incident_brief.pdf")
    pdf_doc.close()


def generate_structured_datasets() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # 12. Financial CSV (includes ambiguous field `ref_code`, custom unknown params, and duplicate row)
    bank_fields = [
        "txn_id",
        "timestamp",
        "sender_upi",
        "receiver_upi",
        "sender_account",
        "receiver_account",
        "amount",
        "currency",
        "balance",
        "merchant",
        "device_id",
        "ip_address",
        "status",
        "ref_code",
        "risk_cohort_alpha",
        "terminal_seal_tag",
    ]
    bank_rows = [
        {
            "txn_id": "TXN-2026-88914021",
            "timestamp": "2026-11-18T14:22:10Z",
            "sender_upi": "victim.meera@okaxis",
            "receiver_upi": "mule.rajesh99@ybl",
            "sender_account": "ACCT-AXIS-77889900",
            "receiver_account": "ACCT-MULE-33445566",
            "amount": 48500.00,
            "currency": "INR",
            "balance": 12450.00,
            "merchant": "P2P Instant Transfer",
            "device_id": "DEV-WIN11-884",
            "ip_address": "203.0.113.45",
            "status": "SUCCESS",
            "ref_code": "KYC-HOP-01",
            "risk_cohort_alpha": "HIGH_VELOCITY_MULE",
            "terminal_seal_tag": "SEAL-MUM-77A",
        },
        {
            "txn_id": "TXN-2026-88914021",
            "timestamp": "2026-11-18T14:22:10Z",
            "sender_upi": "victim.meera@okaxis",
            "receiver_upi": "mule.rajesh99@ybl",
            "sender_account": "ACCT-AXIS-77889900",
            "receiver_account": "ACCT-MULE-33445566",
            "amount": 48500.00,
            "currency": "INR",
            "balance": 12450.00,
            "merchant": "P2P Instant Transfer",
            "device_id": "DEV-WIN11-884",
            "ip_address": "203.0.113.45",
            "status": "SUCCESS",
            "ref_code": "KYC-HOP-01",
            "risk_cohort_alpha": "HIGH_VELOCITY_MULE",
            "terminal_seal_tag": "SEAL-MUM-77A",
        },
        {
            "txn_id": "TXN-2026-88914099",
            "timestamp": "2026-11-18T14:26:40Z",
            "sender_upi": "mule.rajesh99@ybl",
            "receiver_upi": "cashout.agent03@ibl",
            "sender_account": "ACCT-MULE-33445566",
            "receiver_account": "ACCT-CASHOUT-991100",
            "amount": 47900.00,
            "currency": "INR",
            "balance": 600.00,
            "merchant": "ATM Cashout Node 3",
            "device_id": "DEV-DROID-519",
            "ip_address": "198.51.100.77",
            "status": "SUCCESS",
            "ref_code": "KYC-HOP-02",
            "risk_cohort_alpha": "RAPID_LAYERING",
            "terminal_seal_tag": "SEAL-DEL-12B",
        },
    ]
    _write_csv(DATA_DIR / "12_bank_upi_transactions.csv", bank_fields, bank_rows)

    # 13. Network flows CSV (UNSW-NB15-style traffic stats + research attributes + custom field)
    flow_fields = [
        "srcip",
        "dstip",
        "sport",
        "dport",
        "proto",
        "sbytes",
        "dbytes",
        "spkts",
        "dpkts",
        "sttl",
        "dttl",
        "packet_loss",
        "connection_count",
        "attack_cat",
        "label",
        "vector_score",
        "custom_probe_flag",
        "timestamp",
    ]
    flow_rows = [
        {
            "srcip": "198.51.100.77",
            "dstip": "203.0.113.45",
            "sport": 52412,
            "dport": 443,
            "proto": "TCP",
            "sbytes": 18420,
            "dbytes": 96410,
            "spkts": 42,
            "dpkts": 68,
            "sttl": 64,
            "dttl": 58,
            "packet_loss": 0.0,
            "connection_count": 4,
            "attack_cat": "Phishing-Relay",
            "label": 1,
            "vector_score": 0.94,
            "custom_probe_flag": "TLS_SNI_MISMATCH",
            "timestamp": "2026-11-18T14:16:05Z",
        },
        {
            "srcip": "203.0.113.45",
            "dstip": "10.20.4.20",
            "sport": 41920,
            "dport": 443,
            "proto": "TCP",
            "sbytes": 5270,
            "dbytes": 12800,
            "spkts": 20,
            "dpkts": 19,
            "sttl": 58,
            "dttl": 64,
            "packet_loss": 0.02,
            "connection_count": 9,
            "attack_cat": "Credential-Stuffing",
            "label": 1,
            "vector_score": 0.89,
            "custom_probe_flag": "BURST_OAUTH_TOKEN",
            "timestamp": "2026-11-18T14:19:44Z",
        },
    ]
    _write_csv(DATA_DIR / "13_network_flows_unsw_style.csv", flow_fields, flow_rows)

    # 14. CDR & GPS CSV
    cdr_fields = [
        "caller",
        "callee",
        "call_start",
        "call_end",
        "duration_sec",
        "cell_tower_id",
        "imei",
        "imsi",
        "lat",
        "lon",
        "city",
        "country",
    ]
    cdr_rows = [
        {
            "caller": "+91 98765 43210",
            "callee": "+91 91234 56789",
            "call_start": "2026-11-18T14:12:30Z",
            "call_end": "2026-11-18T14:14:05Z",
            "duration_sec": 95,
            "cell_tower_id": "CELL-MUM-409",
            "imei": "359881092345612",
            "imsi": "404450123456789",
            "lat": 19.0760,
            "lon": 72.8777,
            "city": "Mumbai",
            "country": "IN",
        },
        {
            "caller": "+91 91234 56789",
            "callee": "+91 99887 76655",
            "call_start": "2026-11-18T14:25:15Z",
            "call_end": "2026-11-18T14:26:10Z",
            "duration_sec": 55,
            "cell_tower_id": "CELL-DEL-118",
            "imei": "357412089912304",
            "imsi": "404450987654321",
            "lat": 28.6139,
            "lon": 77.2090,
            "city": "New Delhi",
            "country": "IN",
        },
    ]
    _write_csv(DATA_DIR / "14_cdr_gps_records.csv", cdr_fields, cdr_rows)

    # 15. Nested JSON (WhatsApp / Telegram export)
    whatsapp_payload = {
        "platform": "WhatsApp",
        "group_id": "grp_cashout_77",
        "conversation_id": "conv_wa_8891",
        "exported_at": "2026-11-18T14:40:00Z",
        "messages": [
            {
                "message_id": "WA-MSG-1001",
                "timestamp": "2026-11-18T14:21:05Z",
                "sender": "+91 91234 56789",
                "recipient": "+91 99887 76655",
                "message": "Target clicked link https://kyc-axis-verify.example.test/login?ref=TXN-2026-88914021",
                "attachment": "kyc_form.pdf",
                "file_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
                "metadata": {
                    "src_ip": "203.0.113.45",
                    "device_id": "DEV-DROID-519",
                    "custom_channel_badge": "GOLD_MULE_NODE",
                },
            },
            {
                "message_id": "WA-MSG-1002",
                "timestamp": "2026-11-18T14:24:50Z",
                "sender": "@mule_rajesh",
                "recipient": "cashout.agent03@ibl",
                "message": "Received INR 48500.00 in mule.rajesh99@ybl ref TXN-2026-88914021, forwarding TXN-2026-88914099",
                "attachment": None,
                "file_hash": None,
                "metadata": {
                    "src_ip": "198.51.100.77",
                    "device_id": "DEV-DROID-519",
                    "custom_channel_badge": "CASHOUT_CONFIRMED",
                },
            },
        ],
    }
    (DATA_DIR / "15_whatsapp_export.json").write_text(json.dumps(whatsapp_payload, indent=2), encoding="utf-8")

    # 16. XLSX (Bank Ledger Workbook)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bank_Ledger"
    ws.append([
        "transaction_ref",
        "event_time",
        "sender_account",
        "receiver_account",
        "beneficiary",
        "upi_id",
        "amount",
        "currency",
        "branch_city",
        "target_ref",
        "audit_bucket_tag",
    ])
    ws.append([
        "TXN-2026-88914021",
        "2026-11-18T14:22:10Z",
        "ACCT-AXIS-77889900",
        "ACCT-MULE-33445566",
        "Rajesh Mule",
        "mule.rajesh99@ybl",
        48500.00,
        "INR",
        "Mumbai",
        "REF-AXIS-221",
        "CLEARING_FAST_RAIL",
    ])
    ws.append([
        "TXN-2026-88914099",
        "2026-11-18T14:26:40Z",
        "ACCT-MULE-33445566",
        "ACCT-CASHOUT-991100",
        "Cashout Agent 03",
        "cashout.agent03@ibl",
        47900.00,
        "INR",
        "New Delhi",
        "REF-IBL-998",
        "WITHDRAWAL_CLUSTER_B",
    ])
    wb.save(DATA_DIR / "16_bank_ledger_workbook.xlsx")

    # 17. XML (SIEM alerts with attributes)
    xml_text = """<?xml version="1.0" encoding="UTF-8"?>
<siem_alerts feed="cybertrace-test-pack" environment="synthetic">
  <alert id="EVT-SIEM-9001" severity="high" sensor_id="SENS-EDGE-04">
    <timestamp>2026-11-18T14:19:44Z</timestamp>
    <employee_id>EMP-4092</employee_id>
    <username>meera.k@example.com</username>
    <src_ip>203.0.113.45</src_ip>
    <dst_ip>10.20.4.20</dst_ip>
    <mac_address>AA:BB:CC:11:22:33</mac_address>
    <hostname>FIN-WKS-4092.corp.example.test</hostname>
    <process>powershell.exe</process>
    <filename>kyc_updater.exe</filename>
    <file_path>C:\\Users\\meera.k\\Downloads\\kyc_updater.exe</file_path>
    <file_hash>e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855</file_hash>
    <activity>SUSPICIOUS_LOGIN_AND_DROPPER</activity>
    <login_status>SUCCESS</login_status>
    <custom_sensor_tag>RULE_SIG_8842</custom_sensor_tag>
  </alert>
  <alert id="EVT-SIEM-9002" severity="medium" sensor_id="SENS-PROXY-02">
    <timestamp>2026-11-18T14:21:10Z</timestamp>
    <employee_id>EMP-4092</employee_id>
    <username>meera.k@example.com</username>
    <src_ip>198.51.100.77</src_ip>
    <dst_ip>203.0.113.45</dst_ip>
    <url>https://kyc-axis-verify.example.test/login?ref=TXN-2026-88914021</url>
    <domain>kyc-axis-verify.example.test</domain>
    <activity>PHISHING_URL_POST</activity>
    <login_status>CHALLENGED</login_status>
    <custom_sensor_tag>RULE_SIG_8849</custom_sensor_tag>
  </alert>
</siem_alerts>
"""
    (DATA_DIR / "17_siem_alerts.xml").write_text(xml_text, encoding="utf-8")


def write_readme() -> None:
    readme = """# CyberTrace AI Manual Test Data Pack

17 interconnected synthetic files modeling one phishing + UPI mule fraud scenario so you can test **every upload pipeline, OCR / Image AI extractor, dynamic schema mapper, hierarchical entity filter, relationship graph, timeline, findings, and PDF/JSON report** together in one case.

## Folder Breakdown

### 1. `images_ocr_and_ai/`
- **Standard Evidence Vault Upload (`.png`, `.jpg` local PaddleOCR / RapidOCR)** AND **Image AI JSON Upload (all image formats)**:
  - `01_upi_payment_receipt.png` — UPI transaction receipt (`TXN-2026-88914021`, `victim.meera@okaxis` -> `mule.rajesh99@ybl`, `+91 98765 43210`, `203.0.113.45`, IMEI)
  - `02_phishing_sms_alert.jpg` — Deceptive SMS/alert capture (`+91 98765 43210`, phishing URL, emails, timestamp)
- **Image AI JSON Upload (expanded image format coverage)**:
  - `03_suspicious_login_alert.webp` — IPv4, IPv6, MAC, Employee ID, Session ID
  - `04_telegram_chat_capture.bmp` — Telegram `@mule_rajesh`, `grp_cashout_77`, phone, relay IP
  - `05_sim_swap_tower_log.tiff` — Telecom IMSI, Cell Tower ID, GPS lat/lon
  - `06_server_access_diagram.svg` — Network relay pivot diagram + SHA-256 hash
  - `07_device_forensic_banner.gif` — Device ID, hostname, OS, browser, binary/process

### 2. `documents_and_logs/`
- `08_phishing_notice.eml` — RFC 5322 email with `From`, `To`, `Cc`, `Received` IP, phishing URL, attachment metadata
- `09_investigator_intake_notes.txt` — Complainant statement linking account, phone, UPI, workstation, and relay IP
- `10_firewall_auth.log` — Auth/proxy/EDR syslog events with IPs, ports, bytes/packets/TTL, session IDs, hashes
- `11_incident_brief.pdf` — Multi-section FIR/incident brief linking all core indicators

### 3. `structured_datasets/`
- `12_bank_upi_transactions.csv` — Financial CSV with UPI/bank accounts, amounts, duplicate row, ambiguous `ref_code`, and custom fields (`risk_cohort_alpha`, `terminal_seal_tag`)
- `13_network_flows_unsw_style.csv` — UNSW-NB15-style flow stats (`sbytes`, `dbytes`, `spkts`, `dpkts`, `sttl`, `dttl`, `attack_cat`, `label`, `vector_score`, `custom_probe_flag`)
- `14_cdr_gps_records.csv` — Telecom CDR + GPS lat/lon + IMEI/IMSI + cell tower IDs
- `15_whatsapp_export.json` — Nested WhatsApp export with `message_id`, attachments, hashes, metadata, and custom badge
- `16_bank_ledger_workbook.xlsx` — Excel transfer ledger with beneficiary info and ambiguous `target_ref`
- `17_siem_alerts.xml` — XML alert feed with `@severity`, `@sensor_id` attributes, file forensics, processes, and URLs

Regenerate anytime via:
```bash
.venv/bin/python data/test_pack/generate_test_pack.py
```
"""
    (ROOT / "README.md").write_text(readme, encoding="utf-8")


def main() -> None:
    generate_images()
    generate_documents_and_logs()
    generate_structured_datasets()
    write_readme()
    print(f"Generated test pack under {ROOT}")


if __name__ == "__main__":
    main()
