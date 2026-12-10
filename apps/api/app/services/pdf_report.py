from __future__ import annotations

import html
import io
import json
import re
from typing import Any

import pymupdf

_CSS = """
@page { size: a4; margin: 18mm 14mm 18mm 14mm; }
body {
  font-family: sans-serif;
  font-size: 9.5pt;
  line-height: 1.45;
  color: #162032;
}
.cover {
  background-color: #0f172a;
  color: #f8fafc;
  padding: 16px 18px;
  border-radius: 6px;
  margin-bottom: 14px;
}
.brand {
  font-size: 8.5pt;
  letter-spacing: 1.5px;
  color: #38bdf8;
  font-weight: bold;
  margin-bottom: 4px;
}
h1 {
  font-size: 17pt;
  margin: 0 0 4px 0;
  color: #ffffff;
}
.cover-sub {
  font-size: 10pt;
  color: #cbd5e1;
  margin: 0 0 8px 0;
}
.cover-meta {
  font-size: 8.5pt;
  color: #94a3b8;
}
.summary-box {
  background-color: #f1f5f9;
  border-left: 3px solid #0284c7;
  padding: 10px 12px;
  margin-bottom: 14px;
}
h2 {
  font-size: 12pt;
  color: #0f172a;
  border-bottom: 1px solid #cbd5e1;
  padding-bottom: 3px;
  margin: 14px 0 8px 0;
}
p {
  margin: 0 0 6px 0;
}
ul {
  margin: 4px 0 8px 18px;
  padding: 0;
}
li {
  margin-bottom: 4px;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin-bottom: 10px;
  font-size: 8.5pt;
}
th {
  background-color: #e2e8f0;
  color: #0f172a;
  text-align: left;
  padding: 5px 6px;
  border: 1px solid #cbd5e1;
}
td {
  padding: 5px 6px;
  border: 1px solid #e2e8f0;
  vertical-align: top;
  word-break: break-word;
}
.card {
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  padding: 8px 10px;
  margin-bottom: 8px;
  background-color: #ffffff;
}
.card-title {
  font-weight: bold;
  color: #0f172a;
  margin-bottom: 3px;
}
.badge {
  display: inline-block;
  font-size: 7.5pt;
  font-weight: bold;
  padding: 1px 5px;
  border-radius: 3px;
  background-color: #e2e8f0;
  color: #1e293b;
}
.badge-high {
  background-color: #fee2e2;
  color: #991b1b;
}
.badge-medium {
  background-color: #fef3c7;
  color: #92400e;
}
.muted {
  color: #475569;
  font-size: 8.5pt;
}
code, pre {
  font-family: monospace;
  font-size: 8pt;
  word-break: break-all;
}
pre {
  background-color: #f8fafc;
  border: 1px solid #e2e8f0;
  padding: 8px;
  white-space: pre-wrap;
}
"""


def _esc(value: Any) -> str:
    if value is None:
        return "—"
    return html.escape(str(value), quote=True)


def _severity_badge(severity: str | None) -> str:
    level = str(severity or "INFO").upper()
    css_class = "badge"
    if level in {"HIGH", "CRITICAL"}:
        css_class = "badge badge-high"
    elif level == "MEDIUM":
        css_class = "badge badge-medium"
    return f'<span class="{css_class}">{_esc(level)}</span>'


def _render_table(headers: list[str], rows: list[list[str]]) -> str:
    head_html = "".join(f"<th>{_esc(header)}</th>" for header in headers)
    body_html = "".join(f"<tr>{''.join(f'<td>{cell}</td>' for cell in row)}</tr>" for row in rows)
    return f"<table><thead><tr>{head_html}</tr></thead><tbody>{body_html}</tbody></table>"


def report_pdf_filename(title: str, version: int) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", title).strip("-") or "investigation-report"
    return f"{slug}-v{version}.pdf"


def render_report_pdf(report: dict[str, Any]) -> bytes:
    """Render a persisted investigation report snapshot into a multi-page PDF."""
    payload = report.get("payload") or {}
    case = payload.get("case") or {}
    processing = payload.get("processing_summary") or {}
    inventory = payload.get("evidence_inventory") or []
    entities = payload.get("key_entities") or []
    exact = payload.get("exact_correlations") or []
    inferred = payload.get("inferred_correlations") or []
    timeline = payload.get("timeline") or []
    findings = payload.get("findings") or []
    limitations = payload.get("methodology_and_limitations") or []
    appendix = payload.get("source_reference_appendix") or []
    evaluation = payload.get("evaluation")
    risk_assessment = payload.get("risk_assessment") or {}

    parts: list[str] = [
        '<div class="cover">',
        '<div class="brand">CYBERTRACE AI · FORENSIC REPORT</div>',
        f"<h1>{_esc(report.get('title') or 'Investigation Report')}</h1>",
        f'<p class="cover-sub">{_esc(case.get("case_number"))} · {_esc(case.get("title"))}</p>',
        (
            '<div class="cover-meta">'
            f"Version {_esc(report.get('version'))} · "
            f"Generated {_esc(report.get('generated_at'))} · "
            f"Author {_esc(report.get('generated_by'))} · "
            f"Status {_esc(case.get('status'))}"
            "</div>"
        ),
        "</div>",
        '<div class="summary-box">',
        f"<p><strong>Snapshot summary:</strong> {_esc(report.get('summary'))}</p>",
        '<p class="muted">All records below reflect this saved report version. Review cited source records before relying on any statement.</p>',
        "</div>",
        "<h2>1. Case Information</h2>",
        _render_table(
            ["Case Number", "Title", "Incident Type", "Priority / Status", "Incident Time"],
            [[
                _esc(case.get("case_number")),
                _esc(case.get("title")),
                _esc(case.get("incident_type")),
                f"{_esc(case.get('priority'))} / {_esc(case.get('status'))}",
                _esc(case.get("occurred_at") or "Not recorded"),
            ]],
        ),
        f"<p>{_esc(case.get('description') or 'No description was stored for this case.')}</p>",
        "<h2>Risk Score &amp; VirusTotal Malware Summary</h2>",
    ]
    if risk_assessment:
        vt_summary = risk_assessment.get("virustotal_summary") or {}
        factors = risk_assessment.get("factors") or []
        advisory = risk_assessment.get("ai_advisory") or {}
        parts.append(
            _render_table(
                ["Case Risk Score", "Risk Level", "VT Malicious Files", "VT Suspicious Files", "VT Clean Files"],
                [[
                    f"<strong>{_esc(risk_assessment.get('risk_score', 0))}/100</strong>",
                    _severity_badge(risk_assessment.get("risk_level", "LOW")),
                    _esc(vt_summary.get("malicious_files", 0)),
                    _esc(vt_summary.get("suspicious_files", 0)),
                    _esc(vt_summary.get("clean_files", 0)),
                ]],
            )
        )
        if factors:
            parts.append(
                _render_table(
                    ["Risk Factor", "Points", "Details"],
                    [
                        [_esc(f.get("label")), f"+{_esc(f.get('points', 0))}", _esc(f.get("details"))]
                        for f in factors
                    ],
                )
            )
        if advisory.get("status") == "COMPLETED" and advisory.get("summary"):
            parts.append(
                '<div class="card">'
                '<div class="card-title">Gemini Risk Advisory <span class="badge">ADVISORY</span></div>'
                f"<p>{_esc(advisory.get('summary'))}</p>"
                f'<p class="muted">{_esc(advisory.get("confidence_note"))}</p>'
                "</div>"
            )
    else:
        parts.append("<p>No risk assessment data was recorded for this snapshot.</p>")

    parts.append("<h2>2. Evidence Inventory</h2>")

    if inventory:
        parts.append(
            _render_table(
                ["File", "Status", "Size", "SHA-256", "Processing"],
                [
                    [
                        _esc(item.get("filename")),
                        _esc(item.get("status")),
                        f"{(item.get('byte_size') or 0) / 1024:.1f} KB",
                        f"<code>{_esc(str(item.get('sha256') or '')[:16])}…</code>",
                        "—" if item.get("processing_ms") is None else f"{item.get('processing_ms')} ms",
                    ]
                    for item in inventory
                ],
            )
        )
    else:
        parts.append("<p>No evidence files were attached to this case.</p>")

    parts.extend([
        "<h2>3. Processing Summary</h2>",
        _render_table(
            ["Total Files", "Processed", "Failed", "Queued", "Job Attempts"],
            [[
                _esc(processing.get("total_files", 0)),
                _esc(processing.get("processed_files", 0)),
                _esc(processing.get("failed_files", 0)),
                _esc(processing.get("queued_files", 0)),
                _esc(processing.get("total_job_attempts", 0)),
            ]],
        ),
        "<h2>4. Key Entities</h2>",
    ])

    if entities:
        parts.append(
            _render_table(
                ["Entity", "Type", "Occurrences", "Source References"],
                [
                    [
                        f"<code>{_esc(entity.get('canonical_value'))}</code>",
                        _esc(entity.get("entity_type")),
                        _esc(entity.get("occurrence_count")),
                        "<br/>".join(
                            f"{_esc(ref.get('filename'))} ({_esc(ref.get('source_reference'))})"
                            for ref in (entity.get("evidence_references") or [])[:5]
                        )
                        or "—",
                    ]
                    for entity in entities
                ],
            )
        )
    else:
        parts.append("<p>No entities were extracted.</p>")

    parts.append("<h2>5. Exact Correlations</h2>")
    if exact:
        for edge in exact:
            citations = ", ".join(
                f"{_esc(src.get('filename'))} ({_esc(src.get('source_reference'))})"
                for src in (edge.get("supports") or [])[:6]
            )
            parts.append(
                '<div class="card">'
                f'<div class="card-title">{_esc(edge.get("source_entity"))} &harr; {_esc(edge.get("target_entity"))} '
                '<span class="badge">EXACT</span></div>'
                f"<p>{_esc(edge.get('explanation'))}</p>"
                f'<p class="muted">Sources: {citations or "—"}</p>'
                "</div>"
            )
    else:
        parts.append("<p>No exact same-record co-occurrences were established.</p>")

    parts.append("<h2>6. Inferred Correlations</h2>")
    if inferred:
        parts.append(f"<p>{len(inferred)} inferred correlations are recorded in this snapshot.</p>")
    else:
        parts.append("<p>No inferred correlations are currently generated by this ruleset.</p>")

    parts.append("<h2>7. Timeline</h2>")
    if timeline:
        parts.append(
            _render_table(
                ["Event Time (UTC)", "Event", "Source Reference", "Original Timestamp"],
                [
                    [
                        _esc(event.get("event_time")),
                        f"<strong>{_esc(event.get('title'))}</strong><br/><span class=\"muted\">{_esc(event.get('description'))}</span>",
                        f"{_esc(event.get('evidence_filename'))} ({_esc(event.get('source_reference'))})",
                        f"{_esc(event.get('timestamp_precision'))}: {_esc(event.get('timestamp_source'))}",
                    ]
                    for event in timeline
                ],
            )
        )
    else:
        parts.append("<p>No timestamped events were found.</p>")

    parts.append("<h2>8. Suspicious Findings</h2>")
    if findings:
        for finding in findings:
            citations = ", ".join(
                f"{_esc(src.get('filename'))} ({_esc(src.get('source_reference'))})"
                for src in (finding.get("supports") or [])[:8]
            )
            parts.append(
                '<div class="card">'
                f'<div class="card-title">{_esc(finding.get("title"))} {_severity_badge(finding.get("severity"))} '
                f'<span class="muted">({_esc(finding.get("rule_id"))})</span></div>'
                f"<p>{_esc(finding.get('explanation'))}</p>"
                f'<p class="muted">Evidence: {citations or "—"}</p>'
                "</div>"
            )
    else:
        parts.append("<p>No configured rules produced a finding.</p>")

    parts.append("<h2>9. Methodology and Limitations</h2>")
    if limitations:
        parts.append("<ul>" + "".join(f"<li>{_esc(item)}</li>" for item in limitations) + "</ul>")
    else:
        parts.append("<p>No methodology notes recorded.</p>")

    parts.append("<h2>10. Source Reference Appendix</h2>")
    if appendix:
        parts.append(
            _render_table(
                ["Filename", "Evidence ID", "SHA-256"],
                [
                    [
                        _esc(src.get("filename")),
                        f"<code>{_esc(src.get('evidence_id'))}</code>",
                        f"<code>{_esc(src.get('sha256'))}</code>",
                    ]
                    for src in appendix
                ],
            )
        )
    else:
        parts.append("<p>No source files recorded.</p>")

    parts.append("<h2>11. Evaluation Metrics</h2>")
    if evaluation:
        parts.append(f"<pre>{_esc(json.dumps(evaluation, indent=2))}</pre>")
    else:
        parts.append("<p>No ground-truth evaluation was available when this report was generated.</p>")

    html_doc = f"<!DOCTYPE html><html><head><meta charset=\"utf-8\"></head><body>{''.join(parts)}</body></html>"
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    story = pymupdf.Story(html=html_doc, user_css=_CSS)
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (36, 36, -36, -36)
    more = True
    pages = 0
    while more and pages < 200:
        device = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(device, None)
        writer.end_page()
        pages += 1
    writer.close()
    return buffer.getvalue()
