"""Loading, gating and the allowed-number universe of `market_dataset.json`.

The dataset is produced by the `token-market-dataset` skill
(contract: tokenbel.token_market_dataset v2). This module never modifies it.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

from ru_format import dec, month_year_slug, month_year_title, round_half_up

SCHEMA = "tokenbel.token_market_dataset"
SCHEMA_VERSION = 2

SKILL_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SKILL_DIR.parents[2]
ARTICLES_DIR = REPO_ROOT / "content" / "statistics" / "statistika-rynka-tokenov-belarusi"
ARTICLE_TAGS = ("рынок токенов", "статистика", "эмиссия токенов", "вторичный рынок")

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
ISO_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")

# Exit codes shared by facts.py and check_report.py.
EXIT_OK = 0
EXIT_INPUT = 2  # bad input, unsupported schema, wrong month, target exists
EXIT_FAILED = 3  # dataset validation.status == failed


class GateError(Exception):
    """The dataset must not be used for an article."""

    def __init__(self, message: str, code: int = EXIT_INPUT) -> None:
        super().__init__(message)
        self.code = code


def check_month_arg(month: str | None) -> None:
    if month is not None and not MONTH_RE.match(month):
        raise GateError(f"--month must be YYYY-MM, got {month!r}")


def load(path: Path) -> dict[str, Any]:
    """Read the dataset JSON given by the user; there is no default location."""
    if not path.is_file():
        hint = " (pass the path to the dataset JSON file, not a month)" if MONTH_RE.match(str(path)) else ""
        raise GateError(f"dataset file not found: {path}{hint}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GateError(f"dataset is not valid JSON: {path}: {exc}") from exc


def gate(data: dict[str, Any], expected_month: str | None = None) -> None:
    """Refuse datasets that must not become an article."""
    meta = data.get("meta") or {}
    if meta.get("schema") != SCHEMA or meta.get("schema_version") != SCHEMA_VERSION:
        raise GateError(
            f"unsupported dataset schema {meta.get('schema')!r} v{meta.get('schema_version')!r}; "
            f"this skill reads {SCHEMA} v{SCHEMA_VERSION}"
        )
    month = meta.get("report_month")
    if not isinstance(month, str) or not MONTH_RE.match(month):
        raise GateError(f"meta.report_month is missing or malformed: {month!r}")
    if expected_month and month != expected_month:
        raise GateError(f"dataset is for {month}, expected {expected_month}")
    status = (data.get("validation") or {}).get("status")
    if status == "failed":
        failed = [c["check"] for c in checks(data, "failed")]
        raise GateError(
            f"validation.status = failed; the dataset must not be published (failed checks: {', '.join(failed) or 'unknown'})",
            EXIT_FAILED,
        )
    if status not in ("passed", "passed_with_warnings"):
        raise GateError(f"unknown validation.status: {status!r}")


def checks(data: dict[str, Any], status: str) -> list[dict[str, Any]]:
    return [c for c in (data.get("validation") or {}).get("checks", []) if c.get("status") == status]


def report_month(data: dict[str, Any]) -> str:
    return data["meta"]["report_month"]


def article_slug(month: str) -> str:
    return f"statistika-rynka-tokenov-za-{month_year_slug(month)}"


def article_path(month: str) -> Path:
    return ARTICLES_DIR / article_slug(month) / "index.md"


def article_title(month: str) -> str:
    return f"Статистика рынка токенов за {month_year_title(month)}"


def secondary_available(data: dict[str, Any]) -> bool:
    return (data.get("secondary_market") or {}).get("totals") is not None


def available_comparisons(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out = {}
    for key in ("previous_month", "previous_year_month"):
        comparison = (data.get("comparisons") or {}).get(key) or {}
        if comparison.get("available"):
            out[key] = comparison
    return out


# --- derived values -------------------------------------------------------


def derived_values(data: dict[str, Any]) -> dict[str, Decimal]:
    """Transparent derivations the writer may use beyond the raw fields.

    Everything facts.py prints that is not a raw field comes from here, and
    check_report.py accepts exactly these extra numbers.
    """
    out: dict[str, Decimal] = {}
    secondary = data.get("secondary_market") or {}
    totals = secondary.get("totals")
    if totals:
        stats = secondary.get("daily_stats") or {}
        if stats.get("covered_days") is not None and stats.get("active_days") is not None:
            out["secondary.days_without_offers"] = dec(stats["covered_days"] - stats["active_days"])
        if totals.get("offer_count"):
            out["secondary.offers_on_new_share_percent"] = round_half_up(
                dec(totals["offers_on_new_emissions"]) * 100 / dec(totals["offer_count"]), 2
            )
            out["secondary.offers_on_earlier_share_percent"] = round_half_up(
                dec(totals["offers_on_earlier_emissions"]) * 100 / dec(totals["offer_count"]), 2
            )
    maturities = (data.get("maturities") or {}).get("totals") or {}
    if maturities.get("issue_volume_byn"):
        out["maturities.placed_share_of_issue_percent"] = round_half_up(
            dec(maturities["placed_volume_byn"]) * 100 / dec(maturities["issue_volume_byn"]), 2
        )
    snapshot = (data.get("market_snapshot") or {}).get("in_circulation") or {}
    if snapshot.get("issue_volume_byn"):
        out["market_snapshot.in_circulation.placed_share_of_issue_percent"] = round_half_up(
            dec(snapshot["placed_volume_byn"]) * 100 / dec(snapshot["issue_volume_byn"]), 2
        )
    for key, comparison in available_comparisons(data).items():
        for kpi, delta in (comparison.get("deltas") or {}).items():
            current, previous = delta.get("current"), delta.get("comparison")
            if current in (None, 0) or previous in (None, 0):
                continue
            out[f"{key}.{kpi}.ratio"] = round_half_up(dec(current) / dec(previous), 2)
            out[f"{key}.{kpi}.inverse_ratio"] = round_half_up(dec(previous) / dec(current), 2)
    return out


# --- allowed-number universe ---------------------------------------------


def _walk(node: Any, numbers: set[Decimal], dates: set[str]) -> None:
    if isinstance(node, bool) or node is None:
        return
    if isinstance(node, (int, float)):
        numbers.add(abs(dec(node)))
    elif isinstance(node, str):
        match = ISO_DATE_RE.match(node)
        if match:
            dates.add(match.group(1))
    elif isinstance(node, dict):
        for value in node.values():
            _walk(value, numbers, dates)
    elif isinstance(node, list):
        numbers.add(Decimal(len(node)))
        for value in node:
            _walk(value, numbers, dates)


def universe(data: dict[str, Any]) -> tuple[set[Decimal], set[str]]:
    """All numbers (absolute values) and ISO dates the article may quote."""
    numbers: set[Decimal] = set()
    dates: set[str] = set()
    _walk(data, numbers, dates)
    numbers.update(abs(v) for v in derived_values(data).values())
    return numbers, dates


def protected_names(data: dict[str, Any]) -> set[str]:
    """Emission and company names: their digits are not statistics."""
    names: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("emission_name", "company_name") and isinstance(value, str):
                    names.add(value)
                else:
                    walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(data)
    return names
