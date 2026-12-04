"""Historical import, run construction, artifact safety, and deterministic comparisons."""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .db import Database, new_id
from .models import DataSourceSettings, ResearchConfig

TERMINAL_STATUSES = {"succeeded", "failed", "canceled"}
ARTIFACT_FILES = {
    "report.md", "report.pdf", "report.json", "research.json", "research_before_review.json",
    "evidence.json", "depth.json", "metrics.json", "audit.json", "tool_trace.json",
    "crosscheck.json", "claim_review.json", "claim_repairs.json", "editorial_checks.json",
    "validation.json", "run_config.json", "pdf_validation.json", "failure.json",
}


def public_run(row: dict, detail: bool = False) -> dict:
    result = {
        "run_id": row["run_id"], "batch_id": row["batch_id"], "parent_id": row["parent_id"],
        "ticker": row["ticker"], "as_of": row["as_of"], "status": row["status"],
        "created_at": row["created_at"], "started_at": row["started_at"], "finished_at": row["finished_at"],
        "duration_seconds": row["duration_seconds"], "version": row["version"],
        "imported": bool(row["imported"]), "cancel_requested": bool(row["cancel_requested"]),
        "error": row["error"],
    }
    if detail:
        result["config"] = json.loads(row["config_json"])
        result["research_config"] = json.loads(row["research_config_json"])
        result["artifacts"] = available_artifacts(row)
    return result


def import_existing_runs(db: Database, v4_runs: Path) -> int:
    """Import only real report files. No events or elapsed times are invented."""
    imported = 0
    if not v4_runs.exists():
        return 0
    for directory in sorted(v4_runs.glob("*/*")):
        if not directory.is_dir() or directory.name not in ("NVDA", "MSFT"):
            continue
        if not (directory / "research.json").is_file() or not (directory / "report.md").is_file():
            continue
        run_id = f"history_{directory.parent.name}_{directory.name}"
        run_id = re.sub(r"[^A-Za-z0-9_-]", "_", run_id)
        if db.get_run(run_id):
            continue
        try:
            research = json.loads((directory / "research.json").read_text(encoding="utf-8"))
            evidence = json.loads((directory / "evidence.json").read_text(encoding="utf-8")) if (directory / "evidence.json").exists() else {}
            # Parsing required files prevents corrupt partial output from becoming a success record.
            if not isinstance(research, dict) or not isinstance(evidence, dict):
                continue
            if any(isinstance(item, dict) and (item.get("synthetic") is True or str(item.get("url", "")).startswith("fixture://"))
                   for item in evidence.values()):
                continue
            as_of = next((str(v["as_of"])[:10] for v in evidence.values() if v.get("as_of")), None)
            if not as_of:
                match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", (directory / "report.md").read_text(encoding="utf-8")[:500])
                as_of = match.group(1) if match else None
            if not as_of:
                continue
            try:
                created = datetime.strptime(directory.parent.name, "%Y%m%dT%H%M%S%fZ").replace(tzinfo=timezone.utc).isoformat()
            except ValueError:
                created = datetime.fromtimestamp(directory.stat().st_mtime, timezone.utc).isoformat()
            config = ResearchConfig(tickers=[directory.name], as_of=as_of, snapshot_only=True).model_dump(mode="json")
            db.create_run(
                run_id=run_id, batch_id=f"import_{directory.parent.name}", ticker=directory.name,
                config=config, research_config={"source": "existing_v4_output"},
                artifact_dir=str(directory.resolve()), imported=True, status="succeeded", created_at=created,
            )
            imported += 1
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            # A malformed historical directory is skipped rather than represented as a valid report.
            continue
    return imported


def build_research_config(config: ResearchConfig, sources: DataSourceSettings, filings_dir: Path) -> dict:
    values = config.model_dump(mode="json")
    requested = set(values.pop("data_sources"))
    values.pop("tickers")
    # V4 consumes per-source objects. Lower priority numbers run first; requested and
    # globally disabled sources are both honored, and cache/custom-URL controls are real.
    ordered = sorted(sources.enabled, key=lambda key: (sources.priority.get(key, 100), key))
    effective = {}
    for source_id in ordered:
        effective[source_id] = {
            "enabled": sources.enabled.get(source_id, True) and source_id in requested,
            "priority": sources.priority.get(source_id, 100),
            "cache_fallback": sources.cache_fallback.get(source_id, True),
            "custom_urls": ([item.model_dump(mode="json") for item in sources.custom_urls]
                            if source_id == "corporate_ir" else []),
        }
    return {
        **values,
        "requested_data_sources": sorted(requested),
        "data_sources": effective,
        "filings_root": str(filings_dir.resolve()),
    }


def enqueue_config(db: Database, config: ResearchConfig, *, artifacts_root: Path, filings_dir: Path,
                   batch_id: str | None = None, parent_id: str | None = None,
                   version: int = 1, only_ticker: str | None = None) -> list[dict]:
    sources = DataSourceSettings.model_validate(db.get_setting("data_sources", DataSourceSettings().model_dump()))
    batch_id = batch_id or new_id("batch")
    research_config = build_research_config(config, sources, filings_dir)
    rows = []
    for ticker in ([only_ticker] if only_ticker else config.tickers):
        run_id = new_id("run")
        artifact_dir = (artifacts_root / run_id / ticker).resolve()
        # This also verifies the constructed path never escapes the artifact root.
        artifact_dir.relative_to(artifacts_root.resolve())
        row = db.create_run(
            run_id=run_id, batch_id=batch_id, parent_id=parent_id, ticker=ticker,
            config=config.model_dump(mode="json"), research_config=research_config,
            artifact_dir=str(artifact_dir), version=version,
        )
        db.add_event(run_id, {"type": "run", "stage": "queue", "status": "queued",
                              "message": f"Research queued for {ticker}", "tool": None, "details": {"batch_id": batch_id}})
        rows.append(row)
    return rows


def _requested_formats(run: dict) -> set[str]:
    try:
        return set(json.loads(run["config_json"]).get("report_formats", ("md", "pdf", "json")))
    except (ValueError, TypeError):
        return {"md", "pdf", "json"}


def available_artifacts(run: dict) -> list[str]:
    output = []
    requested = _requested_formats(run)
    for alias in sorted(ARTIFACT_FILES):
        if alias.rsplit(".", 1)[-1] not in requested:
            continue
        try:
            resolve_artifact(run, alias)
            output.append(alias)
        except (FileNotFoundError, ValueError, OSError):
            pass
    return output


def resolve_artifact(run: dict, artifact: str) -> Path:
    if artifact not in ARTIFACT_FILES or artifact.rsplit(".", 1)[-1] not in _requested_formats(run):
        raise ValueError("artifact is not allowed")
    directory = Path(run["artifact_dir"]).resolve()
    if artifact == "report.pdf":
        path = directory / f"{run['ticker']}_Equity_Research_V4.pdf"
    elif artifact == "report.json":
        path = directory / "research.json"
    elif artifact == "report.md":
        path = directory / "report.md"
    else:
        # All remaining aliases are literal, pre-approved filenames in this run directory.
        path = directory / artifact
    resolved = path.resolve(strict=True)
    if resolved.parent != directory or not resolved.is_file():
        raise ValueError("artifact escapes its run directory")
    return resolved


def _read_json(directory: Path, name: str, errors: list[str], default: Any) -> Any:
    path = directory / name
    try:
        # Keep every artifact inside the stored directory, including symlink checks.
        if path.resolve(strict=True).parent != directory.resolve():
            raise ValueError("artifact path escaped")
        value = json.loads(path.read_text(encoding="utf-8"))
        return value
    except FileNotFoundError:
        errors.append(f"{name} is not present")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        errors.append(f"{name} could not be read: {type(exc).__name__}")
    return default


def load_report(run: dict) -> dict:
    directory = Path(run["artifact_dir"]).resolve()
    errors: list[str] = []
    research = _read_json(directory, "research.json", errors, {})
    evidence = _read_json(directory, "evidence.json", errors, {})
    depth = _read_json(directory, "depth.json", errors, {})
    metrics = _read_json(directory, "metrics.json", errors, {})
    audit = _read_json(directory, "audit.json", errors, {})
    if not isinstance(research, dict):
        research = {}
    if not isinstance(depth, dict):
        depth = {}
    tables = depth.get("tables", {}) if isinstance(depth.get("tables", {}), dict) else {}
    unavailable = []
    if isinstance(depth.get("metrics"), dict):
        for key, metric in depth["metrics"].items():
            if isinstance(metric, dict) and metric.get("value") is None:
                unavailable.append({"metric_key": key, "reason": metric.get("notes") or "Required compatible inputs are unavailable",
                                    "source_ids": metric.get("input_source_ids", [])})
    missing_claims = []
    for section, claims in research.items():
        if isinstance(claims, list):
            for index, claim in enumerate(claims):
                if isinstance(claim, dict) and claim.get("type") == "missing":
                    missing_claims.append({"claim_id": f"{section}:{index}", "section": section,
                                           "reason": claim.get("text", ""), "source_ids": claim.get("source_ids", [])})
    selected_metrics = json.loads(run.get("research_config_json") or "{}").get("metrics", [])
    config = json.loads(run.get("config_json") or "{}")
    from tools.depth import insights
    return {
        "run_id": run["run_id"], "ticker": run["ticker"], "as_of": run["as_of"], "version": run.get("version", 1),
        "research": research, "evidence": evidence, "depth": depth, "metrics": metrics, "audit": audit,
        "selected_metrics": selected_metrics, "selected_modules": config.get("modules", []),
        "peer": config.get("peer"), "insights": insights(depth, run["ticker"]) if depth else [],
        "na": {"metrics": unavailable, "claims": missing_claims, "depth_warnings": depth.get("warnings", [])},
        # Frontend charts consume these original deterministic depth tables without reconstructed data.
        "charts": [{"key": key, "data": value} for key, value in tables.items()],
        "depth_tables": tables,
        "artifacts": available_artifacts(run), "read_errors": errors,
    }


def _claim_map(research: dict, sections: list[str] | None = None) -> dict[str, dict]:
    output = {}
    for section, claims in research.items():
        if sections is not None and section not in sections or not isinstance(claims, list):
            continue
        for index, claim in enumerate(claims):
            if isinstance(claim, dict):
                output[f"{section}:{index}"] = {
                    "section": section, "type": claim.get("type"), "text": claim.get("text", ""),
                    "source_ids": claim.get("source_ids", []),
                }
    return output


def _claim_diff(left: dict, right: dict, sections: list[str] | None = None) -> dict:
    a, b = _claim_map(left, sections), _claim_map(right, sections)
    common = a.keys() & b.keys()
    return {
        "added": [{"claim_id": key, **b[key]} for key in sorted(b.keys() - a.keys())],
        "removed": [{"claim_id": key, **a[key]} for key in sorted(a.keys() - b.keys())],
        "changed": [{"claim_id": key, "left": a[key], "right": b[key]} for key in sorted(common) if a[key] != b[key]],
        "unchanged": sorted(key for key in common if a[key] == b[key]),
        "method": "Exact claim ID, type, text, and source-ID comparison; no semantic equivalence is inferred.",
    }


def compare_reports(left_run: dict, right_run: dict) -> dict:
    left, right = load_report(left_run), load_report(right_run)
    lm = left["depth"].get("metrics", {}) if isinstance(left["depth"], dict) else {}
    rm = right["depth"].get("metrics", {}) if isinstance(right["depth"], dict) else {}
    changes = []
    for key in sorted(set(lm) | set(rm)):
        a, b = lm.get(key), rm.get(key)
        av, bv = (a or {}).get("value"), (b or {}).get("value")
        numeric = all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (av, bv))
        delta = bv - av if numeric else None
        relative = delta / abs(av) if numeric and av != 0 else None
        status = "added" if a is None else "removed" if b is None else "unchanged" if a == b else "changed"
        changes.append({"metric_key": key, "status": status, "left": a, "right": b,
                        "delta": delta, "relative_change": relative})
    lresearch = left["research"] if isinstance(left["research"], dict) else {}
    rresearch = right["research"] if isinstance(right["research"], dict) else {}
    narrative_sections = {"management_guidance", "key_risks"}
    return {
        "left": public_run(left_run), "right": public_run(right_run), "metrics": changes,
        "claims": _claim_diff(lresearch, rresearch, sorted((set(lresearch) | set(rresearch)) - narrative_sections)),
        "guidance": _claim_diff(lresearch, rresearch, ["management_guidance"]),
        "risks": _claim_diff(lresearch, rresearch, ["key_risks"]),
        "read_errors": {"left": left["read_errors"], "right": right["read_errors"]},
    }
