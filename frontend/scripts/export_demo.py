"""Export a curated, read-only snapshot of real V4 runs for GitHub Pages.

No model calls or network requests are made. Source documents, local paths and
credentials are not copied. Evidence text is shortened and full third-party
source documents remain excluded from the public repository.
"""
from __future__ import annotations

import copy
import json
import re
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from workspace.app import create_app

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUT = PROJECT_ROOT / "frontend" / "public" / "demo"
DEMO_RUN_ID = "run_68d0ddf11f4b4b9987f4357b9e87769a"
NVDA_HISTORY_ID = "history_20261204T060843913221Z_NVDA"
MSFT_HISTORY_ID = "history_20261204T060843910235Z_MSFT"
RUN_IDS = [DEMO_RUN_ID, NVDA_HISTORY_ID, MSFT_HISTORY_ID]
COMPANY_NAMES = {"NVDA": "NVIDIA", "MSFT": "Microsoft"}
PUBLIC_ARTIFACTS = ["report.pdf", "report.md", "report.json", "evidence.json", "metrics.json", "audit.json"]


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def compact(value: object, limit: int = 900) -> str:
    text = json.dumps(value, ensure_ascii=False, allow_nan=False)
    text = re.sub(r"[A-Za-z]:[\\/][^\"]+", "[local path removed]", text)
    return text if len(text) <= limit else text[:limit] + "… [truncated]"


def public_event(event: dict) -> dict:
    result = {key: copy.deepcopy(event[key]) for key in (
        "id", "created_at", "type", "stage", "status", "message", "duration_seconds", "source_ids", "tool", "current_task",
    ) if key in event}
    details = event.get("details") or {}
    if details.get("arguments") is not None:
        result["input_summary"] = compact(details["arguments"])
    if details.get("result") is not None:
        result["output_summary"] = compact(details["result"])
    if details.get("error"):
        result["error"] = str(details["error"])[:900]
    return result


def public_evidence(value: dict) -> dict:
    output = {}
    for source_id, source in value.items():
        if not isinstance(source, dict):
            continue
        item = {key: copy.deepcopy(source[key]) for key in (
            "ticker", "as_of", "kind", "synthetic", "title", "url", "period_end", "published_at", "source", "offset",
        ) if key in source}
        if source.get("text"):
            text = str(source["text"])
            item["text"] = text[:700] + ("… [excerpt truncated for static demo]" if len(text) > 700 else "")
        output[source_id] = item
    return output


def public_report(report: dict, run_id: str) -> dict:
    result = copy.deepcopy(report)
    result["evidence"] = public_evidence(result.get("evidence", {}))
    depth = result.get("depth") or {}
    depth.pop("raw", None)
    result.pop("charts", None)
    result.pop("depth_tables", None)
    result["artifacts"] = PUBLIC_ARTIFACTS if run_id == DEMO_RUN_ID else []
    result["demo_notice"] = "Curated snapshot of a real completed run; source excerpts are shortened and no live API is connected."
    return result


def public_compare(value: dict) -> dict:
    result = copy.deepcopy(value)
    metrics = result.get("metrics", [])
    changed = [item for item in metrics if item.get("status") != "unchanged"]
    unchanged = [item for item in metrics if item.get("status") == "unchanged"]
    result["metrics"] = changed + unchanged[:8]
    result["demo_summary"] = {
        "changed_metrics": len(changed),
        "unchanged_metrics": len(unchanged),
        "note": "The static view keeps all changed metrics and eight unchanged examples. Full comparison remains available through the live backend.",
    }
    return result


def main() -> None:
    app = create_app(worker_enabled=False)
    with TestClient(app) as client:
        capabilities = client.get("/api/capabilities").json()
        write_json(OUTPUT / "capabilities.json", capabilities)
        write_json(OUTPUT / "data-sources.json", {"data_sources": capabilities["data_sources"]})

        run_summaries = []
        for run_id in RUN_IDS:
            detail = client.get(f"/api/runs/{run_id}").json()
            detail["company_name"] = COMPANY_NAMES[detail["ticker"]]
            detail.pop("research_config", None)
            detail["events"] = [public_event(event) for event in detail.get("events", [])]
            detail["artifacts"] = PUBLIC_ARTIFACTS if run_id == DEMO_RUN_ID else []
            write_json(OUTPUT / "runs" / f"{run_id}.json", detail)

            summary = {key: copy.deepcopy(value) for key, value in detail.items() if key not in ("events", "stages", "artifacts")}
            run_summaries.append(summary)

            report = client.get(f"/api/runs/{run_id}/report").json()
            write_json(OUTPUT / "reports" / f"{run_id}.json", public_report(report, run_id))

        write_json(OUTPUT / "runs.json", {"runs": run_summaries})
        copilot = client.get(f"/api/copilot/{DEMO_RUN_ID}/sessions/live_validation").json()
        write_json(OUTPUT / "copilot" / f"{DEMO_RUN_ID}.json", copilot)
        comparison = client.get(f"/api/reports/compare?left={NVDA_HISTORY_ID}&right={DEMO_RUN_ID}").json()
        write_json(OUTPUT / "compare" / f"{NVDA_HISTORY_ID}--{DEMO_RUN_ID}.json", public_compare(comparison))

        config = run_summaries[0]["config"]
        templates = [
            {"template_id": "template_nvda_quick", "name": "NVDA Evidence-first Quick Research",
             "description": "The actual configuration used by the completed public demo run.", "config": config},
            {"template_id": "template_peer_deep", "name": "NVDA + MSFT Deep Peer Review",
             "description": "Configuration-design example only; this template has not been executed in the static demo.",
             "config": {**config, "tickers": ["NVDA", "MSFT"], "preset": "deep", "report_length": "long"}},
        ]
        write_json(OUTPUT / "templates.json", {"templates": templates})
        schedule = {
            "schedule_id": "schedule_nvda_weekly_snapshot", "name": "NVDA Weekly Evidence Review · Snapshot",
            "config": config, "frequency": "weekly", "time": "09:00", "timezone": "Asia/Shanghai",
            "weekday": 1, "start_date": "2026-12-04", "enabled": True,
            "last_run": run_summaries[0]["finished_at"], "next_run": "2026-12-08T01:00:00+00:00",
            "last_run_id": DEMO_RUN_ID, "run_ids": [DEMO_RUN_ID, NVDA_HISTORY_ID],
            "history": [
                {"run_id": DEMO_RUN_ID, "status": "succeeded", "created_at": run_summaries[0]["created_at"]},
                {"run_id": NVDA_HISTORY_ID, "status": "succeeded", "created_at": run_summaries[1]["created_at"]},
            ], "created_at": run_summaries[0]["created_at"],
        }
        write_json(OUTPUT / "schedules.json", {"schedules": [schedule]})
        write_json(OUTPUT / "llm-settings.json", {
            "provider": "deepseek", "base_url": "https://api.deepseek.com", "model": "deepseek-flash",
            "key_configured": False, "timeout": 90,
        })

        source_dir = Path(client.app.state.db.get_run(DEMO_RUN_ID)["artifact_dir"])
        artifact_dir = OUTPUT / "artifacts" / DEMO_RUN_ID
        artifact_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_dir / "NVDA_Equity_Research_V4.pdf", artifact_dir / "report.pdf")
        shutil.copyfile(source_dir / "report.md", artifact_dir / "report.md")
        for name in ("metrics.json", "audit.json"):
            shutil.copyfile(source_dir / name, artifact_dir / name)
        shutil.copyfile(source_dir / "research.json", artifact_dir / "report.json")
        write_json(artifact_dir / "evidence.json", public_evidence(json.loads((source_dir / "evidence.json").read_text(encoding="utf-8"))))

        write_json(OUTPUT / "manifest.json", {
            "mode": "real_run_snapshot", "primary_run_id": DEMO_RUN_ID, "run_ids": RUN_IDS,
            "primary_run_events": 76, "primary_run_evidence": 51, "primary_run_pdf_pages": 9,
            "source_as_of": "2026-12-03", "real_run_completed_at": run_summaries[0]["finished_at"],
            "live_api": False, "credentials_included": False, "full_source_documents_included": False,
        })

    for path in OUTPUT.rglob("*"):
        if path.is_file() and path.suffix in (".json", ".md"):
            text = path.read_text(encoding="utf-8")
            if "C:\\Users\\" in text or "C:/Users/" in text:
                raise RuntimeError(f"Local path leaked into {path}")
            if re.search(r"sk-[A-Za-z0-9_-]{16,}", text):
                raise RuntimeError(f"Potential credential leaked into {path}")
    print(f"Static demo exported to {OUTPUT}")


if __name__ == "__main__":
    main()
