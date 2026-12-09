"""End-to-end route and database integration test for the demo workflow."""

import base64
from io import BytesIO
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app as app_module
from database import get_db, init_db

app = app_module.app


class LostFoundWorkflowIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="lost-found-integration-")
        cls.original_database = app.config["DATABASE"]
        cls.original_testing = app.config.get("TESTING", False)
        cls.original_upload_folder = app_module.UPLOAD_FOLDER
        cls.temp_upload_folder = Path(cls.temp_dir.name) / "uploads"
        cls.temp_upload_folder.mkdir()
        app.config.update(
            TESTING=True,
            DATABASE=str(Path(cls.temp_dir.name) / "integration.sqlite3"),
        )
        app_module.UPLOAD_FOLDER = cls.temp_upload_folder
        app_module.workflow.image_agent.upload_folder = cls.temp_upload_folder
        with app.app_context():
            init_db()
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        app.config.update(
            DATABASE=cls.original_database,
            TESTING=cls.original_testing,
        )
        app_module.UPLOAD_FOLDER = cls.original_upload_folder
        app_module.workflow.image_agent.upload_folder = cls.original_upload_folder
        cls.temp_dir.cleanup()

    def test_pages_and_complete_report_to_recovery_flow(self):
        page_urls = [
            "/", "/report/lost", "/report/found", "/matching",
            "/verification", "/my-reports", "/admin",
        ]
        for url in page_urls:
            with self.subTest(page=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200, response.get_data(as_text=True))

        sample_png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADUlEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC"
        )
        found_response = self.client.post("/reports", data={
            "report_type": "found",
            "display_name": "Campus Finder",
            "contact": "finder@example.test",
            "title": "Blue hiking backpack",
            "category": "Bags",
            "description": "Blue hiking backpack with green triangle patch and front pockets",
            "location": "North library reading room",
            "event_time": "2026-12-09T10:00",
            "image": (BytesIO(sample_png), "../../blue-backpack.png"),
        }, follow_redirects=True)
        self.assertEqual(found_response.status_code, 200)
        self.assertIn(b"Blue hiking backpack", found_response.data)

        lost_response = self.client.post("/reports", data={
            "report_type": "lost",
            "display_name": "Student Owner",
            "contact": "owner@example.test",
            "title": "Blue hiking backpack",
            "category": "Bags",
            "description": "Blue hiking backpack with green triangle patch and front pockets",
            "location": "North library reading room",
            "event_time": "2026-12-09T10:05",
        }, follow_redirects=True)
        self.assertEqual(lost_response.status_code, 200)
        self.assertIn(b"clue similarity", lost_response.data)
        self.assertIn(b"item names share", lost_response.data.lower())

        with app.app_context():
            db = get_db()
            found_item = db.execute("SELECT * FROM found_items").fetchone()
            lost_item = db.execute("SELECT * FROM lost_items").fetchone()
            potential_match = db.execute(
                "SELECT * FROM potential_matches WHERE lost_item_id=? AND found_item_id=?",
                (lost_item["id"], found_item["id"]),
            ).fetchone()
            question = db.execute(
                "SELECT * FROM verification_questions WHERE found_item_id=?",
                (found_item["id"],),
            ).fetchone()
            self.assertIsNotNone(potential_match)
            self.assertGreaterEqual(potential_match["score"], 70)
            self.assertIn("not shown", question["question_text"])
            self.assertEqual(Path(found_item["image_filename"]).name, found_item["image_filename"])
            self.assertTrue((self.temp_upload_folder / found_item["image_filename"]).is_file())

        image_response = self.client.get(f"/uploads/{found_item['image_filename']}")
        self.assertEqual(image_response.status_code, 200)
        self.assertTrue(image_response.data.startswith(b"\x89PNG\r\n\x1a\n"))
        image_response.close()

        claim_response = self.client.post(
            f"/claim/{found_item['id']}",
            data={
                "claimant_name": "Student Owner",
                "claimant_contact": "owner@example.test",
                "ownership_answer": "A green triangle patch is attached near the front pocket.",
            },
            follow_redirects=True,
        )
        self.assertEqual(claim_response.status_code, 200)
        self.assertIn(b"ownership details were sent", claim_response.data.lower())

        with app.app_context():
            db = get_db()
            claim = db.execute("SELECT * FROM ownership_claims").fetchone()
            self.assertEqual(claim["status"], "pending")
            self.assertEqual(claim["review_note"], "Ready for administrator review.")

        # The recovery route must reject handover until the admin approves the claim.
        blocked_response = self.client.post(
            f"/admin/claims/{claim['id']}/recover", follow_redirects=True
        )
        self.assertEqual(blocked_response.status_code, 200)
        self.assertIn(b"administrator must approve", blocked_response.data.lower())
        with app.app_context():
            self.assertEqual(
                get_db().execute(
                    "SELECT status FROM found_items WHERE id=?", (found_item["id"],)
                ).fetchone()["status"],
                "open",
            )

        approval_response = self.client.post(
            f"/admin/claims/{claim['id']}", data={"status": "approved"},
            follow_redirects=True,
        )
        self.assertEqual(approval_response.status_code, 200)
        self.assertIn(b"Claim status updated", approval_response.data)
        self.assertIn(b"claim approved", approval_response.data.lower())

        recovery_response = self.client.post(
            f"/admin/claims/{claim['id']}/recover", follow_redirects=True
        )
        self.assertEqual(recovery_response.status_code, 200)
        self.assertIn(b"Recovery recorded", recovery_response.data)

        with app.app_context():
            db = get_db()
            self.assertEqual(
                db.execute("SELECT status FROM found_items WHERE id=?", (found_item["id"],)).fetchone()["status"],
                "returned",
            )
            self.assertEqual(
                db.execute("SELECT status FROM ownership_claims WHERE id=?", (claim["id"],)).fetchone()["status"],
                "returned",
            )
            stages = {
                row["stage"] for row in db.execute("SELECT stage FROM workflow_logs").fetchall()
            }
            self.assertTrue({
                "description_analysis", "image_analysis", "matching",
                "verification_question", "ownership_verification",
                "administrator_review", "recovery_completed",
            }.issubset(stages))
            self.assertGreaterEqual(
                db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0], 4
            )

        verification_response = self.client.get("/verification")
        self.assertNotIn(b"Blue hiking backpack", verification_response.data)

        reports_response = self.client.post(
            "/my-reports", data={"contact": "finder@example.test"}, follow_redirects=True
        )
        self.assertEqual(reports_response.status_code, 200)
        self.assertIn(b"returned", reports_response.data.lower())

    def test_rejects_fake_image_and_does_not_create_a_report(self):
        with app.app_context():
            before = get_db().execute("SELECT COUNT(*) FROM found_items").fetchone()[0]
        response = self.client.post("/reports", data={
            "report_type": "found",
            "display_name": "Finder",
            "contact": "fake-image@example.test",
            "title": "Not an image",
            "category": "Other",
            "description": "This uploaded file has a fake image extension.",
            "location": "Main hall",
            "event_time": "2026-12-09T10:00",
            "image": (BytesIO(b"not an image"), "fake.png"),
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"does not appear to be a valid image", response.data.lower())
        with app.app_context():
            after = get_db().execute("SELECT COUNT(*) FROM found_items").fetchone()[0]
        self.assertEqual(after, before)

    def test_public_deployment_requires_admin_password(self):
        with patch.dict(os.environ, {"DEPLOYMENT_MODE": "public", "ADMIN_PASSWORD": ""}):
            missing_password = self.client.get("/admin")
        self.assertEqual(missing_password.status_code, 503)

        with patch.dict(os.environ, {"DEPLOYMENT_MODE": "public", "ADMIN_PASSWORD": "test-admin-password"}):
            unauthorized = self.client.get("/admin")
            authorization = "Basic " + base64.b64encode(
                b"admin:test-admin-password"
            ).decode("ascii")
            authorized = self.client.get("/admin", headers={"Authorization": authorization})
        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(authorized.status_code, 200)


if __name__ == "__main__":
    unittest.main()
