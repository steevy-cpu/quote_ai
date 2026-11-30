"""Exercise the browser's HTTP contracts with real stdio MCP, MiniLM and SQLite."""

from contextlib import closing
from pathlib import Path
import secrets
import sqlite3
import unicodedata
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4
from unittest.mock import patch

import pymupdf
from starlette.testclient import TestClient

from app.web.server import create_app


class BrowserAPIJourney(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        key = secrets.token_urlsafe()
        database = Path(directory) / "test.sqlite3"
        self.client = self.enterContext(TestClient(create_app(database, key, "local-staff"), base_url="http://localhost"))
        self.db = self.enterContext(closing(sqlite3.connect(database)))
        self.staff = {"X-Review-Key": key}
        self.request_id = str(uuid4())

    def intake(self, *messages, service_address=None):
        data = {"request_id": self.request_id, "name": "Emily Carter", "email": "emily@example.com",
                "messages": list(messages)}
        if service_address is not None:
            data["service_address"] = service_address
        r = self.client.post("/api/intake", json=data)
        self.assertTrue(r.is_success, r.text)
        return r.json()

    def read_draft(self, *messages, service_address=None):
        result = self.intake(*messages, service_address=service_address)
        self.assertEqual(set(result), {"receipt"})
        self.assertEqual(set(result["receipt"]), {"work"})
        rows = self.client.get("/api/proposals", headers=self.staff).json()["requests"]
        p = self.client.get("/api/proposals/" + rows[0]["proposal_id"], headers=self.staff).json()
        self.assertEqual(p["request_id"], self.request_id)
        return p

    def test_service_address_is_separate_from_pricing_and_messages(self):
        messages = ["I need lawn mowing.", "Okay it’s 600 square feet."]
        quotes = []
        for count, address in enumerate((None, "400 Cedar Lane")):
            self.request_id = str(uuid4())
            self.assertIn("mowable lawn", self.intake(messages[0], service_address=address)["question"])
            self.assertEqual(self.db.execute("SELECT count(*) FROM quote_snapshots").fetchone()[0], count)
            p = self.read_draft(*messages, service_address=address)
            self.assertEqual(p["customer_request"].get("service_address"), address)
            self.assertEqual(p["customer_request"]["message"], "\n".join(messages))
            quotes.append(p["quote"]["items"])
            self.assertEqual(p["quote"]["total_cents"], 2400)
            url = "/api/proposals/" + p["proposal_id"]
            for action in ("approve", "send"):
                self.assertTrue(self.client.post(url + "/" + action, headers=self.staff, json={"version": 1}).is_success)
            pdf = self.client.get(url + "/versions/1/pdf", headers=self.staff)
            with pymupdf.open(stream=pdf.content, filetype="pdf") as doc:
                text = " ".join(page.get_text() for page in doc)
                if address:
                    self.assertIn(address, text)
                else:
                    self.assertNotIn("400 Cedar Lane", text)
                    self.assertNotIn("Service address", text)
        self.assertEqual(quotes[0], quotes[1])

    def test_garden_review_retry_revision_and_pdf(self):
        p = self.read_draft("How much for two garden visits, and can you come Friday?")
        self.assertEqual(p["quote"]["total_cents"], 5000)
        self.assertEqual(p["quote"]["items"][0]["quantity"], "2")
        self.assertTrue({"SG-04", "VQ-02"} <= {c["chunk_id"] for c in p["citations"]})
        self.assertIn("Friday (pending staff confirmation)", p["scope"])
        url = "/api/proposals/" + p["proposal_id"]
        self.assertEqual(self.client.get(url, headers=self.staff).json(), p)
        for private in ("/api/proposals", url, url + "/versions/2/pdf"):
            self.assertEqual(self.client.get(private).status_code, 403)

        def act(action, v, **fields):
            return self.client.post(f"{url}/{action}", headers=self.staff, json={"version": v, **fields})

        self.assertEqual(act("send", 1).json()["error"]["code"], "delivery_not_eligible")
        self.assertEqual(self.client.post(url + "/approve", json={"version": 1}).status_code, 403)
        self.assertEqual(act("approve", 1).json()["proposal"]["status"], "approved")
        revised = act("edit", 1, title="Spring garden visits", scope="Two visits to the front beds. Friday requested.").json()["proposal"]
        self.assertEqual((revised["version"], revised["status"]), (2, "drafting"))
        self.assertEqual(act("send", 1).json()["error"]["code"], "version_conflict")
        self.assertEqual(act("send", 2).json()["error"]["code"], "delivery_not_eligible")
        self.assertEqual(act("approve", 1).json()["error"]["code"], "version_conflict")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM email_outbox").fetchone()[0], 0)
        self.assertEqual(act("approve", 2).json()["proposal"]["status"], "approved")
        receipt = act("send", 2).json()["delivery"]
        self.assertEqual(act("send", 2).json()["delivery"], receipt)
        rows = self.db.execute("SELECT recipient, version, attachment_type, attachment_name, attachment FROM email_outbox").fetchall()
        self.assertEqual(len(rows), 1)
        email, version, mime, filename, pdf = rows[0]
        self.assertEqual((email, version, mime, filename), ("emily@example.com", 2, "application/pdf", "proposal.pdf"))
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            text = " ".join(unicodedata.normalize("NFKC", " ".join(page.get_text() for page in doc)).split())
            for private in ("SG-04", "VQ-02", "garden_visit", "Company policy references"):
                self.assertNotIn(private, text)
            self.assertNotIn("Estimated total per visit", text)
            for value in ("Estimated total: $50.00", "$25.00 per visit", "Spring garden visits", "Emily Carter",
                          "front beds", p["proposal_id"], "Approved v2", "2 visits", "Plant purchases and installation",
                          "A price quote does not reserve the date."):
                self.assertIn(value, text)
        staged = self.client.get(url + "/versions/2/pdf", headers=self.staff)
        self.assertEqual(staged.headers["content-type"], "application/pdf")
        self.assertEqual(staged.content, pdf)
        self.assertEqual(self.client.get(url + "/versions/1/pdf", headers=self.staff).status_code, 404)
        self.assertEqual(act("edit", 2, title="Updated garden visit proposal").json()["proposal"]["version"], 3)
        dashboard = self.client.get("/api/proposals", headers=self.staff).json()
        entry, = dashboard["outbox"]
        self.assertEqual((entry["proposal_id"], entry["version"], entry["title"], entry["message_id"]),
                         (p["proposal_id"], 2, "Spring garden visits", receipt["delivery_id"]))
        self.assertEqual(dashboard["requests"][0]["status"], "drafting")
        self.assertEqual(act("send", 2).json()["error"]["code"], "version_conflict")
        self.assertEqual(act("send", 3).json()["error"]["code"], "delivery_not_eligible")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM email_outbox").fetchone()[0], 1)

    def test_long_contact_and_revised_scope_paginate_in_staged_pdf(self):
        name = "Garden cooperative member " * 65 + "NameEnd"
        address = "Juniper Terrace, north entrance " * 62 + "AddressEnd"
        scope = "Mow the lawn along the accessible path. " * 60 + "ScopeEnd"
        r = self.client.post("/api/intake", json={
            "request_id": self.request_id, "name": name, "email": "coop@example.org",
            "service_address": address, "messages": ["Mow 600 square feet of mowable lawn."],
        })
        self.assertIn("receipt", r.json())
        pid = self.client.get("/api/proposals", headers=self.staff).json()["requests"][0]["proposal_id"]
        url = "/api/proposals/" + pid
        revised = self.client.post(url + "/edit", headers=self.staff,
                                   json={"version": 1, "title": "Grounds maintenance", "scope": scope})
        self.assertEqual(revised.json()["proposal"]["version"], 2)
        for action in ("approve", "send"):
            self.assertTrue(self.client.post(url + "/" + action, headers=self.staff, json={"version": 2}).is_success)
        attachment = self.client.get(url + "/versions/2/pdf", headers=self.staff)
        with pymupdf.open(stream=attachment.content, filetype="pdf") as doc:
            self.assertGreater(len(doc), 1)
            markers = {}
            for index, page in enumerate(doc):
                self.assertEqual(page.rect, pymupdf.paper_rect("letter"))
                self.assertIn("Approved v2", page.get_text())
                for x0, y0, x1, y1, word, *_ in page.get_text("words"):
                    self.assertGreaterEqual(x0, 47)
                    self.assertLessEqual(x1, 566)
                    if 100 < y0 < 735:
                        self.assertLess(y1, 735, word)
                    if word in {"NameEnd", "AddressEnd", "ScopeEnd", "Qty"}:
                        markers[word] = (index, y0)
            self.assertLess(markers["NameEnd"], markers["AddressEnd"])
            self.assertLess(markers["AddressEnd"], markers["ScopeEnd"])
            self.assertLess(markers["ScopeEnd"], markers["Qty"])

    def test_clarification_before_pricing(self):
        first = "I need landscaping for a 2,500 sq. ft. property"
        self.assertIn("Which service", self.intake(first)["question"])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM quote_snapshots").fetchone()[0], 0)
        p = self.read_draft(first, "One-time mowing of 2,500 sq. ft. of mowable lawn")
        self.assertEqual(p["quote"]["total_cents"], 10000)
        line, = p["quote"]["items"]
        self.assertEqual((line["service_id"], line["quantity"], line["unit"]), ("lawn_mowing", "2500", "sq_ft"))
        self.assertIn("SG-02", [c["chunk_id"] for c in p["citations"]])
        duplicate = self.read_draft(first, "One-time mowing of 2,500 sq. ft. of mowable lawn")
        self.assertEqual(duplicate, p)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM quote_snapshots").fetchone()[0], 1)

    def test_short_mowing_measurements(self):
        initial = "How much do you guys charge people for a regular lawn mowing service. My yard is really small."
        for count, answer in enumerate(("400 sq ft", "400 square feet", "400 squared feet", "okay 400 square feet.")):
            with self.subTest(answer=answer):
                self.request_id = str(uuid4())
                messages = [initial]
                for reply in ("okay, but it is really small.", answer):
                    self.assertIn("square feet of mowable lawn", self.intake(*messages)["question"])
                    self.assertEqual(self.db.execute("SELECT COUNT(*) FROM quote_snapshots").fetchone()[0], count)
                    messages.append(reply)
                draft = self.read_draft(*messages)
                line, = draft["quote"]["items"]
                self.assertEqual((line["service_id"], line["quantity"], line["unit"]), ("lawn_mowing", "400", "sq_ft"))
                self.assertEqual(draft["quote"]["total_cents"], 1600)
                self.assertIn("SG-02", [c["chunk_id"] for c in draft["citations"]])
                self.assertEqual(self.read_draft(*messages)["proposal_id"], draft["proposal_id"])
                self.assertEqual(self.db.execute("SELECT COUNT(*) FROM quote_snapshots").fetchone()[0], count + 1)

    def test_conflicting_replies_leave_mowing_quantity_open(self):
        messages = ["Lawn mowing please"]
        for reply in ("My entire lot is 400 square feet.", "400 hours", "Two garden visits"):
            messages.append(reply)
            self.assertIn("square feet of mowable lawn", self.intake(*messages)["question"])
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM quote_snapshots").fetchone()[0], 0)

    def test_interpret_mowing_area_in_context(self):
        first = "Lawn mowing please"
        for reply in (
            "Okay it’s 400 square feet.",
            "I checked again; that comes out to 400 square feet.",
            "I just measured it and got 400 square feet.",
            "My lot is 2,500 sq. ft., but only 400 sq. ft. is grass",
            "400 square feet is grass, and the lot is 2,500 square feet.",
        ):
            with self.subTest(reply=reply):
                self.request_id = str(uuid4())
                p = self.read_draft(first, reply)
                line, = p["quote"]["items"]
                self.assertEqual((line["quantity"], line["unit"], p["quote"]["total_cents"]), ("400", "sq_ft", 1600))

    def test_only_confirm_a_known_property_measurement(self):
        first = "Lawn mowing please"
        for reply in (
            "yes, all of it", "It’s 400 square meters.", "The lawn is 400 or 500 square feet.",
            "400 sq ft is lawn and 500 sq ft is grass.", "400 sq ft of lawn, actually 500.",
            "400 sq ft of grass and concrete.",
        ):
            with self.subTest(reply=reply):
                self.request_id = str(uuid4())
                self.assertIn("question", self.intake(first, reply))
        lot = "It’s 2,500 square feet, but that’s the whole property."
        self.request_id = str(uuid4())
        self.assertIn("2,500", self.intake(first, lot)["question"])
        self.assertIn("question", self.intake(first, lot, "Yes, except the driveway."))
        self.request_id = str(uuid4())
        self.assertIn("question", self.intake(first, lot, "No.", "yes, all of it"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM quote_snapshots").fetchone()[0], 0)
        for answer in ("yes, all of it,", "Yes, all of it is grass."):
            self.request_id = str(uuid4())
            self.assertEqual(self.read_draft(first, lot, answer)["quote"]["total_cents"], 10000)


    def test_public_request_reaches_staff_before_pricing(self):
        first, reply = "I need landscaping for a 2,500 sq. ft. property.", "Only 400 sq. ft. needs mowing."
        question = self.intake(first)["question"]
        def inbox():
            return self.client.get("/api/proposals", headers=self.staff).json()["requests"]
        row, = inbox()
        self.assertEqual((row["request_id"], row["messages"], row["question"]), (self.request_id, [first], question))
        self.assertEqual((row["status"], row["total_cents"], row["proposal_id"]), ("awaiting_clarification", None, None))
        self.assertEqual(self.db.execute("SELECT count(*) FROM quote_snapshots").fetchone(), (0,))
        self.assertEqual(self.intake(first), {"question": question})
        changed = self.client.post("/api/intake", json={"request_id": self.request_id, "name": "Emily Carter",
                                   "email": "emily@example.com", "messages": ["Changed original"]})
        self.assertEqual(changed.status_code, 409)
        proposal = self.read_draft(first, reply)
        row, = inbox()
        self.assertEqual((row["request_id"], row["proposal_id"], row["messages"], row["total_cents"]),
                         (self.request_id, proposal["proposal_id"], [first, reply], 1600))

    def test_staff_rates_and_single_proposal_adjustment(self):
        message = "Mow 400 square feet of lawn."
        original = self.read_draft(message)
        url = "/api/pricing"
        def post(path, data):
            return self.client.post(path, headers=self.staff, json=data)
        update = {"service_id": "lawn_mowing", "version": 1, "unit_rate": "0.05"}
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, json=update).status_code, 403)
        for value in ("-1", "0", "0.0000001", "NaN", "1e3", True, 0.05):
            self.assertIn("error", post(url, dict(update, unit_rate=value)).json())
        self.assertIn("error", post(url, dict(update, unit="hour")).json())
        before = self.client.get(url, headers=self.staff).json()
        after = post(url, update).json()
        self.assertEqual(after["version"], 2)
        self.assertEqual([r["unit"] for r in before["rates"]], [r["unit"] for r in after["rates"]])
        self.assertEqual(post(url, update).json()["error"]["code"], "version_conflict")
        self.request_id = str(uuid4())
        second = self.read_draft(message)
        self.assertEqual(second["quote"]["total_cents"], 2000)
        base = "/api/proposals/" + second["proposal_id"]
        self.assertEqual(post(base + "/approve", {"version": 1}).json()["proposal"]["status"], "approved")
        adjustment = {"version": 1, "index": 0, "unit_rate": "0.045", "reason": "One-time courtesy"}
        self.assertEqual(self.client.post(base + "/adjust", json=adjustment).status_code, 403)
        for fields in ({"index": -1}, {"reason": " "}, {"unit_rate": "-1"}):
            self.assertIn("error", post(base + "/adjust", dict(adjustment, **fields)).json())
        preview = post(base + "/preview-adjustment", adjustment).json()["quote"]
        self.assertEqual(preview["total_cents"], 1800)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM quote_snapshots").fetchone(), (2,))
        result = post(base + "/adjust", adjustment).json()["proposal"]
        self.assertEqual((result["version"], result["status"], result["quote"]["total_cents"]), (2, "drafting", 1800))
        self.assertEqual(result["quote"]["items"], preview["items"])
        line, = result["quote"]["items"]
        self.assertEqual((line["original_unit_price_cents"], line["unit_price_cents"], line["adjustment_reason"]),
                         (5, "4.5", adjustment["reason"]))
        self.assertEqual(post(base + "/adjust", adjustment).json()["error"]["code"], "version_conflict")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM quote_snapshots").fetchone(), (3,))
        for version in (1, 2):
            self.assertIn("error", post(base + "/send", {"version": version}).json())
        self.assertEqual(post(base + "/approve", {"version": 2}).json()["proposal"]["status"], "approved")
        self.assertIn("delivery", post(base + "/send", {"version": 2}).json())
        pdf = self.client.get(base + "/versions/2/pdf", headers=self.staff).content
        with pymupdf.open(stream=pdf, filetype="pdf") as document:
            text = " ".join(document[0].get_text().split())
            for label in ("$0.045 per sq ft", "Estimated total per visit: $18.00", "Approved v2"):
                self.assertIn(label, text)
        self.assertEqual(self.client.get("/api/proposals/" + original["proposal_id"], headers=self.staff).json(), original)
        self.request_id = str(uuid4())
        self.assertEqual(self.read_draft(message)["quote"]["total_cents"], 2000)
        self.assertEqual(self.client.get(url, headers=self.staff).json(), after)

    def test_integration_status_checks_dependencies_without_creating_records(self):
        self.assertEqual(self.client.get("/api/integrations").status_code, 403)
        def statuses():
            rows = self.client.get("/api/integrations", headers=self.staff).json()["integrations"]
            return {r["name"]: r["status"] for r in rows}
        self.assertEqual(list(statuses().values()), ["Connected"] * 5 + ["Coming soon"] * 3)
        with self.db:
            self.db.execute("DROP TABLE company_rate_changes")
        result = statuses()
        self.assertEqual(result["Pricing catalog"], "Unavailable")
        self.assertEqual(result["Proposal workflow"], "Unavailable")
        self.assertEqual(result["Company knowledge"], "Connected")
        for table in ("website_requests", "quote_snapshots", "proposal_versions", "email_outbox"):
            self.assertEqual(self.db.execute(f"SELECT count(*) FROM {table}").fetchone(), (0,))

    def test_quote_form_sharing_and_frame_policy(self):
        info = "/api/quote-form"
        self.assertEqual(self.client.get(info).status_code, 403)
        self.assertEqual(self.client.get(info, headers=self.staff).json()["url"], "http://localhost/")
        for path in ("/staff", "/staff/", "/?demo"):
            response = self.client.get(path)
            self.assertEqual(response.headers["content-security-policy"], "frame-ancestors 'none'")
            self.assertEqual(response.headers["x-frame-options"], "DENY")
        self.assertNotIn("x-frame-options", self.client.get("/").headers)
        public = "https://quotes.greenview.example:8443"
        with patch.dict("os.environ", QUOTEAI_PUBLIC_BASE_URL=public):
            app = create_app(":memory:", self.staff["X-Review-Key"], "test-reviewer")
            client = TestClient(app, base_url=public)
            self.addCleanup(client.close)
            self.assertEqual(client.get(info, headers=self.staff).json(), {"url": public + "/"})
            self.assertEqual(client.get(info, headers={**self.staff, "Host": "unconfigured.example"}).status_code, 400)
        for invalid in ("https://*.example", "https://staff:key@example.com", public + "/staff", "javascript:example"):
            with patch.dict("os.environ", QUOTEAI_PUBLIC_BASE_URL=invalid), self.assertRaises(ValueError):
                create_app(":memory:", "key", "test-reviewer")
