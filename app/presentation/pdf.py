"""Render the immutable proposal version supplied by Jorge's delivery hook."""

from decimal import Decimal
from html import escape
from io import BytesIO

import pymupdf

from .greenview import work_description


def money(cents):
    return f"${Decimal(cents) / 100:,.2f}"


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


def render_pdf(proposal):
    quote = proposal["quote"]
    customer = proposal["customer_request"]["customer_name"]
    identity = f"{proposal['proposal_id']} / v{proposal['version']}"
    parts = [
        "<h1>Greenview Services</h1>", f"<p>Prepared for {escape(customer)}</p>",
    ]
    address = proposal["customer_request"].get("service_address")
    if address:
        parts.append(f"<p>Service address: {escape(address)}</p>")
    parts.append(f"<h2>{escape(proposal['title'])}</h2>")
    for item in quote["items"]:
        parts.append(f"<p>{escape(work_description(item))} &mdash; {money(item['line_total_cents'])}</p>")
    parts.append(f"<p><b>Total ({escape(quote['currency'])}): {money(quote['total_cents'])}</b></p>")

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
        sections["Scheduling"].append("Greenview will confirm the appointment separately.")
    for heading, lines in sections.items():
        if lines:
            parts.append(f"<h3>{heading}</h3><p>{escape(' '.join(dict.fromkeys(lines)))}</p>")
    parts.append(f"<p>Proposal {escape(identity)}</p>")
    stream = BytesIO()
    writer = pymupdf.DocumentWriter(stream)
    page = pymupdf.paper_rect("letter")
    frame = page + (48, 48, -48, -48)
    css = ("body {font-family: sans-serif; color: #20352b; font-size: 11pt;} "
           "h1 {color: #24563d; font-size: 23pt;} h3 {color: #24563d; margin-bottom: 3pt;}")
    pymupdf.Story(html="".join(parts), user_css=css).write(writer, lambda *_: (page, frame, None))
    writer.close()
    return {"proposal_id": proposal["proposal_id"], "version": proposal["version"],
            "artifact_id": f"{proposal['proposal_id']}-v{proposal['version']}", "pdf_bytes": stream.getvalue()}
