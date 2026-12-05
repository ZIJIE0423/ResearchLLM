"""FastAPI entry point for the local equity research workspace."""
from __future__ import annotations

import asyncio
import atexit
import hashlib
import json
import os
import threading
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .copilot import CopilotEngine
from .db import Database, json_text, new_id, utcnow
from .llm import build_client, llm_settings, public_llm_settings, redact
from .manager import RunManager
from .models import (
    DATA_SOURCES, METRICS, MODULES, TICKERS, CopilotMessageInput, CustomSourceURL, DataSourceSettings, DataSourceUpdate,
    LLMSettingsInput, ResearchConfig, ResearchRequest, ScheduleInput, TemplateInput, VersionRequest,
)
from .reports import (
    ARTIFACT_FILES, TERMINAL_STATUSES, available_artifacts, compare_reports, enqueue_config, import_existing_runs,
    load_report, public_run, resolve_artifact,
)
from .scheduling import next_run, public_schedule

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOCAL_ORIGINS = [
    "http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:5173", "http://127.0.0.1:5173",
    "http://localhost:8080", "http://127.0.0.1:8080", "http://localhost:8000", "http://127.0.0.1:8000",
]
COMPANIES = [{"ticker": "NVDA", "name": "NVIDIA", "market": "US", "currency": "USD", "available": True},
             {"ticker": "MSFT", "name": "Microsoft", "market": "US", "currency": "USD", "available": True}]
PIPELINE_STAGES = ("research_planning", "data_collection", "evidence_extraction", "financial_calculation",
                   "research_analysis", "review_and_self_reflection", "report_generation")
SOURCE_CATALOG = {
    "yahoo_finance": ("Yahoo Finance", "market / estimates", "Adjusted prices, news metadata and dated analyst estimates"),
    "sec_edgar": ("SEC EDGAR", "primary filings", "Archived SEC XBRL and configured online 10-K/10-Q/8-K collection"),
    "corporate_ir": ("Corporate Investor Relations", "official primary source", "Targeted NVIDIA/Microsoft official announcements; not exhaustive discovery"),
    "transcripts": ("Earnings Call Transcripts", "earnings call", "Archived transcripts and bounded public-page refresh"),
    "seeking_alpha": ("Seeking Alpha", "news metadata", "Public RSS metadata only; article bodies are not collected"),
    "datasinking": ("DataSinking", "report discovery", "Unverified remote report metadata; requires DATASINK_API_KEY"),
    "uploads": ("User Uploads", "local evidence", "Validated JSON/TXT/MD/PDF records stored locally for NVDA/MSFT"),
    "fred": ("FRED", "macro", "Adapter not implemented; risk-free inputs and Sharpe remain N/A"),
}


def _event_source(event: dict) -> str | None:
    tool = event.get("tool"); details = event.get("details") or {}
    args = details.get("arguments") or {}
    if tool == "refresh_data":
        return {"prices": "yahoo_finance", "news": "yahoo_finance", "estimates": "yahoo_finance",
                "financials": "sec_edgar", "filings": "sec_edgar", "official": "corporate_ir",
                "transcripts": "transcripts", "seekingalpha": "seeking_alpha"}.get(args.get("category"))
    if tool == "get_market_context":
        return "seeking_alpha" if args.get("category") == "seekingalpha" else "yahoo_finance"
    return {"get_price_history": "yahoo_finance", "get_financial_facts": "sec_edgar",
            "read_official_announcements": "corporate_ir", "discover_remote_reports": "datasinking"}.get(tool)


def data_source_catalog(db: Database) -> tuple[DataSourceSettings, list[dict]]:
    settings = DataSourceSettings.model_validate(db.get_setting("data_sources", DataSourceSettings().model_dump()))
    latest: dict[str, dict] = {}
    latest_success: dict[str, str] = {}
    for row in db.all("SELECT created_at,payload_json FROM events ORDER BY event_id DESC LIMIT 5000"):
        event = json.loads(row["payload_json"]); source = _event_source(event)
        if source and event.get("type") == "tool.finished":
            if source not in latest:
                latest[source] = {"created_at": row["created_at"], "failed": event.get("status") in ("failed", "partial"),
                                  "message": event.get("message", "")}
            if source not in latest_success and event.get("status") in ("completed", "partial"):
                latest_success[source] = row["created_at"]
    items = []
    for source_id in sorted(SOURCE_CATALOG):
        name, kind, coverage = SOURCE_CATALOG[source_id]
        known = source_id in DATA_SOURCES
        enabled = settings.enabled.get(source_id, True) if known else False
        last = latest.get(source_id); key_required = source_id == "datasinking"
        key_configured = bool(os.getenv("DATASINK_API_KEY")) if key_required else False
        status = "unavailable" if not known else "disabled" if not enabled else "requires_configuration" if key_required and not key_configured else "degraded" if last and last["failed"] else "connected" if last else "unverified"
        items.append({"id": source_id, "name": name, "type": kind, "coverage": coverage, "enabled": enabled,
                      "status": status, "connected": (not last["failed"]) if last else None,
                      "last_success_at": latest_success.get(source_id),
                      "error": last["message"] if last and last["failed"] else "FRED adapter not implemented" if not known else "DATASINK_API_KEY is not configured" if key_required and not key_configured else None,
                      "key_required": key_required, "key_configured": key_configured,
                      "cache_fallback": settings.cache_fallback.get(source_id, True) if known else False,
                      "priority": settings.priority.get(source_id, 100) if known else None,
                      "official_url": next((x.url for x in settings.custom_urls if source_id == "corporate_ir"), None)})
    return settings, items


def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI's default errors echo the complete input, which could reflect a rejected API key.
    errors = [{"loc": list(error.get("loc", ())), "msg": error.get("msg", "Invalid input"),
               "type": error.get("type", "validation_error")} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


def create_app(*, data_dir: str | Path | None = None, v4_runs_dir: str | Path | None = None,
               filings_dir: str | Path | None = None, worker_enabled: bool | None = None) -> FastAPI:
    data = Path(data_dir or os.getenv("WORKSPACE_DATA_DIR", PROJECT_ROOT / "workspace_data")).resolve()
    historical = Path(v4_runs_dir or PROJECT_ROOT / "v4_runs").resolve()
    filings = Path(filings_dir or PROJECT_ROOT / "data" / "filings").resolve()
    artifacts = (data / "artifacts").resolve()
    artifacts.mkdir(parents=True, exist_ok=True)
    db = Database(data / "workspace.sqlite3")
    atexit.register(db.close)
    if worker_enabled is None:
        worker_enabled = os.getenv("WORKSPACE_DISABLE_WORKER", "").lower() not in ("1", "true", "yes")
    manager = RunManager(db, data, artifacts, filings, enabled=bool(worker_enabled))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        import_existing_runs(db, historical)
        manager.start()
        try:
            yield
        finally:
            manager.stop()

    app = FastAPI(title="Equity Research Workspace", version="1.0.0", lifespan=lifespan)
    app.state.db = db
    app.state.manager = manager
    app.state.artifacts_root = artifacts
    app.state.filings_dir = filings
    app.state.client_factory = build_client
    app.state.upload_lock = threading.Lock()
    cors_origins = LOCAL_ORIGINS + [origin.strip().rstrip("/") for origin in os.getenv("WORKSPACE_CORS_ORIGINS", "").split(",") if origin.strip()]
    app.add_middleware(
        CORSMiddleware, allow_origins=list(dict.fromkeys(cors_origins)), allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"], allow_headers=["Content-Type"],
    )
    app.add_exception_handler(RequestValidationError, _validation_error)

    @app.get("/api/health")
    def health():
        process = manager.worker
        return {"status": "ok", "database": "ok", "worker_enabled": manager.enabled,
                "worker_running": bool(process and process.poll() is None), "time": utcnow()}

    @app.get("/api/capabilities")
    def capabilities(request: Request):
        source_settings, source_items = data_source_catalog(db)
        return {
            "tickers": list(TICKERS), "companies": COMPANIES,
            "modules": [{"key": key, "name": key.replace("_", " ").title(), "status": "implemented", "source": "V4 research schema"} for key in MODULES],
            "metrics": [{"key": key, "name": key.replace("_", " ").title(),
                         "status": "unavailable" if key == "sharpe" else "conditional",
                         "reason": "FRED risk-free adapter is not implemented" if key == "sharpe" else "Calculated only when compatible dated inputs exist; otherwise N/A",
                         "na_behavior": "Value remains null/N/A with deterministic reason and lineage"} for key in sorted(METRICS)],
            "data_sources": source_items, "data_source_settings": source_settings.model_dump(mode="json"),
            "execution": {"mode": "single_serial_subprocess", "persistent_events": True, "sse": True,
                          "supported_artifacts": sorted(ARTIFACT_FILES)},
            "limitations": [
                "Only NVDA and MSFT are supported; values with incompatible inputs remain N/A.",
                "Archived snapshots and third-party estimates may be stale and are not independently reverified.",
                "Reports are English; short/standard/long change investigation budget and writing constraints. JSON is always retained as an internal audit artifact.",
                "Report comparison uses deterministic values and exact claim differences, not semantic equivalence.",
                "Uploaded filings are local user-provided evidence; the server does not fetch arbitrary URLs.",
                "Source priority is persisted and injected; current V4 does not implement a separate priority-based failover scheduler.",
                "FRED, Chinese/bilingual reports and companies beyond NVDA/MSFT are not implemented.",
            ],
        }

    @app.get("/api/companies/search")
    def company_search(q: str = Query(min_length=1, max_length=100)):
        query = q.casefold()
        return {"results": [c for c in COMPANIES if query in c["ticker"].casefold() or query in c["name"].casefold()],
                "supported_only": True}

    @app.post("/api/research", status_code=201)
    def research(payload: ResearchRequest, request: Request):
        rows = enqueue_config(db, payload.config, artifacts_root=artifacts, filings_dir=filings)
        return {"batch_id": rows[0]["batch_id"], "runs": [public_run(row) for row in rows]}

    @app.get("/api/runs")
    def runs(limit: int = Query(default=100, ge=1, le=200)):
        return {"runs": [public_run(row) for row in db.list_runs(limit)]}

    @app.get("/api/runs/{run_id}")
    def run_detail(run_id: str):
        result = public_run(require_run_from_db(run_id), detail=True)
        events = db.events(run_id)
        by_stage = {stage: {"id": stage, "name": stage.replace("_", " ").title(), "status": "pending"} for stage in PIPELINE_STAGES}
        for event in events:
            stage = event.get("stage")
            if stage not in by_stage:
                continue
            if event.get("type") == "stage.started":
                by_stage[stage].update(status="running", started_at=event["created_at"])
            elif event.get("type") in ("stage.completed", "stage.failed"):
                by_stage[stage].update(status="failed" if event["type"].endswith("failed") else "completed",
                                       completed_at=event["created_at"], error=event.get("message") if event["type"].endswith("failed") else None)
            if event.get("duration_seconds") is not None:
                by_stage[stage]["duration_ms"] = round(float(event["duration_seconds"]) * 1000, 3)
        result["events"] = events; result["stages"] = list(by_stage.values())
        if events:
            result["current_stage"] = events[-1].get("stage"); result["current_task"] = events[-1].get("message")
        result["progress"] = sum(stage["status"] == "completed" for stage in by_stage.values()) / len(PIPELINE_STAGES)
        return result

    def require_run_from_db(run_id: str) -> dict:
        row = db.get_run(run_id)
        if not row:
            raise HTTPException(404, "Run not found")
        return row

    @app.post("/api/runs/{run_id}/cancel")
    def cancel_run(run_id: str):
        row = require_run_from_db(run_id)
        if row["status"] in TERMINAL_STATUSES:
            raise HTTPException(409, "Terminal runs cannot be canceled")
        status = manager.cancel(run_id)
        return {"run_id": run_id, "status": public_run(require_run_from_db(run_id))["status"],
                "cancel_requested": status is not None}

    @app.get("/api/runs/{run_id}/events")
    def run_events(run_id: str, after: int = Query(default=0, ge=0)):
        require_run_from_db(run_id)
        events = db.events(run_id, after)
        return {"events": events, "next_after": events[-1]["id"] if events else after}

    @app.get("/api/runs/{run_id}/events/stream")
    async def event_stream(run_id: str, request: Request, after: int = Query(default=0, ge=0)):
        require_run_from_db(run_id)

        async def generate():
            cursor = after
            idle = 0.0
            yield ": connected to persisted SQLite events\n\n"
            while True:
                if await request.is_disconnected():
                    break
                events = db.events(run_id, cursor)
                for event in events:
                    cursor = event["id"]
                    # Keep the default message event so native EventSource.onmessage receives it;
                    # the exact event type remains inside the JSON payload.
                    yield f"id: {cursor}\ndata: {json_text(event)}\n\n"
                row = db.get_run(run_id)
                if row and row["status"] in TERMINAL_STATUSES and not db.events(run_id, cursor):
                    break
                if not events:
                    await asyncio.sleep(0.5)
                    idle += 0.5
                    if idle >= 15:
                        yield ": keepalive\n\n"
                        idle = 0.0
                else:
                    idle = 0.0

        return StreamingResponse(generate(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/runs/{run_id}/report")
    def report(run_id: str):
        row = require_run_from_db(run_id)
        if row["status"] != "succeeded":
            raise HTTPException(409, "Report is available only for succeeded runs")
        return load_report(row)

    @app.get("/api/runs/{run_id}/artifacts/{artifact}")
    def artifact(run_id: str, artifact: str):
        row = require_run_from_db(run_id)
        if row["status"] != "succeeded" and artifact not in {"failure.json", "tool_trace.json", "run_config.json"}:
            raise HTTPException(409, "Report artifacts require a succeeded run; only diagnostics are available for failed runs")
        try:
            path = resolve_artifact(row, artifact)
        except (ValueError, FileNotFoundError, OSError):
            raise HTTPException(404, "Allowed artifact not found") from None
        media = "application/pdf" if artifact.endswith("pdf") else "application/json" if artifact.endswith("json") else "text/markdown"
        return FileResponse(path, media_type=media, filename=artifact)

    @app.post("/api/runs/{run_id}/versions", status_code=201)
    def version(run_id: str, payload: VersionRequest):
        original = require_run_from_db(run_id)
        config_values = json.loads(original["config_json"])
        if "tickers" in payload.overrides:
            raise HTTPException(422, "A version keeps the original ticker")
        config_values.update(payload.overrides)
        try:
            config = ResearchConfig.model_validate(config_values)
            config = config.model_copy(update={"tickers": [original["ticker"]]})
        except ValidationError:
            raise HTTPException(422, "Version overrides do not form a valid research configuration") from None
        rows = enqueue_config(db, config, artifacts_root=artifacts, filings_dir=filings,
                              batch_id=original["batch_id"], parent_id=original["run_id"],
                              version=original["version"] + 1, only_ticker=original["ticker"])
        return public_run(rows[0])

    @app.get("/api/settings/llm")
    def get_llm():
        return public_llm_settings(db)

    @app.put("/api/settings/llm")
    def put_llm(payload: LLMSettingsInput):
        current = llm_settings(db)
        if payload.clear_api_key:
            key = None
        elif payload.api_key is not None:
            key = payload.api_key
        else:
            key = current.get("api_key")
        db.put_setting("llm", {"api_key": key, "base_url": payload.base_url, "model": payload.model})
        return public_llm_settings(db)

    @app.post("/api/settings/llm/test")
    def test_llm(payload: LLMSettingsInput, request: Request):
        current = llm_settings(db)
        # Test exactly the submitted non-secret connection fields; reuse only the server-held key
        # when the input is blank. This test does not persist the configuration.
        settings = {"base_url": payload.base_url, "model": payload.model,
                    "api_key": None if payload.clear_api_key else payload.api_key or current.get("api_key")}
        try:
            client = request.app.state.client_factory(settings)
            response = client.complete([
                {"role": "system", "content": "Return a JSON object with ok set to true."},
                {"role": "user", "content": "Connectivity test"},
            ])
            if not isinstance(response, dict) or not response.get("content"):
                raise RuntimeError("Model returned an empty response")
            return {"ok": True, "model": settings["model"], "response_received": True}
        except Exception as exc:
            message = redact(str(exc) or type(exc).__name__, [settings.get("api_key")])
            raise HTTPException(502, f"Real model request failed: {message[:500]}") from None

    @app.post("/api/copilot/{run_id}/messages")
    def copilot_message(run_id: str, payload: CopilotMessageInput, request: Request):
        row = require_run_from_db(run_id)
        if row["status"] != "succeeded":
            raise HTTPException(409, "Copilot requires a succeeded report")
        history = db.session_messages(run_id, payload.session_id)
        if history is None:
            history = {"messages": []}
        settings = llm_settings(db)
        try:
            client = request.app.state.client_factory(settings)
            bundle = load_report(row)
            engine = CopilotEngine(bundle, client)
            answer, receipts = engine.chat(history["messages"] + [{"role": "user", "content": payload.message}])
        except Exception as exc:
            message = redact(str(exc) or type(exc).__name__, [settings.get("api_key")])
            raise HTTPException(502, f"Copilot could not produce a grounded answer: {message[:500]}") from None
        # Persist only completed exchanges so a failed model call can be retried without duplicates.
        db.add_message(run_id, payload.session_id, "user", payload.message)
        db.add_message(run_id, payload.session_id, "assistant", answer, receipts)
        source_ids, metric_keys = set(), set()
        for receipt in receipts:
            result = receipt.get("result", {})
            source_ids.update(result.get("source_ids", []))
            metric_keys.update(result.get("metric_keys", []))
            for metric in result.get("matches", []):
                source_ids.update(metric.get("source_ids", []))
                if metric.get("metric_key"):
                    metric_keys.add(metric["metric_key"])
            for item in result.get("results", []):
                if item.get("source_id"):
                    source_ids.add(item["source_id"])
                if item.get("metric_key"):
                    metric_keys.add(item["metric_key"])
        session = db.session_messages(run_id, payload.session_id)
        return {**session, "session_id": payload.session_id, "run_id": run_id,
                "message": {"role": "assistant", "content": answer}, "answer": answer,
                "citations": {"source_ids": sorted(source_ids), "metric_keys": sorted(metric_keys)},
                "tool_calls": receipts}

    @app.get("/api/copilot/{run_id}/sessions/{session_id}")
    def copilot_session(run_id: str, session_id: str):
        require_run_from_db(run_id)
        result = db.session_messages(run_id, session_id)
        if result is None:
            raise HTTPException(404, "Copilot session not found")
        return result

    @app.get("/api/templates")
    def templates():
        rows = db.all("SELECT * FROM templates ORDER BY updated_at DESC,template_id")
        return {"templates": [{**row, "config": json.loads(row.pop("config_json"))} for row in rows]}

    @app.post("/api/templates", status_code=201)
    def create_template(payload: TemplateInput):
        template_id, now = new_id("template"), utcnow()
        db.execute("INSERT INTO templates(template_id,name,description,config_json,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                   (template_id, payload.name, payload.description, json_text(payload.config.model_dump(mode="json")), now, now))
        row = db.one("SELECT * FROM templates WHERE template_id=?", (template_id,))
        return {**row, "config": json.loads(row.pop("config_json"))}

    @app.get("/api/templates/{template_id}")
    def get_template(template_id: str):
        row = db.one("SELECT * FROM templates WHERE template_id=?", (template_id,))
        if not row:
            raise HTTPException(404, "Template not found")
        return {**row, "config": json.loads(row.pop("config_json"))}

    @app.put("/api/templates/{template_id}")
    def update_template(template_id: str, payload: TemplateInput):
        if not db.one("SELECT 1 AS found FROM templates WHERE template_id=?", (template_id,)):
            raise HTTPException(404, "Template not found")
        db.execute("UPDATE templates SET name=?,description=?,config_json=?,updated_at=? WHERE template_id=?",
                   (payload.name, payload.description, json_text(payload.config.model_dump(mode="json")), utcnow(), template_id))
        row = db.one("SELECT * FROM templates WHERE template_id=?", (template_id,))
        return {**row, "config": json.loads(row.pop("config_json"))}

    @app.delete("/api/templates/{template_id}", status_code=204)
    def delete_template(template_id: str):
        if not db.execute("DELETE FROM templates WHERE template_id=?", (template_id,)):
            raise HTTPException(404, "Template not found")
        return None

    @app.get("/api/schedules")
    def schedules():
        items = []
        for row in db.all("SELECT * FROM schedules ORDER BY created_at,schedule_id"):
            item = public_schedule(row); item["last_run_at"] = row["last_run"]; item["next_run_at"] = row["next_run"]
            history = db.all("SELECT run_id,status,created_at FROM runs WHERE batch_id LIKE ? ORDER BY created_at DESC", (f"schedule_{row['schedule_id']}_%",))
            item["history"] = history
            item["run_ids"] = [run["run_id"] for run in history]
            item["last_run_id"] = next((run["run_id"] for run in history if run["status"] == "succeeded"), None)
            items.append(item)
        return {"schedules": items}

    def schedule_values(payload: ScheduleInput) -> tuple:
        values = payload.model_dump(mode="json")
        if not values["start_date"]:
            values["start_date"] = datetime.now(timezone.utc).astimezone(__import__("zoneinfo").ZoneInfo(payload.timezone)).date().isoformat()
        following = next_run(values).isoformat()
        return values, following

    @app.post("/api/schedules", status_code=201)
    def create_schedule(payload: ScheduleInput):
        schedule_id, now = new_id("schedule"), utcnow()
        values, following = schedule_values(payload)
        db.execute("""INSERT INTO schedules(schedule_id,name,config_json,frequency,time,timezone,interval_days,weekday,
                   day_of_month,start_date,enabled,next_run,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (schedule_id, payload.name, json_text(payload.config.model_dump(mode="json")), payload.frequency,
                    payload.time, payload.timezone, payload.interval_days, payload.weekday, payload.day_of_month,
                    values["start_date"], int(payload.enabled), following, now, now))
        return public_schedule(db.one("SELECT * FROM schedules WHERE schedule_id=?", (schedule_id,)))

    @app.get("/api/schedules/{schedule_id}")
    def get_schedule(schedule_id: str):
        row = db.one("SELECT * FROM schedules WHERE schedule_id=?", (schedule_id,))
        if not row:
            raise HTTPException(404, "Schedule not found")
        return public_schedule(row)

    @app.put("/api/schedules/{schedule_id}")
    def update_schedule(schedule_id: str, payload: ScheduleInput):
        if not db.one("SELECT 1 AS found FROM schedules WHERE schedule_id=?", (schedule_id,)):
            raise HTTPException(404, "Schedule not found")
        values, following = schedule_values(payload)
        db.execute("""UPDATE schedules SET name=?,config_json=?,frequency=?,time=?,timezone=?,interval_days=?,weekday=?,
                   day_of_month=?,start_date=?,enabled=?,next_run=?,updated_at=? WHERE schedule_id=?""",
                   (payload.name, json_text(payload.config.model_dump(mode="json")), payload.frequency, payload.time,
                    payload.timezone, payload.interval_days, payload.weekday, payload.day_of_month, values["start_date"],
                    int(payload.enabled), following, utcnow(), schedule_id))
        return public_schedule(db.one("SELECT * FROM schedules WHERE schedule_id=?", (schedule_id,)))

    @app.delete("/api/schedules/{schedule_id}", status_code=204)
    def delete_schedule(schedule_id: str):
        if not db.execute("DELETE FROM schedules WHERE schedule_id=?", (schedule_id,)):
            raise HTTPException(404, "Schedule not found")
        return None

    @app.get("/api/reports/compare")
    def compare(left: str, right: str):
        left_run, right_run = require_run_from_db(left), require_run_from_db(right)
        if left_run["status"] != "succeeded" or right_run["status"] != "succeeded":
            raise HTTPException(409, "Both reports must be succeeded runs")
        return compare_reports(left_run, right_run)

    @app.get("/api/data-sources")
    def get_data_sources():
        settings, items = data_source_catalog(db)
        values = settings.model_dump(mode="json")
        return {**values, "data_sources": items, "settings": values}

    @app.put("/api/data-sources")
    def put_data_sources(payload: DataSourceSettings):
        db.put_setting("data_sources", payload.model_dump(mode="json"))
        _, items = data_source_catalog(db)
        values = payload.model_dump(mode="json")
        return {**values, "data_sources": items, "settings": values}

    @app.put("/api/data-sources/{source_id}")
    def put_data_source(source_id: str, payload: DataSourceUpdate):
        if source_id not in DATA_SOURCES:
            raise HTTPException(422, "This source is not implemented or cannot be configured")
        settings = DataSourceSettings.model_validate(db.get_setting("data_sources", DataSourceSettings().model_dump()))
        settings.enabled[source_id] = payload.enabled; settings.cache_fallback[source_id] = payload.cache_fallback
        settings.priority[source_id] = payload.priority
        if payload.official_url:
            item = CustomSourceURL(url=payload.official_url, ticker=payload.ticker, title=payload.title,
                                   published_at=payload.published_at, period_end=payload.period_end)
            settings.custom_urls = [x for x in settings.custom_urls if x.url != item.url]
            settings.custom_urls.append(item)
        db.put_setting("data_sources", settings.model_dump(mode="json"))
        _, items = data_source_catalog(db)
        return next(item for item in items if item["id"] == source_id)

    @app.post("/api/filings/upload", status_code=201)
    async def upload_filing(request: Request, file: UploadFile = File(...), ticker: str = Form(...),
                            published_at: str = Form(...), period_end: str | None = Form(default=None),
                            document_type: str = Form(default="other")):
        ticker = ticker.upper()
        if ticker not in TICKERS:
            raise HTTPException(422, "Only NVDA/MSFT filings are accepted")
        try:
            published = date.fromisoformat(published_at)
            period = date.fromisoformat(period_end) if period_end else None
        except ValueError:
            raise HTTPException(422, "Dates must use YYYY-MM-DD") from None
        if published > date.today() or period and (period > published or period > date.today()):
            raise HTTPException(422, "Filing dates cannot be future and period_end cannot follow publication")
        if document_type not in {"10-K", "10-Q", "8-K", "official_announcement", "transcript", "other"}:
            raise HTTPException(422, "Unsupported document_type")
        suffix = Path(file.filename or "").suffix.lower()
        if suffix not in {".json", ".txt", ".md", ".pdf"}:
            raise HTTPException(422, "Only JSON, TXT, MD, and PDF files are accepted")
        chunks, size = [], 0
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > 10 * 1024 * 1024:
                raise HTTPException(413, "Upload exceeds the 10 MB limit")
            chunks.append(chunk)
        content = b"".join(chunks)
        if not content:
            raise HTTPException(422, "Empty filing")
        try:
            if suffix == ".pdf":
                from io import BytesIO
                from pypdf import PdfReader
                reader = PdfReader(BytesIO(content), strict=True)
                if reader.is_encrypted or len(reader.pages) > 300:
                    raise ValueError("Encrypted or excessively long PDF")
                text = "\n".join((page.extract_text() or "") for page in reader.pages)
            elif suffix == ".json":
                parsed = json.loads(content.decode("utf-8-sig"))
                text = parsed.get("text", "") if isinstance(parsed, dict) else ""
                if not isinstance(text, str) or not text:
                    text = json.dumps(parsed, ensure_ascii=False, allow_nan=False)
            else:
                text = content.decode("utf-8-sig")
            if not text.strip() or len(text) > 20_000_000:
                raise ValueError("No usable text or extracted text too large")
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(422, f"Filing content could not be safely parsed: {type(exc).__name__}") from None
        digest = hashlib.sha256(content).hexdigest()
        record = {"ticker": ticker, "title": Path(file.filename or f"upload{suffix}").name[:300],
                  "url": f"upload://{ticker}/{digest}", "published_at": published.isoformat(),
                  "period_end": period.isoformat() if period else None, "text": text, "source": "user upload",
                  "document_type": document_type, "retrieved_at": utcnow(), "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                  "upload_sha256": digest}
        directory = (filings / ticker).resolve()
        directory.relative_to(filings.resolve())
        directory.mkdir(parents=True, exist_ok=True)
        original = directory / f"{published.isoformat()}_{digest[:20]}{suffix}"
        with request.app.state.upload_lock:
            index = filings / f"{ticker}.json"
            try:
                records = json.loads(index.read_text(encoding="utf-8")) if index.exists() else []
                if not isinstance(records, list):
                    records = []
            except (OSError, ValueError):
                raise HTTPException(409, "Existing filing index is invalid; upload was not indexed") from None
            existing = next((item for item in records if isinstance(item, dict) and item.get("upload_sha256") == digest), None)
            duplicate = existing is not None
            stored_record = existing if duplicate else record
            if not duplicate:
                if not original.exists():
                    original.write_bytes(content)
                records.append({**record, "stored_file": str(original.relative_to(filings))})
                temporary = filings / f".{ticker}.{digest[:20]}.tmp"
                temporary.write_text(json.dumps(records, ensure_ascii=False, allow_nan=False), encoding="utf-8")
                os.replace(temporary, index)
        return {"ticker": ticker, "published_at": stored_record["published_at"], "period_end": stored_record["period_end"],
                "sha256": digest, "document_type": stored_record["document_type"], "stored": True, "deduplicated": duplicate}

    # Production uses one public port: FastAPI serves both /api and the built React SPA.
    # API routes are registered above, so this fallback never shadows a valid endpoint.
    frontend_dist = (PROJECT_ROOT / "frontend" / "dist").resolve()
    if frontend_dist.is_dir():
        assets_dir = frontend_dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def frontend_spa(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "API endpoint not found"})
            if full_path:
                candidate = (frontend_dist / full_path).resolve()
                try:
                    candidate.relative_to(frontend_dist)
                except ValueError:
                    return JSONResponse(status_code=404, content={"detail": "Not found"})
                if candidate.is_file():
                    return FileResponse(candidate)
            return FileResponse(frontend_dist / "index.html")

    return app


app = create_app()
