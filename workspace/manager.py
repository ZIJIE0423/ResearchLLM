"""Owns the single subprocess worker and the persistent schedule loop."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .db import Database, utcnow
from .models import ResearchConfig
from .reports import enqueue_config
from .scheduling import next_run

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class RunManager:
    def __init__(self, db: Database, data_dir: Path, artifacts_root: Path, filings_dir: Path, enabled: bool = True):
        self.db, self.data_dir = db, data_dir
        self.artifacts_root, self.filings_dir = artifacts_root, filings_dir
        self.enabled = enabled
        self.worker: subprocess.Popen | None = None
        self._worker_lock = threading.RLock()
        self._stop = threading.Event()
        self._scheduler: threading.Thread | None = None

    def start(self) -> None:
        # A process that disappeared cannot honestly remain "running" after an API restart.
        for row in self.db.all("SELECT run_id FROM runs WHERE status='running'"):
            self.db.update_run(row["run_id"], status="failed", finished_at=utcnow(),
                               error="Research interrupted by API server restart")
            self.db.add_event(row["run_id"], {"type": "error", "stage": "recovery", "status": "failed", "tool": None,
                                              "message": "Research interrupted by API server restart", "details": {}})
        if self.enabled:
            self.start_worker()
            self._scheduler = threading.Thread(target=self._schedule_loop, name="workspace-scheduler", daemon=True)
            self._scheduler.start()

    def start_worker(self) -> None:
        if not self.enabled:
            return
        with self._worker_lock:
            if self.worker is not None and self.worker.poll() is None:
                return
            self.worker = subprocess.Popen(
                [sys.executable, "-m", "workspace.worker", "--data-dir", str(self.data_dir)],
                cwd=str(PROJECT_ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, shell=False,
            )

    def _stop_worker(self) -> None:
        with self._worker_lock:
            process, self.worker = self.worker, None
            if process is None or process.poll() is not None:
                return
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

    def cancel(self, run_id: str) -> str | None:
        status = self.db.request_cancel(run_id)
        if status == "queued":
            self.db.add_event(run_id, {"type": "run", "stage": "cancel", "status": "canceled", "tool": None,
                                       "message": "Queued research canceled before worker start", "details": {}})
        elif status == "cancel_requested" and self.enabled:
            # V4 is not preemptible internally. Restarting its isolated worker provides real
            # cancellation; the next queued run remains serialized in the replacement process.
            self._stop_worker()
            self.db.mark_canceled(run_id)
            self.db.add_event(run_id, {"type": "run", "stage": "cancel", "status": "canceled", "tool": None,
                                       "message": "Running research worker terminated by cancellation", "details": {}})
            self.start_worker()
        return status

    def _enqueue_due_schedules(self) -> int:
        """Atomically enqueue runs and advance each schedule; failures remain visible and retryable."""
        now = datetime.now(timezone.utc)
        due = self.db.all(
            "SELECT schedule_id FROM schedules WHERE enabled=1 AND next_run IS NOT NULL AND next_run<=? ORDER BY next_run",
            (now.isoformat(),),
        )
        enqueued = 0
        for due_row in due:
            schedule_id = due_row["schedule_id"]
            try:
                with self.db._lock:
                    conn = self.db.connection()
                    conn.execute("BEGIN IMMEDIATE")
                    try:
                        row = conn.execute(
                            "SELECT * FROM schedules WHERE schedule_id=? AND enabled=1 AND next_run<=?",
                            (schedule_id, now.isoformat()),
                        ).fetchone()
                        if not row:
                            conn.execute("ROLLBACK")
                            continue
                        row = dict(row)
                        config = ResearchConfig.model_validate(json.loads(row["config_json"]))
                        trigger_date = datetime.fromisoformat(row["next_run"]).astimezone(ZoneInfo(row["timezone"])).date()
                        config = config.model_copy(update={"as_of": trigger_date})
                        enqueue_config(
                            self.db, config, artifacts_root=self.artifacts_root, filings_dir=self.filings_dir,
                            batch_id=f"schedule_{schedule_id}_{now.strftime('%Y%m%dT%H%M%S')}",
                        )
                        following = next_run(row, now).isoformat()
                        conn.execute(
                            "UPDATE schedules SET last_run=?,next_run=?,last_error=NULL,last_error_at=NULL,updated_at=? WHERE schedule_id=?",
                            (now.isoformat(), following, utcnow(), schedule_id),
                        )
                        conn.execute("COMMIT")
                        enqueued += 1
                    except Exception:
                        conn.execute("ROLLBACK")
                        raise
            except Exception as exc:
                self.db.execute(
                    "UPDATE schedules SET last_error=?,last_error_at=?,next_run=?,updated_at=? WHERE schedule_id=?",
                    (str(exc)[:1000], utcnow(), (now + timedelta(minutes=1)).isoformat(), utcnow(), schedule_id),
                )
        return enqueued

    def _schedule_loop(self) -> None:
        while not self._stop.wait(1.0):
            try:
                self._enqueue_due_schedules()
            except Exception:
                # An unexpected scheduler failure must not terminate the worker manager.
                continue

    def stop(self) -> None:
        self._stop.set()
        if self._scheduler is not None:
            self._scheduler.join(timeout=3)
        self._stop_worker()
        self.db.close()
