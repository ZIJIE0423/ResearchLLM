import json
import tempfile
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from workspace.app import create_app
from workspace.copilot import calculate_growth, calculate_ratio
from workspace.db import json_text
from workspace.manager import RunManager
from workspace.models import ResearchConfig
from workspace.reports import enqueue_config
from workspace.scheduling import next_run
from workspace.worker import execute_run


def config(**overrides):
    value = {
        "tickers": ["NVDA"], "as_of": "2026-12-03", "snapshot_only": True,
        "annual_years": 3, "quarter_limit": 8, "history_days": 365,
        "document_window_days": 1095, "modules": ["fundamental_analysis", "management_guidance", "market_and_risk_analysis"],
        "metrics": ["revenue", "gross_margin"], "custom_instructions": "",
        "preset": None, "benchmark": "SPY", "peer": None, "report_language": "en",
        "report_length": "standard", "report_formats": ["md", "json"],
        "data_sources": ["corporate_ir", "yahoo_finance", "sec_edgar", "uploads"],
    }
    value.update(overrides)
    return value


class ToolCallingClient:
    def __init__(self):
        self.calls = 0

    def complete(self, messages, tools=None):
        self.calls += 1
        if self.calls == 1:
            return {"role": "assistant", "content": None, "tool_calls": [{
                "id": "call-1", "type": "function", "function": {"name": "calculate_growth", "arguments": json.dumps({
                    "current_metric_key": "NVDA.annual.2026.revenue", "previous_metric_key": "NVDA.annual.2025.revenue"
                })}
            }]}
        return {"role": "assistant", "content": "Revenue grew 10.0% [S001] (NVDA.annual.2026.revenue).", "tool_calls": []}


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.app = create_app(data_dir=self.root / "workspace_data", v4_runs_dir=self.root / "v4_runs",
                              filings_dir=self.root / "data" / "filings", worker_enabled=False)
        self.client_context = TestClient(self.app)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.temp.cleanup()

    def make_history(self, run="20261204T060843913221Z", ticker="NVDA", revenue=110, text="Initial claim"):
        directory = self.root / "v4_runs" / run / ticker
        directory.mkdir(parents=True, exist_ok=True)
        research = {"executive_summary": [{"type": "fact", "text": text, "source_ids": ["S001"]}],
                    "management_guidance": [{"type": "fact", "text": "Guidance A", "source_ids": ["S001"]}],
                    "key_risks": [{"type": "missing", "text": "Risk evidence unavailable", "source_ids": []}]}
        depth = {"raw": {}, "metrics": {
            f"{ticker}.annual.2025.revenue": {"value": 100, "unit": "USD", "period": "2025", "input_source_ids": ["S001"], "notes": "fixture"},
            f"{ticker}.annual.2026.revenue": {"value": revenue, "unit": "USD", "period": "2026", "input_source_ids": ["S001"], "notes": "fixture"},
            f"{ticker}.valuation.pb": {"value": None, "unit": "multiple", "input_source_ids": [], "notes": "Shares unavailable"},
        }, "tables": {f"{ticker}_annual": ["2025", "2026"]}, "warnings": []}
        evidence = {"S001": {"ticker": ticker, "as_of": "2026-12-03", "title": "Real fixture evidence",
                             "published_at": "2026-12-01", "url": "https://www.sec.gov/example", "text": "Revenue evidence"}}
        for name, value in {"research.json": research, "depth.json": depth, "evidence.json": evidence,
                            "metrics.json": {}, "audit.json": {"status": "pass", "elapsed_seconds": 12.5}}.items():
            (directory / name).write_text(json.dumps(value), encoding="utf-8")
        (directory / "report.md").write_text(f"# {ticker} | 2026-12-03\n", encoding="utf-8")
        return directory

    def test_llm_settings_are_write_only_and_urls_validated(self):
        secret = "workspace-test-secret"
        response = self.client.put("/api/settings/llm", json={"api_key": secret, "base_url": "https://api.deepseek.com", "model": "deepseek-flash"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(secret, response.text)
        response = self.client.get("/api/settings/llm")
        self.assertEqual(response.json(), {"key_configured": True, "base_url": "https://api.deepseek.com", "model": "deepseek-flash"})
        self.assertNotIn(secret, response.text)
        for url in ["http://api.deepseek.com", "https://user:pass@api.deepseek.com", "https://api.deepseek.com/?key=x", "https://api.deepseek.com/#key"]:
            self.assertEqual(self.client.put("/api/settings/llm", json={"base_url": url, "model": "deepseek-flash"}).status_code, 422)
        self.assertEqual(self.client.get("/api/settings/llm").json()["key_configured"], True)
        cleared = self.client.put("/api/settings/llm", json={"clear_api_key": True, "base_url": "https://api.deepseek.com", "model": "deepseek-flash"})
        self.assertFalse(cleared.json()["key_configured"])

    def test_run_config_rejects_secret_and_invalid_values_without_echo(self):
        secret = "must-not-be-reflected"
        bad = self.client.post("/api/research", json={"config": config(api_key=secret, base_url="http://bad")})
        self.assertEqual(bad.status_code, 422)
        self.assertNotIn(secret, bad.text)
        self.assertEqual(self.client.post("/api/research", json={"config": config(tickers=["AAPL"])}).status_code, 422)
        self.assertEqual(self.client.post("/api/research", json={"config": config(modules=["unknown"])}).status_code, 422)
        response = self.client.post("/api/research", json={"config": config(tickers=["NVDA", "MSFT"])})
        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        self.assertEqual(len(body["runs"]), 2)
        self.assertEqual({r["status"] for r in body["runs"]}, {"queued"})
        self.assertTrue(all(r["run_id"] for r in body["runs"]))

    def test_deep_preset_round_trip(self):
        response = self.client.post("/api/research", json={"config": config(preset="deep")})
        self.assertEqual(response.status_code, 201, response.text)
        run_id = response.json()["runs"][0]["run_id"]
        stored = json.loads(self.app.state.db.get_run(run_id)["config_json"])
        self.assertEqual(stored["preset"], "deep")
        template = self.client.post("/api/templates", json={"name": "Deep", "description": "", "config": config(preset="deep")})
        self.assertEqual(template.status_code, 201, template.text)
        self.assertEqual(template.json()["config"]["preset"], "deep")

    def test_synthetic_history_is_not_imported_as_real_research(self):
        directory = self.make_history(run="20261204T070000000000Z")
        evidence_path = directory / "evidence.json"
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        evidence["S001"]["synthetic"] = True
        evidence_path.write_text(json.dumps(evidence), encoding="utf-8")
        self.client_context.__exit__(None, None, None)
        self.app = create_app(data_dir=self.root / "workspace_data", v4_runs_dir=self.root / "v4_runs",
                              filings_dir=self.root / "data" / "filings", worker_enabled=False)
        self.client_context = TestClient(self.app)
        self.client = self.client_context.__enter__()
        self.assertEqual(self.client.get("/api/runs/history_20261204T070000000000Z_NVDA").status_code, 404)

    def test_history_import_report_and_artifact_whitelist(self):
        directory = self.make_history()
        self.client_context.__exit__(None, None, None)
        self.app = create_app(data_dir=self.root / "workspace_data", v4_runs_dir=self.root / "v4_runs",
                              filings_dir=self.root / "data" / "filings", worker_enabled=False)
        self.client_context = TestClient(self.app)
        self.client = self.client_context.__enter__()
        run_id = "history_20261204T060843913221Z_NVDA"
        detail = self.client.get(f"/api/runs/{run_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        self.assertEqual(detail.json()["status"], "succeeded")
        self.assertIsNone(detail.json()["duration_seconds"])
        self.assertEqual(self.client.get(f"/api/runs/{run_id}/events").json()["events"], [])
        report = self.client.get(f"/api/runs/{run_id}/report")
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.json()["audit"]["elapsed_seconds"], 12.5)
        self.assertEqual(report.json()["depth_tables"], {"NVDA_annual": ["2025", "2026"]})
        self.assertEqual(report.json()["na"]["metrics"][0]["reason"], "Shares unavailable")
        self.assertEqual(self.client.get(f"/api/runs/{run_id}/artifacts/report.md").status_code, 200)
        downloaded = self.client.get(f"/api/runs/{run_id}/artifacts/report.json")
        self.assertEqual(downloaded.json()["executive_summary"][0]["text"], "Initial claim")
        evidence_download = self.client.get(f"/api/runs/{run_id}/artifacts/evidence.json")
        self.assertEqual(evidence_download.status_code, 200)
        self.assertIn("S001", evidence_download.json())
        self.assertEqual(self.client.get(f"/api/runs/{run_id}/artifacts/..%2Fresearch.json").status_code, 404)
        outside = self.root / "outside.md"
        outside.write_text("not public", encoding="utf-8")
        try:
            (directory / "report.md").unlink()
            (directory / "report.md").symlink_to(outside)
        except OSError:
            self.skipTest("Symlink creation is unavailable")
        self.assertEqual(self.client.get(f"/api/runs/{run_id}/artifacts/report.md").status_code, 404)

    def test_copilot_calculators_and_real_tool_call_flow(self):
        self.assertAlmostEqual(calculate_growth(110, 100), 0.1)
        self.assertAlmostEqual(calculate_ratio(10, 4), 2.5)
        with self.assertRaises(ValueError):
            calculate_growth(10, 0)
        with self.assertRaises(ValueError):
            calculate_ratio(10, -1)
        self.make_history()
        self.client_context.__exit__(None, None, None)
        self.app = create_app(data_dir=self.root / "workspace_data", v4_runs_dir=self.root / "v4_runs",
                              filings_dir=self.root / "data" / "filings", worker_enabled=False)
        self.client_context = TestClient(self.app)
        self.client = self.client_context.__enter__()
        fake = ToolCallingClient()
        self.app.state.client_factory = lambda settings: fake
        run_id = "history_20261204T060843913221Z_NVDA"
        response = self.client.post(f"/api/copilot/{run_id}/messages", json={"session_id": "session-1", "message": "Calculate growth"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["citations"]["source_ids"], ["S001"])
        self.assertEqual(response.json()["session_id"], "session-1")
        self.assertEqual(response.json()["run_id"], run_id)
        self.assertEqual(len(response.json()["messages"]), 2)
        self.assertEqual(fake.calls, 2)
        receipts = response.json()["tool_calls"]
        self.assertAlmostEqual(receipts[0]["result"]["value"], 0.1)
        session = self.client.get(f"/api/copilot/{run_id}/sessions/session-1")
        self.assertEqual(session.status_code, 200)
        self.assertEqual([m["role"] for m in session.json()["messages"]], ["user", "assistant"])

    def test_copilot_model_failure_does_not_persist_a_partial_exchange(self):
        self.make_history()
        self.client_context.__exit__(None, None, None)
        self.app = create_app(data_dir=self.root / "workspace_data", v4_runs_dir=self.root / "v4_runs",
                              filings_dir=self.root / "data" / "filings", worker_enabled=False)
        self.client_context = TestClient(self.app)
        self.client = self.client_context.__enter__()
        class FailingClient:
            def complete(self, messages, tools=None):
                raise RuntimeError("offline test failure")
        self.app.state.client_factory = lambda settings: FailingClient()
        run_id = "history_20261204T060843913221Z_NVDA"
        response = self.client.post(f"/api/copilot/{run_id}/messages", json={"session_id": "retry-session", "message": "Question"})
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.client.get(f"/api/copilot/{run_id}/sessions/retry-session").status_code, 404)

    def test_schedule_next_run_and_pause(self):
        base = {"timezone": "UTC", "time": "09:30", "start_date": "2026-12-01", "interval_days": None,
                "weekday": None, "day_of_month": None}
        after = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
        daily = next_run({**base, "frequency": "daily"}, after)
        self.assertEqual(daily.isoformat(), "2026-12-05T09:30:00+00:00")
        weekly = next_run({**base, "frequency": "weekly", "weekday": 0}, after)
        self.assertEqual(weekly.isoformat(), "2026-12-07T09:30:00+00:00")
        monthly = next_run({**base, "frequency": "monthly", "day_of_month": 31}, after)
        self.assertEqual(monthly.isoformat(), "2026-12-31T09:30:00+00:00")
        custom = next_run({**base, "frequency": "custom", "interval_days": 3}, after)
        # The strictly-next custom occurrence is Dec 7 because Dec 4 09:30 has passed.
        self.assertEqual(custom.isoformat(), "2026-12-07T09:30:00+00:00")
        future_daily = next_run({**base, "frequency": "daily", "start_date": "2026-12-10"}, after)
        self.assertEqual(future_daily.isoformat(), "2026-12-10T09:30:00+00:00")
        future_weekly = next_run({**base, "frequency": "weekly", "weekday": 0, "start_date": "2026-12-10"}, after)
        self.assertEqual(future_weekly.isoformat(), "2026-12-14T09:30:00+00:00")
        future_monthly = next_run({**base, "frequency": "monthly", "day_of_month": 1, "start_date": "2026-12-10"}, after)
        self.assertEqual(future_monthly.isoformat(), "2027-01-01T09:30:00+00:00")
        payload = {"name": "Daily research", "config": config(), "frequency": "daily", "time": "09:30", "timezone": "Asia/Shanghai", "enabled": True}
        response = self.client.post("/api/schedules", json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        schedule = response.json()
        self.assertIsNotNone(schedule["next_run"])
        schedule_id = schedule["schedule_id"]
        paused = self.client.put(f"/api/schedules/{schedule_id}", json={**payload, "enabled": False})
        self.assertFalse(paused.json()["enabled"])
        self.assertFalse(self.app.state.db.get_run("does-not-exist"))

    def test_schedule_enqueue_failure_is_persistent_and_does_not_advance_last_run(self):
        response = self.client.post("/api/schedules", json={"name": "Recoverable", "config": config(), "frequency": "daily",
                                    "time": "09:30", "timezone": "UTC", "start_date": "2026-12-01", "enabled": True})
        schedule_id = response.json()["schedule_id"]
        self.app.state.db.execute("UPDATE schedules SET config_json='{}',next_run='2026-12-01T09:30:00+00:00' WHERE schedule_id=?", (schedule_id,))
        manager = RunManager(self.app.state.db, self.root / "workspace_data", self.app.state.artifacts_root,
                             self.app.state.filings_dir, enabled=False)
        self.assertEqual(manager._enqueue_due_schedules(), 0)
        schedule = self.app.state.db.one("SELECT * FROM schedules WHERE schedule_id=?", (schedule_id,))
        self.assertIsNone(schedule["last_run"])
        self.assertTrue(schedule["last_error"])
        self.assertEqual(self.app.state.db.list_runs(), [])
        self.app.state.db.execute("UPDATE schedules SET config_json=?,next_run='2026-12-01T09:30:00+00:00' WHERE schedule_id=?",
                                  (json_text(config()), schedule_id))
        self.assertEqual(manager._enqueue_due_schedules(), 1)
        schedule = self.app.state.db.one("SELECT * FROM schedules WHERE schedule_id=?", (schedule_id,))
        self.assertIsNotNone(schedule["last_run"])
        self.assertIsNone(schedule["last_error"])
        self.assertEqual(len(self.app.state.db.list_runs()), 1)

    def test_worker_injects_research_config_and_persists_real_events(self):
        db = self.app.state.db
        db.put_setting("llm", {"api_key": "fake-offline-key", "base_url": "https://api.deepseek.com", "model": "fake-model"})
        rows = enqueue_config(db, ResearchConfig.model_validate(config()),
                              artifacts_root=self.app.state.artifacts_root, filings_dir=self.app.state.filings_dir)
        claimed = db.claim_next_run()
        captured = {}

        def fake_v4_run(ticker, as_of, root, snapshot_only=False, client=None, on_event=None,
                        research_config=None, run_id=None):
            captured.update(ticker=ticker, as_of=as_of, snapshot_only=snapshot_only,
                            research_config=research_config, run_id=run_id, client=client)
            on_event({"type": "progress", "stage": "fixture", "status": "running", "message": "actual callback", "tool": None, "details": {}})
            output = root / run_id / ticker
            output.mkdir(parents=True)
            (output / "research.json").write_text(json.dumps({"executive_summary": []}), encoding="utf-8")
            (output / "report.md").write_text("# offline worker fixture", encoding="utf-8")
            return output

        with patch.dict("sys.modules", {"v4": types.SimpleNamespace(run=fake_v4_run)}), patch("workspace.worker.build_client", lambda settings: object()):
            execute_run(db, claimed, self.app.state.artifacts_root / claimed["run_id"])
        finished = db.get_run(rows[0]["run_id"])
        self.assertEqual(finished["status"], "succeeded")
        self.assertEqual(captured["run_id"], claimed["run_id"])
        self.assertEqual(captured["research_config"]["annual_years"], 3)
        self.assertIn("data_sources", captured["research_config"])
        self.assertEqual(Path(finished["artifact_dir"]), self.app.state.artifacts_root / claimed["run_id"] / "NVDA")
        events = db.events(claimed["run_id"])
        self.assertTrue(any(event.get("message") == "actual callback" for event in events))
        self.assertNotIn("fake-offline-key", json.dumps(events))

    def test_upload_is_local_validated_and_deduplicated(self):
        response = self.client.post("/api/filings/upload", data={"ticker": "NVDA", "published_at": "2026-12-03",
                                    "period_end": "2026-09-30", "document_type": "10-Q"},
                                   files={"file": ("../quarter.txt", b"User supplied filing text", "text/plain")})
        self.assertEqual(response.status_code, 201, response.text)
        self.assertFalse(response.json()["deduplicated"])
        duplicate = self.client.post("/api/filings/upload", data={"ticker": "NVDA", "published_at": "2026-12-03",
                                     "period_end": "2026-09-30", "document_type": "10-Q"},
                                    files={"file": ("../quarter.txt", b"User supplied filing text", "text/plain")})
        self.assertTrue(duplicate.json()["deduplicated"])
        records = json.loads((self.root / "data" / "filings" / "NVDA.json").read_text(encoding="utf-8"))
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["text"], "User supplied filing text")
        self.assertEqual(self.client.post("/api/filings/upload", data={"ticker": "AAPL", "published_at": "2026-12-03"},
                                         files={"file": ("x.txt", b"text", "text/plain")}).status_code, 422)

    def test_data_source_url_validation_and_template_crud(self):
        sources = self.client.get("/api/data-sources").json()
        sources["custom_urls"] = [{"url": "https://evil.example.com/report", "ticker": "NVDA", "published_at": "2026-12-01", "title": "Bad"}]
        self.assertEqual(self.client.put("/api/data-sources", json=sources).status_code, 422)
        sources["custom_urls"] = [{"url": "https://investor.nvidia.com/news/example", "ticker": "NVDA",
                                    "published_at": "2026-12-01", "title": "Configured official release"}]
        self.assertEqual(self.client.put("/api/data-sources", json=sources).status_code, 200)
        created = self.client.post("/api/templates", json={"name": "Base", "description": "test", "config": config()})
        self.assertEqual(created.status_code, 201)
        template_id = created.json()["template_id"]
        self.assertEqual(self.client.get(f"/api/templates/{template_id}").json()["name"], "Base")
        self.assertEqual(self.client.delete(f"/api/templates/{template_id}").status_code, 204)

    def test_deterministic_report_comparison(self):
        self.make_history(run="20261203T060843913221Z", revenue=105, text="Old claim")
        self.make_history(run="20261204T060843913221Z", revenue=110, text="New claim")
        self.client_context.__exit__(None, None, None)
        self.app = create_app(data_dir=self.root / "workspace_data", v4_runs_dir=self.root / "v4_runs",
                              filings_dir=self.root / "data" / "filings", worker_enabled=False)
        self.client_context = TestClient(self.app)
        self.client = self.client_context.__enter__()
        response = self.client.get("/api/reports/compare", params={
            "left": "history_20261203T060843913221Z_NVDA", "right": "history_20261204T060843913221Z_NVDA"})
        self.assertEqual(response.status_code, 200, response.text)
        metric = next(m for m in response.json()["metrics"] if m["metric_key"] == "NVDA.annual.2026.revenue")
        self.assertEqual(metric["delta"], 5)
        self.assertAlmostEqual(metric["relative_change"], 5 / 105)
        self.assertTrue(response.json()["claims"]["changed"])


if __name__ == "__main__":
    unittest.main()
