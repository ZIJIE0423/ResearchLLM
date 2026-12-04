"""Independent serial research worker. Run with ``python -m workspace.worker``."""
from __future__ import annotations

import argparse
import inspect
import json
import os
import shutil
import signal
import time
from pathlib import Path

from .db import Database, utcnow
from .llm import build_client, llm_settings, redact

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class RunCancelled(Exception):
    pass


def execute_run(db: Database, row: dict, run_root: Path) -> None:
    run_id, ticker = row["run_id"], row["ticker"]
    settings = llm_settings(db)
    secrets = [settings.get("api_key")]
    started = time.monotonic()

    def emit(event: dict) -> None:
        if db.is_cancel_requested(run_id):
            raise RunCancelled()
        safe = redact(event, secrets)
        safe.setdefault("type", "progress")
        safe.setdefault("stage", "research")
        safe.setdefault("status", "running")
        safe.setdefault("message", "V4 progress")
        safe.setdefault("tool", None)
        safe.setdefault("details", {})
        db.add_event(run_id, safe)

    db.add_event(run_id, {"type": "run", "stage": "worker", "status": "running",
                          "message": f"Started real V4 research for {ticker}", "tool": None, "details": {}})
    try:
        if not settings.get("api_key"):
            raise RuntimeError("DeepSeek API key is not configured; update LLM settings before running research")
        import v4
        parameters = inspect.signature(v4.run).parameters
        extended = {"client", "on_event", "research_config", "run_id"}.issubset(parameters)
        kwargs = {"snapshot_only": bool(json.loads(row["config_json"]).get("snapshot_only"))}
        if extended:
            kwargs.update(client=build_client(settings), on_event=emit,
                          research_config=json.loads(row["research_config_json"]), run_id=run_id)
        else:
            # Compatibility for the pre-extension V4. This subprocess is isolated and serial, so
            # temporary environment injection cannot race another research run or API request.
            emit({"type": "warning", "stage": "compatibility", "status": "running", "tool": None,
                  "message": "Legacy V4 detected; extended controls and live V4 events are unavailable for this run",
                  "details": {"applied": ["ticker", "as_of", "snapshot_only", "llm_settings"]}})
            os.environ["DEEPSEEK_API_KEY"] = settings["api_key"]
            os.environ["DEEPSEEK_BASE_URL"] = settings["base_url"]
            os.environ["DEEPSEEK_MODEL"] = settings["model"]
        expected = (run_root / ticker).resolve()
        expected.parent.mkdir(parents=True, exist_ok=True)
        # Extended V4 accepts run_id and therefore writes exactly <root>/<run_id>/<ticker>.
        # Legacy V4 creates a timestamp directory below run_root and is normalized afterwards.
        result = v4.run(ticker=ticker, as_of=row["as_of"], root=run_root.parent if extended else run_root, **kwargs)
        actual = Path(result).resolve() if result is not None else expected
        actual.relative_to(run_root.resolve())
        if actual != expected:
            if actual.name != ticker:
                raise RuntimeError("V4 returned an unexpected artifact directory")
            if expected.exists():
                shutil.rmtree(expected)
            shutil.move(str(actual), str(expected))
        if db.is_cancel_requested(run_id):
            raise RunCancelled()
        if not (expected / "research.json").is_file():
            raise RuntimeError("V4 finished without the required research.json artifact")
        requested_formats = set(json.loads(row["config_json"]).get("report_formats", ["md", "pdf", "json"]))
        if "md" in requested_formats and not (expected / "report.md").is_file():
            raise RuntimeError("Markdown was requested but V4 did not generate report.md")
        if "pdf" in requested_formats and not (expected / f"{ticker}_Equity_Research_V4.pdf").is_file():
            raise RuntimeError("PDF was requested but V4 did not generate a report PDF")
        db.update_run(run_id, status="succeeded", artifact_dir=str(expected), finished_at=utcnow(),
                      duration_seconds=round(time.monotonic() - started, 3), error=None)
        db.add_event(run_id, {"type": "run", "stage": "complete", "status": "succeeded",
                              "message": f"V4 research completed for {ticker}", "tool": None, "details": {}})
    except RunCancelled:
        db.update_run(run_id, status="canceled", finished_at=utcnow(), duration_seconds=round(time.monotonic() - started, 3))
        db.add_event(run_id, {"type": "run", "stage": "cancel", "status": "canceled",
                              "message": "Research canceled", "tool": None, "details": {}})
    except Exception as exc:
        message = redact(str(exc) or type(exc).__name__, secrets)
        db.update_run(run_id, status="failed", finished_at=utcnow(), duration_seconds=round(time.monotonic() - started, 3),
                      error=message[:1000])
        db.add_event(run_id, {"type": "error", "stage": "worker", "status": "failed", "tool": None,
                              "message": message[:1000], "details": {"exception": type(exc).__name__}})
    finally:
        # Avoid retaining the key in this long-lived worker's environment after a legacy run.
        os.environ.pop("DEEPSEEK_API_KEY", None)


def _try_lock(handle) -> bool:
    """Cross-process mutex: multiple API instances must never run V4 concurrently."""
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def serve(data_dir: Path) -> None:
    db = Database(data_dir / "workspace.sqlite3")
    stopping = False

    def stop(signum, frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    lock_handle = (data_dir / "worker.lock").open("a+b")
    lock_handle.seek(0, os.SEEK_END)
    if lock_handle.tell() == 0:
        lock_handle.write(b"0")
        lock_handle.flush()
    locked = False
    try:
        while not stopping:
            if not locked:
                locked = _try_lock(lock_handle)
                if not locked:
                    time.sleep(0.5)
                    continue
            row = db.claim_next_run()
            if row is None:
                time.sleep(0.5)
                continue
            execute_run(db, row, data_dir / "artifacts" / row["run_id"])
    finally:
        db.close()
        if locked and os.name != "nt":
            import fcntl
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
        elif locked:
            import msvcrt
            lock_handle.seek(0)
            msvcrt.locking(lock_handle.fileno(), msvcrt.LK_UNLCK, 1)
        lock_handle.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args()
    serve(args.data_dir.resolve())


if __name__ == "__main__":
    main()
