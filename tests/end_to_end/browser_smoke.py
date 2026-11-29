"""Run the built React app in Chromium against a temporary SQLite outbox."""

from contextlib import closing
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

import pymupdf
from playwright.sync_api import expect, sync_playwright


def customer_requests(page, db):
    property_request = ["I need landscaping for a 2,500 sq. ft. property.", "Lawn mowing",
                        "okay, 2,500 sq. ft. property."]
    cases = [
        ("Pat", property_request + ["yes, all of it"], "Mow 2500 sq ft of lawn per visit"),
        ("Lee", property_request + ["only 400 square feet is grass"], "Mow 400 sq ft of lawn per visit"),
        ("Sam", ["How much for two garden visits, and can you come Friday?"], "Garden care for 2 visits"),
        ("Emily Carter", ["How much do you guys charge people for a regular lawn mowing service? My yard is really small.",
                          "Okay, but it is really small.", "Okay it’s 400 square feet."], "Mow 400 sq ft of lawn per visit"),
        ("Morgan Ellis", ["Please mow 600 square feet of mowable lawn. Could you come Friday?"], "Mow 600 sq ft of lawn per visit"),
    ]
    request_ids = set()
    with closing(sqlite3.connect(db)) as connection:
        for index, (name, messages, expected_work) in enumerate(cases):
            if index:
                page.get_by_role("link", name="New request").click()
            expect(page.get_by_role("heading", name="What can we help you with?")).to_be_visible()
            page.get_by_label("Customer name").fill(name)
            page.get_by_label("Customer email").fill("customer@example.com")
            address = "400 Cedar Lane" if name in ("Emily Carter", "Morgan Ellis") else ""
            page.get_by_label("Service address").fill(address)
            for turn, message in enumerate(messages):
                page.get_by_label("Clarification" if turn else "Requested work").fill(message)
                with page.expect_response(lambda r: r.url.endswith("/api/intake"), timeout=60000) as response:
                    page.get_by_role("button", name="Submit clarification" if turn else "Submit request").click()
                payload = response.value.request.post_data_json
                assert payload["messages"] == messages[:turn + 1]
                assert payload["service_address"] == address
                if not turn:
                    request_id = payload["request_id"]
                    assert request_id not in request_ids
                    request_ids.add(request_id)
                assert payload["request_id"] == request_id
                assert response.value.ok, response.value.text()
                result = response.value.json()
                complete = turn == len(messages) - 1
                count = connection.execute("SELECT count(*) FROM quote_snapshots").fetchone()[0]
                assert count == index + int(complete)
                if complete:
                    assert result == {"receipt": {"work": [expected_work]}}
                    expect(page.get_by_role("heading", name="Request received")).to_be_visible()
                    expect(page.get_by_text(expected_work, exact=True)).to_be_visible()
                    expect(page.get_by_text("Greenview will review", exact=False)).to_be_visible()
                    expect(page.locator('input[type=password], .total-row')).to_have_count(0)
                    expect(page.get_by_role("button", name="Approve", exact=False)).to_have_count(0)
                    expect(page.get_by_text("SG-02", exact=False)).to_have_count(0)
                else:
                    question = result["question"]
                    expect(page.get_by_role("status")).to_contain_text(question)
                    if messages[:3] == property_request:
                        assert ("Which service" if turn == 0 else "2,500") in question
                    else:
                        assert "mowable lawn" in question
    print("Customer receipts passed for both property clarifications, Friday garden visits and Emily's 400 sq ft.")


def unlock_staff(context, url, key):
    page = context.new_page()
    page.goto(url + "/?demo")
    expect(page).to_have_url(url + "/staff")
    assert page.evaluate("localStorage.length") == 0
    expect(page.get_by_role("heading", name="QuoteAI | Greenview staff workspace")).to_be_visible()
    assert context.request.get(url + "/api/proposals").status == 403
    page.get_by_label("Local staff review key").fill(key)
    page.get_by_role("button", name="Unlock workspace").click()
    expect(page.locator(".stat-value")).to_have_text(["0", "0", "0", "0"])
    expect(page.get_by_role("navigation", name="Workspace navigation").get_by_role("button")).to_have_text(
        ["Dashboard", "Requests", "Local outbox"])
    return page


def staff_review(context, page, url, key, db):
    page.bring_to_front()
    page.get_by_role("button", name="Refresh requests").click()
    expect(page.locator(".stat-value")).to_have_text(["5", "5", "0", "0"])
    rows = page.locator(".request-list button")
    expect(rows).to_have_count(5)
    for i, (name, price) in enumerate((("Morgan Ellis", "$24.00"), ("Emily Carter", "$16.00"), ("Sam", "$50.00"), ("Lee", "$16.00"), ("Pat", "$100.00"))):
        expect(rows.nth(i)).to_contain_text(name)
        expect(rows.nth(i)).to_contain_text(price)
    with page.expect_response(lambda r: "/api/proposals/" in r.url) as detail:
        rows.first.click()
    p = detail.value.json()
    assert p["customer_request"]["service_address"] == "400 Cedar Lane"
    assert "Cedar Lane" not in p["customer_request"]["message"]
    expect(page.locator(".review-contact").get_by_text("400 Cedar Lane", exact=True)).to_be_visible()
    path = url + "/api/proposals/" + p["proposal_id"]
    assert context.request.get(path).status == 403
    assert context.request.post(path + "/approve", data={"version": p["version"]}).status == 403
    expect(page.locator(".total-row strong")).to_have_text("$24.00")
    expect(page.get_by_role("paragraph").filter(has_text="Mow 600 square feet of lawn per visit.")).to_be_visible()
    expect(page.locator(".policy-passage").get_by_text("SG-02", exact=True)).to_be_visible()
    stage = page.get_by_role("button", name="Stage in local outbox")
    expect(stage).to_be_disabled()
    page.get_by_role("button", name="Approve version 1").click()
    expect(stage).to_be_enabled()
    nav = page.get_by_role("navigation", name="Workspace navigation")
    nav.get_by_role("button", name="Dashboard").click()
    expect(page.locator(".stat-value")).to_have_text(["5", "4", "1", "0"])
    page.locator(".action-card").get_by_role("button", name="Morgan Ellis", exact=False).click()
    stage.click()
    expect(page.get_by_text("PDF staged in local outbox", exact=True)).to_be_visible()
    with page.expect_response(lambda r: r.url.endswith("/versions/1/pdf")) as artifact:
        page.get_by_role("button", name="Open staged PDF").click()
    frame = page.get_by_title("Staged proposal PDF")
    expect(frame).to_be_visible()
    assert frame.get_attribute("src").startswith("blob:")
    assert artifact.value.headers["content-type"] == "application/pdf"
    viewer_bytes = frame.evaluate("async el => Array.from(new Uint8Array(await (await fetch(el.src)).arrayBuffer()))")
    pdf = bytes(viewer_bytes)
    attachment = context.request.get(path + "/versions/1/pdf", headers={"X-Review-Key": key})
    assert attachment.ok and attachment.body() == pdf, "Viewer differs from the authenticated PDF download"
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        text = " ".join(" ".join(p.get_text() for p in doc).split())
        for content in ("Greenview Services", "Morgan Ellis", "400 Cedar Lane", "600 sq ft", "$0.04 per sq ft",
                        "Estimated total per visit: $24.00", "Clippings stay", "Powered by QuoteAI", "Approved v1"):
            assert content in text, text
        for private in ("DEMO", "sq_ft", "lawn_mowing", "SG-02"):
            assert private not in text, text
    with page.expect_response(lambda r: r.url.endswith("/send")):
        page.get_by_role("button", name="Retry staging").click()
    with closing(sqlite3.connect(db)) as connection:
        assert connection.execute("SELECT version, attachment FROM email_outbox").fetchall() == [(1, pdf)]
    page.get_by_role("button", name="Back to requests").click()
    rows.filter(has=page.get_by_text("Sam", exact=True)).click()
    expect(page.locator(".policy-passage").get_by_text("SG-04", exact=True)).to_be_visible()
    expect(page.locator(".policy-passage").get_by_text("VQ-02", exact=True)).to_be_visible()
    expect(page.get_by_text("Friday (pending staff confirmation)", exact=False).first).to_be_visible()
    nav.get_by_role("button", name="Dashboard").click()
    expect(page.locator(".stat-value")).to_have_text(["5", "4", "0", "1"])
    nav.get_by_role("button", name="Local outbox").click()
    expect(page.locator(".outbox-entry")).to_have_count(1)
    expect(page.locator(".outbox-entry")).to_contain_text("Morgan Ellis")
    expect(page.locator(".outbox-entry")).to_contain_text("Version 1")
    page.get_by_role("button", name="Open staged PDF").click()
    expect(page.get_by_title("Staged proposal PDF")).to_be_visible()
    outbox_bytes = frame.evaluate("async el => Array.from(new Uint8Array(await (await fetch(el.src)).arrayBuffer()))")
    assert bytes(outbox_bytes) == pdf, "Local outbox viewer must open the saved attachment"
    review_dir = os.environ.get("QUOTEAI_PDF_REVIEW_DIR")
    if review_dir:
        folder = Path(review_dir)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "greenview-mowing.pdf").write_bytes(pdf)
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            assert len(doc) == 1 and doc[0].rect == pymupdf.paper_rect("letter")
            doc[0].get_pixmap(matrix=pymupdf.Matrix(2, 2)).save(folder / "greenview-mowing.png")
    page.get_by_label("Search customer requests").fill("Sam")
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("$50.00")
    page.get_by_role("button", name="Lock workspace").click()
    expect(page.get_by_label("Local staff review key")).to_have_value("")
    expect(page.locator(".request-list button")).to_have_count(0)
    print("Separate Chromium windows: empty authenticated dashboard; 5 real requests; "
          "$24 per visit with SG-02; approved v1; one staged PDF after retry, opened from local outbox; "
          "4 pending, 1 outbox entry. Staff search and lock passed.")


def staff_mvp(customer, staff, url, key, db):
    page = customer.new_page()
    page.goto(url)
    first = "I need landscaping for a 2,500 sq. ft. property."
    reply = "Only 400 sq. ft. needs mowing."

    def submit(name, message, clarify=False):
        if not clarify:
            page.get_by_label("Customer name").fill(name)
            page.get_by_label("Customer email").fill("customer@example.org")
        page.get_by_label("Clarification" if clarify else "Requested work").fill(message)
        with page.expect_response(lambda r: r.url.endswith("/api/intake"), timeout=60000) as response:
            page.get_by_role("button", name="Submit clarification" if clarify else "Submit request").click()
        assert response.value.ok, response.value.text()
        return response.value.request.post_data_json["request_id"]

    # Staff opens the workspace after this visitor's first message, before a price exists.
    rid = submit("River Lane", first)
    expect(page.get_by_role("status")).to_contain_text("Which service")
    desk = staff.new_page()
    desk.goto(url + "/?demo")
    expect(desk).to_have_url(url + "/staff")
    desk.get_by_label("Local staff review key").fill(key)
    desk.get_by_role("button", name="Unlock workspace").click()
    nav = desk.get_by_role("navigation", name="Workspace navigation")
    tools = desk.get_by_role("navigation", name="Tools")
    rows = desk.locator(".request-list button")
    expect(desk.locator(".stat-value")).to_have_text(["1", "0", "0", "0"])
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("Awaiting clarification")
    expect(desk.get_by_text("Connected", exact=True)).to_have_count(5, timeout=60000)
    folder = os.environ.get("QUOTEAI_PDF_REVIEW_DIR")

    def capture(name):
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)
            desk.screenshot(path=str(Path(folder) / (name + ".png")), full_page=True)

    capture("dashboard")
    nav.get_by_role("button", name="Requests").click()
    desk.get_by_label("Search customer requests").fill("2,500")
    expect(rows).to_have_count(1)
    capture("requests")
    rows.first.click()
    expect(desk.get_by_text(first, exact=True)).to_be_visible()
    with closing(sqlite3.connect(db)) as connection:
        assert connection.execute("SELECT count(*) FROM quote_snapshots").fetchone() == (0,)
    assert submit("", reply, clarify=True) == rid
    expect(page.get_by_role("heading", name="Request received")).to_be_visible()
    nav.get_by_role("button", name="Requests").click()
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("Ready for review")
    rows.first.click()
    desk.get_by_text("Record details", exact=True).click()
    expect(desk.locator(".review-ids").get_by_text(rid, exact=True)).to_be_visible()
    desk.get_by_text("Record details", exact=True).click()
    expect(desk.locator(".policy-passage").get_by_text("SG-02", exact=True)).to_be_visible()
    expect(desk.locator(".total-row strong")).to_have_text("$16.00")
    desk.get_by_text("Original request", exact=True).click()
    expect(desk.locator(".request-message")).to_contain_text(first)
    expect(desk.locator(".request-message")).to_contain_text(reply)
    desk.get_by_text("Original request", exact=True).click()
    desk.get_by_role("button", name="Approve version 1").click()
    desk.get_by_role("button", name="Stage in local outbox").click()
    with desk.expect_response(lambda r: r.url.endswith("/send") and r.ok):
        desk.get_by_role("button", name="Retry staging").click()
    expect(desk.get_by_text("Staged in local outbox", exact=True)).to_be_visible()
    expect(desk.locator(".policy-catalog code").filter(has_text="sq_ft")).to_be_visible()
    if folder:
        desk.locator(".review-grid").screenshot(path=str(Path(folder) / "staged-proposal-review.png"))
    nav.get_by_role("button", name="Local outbox").click()
    expect(desk.locator(".outbox-entry")).to_have_count(1)

    def open_attachment(total, version, rate):
        desk.get_by_role("button", name="Open staged PDF").first.click()
        frame = desk.get_by_title("Staged proposal PDF")
        expect(frame).to_be_visible()
        pdf = bytes(frame.evaluate("async el => Array.from(new Uint8Array(await (await fetch(el.src)).arrayBuffer()))"))
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            text = " ".join(document[0].get_text().split())
            assert "DEMO" not in text and "PROPOSAL" in text, text
            for expected in ("Estimated total per visit: " + total, "Approved v" + str(version), rate + " per sq ft"):
                assert expected in text, text
        return pdf

    original = open_attachment("$16.00", 1, "$0.04")
    with closing(sqlite3.connect(db)) as connection:
        assert connection.execute("SELECT attachment FROM email_outbox").fetchall() == [(original,)]
    tools.get_by_role("button", name="Integrations").click()
    expect(desk.get_by_text("Connected", exact=True)).to_have_count(5, timeout=60000)
    expect(desk.get_by_text("Coming soon", exact=True)).to_have_count(3)
    capture("integrations")
    tools.get_by_role("button", name="Pricing").click()
    desk.get_by_label("Lawn mowing USD rate").fill("0.05")
    desk.get_by_role("button", name="Change from $0.04 to $0.05", exact=False).click()
    expect(desk.get_by_role("status")).to_contain_text("rate saved")
    for name in ("Avery Park", "Jordan Reed"):
        page.get_by_role("link", name="New request").click()
        submit(name, "Mow 400 square feet of lawn.")
        expect(page.get_by_role("heading", name="Request received")).to_be_visible()
        nav.get_by_role("button", name="Requests").click()
        desk.get_by_role("button", name="Refresh requests").click()
        row = rows.filter(has=desk.get_by_text(name, exact=True))
        expect(row).to_contain_text("$20.00")
        if name == "Jordan Reed":
            break
        row.click()
        desk.get_by_role("button", name="Adjust draft price").click()
        desk.get_by_label("Adjusted unit rate").fill("0.045")
        desk.get_by_label("Reason for adjustment").fill("One-time courtesy rate")
        desk.get_by_role("button", name="Preview adjustment").click()
        expect(desk.get_by_text("Revised total", exact=False)).to_contain_text("$18.00")
        desk.get_by_role("button", name="Save adjusted version").click()
        expect(desk.locator(".total-row strong")).to_have_text("$18.00")
        expect(desk.get_by_role("button", name="Stage in local outbox")).to_be_disabled()
        desk.get_by_role("button", name="Approve version 2").click()
        desk.get_by_role("button", name="Stage in local outbox").click()
        expect(desk.get_by_text("PDF staged in local outbox", exact=True)).to_be_visible()
        nav.get_by_role("button", name="Local outbox").click()
        expect(desk.locator(".outbox-entry")).to_have_count(2)
        open_attachment("$18.00", 2, "$0.045")
    expect(rows.filter(has=desk.get_by_text("River Lane", exact=True))).to_contain_text("$16.00")
    with closing(sqlite3.connect(db)) as connection:
        assert connection.execute("SELECT count(*) FROM email_outbox WHERE attachment=?", (original,)).fetchone() == (1,)
    print("Two Chromium sessions: pending 2,500 sq ft request → same ID, 400 sq ft, $16, SG-02; "
          "retry produced one PDF. Five verified integrations. Catalog $0.05 → $20; "
          "adjustment $0.045 → approved v2 $18 PDF; next visitor $20. Original attachment unchanged.")


def main():
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory() as temp, closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        url = f"http://127.0.0.1:{port}"
        db = Path(temp) / "journey.sqlite3"
        key = secrets.token_urlsafe()
        env = {**os.environ, "QUOTEAI_REVIEW_KEY": key}
        if "--sharing" in sys.argv:
            env["QUOTEAI_PUBLIC_BASE_URL"] = f"http://localhost:{port}"
        server = subprocess.Popen([sys.executable, "-B", "-m", "app.web", "--port", str(port),
                                   "--database", str(db)], cwd=root, env=env)
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("The local API exited during startup")
                try:
                    with urlopen(url, timeout=2):
                        break
                except URLError:
                    time.sleep(0.2)
            else:
                raise RuntimeError("The local API did not become ready")
            with sync_playwright() as engine:
                browser = engine.chromium.launch(channel="chromium")
                staff = browser.new_context()
                customer = browser.new_context()
                if "--staff-mvp" in sys.argv:
                    staff_mvp(customer, staff, url, key, db)
                    browser.close()
                    return
                dashboard = unlock_staff(staff, url, key)
                if "--sharing" in sys.argv:
                    from browser_sharing import sharing_journey
                    sharing_journey(dashboard, staff, customer, url, db)
                    browser.close()
                    return
                page = customer.new_page()
                page.goto(url)
                customer_requests(page, db)
                customer.close()
                staff_review(staff, dashboard, url, key, db)
                staff.close()
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__ == "__main__":
    main()
