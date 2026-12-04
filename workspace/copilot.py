"""Evidence-first Copilot with real model tool calling and deterministic calculators."""
from __future__ import annotations

import json
import math
import re
from typing import Any


def _finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def calculate_growth(current: float, previous: float) -> float:
    current, previous = _finite(current, "current"), _finite(previous, "previous")
    if previous <= 0:
        raise ValueError("growth requires previous > 0")
    return current / previous - 1


def calculate_ratio(numerator: float, denominator: float) -> float:
    numerator, denominator = _finite(numerator, "numerator"), _finite(denominator, "denominator")
    if denominator <= 0:
        raise ValueError("ratio requires denominator > 0")
    return numerator / denominator


TOOL_SCHEMAS = [
    {"type": "function", "function": {"name": "search_evidence", "description": "Search only this run's stored evidence; returns real source IDs and excerpts.", "parameters": {"type": "object", "properties": {"query": {"type": "string", "minLength": 1}}, "required": ["query"], "additionalProperties": False}}},
    {"type": "function", "function": {"name": "lookup_metric", "description": "Look up an exact deterministic metric key and its lineage, or list substring matches.", "parameters": {"type": "object", "properties": {"metric_key": {"type": "string", "minLength": 1}}, "required": ["metric_key"], "additionalProperties": False}}},
    {"type": "function", "function": {"name": "calculate_growth", "description": "Calculate current/previous - 1. Prefer metric keys so source lineage is retained.", "parameters": {"type": "object", "properties": {"current": {"type": "number"}, "previous": {"type": "number"}, "current_metric_key": {"type": "string"}, "previous_metric_key": {"type": "string"}}, "required": [], "additionalProperties": False}}},
    {"type": "function", "function": {"name": "calculate_ratio", "description": "Calculate numerator/denominator. Prefer metric keys so source lineage is retained.", "parameters": {"type": "object", "properties": {"numerator": {"type": "number"}, "denominator": {"type": "number"}, "numerator_metric_key": {"type": "string"}, "denominator_metric_key": {"type": "string"}}, "required": [], "additionalProperties": False}}},
    {"type": "function", "function": {"name": "get_report_section", "description": "Return claims from a named report section with stable claim and source IDs.", "parameters": {"type": "object", "properties": {"section": {"type": "string", "minLength": 1}}, "required": ["section"], "additionalProperties": False}}},
]


class CopilotEngine:
    def __init__(self, report: dict, client: Any):
        self.report = report
        self.client = client
        depth = report.get("depth") if isinstance(report.get("depth"), dict) else {}
        self.metrics = depth.get("metrics", {}) if isinstance(depth.get("metrics"), dict) else {}
        if not self.metrics and isinstance(report.get("metrics"), dict):
            self.metrics = report["metrics"]
        self.evidence = report.get("evidence", {}) if isinstance(report.get("evidence"), dict) else {}
        self.research = report.get("research", {}) if isinstance(report.get("research"), dict) else {}

    def _metric(self, key: str) -> dict:
        metric = self.metrics.get(key)
        if not isinstance(metric, dict):
            raise ValueError("metric key does not exist in this run")
        return {"metric_key": key, **metric, "source_ids": metric.get("input_source_ids", metric.get("source_ids", []))}

    def _key_value(self, key: str | None, value: Any, label: str) -> tuple[float, dict]:
        if key is not None:
            metric = self._metric(key)
            number = _finite(metric.get("value"), f"{key}.value")
            return number, {"metric_keys": [key], "source_ids": metric["source_ids"]}
        return _finite(value, label), {"metric_keys": [], "source_ids": []}

    def execute(self, name: str, args: dict) -> dict:
        if not isinstance(args, dict):
            return {"error": "Tool arguments must be an object"}
        try:
            if name == "search_evidence":
                return self.search_evidence(str(args.get("query", "")))
            if name == "lookup_metric":
                key = str(args.get("metric_key", ""))
                if key in self.metrics:
                    return self._metric(key)
                matches = [self._metric(k) for k in sorted(self.metrics) if key.lower() in k.lower()][:20]
                return {"matches": matches, "reason": "Exact key not found" if matches else "No matching metric key"}
            if name == "calculate_growth":
                current, a = self._key_value(args.get("current_metric_key"), args.get("current"), "current")
                previous, b = self._key_value(args.get("previous_metric_key"), args.get("previous"), "previous")
                return {"value": calculate_growth(current, previous), "unit": "ratio", "formula": "current / previous - 1",
                        "current": current, "previous": previous, **a, "source_ids": list(dict.fromkeys(a["source_ids"] + b["source_ids"])),
                        "metric_keys": a["metric_keys"] + b["metric_keys"]}
            if name == "calculate_ratio":
                numerator, a = self._key_value(args.get("numerator_metric_key"), args.get("numerator"), "numerator")
                denominator, b = self._key_value(args.get("denominator_metric_key"), args.get("denominator"), "denominator")
                return {"value": calculate_ratio(numerator, denominator), "unit": "ratio", "formula": "numerator / denominator",
                        "numerator": numerator, "denominator": denominator, **a, "source_ids": list(dict.fromkeys(a["source_ids"] + b["source_ids"])),
                        "metric_keys": a["metric_keys"] + b["metric_keys"]}
            if name == "get_report_section":
                section = str(args.get("section", ""))
                if section not in self.research or not isinstance(self.research[section], list):
                    return {"error": "Unknown report section", "available_sections": sorted(self.research)}
                claims = [{"claim_id": f"{section}:{i}", **claim}
                          for i, claim in enumerate(self.research[section]) if isinstance(claim, dict)]
                return {"section": section, "claims": claims,
                        "source_ids": sorted({source for claim in claims for source in claim.get("source_ids", [])})}
            return {"error": "Unknown tool"}
        except (ValueError, TypeError) as exc:
            return {"error": str(exc)}

    def search_evidence(self, query: str) -> dict:
        words = list(dict.fromkeys(re.findall(r"[\w-]{2,}", query.lower())))[:20]
        if not words or len(query) > 1000:
            return {"results": [], "reason": "A non-empty query of at most 1000 characters is required"}
        results = []
        for source_id, source in self.evidence.items():
            if not isinstance(source, dict):
                continue
            # Large price arrays are deliberately excluded from text search.
            searchable = {k: v for k, v in source.items() if k not in ("dates", "adjusted_close")}
            text = json.dumps(searchable, ensure_ascii=False, default=str)
            lower = text.lower()
            score = sum(lower.count(word) for word in words)
            if not score:
                continue
            positions = [lower.find(word) for word in words if lower.find(word) >= 0]
            start = max(0, min(positions) - 250)
            results.append({"source_id": source_id, "title": source.get("title"), "published_at": source.get("published_at"),
                            "url": source.get("url"), "score": score, "excerpt": text[start:start + 1600]})
        results.sort(key=lambda item: (-item["score"], item["source_id"]))
        return {"results": results[:6], "warning": "Excerpts are from stored run evidence; no external search was performed."}

    def chat(self, history: list[dict]) -> tuple[str, list[dict]]:
        catalog = {"sections": sorted(self.research), "metric_keys": sorted(self.metrics),
                   "source_ids": sorted(self.evidence), "ticker": self.report.get("ticker"), "as_of": self.report.get("as_of")}
        messages = [{"role": "system", "content": (
            "You are an equity-research copilot restricted to the supplied run. Use tools before factual or numeric claims. "
            "Search existing evidence first. Never invent values, citations, or unavailable data. For important conclusions cite "
            "source IDs like [S001] and exact metric_keys. Explicitly explain N/A reasons. Growth and ratios must be calculated "
            "with tools, not mental arithmetic. Return a concise answer, not JSON. Run catalog: " + json.dumps(catalog, ensure_ascii=False)
        )}]
        messages.extend({"role": m["role"], "content": m["content"]} for m in history if m.get("role") in ("user", "assistant"))
        tool_receipts = []
        for _ in range(8):
            response = self.client.complete(messages, TOOL_SCHEMAS)
            clean = {key: response[key] for key in ("role", "content", "tool_calls") if key in response}
            messages.append(clean)
            calls = response.get("tool_calls") or []
            if not calls:
                content = response.get("content")
                if not isinstance(content, str) or not content.strip():
                    raise RuntimeError("Model returned no answer")
                citation_tokens = []
                for receipt in tool_receipts:
                    result = receipt.get("result", {})
                    citation_tokens.extend(result.get("source_ids", []))
                    citation_tokens.extend(result.get("metric_keys", []))
                    citation_tokens.extend(item.get("source_id") for item in result.get("results", []) if item.get("source_id"))
                    for item in result.get("matches", []):
                        citation_tokens.extend(item.get("source_ids", []))
                        if item.get("metric_key"):
                            citation_tokens.append(item["metric_key"])
                missing_citations = [token for token in dict.fromkeys(citation_tokens) if token not in content]
                if citation_tokens and len(missing_citations) == len(set(citation_tokens)):
                    messages.append({"role": "user", "content": "The answer used tool results but cited none of their source IDs or metric keys. Revise it with exact citations, or explicitly state that no evidence-based conclusion is possible."})
                    continue
                return content, tool_receipts
            for call in calls:
                function = call.get("function", {})
                name = function.get("name", "")
                try:
                    args = json.loads(function.get("arguments", "{}"))
                except (ValueError, TypeError):
                    args = None
                result = self.execute(name, args)
                tool_receipts.append({"tool": name, "arguments": args, "result": result})
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": json.dumps(result, ensure_ascii=False, allow_nan=False)})
        raise RuntimeError("Copilot tool-call budget exhausted before an answer was produced")
