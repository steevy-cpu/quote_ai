"""Exercise staff clipboard actions and the customer form on a separate website."""

from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import sqlite3
from threading import Thread

from playwright.sync_api import expect


def sharing_journey(desk, staff, visitor, app_url, database):
    staff.grant_permissions(["clipboard-read", "clipboard-write"], origin=app_url)
    desk.get_by_role("button", name="Share quote form").click()
    expect(desk.get_by_role("heading", name="Quote form", exact=True)).to_be_visible()
    desk.get_by_role("navigation", name="Workspace navigation").get_by_role("button", name="Dashboard").click()
    desk.get_by_role("navigation", name="Tools").get_by_role("button", name="Quote form").click()
    # The server is reached via 127.0.0.1 by staff but configured to share localhost.
    public_url = app_url.replace("127.0.0.1", "localhost") + "/"
    expect(desk.get_by_label("Public form URL")).to_have_value(public_url)
    expect(desk.get_by_text("Local preview — this link only works on this computer.")).to_be_visible()

    def copied(action, label):
        desk.bring_to_front()
        desk.get_by_role("button", name=action, exact=True).click()
        expect(desk.get_by_role("status")).to_have_text(label)
        return desk.evaluate("navigator.clipboard.readText()")

    shared = copied("Copy link", "Form link copied.")
    button = copied("Copy button HTML", "Request a quote button HTML copied.")
    iframe = copied("Copy iframe HTML", "Embedded quote form HTML copied.")
    assert shared == public_url and button == desk.get_by_label("Request a quote button").input_value()
    assert iframe == desk.get_by_label("Embedded quote form").input_value()
    with desk.expect_popup() as opened:
        desk.get_by_role("link", name="Open form").click()
    expect(opened.value).to_have_url(shared)
    expect(opened.value.get_by_label("Requested work")).to_be_visible()
    opened.value.close()
    artifact_dir = os.environ.get("QUOTEAI_PDF_REVIEW_DIR")
    if artifact_dir:
        Path(artifact_dir).mkdir(parents=True, exist_ok=True)
        desk.screenshot(path=str(Path(artifact_dir) / "quote-form-sharing.png"), full_page=True)

    def start(form, name, message):
        form.get_by_label("Customer name").fill(name)
        form.get_by_label("Customer email").fill("customer@example.org")
        form.get_by_label("Requested work").fill(message)
        form.get_by_role("button", name="Submit request").click()

    def receipt(form):
        expect(form.get_by_role("heading", name="Request received")).to_be_visible(timeout=60000)
        expect(form.get_by_text("Greenview will review your request.", exact=False)).to_be_visible()
        expect(form.get_by_text("Powered by QuoteAI", exact=True)).to_be_visible()

    page = visitor.new_page()
    assert visitor.request.get(shared + "api/proposals").status == 403
    page.goto(shared)
    start(page, "Jordan Link", "How much for two garden visits?")
    receipt(page)

    html = ('<!doctype html><html lang="en"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Community garden</title><h1>Community garden</h1>' + button + iframe + '</html>').encode()

    class Website(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

    with ThreadingHTTPServer(("127.0.0.1", 0), Website) as website:
        thread = Thread(target=website.serve_forever, daemon=True)
        thread.start()
        try:
            page.set_viewport_size({"width": 320, "height": 640})
            page.goto(f"http://127.0.0.1:{website.server_port}/")
            expect(page.get_by_role("link", name="Request a quote", exact=True)).to_have_attribute("href", shared)
            form = page.frame_locator('iframe[title="Request a quote from Greenview Services"]')
            expect(form.get_by_label("Requested work")).to_be_visible()
            assert page.evaluate("location.origin") != form.locator("body").evaluate("el => el.ownerDocument.location.origin")
            form.get_by_role("button", name="Submit request").click()
            expect(form.get_by_label("Customer name")).to_be_focused()
            start(form, "Casey Embed", "Please mow my lawn.")
            reply = form.get_by_label("Clarification")
            expect(reply).to_be_focused()
            expect(form.get_by_role("status")).to_contain_text("mowable lawn")
            assert reply.evaluate("""el => {
                const rect = el.getBoundingClientRect();
                return rect.top >= 0 && rect.bottom <= innerHeight &&
                  document.documentElement.scrollWidth <= document.documentElement.clientWidth;
            }"""), "Clarification must fit in the narrow scrolling frame"
            if artifact_dir:
                page.screenshot(path=str(Path(artifact_dir) / "phone-clarification.png"))
            reply.fill("Okay it’s 400 square feet.")
            form.get_by_role("button", name="Submit clarification").click()
            receipt(form)
            expect(form.get_by_text("Mow 400 sq ft of lawn per visit", exact=True)).to_be_visible()
            # The same embedding site cannot frame the staff sign-in.
            with page.expect_event("console", predicate=lambda msg: "frame-ancestors" in msg.text or
                                             "X-Frame-Options" in msg.text):
                page.locator("iframe").evaluate("(el, url) => { el.src = url; }", shared + "staff")
            expect(page.frame_locator("iframe").get_by_label("Local staff review key")).to_have_count(0)
        finally:
            website.shutdown()
            thread.join()

    desk.bring_to_front()
    desk.get_by_role("navigation", name="Workspace navigation").get_by_role("button", name="Requests").click()
    desk.get_by_role("button", name="Refresh requests").click()
    rows = desk.locator(".request-list .request-row")
    expect(rows).to_have_count(2)
    for name, total in (("Jordan Link", "$50.00"), ("Casey Embed", "$16.00")):
        row = rows.filter(has_text=name)
        expect(row).to_have_count(1)
        expect(row).to_contain_text("Ready for review")
        expect(row).to_contain_text(total)
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("SELECT json_array_length(messages) FROM website_requests ORDER BY created_at").fetchall() == [(1,), (2,)]
        assert db.execute("SELECT COUNT(*), COUNT(DISTINCT request_id) FROM proposal_versions").fetchone() == (2, 2)
    print("Real clipboard, signed-out link and separate-origin 320px embed passed. "
          "Clarification remained visible. Exactly two inbox requests and two drafts; staff framing blocked.")
