# Entity normalization

Rules are deterministic and versioned as `cybertrace-normalization-v1` at persistence time. Raw occurrence text and character offsets remain stored independently of canonical values.

| Type | Rule |
|---|---|
| Email | Trim punctuation around the match; validate syntax; lowercase local and domain parts for matching. |
| Phone | Remove display separators; with the configured India default region, 10-digit numbers become `+91…`, leading-zero 11-digit values are normalized, and explicit international numbers keep their country code. Ambiguous numbers retain digits without an asserted country code. |
| IPv4 / IPv6 | Validate with Python `ipaddress`; store compressed lowercase form and distinct type. |
| URL | Accept HTTP/HTTPS only; lowercase scheme and hostname, remove default ports, retain path/query/fragment, and never fetch the URL. |
| Transaction ID | Recognize configurable-prefix MVP patterns (`TXN`, `UPI`, `UTR`, `REF`, `TRX`, `TNO`); preserve punctuation and uppercase the candidate. |

The regex extractor also accepts overlapping entity types when a transaction identifier occurs inside a URL. Phone candidates are excluded when they overlap recognized IP, URL, email, transaction, date, or time spans.

Supported transaction patterns vary by organization. Extend the prefix allowlist and the corresponding normalization tests when onboarding a new format; never silently discard an unrecognized raw identifier.
