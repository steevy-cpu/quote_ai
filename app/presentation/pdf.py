"""Render the immutable proposal version supplied by Jorge's delivery hook."""

from decimal import Decimal
from html import escape
from io import BytesIO

import pymupdf


def money(cents):
    return f"${Decimal(cents) / 100:,.2f}"


def render_pdf(proposal):
    customer = proposal["customer_request"]
    quote = proposal["quote"]
    identity = f"{proposal['proposal_id']} / v{proposal['version']}"
    parts = [
        "<h1>Greenview Services</h1>", f"<h2>{escape(proposal['title'])}</h2>",
        f"<p>Proposal {escape(identity)}</p>",
        f"<p>Prepared for {escape(customer['customer_name'])} &lt;{escape(customer['customer_email'])}&gt;</p>",
        f"<h3>Scope</h3><p>{escape(proposal['scope'])}</p>", "<h3>Quoted work</h3>",
    ]
    for item in quote["items"]:
        parts.append(f"<p>{escape(item['service_id'])}: {escape(item['quantity'])} {escape(item['unit'])} "
                     f"at {money(item['unit_price_cents'])} = {money(item['line_total_cents'])}</p>")
    parts.append(f"<p><b>Total ({escape(quote['currency'])}): {money(quote['total_cents'])}</b></p>")
    for exclusion in proposal["exclusions"]:
        parts.append(f"<p>Excluded: {escape(exclusion)}</p>")
    parts.append("<h3>Company policy references</h3>")
    for p in proposal["citations"]:
        parts.append(f"<p><b>{escape(p['chunk_id'])} &middot; {escape(p['source'])}</b><br>{escape(p['text'])}</p>")
    stream = BytesIO()
    writer = pymupdf.DocumentWriter(stream)
    page = pymupdf.paper_rect("letter")
    frame = page + (48, 48, -48, -48)
    pymupdf.Story(html="".join(parts)).write(writer, lambda *_: (page, frame, None))
    writer.close()
    return {"proposal_id": proposal["proposal_id"], "version": proposal["version"],
            "artifact_id": f"{proposal['proposal_id']}-v{proposal['version']}", "pdf_bytes": stream.getvalue()}
