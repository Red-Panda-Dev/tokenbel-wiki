"""Fixture loading and synthetic dataset variants for the skill tests."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS = Path(__file__).resolve().parents[1]
SKILL = SCRIPTS.parent
FIXTURE = SCRIPTS / "tests" / "fixtures" / "market_dataset_2026-11.json"
EXAMPLE = SKILL / "references" / "example-2026-11.md"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def real() -> dict[str, Any]:
    """The real 2026-11 dataset (validation passed, full secondary coverage)."""
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def coverage_none(data: dict[str, Any]) -> dict[str, Any]:
    """A month before secondary offers were collected (e.g. 2025-08)."""
    data = copy.deepcopy(data)
    data["secondary_market"] = {
        "coverage": {"status": "none", "observed_from": None, "covered_days": 0},
        "totals": None,
    }
    data["meta"]["coverage"]["secondary_status"] = "none"
    data["meta"]["coverage"]["secondary_observed_from"] = None
    for key in list(data["kpis"]):
        if key.startswith("secondary_") and key != "secondary_coverage":
            data["kpis"][key] = None
    data["kpis"]["secondary_coverage"] = "none"
    return data


def coverage_partial(data: dict[str, Any]) -> dict[str, Any]:
    data = copy.deepcopy(data)
    data["secondary_market"]["coverage"].update(status="partial", observed_from="2026-11-13", covered_days=18)
    data["meta"]["coverage"]["secondary_status"] = "partial"
    data["validation"]["status"] = "passed_with_warnings"
    data["validation"]["checks"].append(
        {
            "check": "secondary.coverage",
            "status": "warning",
            "message": "Secondary offers cover only part of the month.",
        }
    )
    return data


def comparisons_unavailable(data: dict[str, Any]) -> dict[str, Any]:
    data = copy.deepcopy(data)
    for key in ("previous_month", "previous_year_month"):
        month = data["comparisons"][key]["report_month"]
        data["comparisons"][key] = {"available": False, "report_month": month, "reason": "unsupported month"}
    return data


def no_maturities(data: dict[str, Any]) -> dict[str, Any]:
    data = copy.deepcopy(data)
    data["maturities"] = {
        "totals": {
            "ended_emission_count": 0,
            "planned_count": 0,
            "early_redemption_count": 0,
            "issuer_count": 0,
            "issue_volume_byn": 0.0,
            "placed_volume_byn": 0.0,
        },
        "emissions": [],
    }
    data["kpis"]["ended_emission_count"] = 0
    data["kpis"]["early_redemption_count"] = 0
    return data


def no_new_emissions(data: dict[str, Any]) -> dict[str, Any]:
    data = copy.deepcopy(data)
    block = data["new_emissions"]
    for key in block["totals"]:
        block["totals"][key] = 0
    block["totals"]["sold_share_of_issue_percent"] = None
    block["by_industry"] = []
    block["by_platform"] = []
    block["by_currency"] = []
    block["tokens"] = []
    for bucket in block["circulation_terms"]["overall"]:
        bucket["emission_count"] = 0
    block["circulation_terms"]["by_platform"] = []
    for key in list(data["kpis"]):
        if key.startswith("new_"):
            data["kpis"][key] = 0
    data["kpis"]["new_sold_share_of_issue_percent"] = None
    data["kpis_by_currency"] = {}
    return data


def failed(data: dict[str, Any]) -> dict[str, Any]:
    data = copy.deepcopy(data)
    data["validation"]["status"] = "failed"
    data["validation"]["checks"].append({"check": "primary.sales_non_negative", "status": "failed", "message": "negative sales"})
    return data
