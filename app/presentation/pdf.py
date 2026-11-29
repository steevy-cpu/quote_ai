"""Render the immutable proposal version supplied by Jorge's delivery hook."""

from decimal import Decimal
from html import escape
from io import BytesIO
from itertools import zip_longest
import re
import textwrap

import pymupdf

from app.backend.pricing import usd_rate
from .greenview import work_description


def money(cents):
    dollars, remainder = divmod(abs(cents), 100)
    return f"{'-' if cents < 0 else ''}${dollars:,}.{remainder:02d}"


# Only use clauses present in this version's saved evidence for quoted services.
# A loosely related passage returned by retrieval cannot expand the quoted work.
POLICY_LINES = {
    "lawn_mowing": ("SG-02", (
        ("Scope", "Lawn mowing includes cutting the grass and edging along accessible paths."),
        ("Scope", "Clippings stay on the lawn."),
        ("Exclusions", "Hauling them away is excluded."),
    )),
    "yard_cleanup": ("SG-03", (
        ("Scope", "We gather loose leaves and small fallen twigs into a designated pile on your property."),
        ("Exclusions", "Off-site hauling and tree removal are excluded."),
    )),
    "garden_visit": ("SG-04", (
        ("Scope", "A garden visit includes hand-weeding and a visual check of existing beds."),
        ("Exclusions", "Plant purchases and installation are excluded."),
    )),
}


def readable_scope(proposal):
    scope = proposal["scope"]
    # Older drafts used catalog tokens in their generated scope.
    for item in proposal["quote"]["items"]:
        old = f"{item['quantity']} {item['unit']} of {item['service_id'].replace('_', ' ')}."
        scope = scope.replace(old, work_description(item) + ".")
    return scope.replace("sq_ft", "sq ft")


def policy_sections(proposal):
    quote = proposal["quote"]
    evidence = {c["chunk_id"]: c["text"] for c in proposal["citations"]}
    sections = {"Scope": [readable_scope(proposal)], "Exclusions": list(proposal["exclusions"]), "Scheduling": []}
    for service in dict.fromkeys(item["service_id"] for item in quote["items"]):
        if service in POLICY_LINES:
            chunk, clauses = POLICY_LINES[service]
            for heading, sentence in clauses:
                if sentence in evidence.get(chunk, ""):
                    sections[heading].append("Grass clipping removal is excluded."
                                             if sentence == "Hauling them away is excluded." else sentence)
    scheduling = "A price quote does not reserve the date. Greenview staff must confirm the appointment."
    if scheduling in evidence.get("VQ-02", ""):
        sections["Scheduling"].append(scheduling)
    return sections


CSS = """
body { margin: 0; font-family: sans-serif; font-size: 10pt; color: #23334c; }
p { margin: 0; }
.kicker { color: #087f70; font-size: 8.5pt; font-weight: bold; letter-spacing: 1.4pt; }
h1 { font-size: 24pt; margin: 7pt 0 19pt; line-height: 1.12; }
h2 { font-size: 12pt; margin: 21pt 0 8pt; }
.copy { color: #52677d; line-height: 1.45; }
table { width: 100%; margin: 0; border-spacing: 0; }
.contacts { background: #f4f8fa; }
.contacts td { width: 50%; vertical-align: top; padding: 1pt 14pt; color: #536a80; line-height: 1.45; }
.contacts .label td { padding-top: 13pt; padding-bottom: 6pt; color: #63798e; font-weight: bold; font-size: 8pt; }
.contacts .last td { padding-bottom: 13pt; }
.contacts b { color: #23334c; }
.services td { padding: 9pt 7pt; border-bottom: 0.6pt solid #e5eaf1; font-size: 9.5pt; }
.services .head td { background: #f1f5f7; font-weight: bold; font-size: 9pt; color: #52677d; }
.number { text-align: right; }
.total { text-align: right; font-weight: bold; margin: 11pt 7pt 4pt; }
.amount { color: #087f70; font-size: 19pt; }
"""


def html_text(value, width=516, size=10):
    # MuPDF wraps prose at spaces. Give exceptionally long uninterrupted tokens
    # break opportunities as well, including user-entered titles and addresses.
    def fit_token(match):
        token = match[0]
        if pymupdf.get_text_length(token, fontname="hebo", fontsize=size) <= width:
            return token
        # A full em per character also leaves room for wide fallback glyphs.
        return "\u200b".join(textwrap.wrap(token, max(1, int(width / size)), break_on_hyphens=False))

    value = re.sub(r"\S+", fit_token, value)
    return escape(value).replace("\n", "<br>")


def contact_blocks(values):
    lines = []
    for value, bold in values:
        if value and value.strip():
            # A Story table row must fit on a page. Split oversized fields,
            # leaving normal contacts together in a single top-aligned cell.
            for i, block in enumerate(textwrap.wrap(value, width=320, break_on_hyphens=False)):
                if i or (lines and len(value) > 320):
                    yield "<br>".join(lines)
                    lines = []
                text = html_text(block, width=216)
                lines.append(f"<b>{text}</b>" if bold else text)
    if lines:
        yield "<br>".join(lines)


def contact_panel(customer):
    left = contact_blocks([(customer["customer_name"], True), (customer["customer_email"], False),
                           (customer.get("service_address"), False)])
    right = contact_blocks([("Greenview Services", True), ("hello@greenview.example", False),
                           ("(555) 010-2400", False)])
    rows = list(zip_longest(left, right, fillvalue=""))
    parts = ['<table class="contacts"><tr class="label"><td>PREPARED FOR</td><td>PREPARED BY</td></tr>']
    for index, (customer_line, company_line) in enumerate(rows):
        style = ' class="last"' if index == len(rows) - 1 else ""
        parts.append(f"<tr{style}><td>{customer_line}</td><td>{company_line}</td></tr>")
    return "".join(parts) + "</table>"


def pricing_table(quote):
    parts = ['<h2>Proposed services</h2><table class="services"><tr class="head">'
             '<td style="width:262pt">Service</td><td class="number" style="width:66pt">Qty</td>'
             '<td class="number" style="width:76pt">Rate</td><td class="number" style="width:56pt">Total</td></tr>']
    for item in quote["items"]:
        service = item["service_id"].replace("_", " ").capitalize()
        unit = item["unit"].replace("_", " ")
        plural = unit + "s" if unit in ("visit", "hour") and Decimal(item["quantity"]) != 1 else unit
        parts.append(f'<tr><td>{escape(service)}</td><td class="number">{html_text(item["quantity"], 66)} {escape(plural)}</td>'
                     f'<td class="number">{html_text("$" + usd_rate(item["unit_price_cents"]), 76)} per {escape(unit)}</td>'
                     f'<td class="number">{html_text(money(item["line_total_cents"]), 56)}</td></tr>')
    only_mowing = all(item["service_id"] == "lawn_mowing" for item in quote["items"])
    label = "Estimated total per visit" if only_mowing else "Estimated total"
    parts.append(f'</table><p class="total">{label}: &nbsp; <span class="amount">{html_text(money(quote["total_cents"]), size=19)}</span></p>')
    return "".join(parts)


def page_furniture(page, proposal):
    navy = (0.137, 0.20, 0.30)
    teal = (0.031, 0.498, 0.439)
    muted = (0.35, 0.43, 0.51)
    line = (0.88, 0.91, 0.93)
    left, right = 48, page.rect.width - 48
    page.draw_rect((left, 38, left + 32, 70), radius=0.22, color=None, fill=teal)
    # A four-point sparkle and two small glints, as in Oleksii's preview.
    white = (1, 1, 1)
    page.draw_polyline([(63, 44), (65, 51), (72, 53), (65, 55), (63, 62),
                        (61, 55), (54, 53), (61, 51), (63, 44)], color=white, width=1.35, lineJoin=1)
    page.draw_line((70, 46), (74, 46), color=white, width=1.2)
    page.draw_line((72, 44), (72, 48), color=white, width=1.2)
    page.draw_circle((56.5, 60), 1.15, color=white, width=1)
    page.insert_text((90, 52), "Greenview Services", fontname="hebo", fontsize=15, color=navy)
    page.insert_text((90, 68), "Professional services", fontsize=8.8, color=muted)
    page.draw_rect((right - 95, 43, right, 65), radius=0.19, color=None, fill=(0.88, 0.96, 0.93))
    page.insert_text((right - 86, 57), "PROPOSAL · DEMO", fontname="hebo", fontsize=8.4, color=teal)
    page.draw_line((left, 93), (right, 93), color=line, width=0.65)

    page.draw_line((left, 736), (right, 736), color=line, width=0.65)
    page.insert_text((left, 752), "Powered by QuoteAI", fontsize=8.3, color=muted)
    version = f"Proposal {proposal['proposal_id']}  ·  Approved v{proposal['version']}"
    width = pymupdf.get_text_length(version, fontsize=8.3)
    page.insert_text((right - width - 4, 752), version, fontsize=8.3, color=muted)


def render_pdf(proposal):
    sections = policy_sections(proposal)
    parts = ['<p class="kicker">PROJECT PROPOSAL</p>', f'<h1>{html_text(proposal["title"], size=24)}</h1>',
             contact_panel(proposal["customer_request"]), '<h2>Project overview</h2>',
             '<p class="copy">' + html_text(" ".join(dict.fromkeys(sections["Scope"]))) + '</p>',
             pricing_table(proposal["quote"])]
    for heading in ("Exclusions", "Scheduling"):
        if sections[heading]:
            parts.append(f'<h2>{heading}</h2><p class="copy">{html_text(" ".join(dict.fromkeys(sections[heading])))}</p>')
    stream = BytesIO()
    writer = pymupdf.DocumentWriter(stream)
    letter = pymupdf.paper_rect("letter")
    frame = pymupdf.Rect(48, 122, letter.width - 48, 704)
    pymupdf.Story(html="".join(parts), user_css=CSS).write(writer, lambda *_: (letter, frame, None))
    writer.close()
    with pymupdf.open(stream=stream.getvalue(), filetype="pdf") as doc:
        for page in doc:
            page_furniture(page, proposal)
        pdf = doc.tobytes(garbage=4, deflate=True)
    return {"proposal_id": proposal["proposal_id"], "version": proposal["version"],
            "artifact_id": f"{proposal['proposal_id']}-v{proposal['version']}", "pdf_bytes": pdf}
