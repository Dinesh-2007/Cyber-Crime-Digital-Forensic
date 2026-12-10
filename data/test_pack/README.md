# CyberTrace AI Manual Test Data Pack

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
