import asyncio
import json
import unittest
from threading import Event, Thread
from unittest.mock import AsyncMock, patch

from flask import Flask
from backend.database import db
from backend.player_monitoring import monitoring_routes as routes, activity_review
from backend.player_monitoring.models import User, MonitoringSample, MonitoringReview, MonitoringSession, MonitoredPlayer
from backend.script_scanning import scan_routes


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config.update(SQLALCHEMY_DATABASE_URI="sqlite://", TESTING=True)
        db.init_app(self.app)
        self.app.register_blueprint(routes.monitoring_bp)
        self.app.register_blueprint(scan_routes.scan_bp)
        self.context = self.app.app_context()
        self.context.push()
        db.create_all()
        self.client = self.app.test_client()
        self.payload = {"session_id": "9fc6a3e1-6631-4bcb-9c3e-6eb1f1726d47", "place_id": "123", "definitions": [],
            "players": [{"user_id": 123, "name": "TestPlayer", "samples": [
                {"sequence": 1, "timestamp": 100, "character_generation": 1, "health": 100, "additional": []},
                {"sequence": 2, "timestamp": 102, "character_generation": 1, "health": 500, "additional": {}}]}]}

        self.assertEqual(self.client.post("/monitoring/start", json=self.payload).status_code, 200)

    def tearDown(self):
        scan_routes.active_scan = None
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.context.pop()

    def test_restart_clears_data_and_rejects_old_uploads(self):
        with patch.object(routes, "Thread") as thread:
            self.client.post("/monitoring/samples", json=self.payload)
            args = thread.call_args.kwargs["args"]
        self.assertEqual(self.client.post("/monitoring/start", json=self.payload).status_code, 200)
        self.assertEqual(MonitoringSample.query.count(), 2)
        fresh = {**self.payload, "session_id": "080bcf7c-3285-4559-8391-3a035bca99f0"}
        self.assertEqual(self.client.post("/monitoring/start", json=fresh).status_code, 200)
        for model in (User, MonitoredPlayer, MonitoringSample, MonitoringReview):
            self.assertEqual(model.query.count(), 0)
        self.assertEqual(MonitoringSession.query.count(), 1)
        self.assertTrue(args[-1]["cancelled"])
        self.assertEqual(self.client.post("/monitoring/samples", json=self.payload).status_code, 409)
        with patch.object(routes, "review_activity", new=AsyncMock()) as review:
            routes.run_activity(*args)
            review.assert_not_called()
        self.assertIsNone(scan_routes.active_scan)
        with patch.object(routes, "schedule_review"):
            self.assertEqual(self.client.post("/monitoring/samples", json=fresh).status_code, 202)
        self.assertFalse(User.query.first().is_sus)
        self.assertEqual(MonitoringReview.query.count(), 0)

    def test_restart_cancels_running_request_and_discards_late_result(self):
        started, cancelled, release = Event(), Event(), Event()

        async def slow_review(*unused):
            started.set()
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                cancelled.set()
                while not release.is_set():
                    await asyncio.sleep(0.01)
            return {"suspicious": True, "confidence": "high", "reason": "Old result", "evidence": []}

        with patch.object(routes, "Thread") as factory:
            self.client.post("/monitoring/samples", json=self.payload)
            args = factory.call_args.kwargs["args"]
        with patch.object(routes, "review_activity", side_effect=slow_review):
            worker = Thread(target=routes.run_activity, args=args)
            worker.start()
            try:
                self.assertTrue(started.wait(3))
                fresh = {**self.payload, "session_id": "080bcf7c-3285-4559-8391-3a035bca99f0"}
                self.assertEqual(self.client.post("/monitoring/start", json=fresh).status_code, 200)
                self.assertTrue(cancelled.wait(3))
                with patch.object(routes, "schedule_review"):
                    self.client.post("/monitoring/samples", json=fresh)
            finally:
                release.set()
                worker.join(3)
            self.assertFalse(worker.is_alive())
        db.session.expire_all()
        self.assertFalse(User.query.first().is_sus)
        self.assertEqual(MonitoringReview.query.count(), 0)
        self.assertIsNone(scan_routes.active_scan)

    def test_upload_retry_and_shared_worker(self):
        with patch.object(routes, "Thread") as thread:
            self.assertEqual(self.client.post("/monitoring/samples", json=self.payload).status_code, 202)
            self.assertEqual(self.client.post("/monitoring/samples", json=self.payload).status_code, 202)
            self.assertEqual(MonitoringSample.query.count(), 2)
            self.assertEqual(User.query.count(), 1)
            self.assertEqual(thread.call_count, 1)
            self.assertEqual(self.client.post("/scan", json={"scripts": []}).status_code, 409)

    def test_suspicious_result_persists_and_normal_result_does_not_clear_it(self):
        with patch.object(routes, "Thread") as thread:
            self.client.post("/monitoring/samples", json=self.payload)
            args = thread.call_args.kwargs["args"]
        result = {"suspicious": True, "confidence": "high", "reason": "Review this change.", "evidence": [{"before": 1, "after": 2, "field": "health"}]}
        with patch.object(routes, "review_activity", new=AsyncMock(return_value=result)):
            routes.run_activity(*args)
        self.assertIsNone(scan_routes.active_scan)
        self.assertTrue(User.query.first().is_sus)
        result = {"suspicious": False, "confidence": "low", "reason": "No concern.", "evidence": []}
        with patch.object(routes, "review_activity", new=AsyncMock(return_value=result)):
            routes.run_activity(*args)
        response = self.client.get("/monitoring/players/123").get_json()
        self.assertTrue(response["suspicious"])
        self.assertEqual(len(response["sessions"][0]["reviews"]), 2)

    def test_unchanged_values_are_compressed_without_losing_timing(self):
        with patch.object(routes, "schedule_review"):
            samples = [{"sequence": i, "timestamp": i * 2, "character_generation": 1,
                        "health": 100, "additional": {}} for i in range(1, 5)]
            self.payload["players"][0]["samples"] = samples
            self.client.post("/monitoring/samples", json=self.payload)
            self.assertEqual(MonitoringSample.query.count(), 1)
            saved = MonitoringSample.query.first()
            self.assertEqual(saved.timestamp, 2)
            self.assertEqual(saved.values["unchanged_until"], {"sequence": 4, "timestamp": 8})
            readings = routes.expand_samples([saved])
            self.assertEqual([r["timestamp"] for r in readings], [2, 8])
            self.client.post("/monitoring/samples", json=self.payload)
            self.assertEqual(MonitoringSample.query.count(), 1)
            samples.append({**samples[-1], "sequence": 5, "timestamp": 10, "health": 90})
            self.client.post("/monitoring/samples", json=self.payload)
            self.assertEqual(MonitoringSample.query.count(), 2)
            samples.append({**samples[-1], "sequence": 6, "timestamp": 12, "character_generation": 2})
            self.client.post("/monitoring/samples", json=self.payload)
            self.assertEqual(MonitoringSample.query.count(), 3)

    def test_retention_and_invalid_values(self):
        with patch.object(routes, "schedule_review"):
            for start in range(1, 361, 60):
                self.payload["players"][0]["samples"] = [{"sequence": i, "timestamp": i * 2, "character_generation": 1, "health": 100 + i % 2} for i in range(start, start + 60)]
                self.assertEqual(self.client.post("/monitoring/samples", json=self.payload).status_code, 202)
            self.assertEqual(MonitoringSample.query.count(), 300)
        self.payload["players"][0]["samples"][0]["health"] = "invalid"
        self.assertEqual(self.client.post("/monitoring/samples", json=self.payload).status_code, 400)

    def test_review_failure_releases_slot_without_flagging(self):
        with patch.object(routes, "Thread") as thread:
            self.client.post("/monitoring/samples", json=self.payload)
            args = thread.call_args.kwargs["args"]
        with patch.object(routes, "review_activity", new=AsyncMock(side_effect=ValueError("Invalid output"))), self.assertLogs(self.app.logger, level="ERROR"):
            routes.run_activity(*args)
        self.assertIsNone(scan_routes.active_scan)
        self.assertFalse(User.query.first().is_sus)
        self.assertEqual(MonitoringReview.query.first().status, "failed")

    def test_evidence_must_match_observed_values_and_same_respawn(self):
        samples = [{"sequence": 1, "timestamp": 100, "character_generation": 1, "values": {"health": 100}},
                   {"sequence": 2, "timestamp": 102, "character_generation": 1, "values": {"health": 500}}]
        result = {"suspicious": True, "confidence": "high", "reason": "Check health.", "evidence": [{"before": 1, "after": 2, "field": "health", "explanation": "Increased."}]}
        with patch.object(activity_review, "_chat_text", new=AsyncMock(return_value=json.dumps(result))):
            checked = asyncio.run(activity_review.review_activity(samples, []))
            self.assertEqual(checked["evidence"][0]["after_value"], 500)
            samples[1]["character_generation"] = 2
            checked = asyncio.run(activity_review.review_activity(samples, []))
            self.assertFalse(checked["suspicious"])
            self.assertEqual(checked["status"], "inconclusive")
            self.assertEqual(checked["evidence"], [])
        samples[1]["character_generation"] = 1
        result["evidence"].append({"before": 999, "after": 2, "field": "health", "explanation": "Invalid accusation"})
        with patch.object(activity_review, "_chat_text", new=AsyncMock(return_value=json.dumps(result))):
            checked = asyncio.run(activity_review.review_activity(samples, []))
            self.assertEqual(len(checked["evidence"]), 1)
            self.assertNotIn("Invalid accusation", checked["reason"])


if __name__ == "__main__":
    unittest.main()
