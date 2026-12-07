#!/usr/bin/env python3
"""Validate a monthly token-market article against its market_dataset.json.

Usage:
    python3 check_report.py ARTICLE --dataset DATASET_JSON [--month YYYY-MM] [--no-location]

DATASET_JSON is the monthly market dataset file supplied by the user. The
expected month defaults to the one in the article folder name.

ERROR — must be fixed (wrong number, structure, forbidden wording, gate).
WARN  — fix or leave deliberately (completeness, style, charts).
Exit codes: 0 no errors, 1 errors, 2 bad input, 3 dataset validation failed.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from datetime import date as Date
from decimal import Decimal
from pathlib import Path
from typing import Any

import facts
import report_data as ds
from ru_format import (
    MONTHS,
    NOUNS,
    about_month,
    dec,
    fmt_date,
    fmt_day_month,
    fmt_number,
    month_names,
    plural_form,
    round_half_up,
)

SECTION_LEVEL3 = (
    "Лидирующие отрасли",
    "Валюты эмиссий",
    "Ставки новых выпусков",
    "Платформы для эмиссий",
    "Сроки обращения токенов",
    "Первичный рынок",
    "Рынок на конец месяца",
    "Погашения",
    "Вторичный рынок",
    "Месяц в цифрах",
    "Методика",
)
COMPARISON_SECTION = "Сравнение с прошлыми периодами"
RATES_SECTION = "Ставки новых выпусков"
SECONDARY_SECTION = "Вторичный рынок"
DESCRIPTION_MIN, DESCRIPTION_MAX = 120, 155
PROSE_WORDS_MIN, PROSE_WORDS_MAX = 700, 2200
MAX_CHARTS, MAX_CHART_POINTS = 4, 31

UP_RE = re.compile(r"больше|выр[ао]с|\bрост|увелич|прирост|\bвыше|повыс", re.IGNORECASE)
DOWN_RE = re.compile(r"меньше|сниз|сократ|\bупал|падени|\bниже|пониз", re.IGNORECASE)
CHANGE_RE = re.compile(r"выр[ао]с\w*|\bрост\w*|увелич\w*|сниз\w*|сократ\w*|\bупал\w*|падени\w*|прирост\w*", re.IGNORECASE)
MONTH_STEMS = "Январ|Феврал|Март|Апрел|Ма[йяе]|Июн|Июл|Август|Сентябр|Октябр|Ноябр|Декабр"
CAPITAL_MONTH_RE = re.compile(rf"\b(?i:о|об|в|за|с|по|до|и|к|на|от)\s+(?:{MONTH_STEMS})\w*")
PLACEHOLDER_RE = re.compile(r"\{\{|<!--|upload:|TODO|<[а-яёА-ЯЁ]")
STATUS_CODE_RE = re.compile(
    r"\b(?:SOLD_OUT|SELL_IN_PROGRESS|SELL_ENDED|SELL_SUSPENDED|SELL_NOT_STARTED|CIRCULATION_ENDED|OBLIGATIONS_COMPLETED)\b"
)
# The month-end snapshot counts emissions by dates only (not redeemed yet); it says
# nothing about trading. `is_active` is a technical population filter.
STATE_RE = re.compile(
    r"в обращении|(?<!не)активн\w*\s+(?:токен|выпуск|эмисси|эмитент)|торгу(?:ет|ют)ся|доступн\w* для торг",
    re.IGNORECASE,
)
SECONDARY_DETAIL_RE = re.compile(r"по валютам|по платформам|внутри (?:валюты|платформы)", re.IGNORECASE)
SECONDARY_BREAKDOWN_ITEM_RE = re.compile(r"^\s*-\s+(?:\*\*)?(?:BYN|USD|EUR|RUB|CNY|AED|Finstore|Bynex|Fainex|Whitebird)\b")
FIELD_NAME_RE = re.compile(r"\b[a-z]+(?:_[a-z0-9]+)+\b")
PLATFORM_CODE_RE = re.compile(r"\b(?:finstore|bynex|fainex|whitebird)\b")
CURRENCY_HINT_RE = re.compile(r"USD|BYN|EUR|RUB|CNY|AED|доллар|рубл|евро|юан|дирхам|валют", re.IGNORECASE)
NUMBER_RE = re.compile(r"(?<![\w.,/])(\d{1,3}(?: \d{3}(?!\d))+|\d+)(?:,(\d+))?(?:\s*(%|п\.п\.|млн|тыс\.))?")
DATE_DOT_RE = re.compile(r"\b(\d{2})\.(\d{2})\.(\d{4})\b")
DAY_MONTH_RE = re.compile(
    r"\b(\d{1,2})\s+(января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)(?:\s+(\d{4}))?"
)
YEAR_RE = re.compile(r"(?<![\d,])(?<!\d )(20\d{2})(?![\d,])(?! \d{3})")
TRADE_RE = re.compile(r"(?<!не )сделк", re.IGNORECASE)
ORDINAL_RE = re.compile(r"(?<![\w,])\d+-(?:е|й|го|му|м|я|х)\b|\bтоп-\d+", re.IGNORECASE)
URL_RE = re.compile(r"\]\([^)]*\)|https?://\S+")
PLURAL_RE = re.compile(
    r"(?<![\w,])(?:(\w+)\s+)?(\d{1,3}(?: \d{3}(?!\d))+|\d+)(,\d+)?\s+"
    r"(эмисси[яий]|эмитент(?:а|ов)?|заяв(?:ка|ки|ок)|токен(?:а|ов)?)\b"
)
PREPOSITIONS = {"по", "из", "к", "от", "до", "у", "с", "о", "об", "при", "на", "в", "для", "около", "свыше", "более", "менее"}
GENITIVE_MONTHS = {MONTHS[m][1]: m for m in MONTHS}


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def error(self, msg: str, line: int | None = None) -> None:
        self.errors.append(f"ERROR{f' line {line}' if line else ''}: {msg}")

    def warn(self, msg: str, line: int | None = None) -> None:
        self.warnings.append(f"WARN{f' line {line}' if line else ''}: {msg}")


@dataclass
class Line:
    number: int  # 1-based line in the file
    text: str
    kind: str  # prose | table | heading | mermaid | fence
    section: str  # current heading text


@dataclass
class Article:
    meta: dict[str, Any]
    lines: list[Line]
    headings: list[tuple[int, str]]


# --- parsing ---------------------------------------------------------------------


def parse_article(text: str, report: Report) -> Article:
    raw = text.splitlines()
    meta: dict[str, Any] = {}
    start = 0
    if raw and raw[0].strip() == "---":
        end = next((i for i in range(1, len(raw)) if raw[i].strip() == "---"), None)
        if end is None:
            report.error("front matter is not closed")
            end = 0
        key = None
        for line in raw[1:end]:
            if line.startswith("  - ") and key:
                meta.setdefault(key, []).append(line[4:].strip().strip('"'))
                continue
            name, sep, value = line.partition(":")
            if sep:
                key = name.strip()
                value = value.strip()
                if value:
                    meta[key] = value.strip('"')
        start = end + 1
    else:
        report.error("front matter is missing")

    lines: list[Line] = []
    headings: list[tuple[int, str]] = []
    section = ""
    in_fence = False
    fence_lang = ""
    for index in range(start, len(raw)):
        text_line = raw[index]
        number = index + 1
        stripped = text_line.strip()
        if stripped.startswith("```"):
            if not in_fence:
                in_fence, fence_lang = True, stripped[3:].strip()
            else:
                in_fence = False
            lines.append(Line(number, text_line, "fence", section))
            continue
        if in_fence:
            lines.append(Line(number, text_line, "mermaid" if fence_lang == "mermaid" else "code", section))
            continue
        if re.match(r"^#{1,6}\s", stripped):
            section = stripped
            headings.append((number, stripped))
            lines.append(Line(number, text_line, "heading", section))
            continue
        kind = "table" if stripped.startswith("|") else "prose"
        lines.append(Line(number, text_line, kind, section))
    return Article(meta, lines, headings)


def expected_headings(data: dict[str, Any]) -> list[str]:
    period = data["meta"]["period"]
    month = int(data["meta"]["report_month"][5:])
    out = [f"## Кратко {about_month(month)} {period['year']}"]
    if ds.available_comparisons(data):
        out.append(f"### {COMPARISON_SECTION}")
    out += [f"### {title}" for title in SECTION_LEVEL3]
    return out


def section_lines(article: Article, title: str) -> list[Line]:
    return [line for line in article.lines if line.section.endswith(title) and line.kind != "heading"]


def split_tables(lines: list[Line]) -> list[list[tuple[int, list[str]]]]:
    """Consecutive table lines grouped per table; separator rows dropped."""
    tables: list[list[tuple[int, list[str]]]] = []
    current: list[tuple[int, list[str]]] | None = None
    for line in lines:
        if line.kind != "table":
            current = None
            continue
        if current is None:
            current = []
            tables.append(current)
        cells = [cell.strip() for cell in line.text.strip().strip("|").split("|")]
        if not all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            current.append((line.number, cells))
    return tables


def table_rows(lines: list[Line]) -> list[tuple[int, list[str]]]:
    return [row for table in split_tables(lines) for row in table]


# --- checks: metadata and structure -----------------------------------------------


def check_location(path: Path, month: str, report: Report) -> None:
    slug = ds.article_slug(month)
    if path.name != "index.md" or path.parent.name != slug:
        report.error(f"article must be {slug}/index.md, got {path.parent.name}/{path.name}")
    if path.resolve().parent.parent != ds.ARTICLES_DIR.resolve():
        report.error(f"article must live in {ds.ARTICLES_DIR.relative_to(ds.REPO_ROOT)}/")


def check_meta(meta: dict[str, Any], data: dict[str, Any], report: Report) -> None:
    month = ds.report_month(data)
    period = data["meta"]["period"]
    names = month_names(int(month[5:]))
    if meta.get("title") != ds.article_title(month):
        report.error(f'title must be "{ds.article_title(month)}"')
    description = meta.get("description", "")
    if not DESCRIPTION_MIN <= len(description) <= DESCRIPTION_MAX:
        report.error(f"description is {len(description)} characters; need {DESCRIPTION_MIN}–{DESCRIPTION_MAX}")
    if f"{names['nominative']} {period['year']}" not in description:
        report.error(f"description must name the month: «{names['nominative']} {period['year']}»")
    if meta.get("date") != period["end_exclusive"]:
        report.error(f'date must be "{period["end_exclusive"]}" (first day after the month)')
    lastmod = meta.get("lastmod", "")
    try:
        if Date.fromisoformat(lastmod) < Date.fromisoformat(period["end_exclusive"]):
            report.error("lastmod must not be earlier than date")
    except ValueError:
        report.error(f"lastmod is not an ISO date: {lastmod!r}")
    if meta.get("draft") != "false":
        report.error("draft must be false")
    if tuple(meta.get("tags", [])) != ds.ARTICLE_TAGS:
        report.error(f"tags must be exactly: {', '.join(ds.ARTICLE_TAGS)}")


def check_structure(article: Article, data: dict[str, Any], report: Report) -> None:
    expected = expected_headings(data)
    actual = [text for _, text in article.headings]
    if actual != expected:
        missing = [h for h in expected if h not in actual]
        extra = [h for h in actual if h not in expected]
        details = []
        if missing:
            details.append("missing: " + "; ".join(missing))
        if extra:
            details.append("unexpected: " + "; ".join(extra))
        if not details:
            details.append("wrong order")
        report.error("headings must be exactly the template sections in order — " + " | ".join(details))


def check_tables(article: Article, data: dict[str, Any], report: Report) -> None:
    rows = table_rows(section_lines(article, "Месяц в цифрах"))
    expected = facts.month_in_numbers(data)
    body = rows[1:] if rows and rows[0][1][:2] == ["Показатель", "Значение"] else rows
    if not rows:
        report.error("«Месяц в цифрах» must contain the table from the facts sheet")
    else:
        got = [tuple(cells[:2]) for _, cells in body]
        for label, value in expected:
            if (label, value) not in got:
                report.error(f"«Месяц в цифрах»: row «{label} | {value}» missing or changed")
        for line_no, cells in body:
            if tuple(cells[:2]) not in expected:
                report.error(f"«Месяц в цифрах»: unexpected row «{' | '.join(cells)}»", line_no)

    check_comparison_tables(article, data, report)


def check_comparison_tables(article: Article, data: dict[str, Any], report: Report) -> None:
    expected_tables = facts.comparison_tables(data)
    if not expected_tables:
        return
    lines = section_lines(article, COMPARISON_SECTION)
    actual_tables = split_tables(lines)
    prose = {line.text.strip() for line in lines if line.kind == "prose"}
    if len(actual_tables) != len(expected_tables):
        report.error(f"«{COMPARISON_SECTION}» must contain {len(expected_tables)} table(s) from the facts sheet")
    for caption, header, expected_rows in expected_tables:
        if caption not in prose:
            report.error(f"«{COMPARISON_SECTION}»: caption line {caption} is missing")
        table = next((t for t in actual_tables if t and t[0][1] == header), None)
        if table is None:
            report.error(f"«{COMPARISON_SECTION}»: no table with header «{' | '.join(header)}»")
            continue
        got_rows = [cells for _, cells in table[1:]]
        for cells in expected_rows:
            if cells not in got_rows:
                report.error(f"«{COMPARISON_SECTION}»: row «{' | '.join(cells)}» missing or changed")
        for line_no, cells in table[1:]:
            if cells not in expected_rows:
                report.error(f"«{COMPARISON_SECTION}»: unexpected row «{' | '.join(cells)}»", line_no)


# --- checks: numbers ------------------------------------------------------------


class NumberUniverse:
    """Numbers and dates an article may quote, with their rounded spellings."""

    def __init__(self, data: dict[str, Any]) -> None:
        numbers, dates = ds.universe(data)
        self.dates = dates
        self.years = {int(d[:4]) for d in dates}
        self.day_months = {(int(d[8:10]), int(d[5:7])) for d in dates}
        self.integers = {v for v in numbers if v == v.to_integral_value()}
        self.rounded: dict[tuple[str, int], set[Decimal]] = {}
        for scale, divisor in (("", Decimal(1)), ("тыс.", Decimal(1_000)), ("млн", Decimal(1_000_000))):
            for places in (0, 1, 2):
                self.rounded[(scale, places)] = {round_half_up(v / divisor, places) for v in numbers}
        # FX rates are quoted with four decimals (1 USD = 3,0065 BYN).
        for places in (3, 4):
            self.rounded[("", places)] = {round_half_up(v, places) for v in numbers}
        self.names = sorted((n for n in ds.protected_names(data) if re.search(r"\d", n)), key=len, reverse=True)
        self.term_labels = sorted(data["meta"]["labels"]["term_buckets"].values(), key=len, reverse=True)

    def allows(self, value: Decimal, places: int, scale: str) -> bool:
        if places > 4 or (places > 2 and scale):
            return False
        if scale in ("млн", "тыс."):
            return value in self.rounded[(scale, places)]
        if places == 0 and scale == "":
            return value in self.integers
        return value in self.rounded[("", places)]


def strip_known(text: str, universe: NumberUniverse, line: Line, report: Report) -> str:
    """Remove names, term labels, ordinals, URLs and dates (validating dates)."""
    text = URL_RE.sub(" ", text)
    for name in universe.names:
        text = text.replace(name, " ")
    for label in universe.term_labels:
        text = text.replace(label, " ")
    text = ORDINAL_RE.sub(" ", text)

    def dot_date(match: re.Match[str]) -> str:
        iso = f"{match.group(3)}-{match.group(2)}-{match.group(1)}"
        if iso not in universe.dates:
            report.error(f"date {match.group(0)} is not in the dataset", line.number)
        return " "

    def day_month(match: re.Match[str]) -> str:
        day, month = int(match.group(1)), GENITIVE_MONTHS[match.group(2)]
        year = match.group(3)
        if year and f"{year}-{month:02d}-{day:02d}" not in universe.dates:
            report.error(f"date «{match.group(0)}» is not in the dataset", line.number)
        elif (day, month) not in universe.day_months:
            report.error(f"date «{match.group(0)}» is not in the dataset", line.number)
        return " "

    text = DATE_DOT_RE.sub(dot_date, text)
    text = DAY_MONTH_RE.sub(day_month, text)

    def year(match: re.Match[str]) -> str:
        if int(match.group(1)) not in universe.years:
            report.error(f"year {match.group(1)} is not a dataset period", line.number)
        return " "

    return YEAR_RE.sub(year, text)


def check_number_tokens(text: str, universe: NumberUniverse, line: Line, report: Report) -> None:
    for match in NUMBER_RE.finditer(text):
        integer, fraction, unit = match.group(1), match.group(2) or "", match.group(3) or ""
        value = Decimal(integer.replace(" ", "") + ("." + fraction if fraction else ""))
        scale = unit if unit in ("млн", "тыс.") else ""
        if not universe.allows(value, len(fraction), scale):
            report.error(f"number «{match.group(0).strip()}» is not in the dataset or its derived values", line.number)


def check_mermaid_numbers(line: Line, universe: NumberUniverse, report: Report) -> None:
    stripped = line.text.strip()
    if stripped.startswith(("x-axis", "y-axis", "xychart", "pie")):
        return
    if stripped.startswith("title"):
        strip_known(stripped, universe, line, report)
        return
    for match in re.finditer(r"(?<![\w.])(\d+)(?:\.(\d+))?", re.sub(r'"[^"]*"', " ", stripped)):
        integer, fraction = match.group(1), match.group(2) or ""
        value = Decimal(integer + ("." + fraction if fraction else ""))
        if fraction:
            ok = universe.allows(value, len(fraction), "млн") or universe.allows(value, len(fraction), "")
        else:
            ok = universe.allows(value, 0, "") or universe.allows(value, 0, "млн")
        if not ok:
            report.error(f"chart value {match.group(0)} is not in the dataset (млн BYN rounded to 0.01 or exact)", line.number)


def check_numbers(article: Article, data: dict[str, Any], report: Report) -> None:
    universe = NumberUniverse(data)
    description = Line(0, article.meta.get("description", ""), "prose", "description")
    for line in [description, *article.lines]:
        if line.kind in ("fence", "code"):
            continue
        if line.kind == "mermaid":
            check_mermaid_numbers(line, universe, report)
            continue
        text = line.text
        if line.kind == "heading":
            text = re.sub(r"^#+\s*", "", text)
        check_number_tokens(strip_known(text, universe, line, report), universe, line, report)


# --- checks: meaning and wording ---------------------------------------------------


def month_mentions(month: str, report_month: str) -> re.Pattern[str]:
    """A comparison period mentioned in text; the year is required when the name is the report month's."""
    names = month_names(int(month[5:]))
    forms = "|".join(names[k] for k in ("nominative", "genitive", "prepositional", "instrumental"))
    year = rf"\s+{month[:4]}" if month[5:] == report_month[5:] else rf"(?:\s+{month[:4]})?"
    return re.compile(rf"\b(?:{forms})\b{year}", re.IGNORECASE)


def sentences(text: str) -> list[str]:
    """Split a paragraph into sentences (good enough for wording rules)."""
    return [part for part in re.split(r"(?<=[.!?])\s+(?=[А-ЯЁA-Z«*])", text) if part.strip()]


def prose_sentences(article: Article) -> list[tuple[int, str]]:
    return [(line.number, sentence) for line in article.lines if line.kind == "prose" for sentence in sentences(line.text)]


def check_wording(article: Article, data: dict[str, Any], report: Report) -> None:
    """Line-level wording rules: terms, placeholders, months, averages, rates."""
    secondary = data["secondary_market"]
    coverage = secondary["coverage"]["status"]
    stats = secondary.get("daily_stats") or {}
    covered = fmt_number(stats["avg_offers_per_covered_day"], 2) if stats else None
    active = fmt_number(stats["avg_offers_per_active_day"], 2) if stats else None

    for line in article.lines:
        if line.kind not in ("prose", "heading"):
            continue
        text, n = line.text, line.number
        low = text.lower()
        if TRADE_RE.search(text):
            report.error("offers are not trades: do not write «сделка» (only «заявки, а не сделки»)", n)
        if PLACEHOLDER_RE.search(text):
            report.error("template placeholder, HTML comment or upload: marker left in the text", n)
        if CAPITAL_MONTH_RE.search(text):
            report.error("month names are lowercase («о ноябре», not «о Ноябре»)", n)
        if STATUS_CODE_RE.search(text):
            report.error("raw status code in the text; status_now is not a month-end fact", n)
        if STATE_RE.search(text):
            report.error(
                "emission state wording: the month-end count is «непогашенные выпуски» by dates; do not write "
                "«в обращении», «активные токены/эмитенты» or «торгуются» (see dataset-map.md)",
                n,
            )
        for field_name in FIELD_NAME_RE.findall(URL_RE.sub(" ", text)):
            report.error(f"raw dataset field name «{field_name}» in the text", n)
        if PLATFORM_CODE_RE.search(text):
            report.warn("platform code in lower case; use the label (Finstore, Bynex, Fainex, Whitebird)", n)
        if "за календарный день" in low and covered and covered not in text:
            report.error(f"«за календарный день» must use avg_offers_per_covered_day = {covered}", n)
        if active and active != covered and active in text and "с заявками" not in low:
            report.error(f"{active} is the average per day with offers: label it «за день с заявками»", n)
        for sentence in sentences(text) if line.kind == "prose" else []:
            if "ставк" in sentence.lower() and not CURRENCY_HINT_RE.search(sentence):
                report.error("coupon rates are per currency: name the currency in the same sentence", n)
        if coverage == "none" and "не зафиксирован" in low:
            report.error("secondary coverage is none: write «данных нет», not «не зафиксированы»", n)


def says_change(text: str) -> bool:
    return bool(CHANGE_RE.search(text) or UP_RE.search(text) or DOWN_RE.search(text))


def check_comparison_wording(article: Article, data: dict[str, Any], report: Report) -> None:
    """Sentence-level rules: change wording only against available, comparable periods."""
    available = ds.available_comparisons(data)
    previous_year = int(ds.report_month(data)[:4]) - 1
    year_ago_re = re.compile(rf"годом ранее|год назад|прошлого года|{previous_year}")
    periods = []
    for key in ("previous_month", "previous_year_month"):
        comparison = data["comparisons"][key]
        pattern = month_mentions(comparison["report_month"], ds.report_month(data))
        periods.append((comparison, pattern, year_ago_re if key == "previous_year_month" else None))

    for n, sentence in prose_sentences(article):
        if CHANGE_RE.search(sentence) and not available:
            report.error("change wording without an available comparison", n)
        for comparison, pattern, extra in periods:
            if not (pattern.search(sentence) or (extra and extra.search(sentence))):
                continue
            if not comparison.get("available") and says_change(sentence):
                report.error(f"comparison with {comparison['report_month']} is unavailable", n)
            elif (
                comparison.get("available")
                and comparison["kpis"].get("secondary_offer_count") is None
                and "заяв" in sentence.lower()
                and says_change(sentence)
            ):
                report.error(f"no secondary data in {comparison['report_month']}: do not compare offers", n)
    check_directions(article, data, report)


def signed_changes(data: dict[str, Any]) -> dict[str, int]:
    """Spelled change -> its sign: '70,18%' for pct_change, '0,80 п.п.' for changes of percent values.

    A spelling that belongs to both a rise and a fall is ambiguous and dropped.
    """
    seen: dict[str, set[int]] = {}

    def add(token: str, value: Any) -> None:
        if value:
            seen.setdefault(token, set()).add(1 if value > 0 else -1)

    for comparison in ds.available_comparisons(data).values():
        for key, delta in comparison["deltas"].items():
            if delta.get("pct_change") is not None:
                add(fmt_number(abs(delta["pct_change"]), 2) + "%", delta["pct_change"])
            if key.endswith("_percent") and delta.get("abs_change") is not None:
                add(fmt_number(abs(delta["abs_change"]), 2) + " п.п.", delta["abs_change"])
        for deltas in (comparison.get("deltas_by_currency") or {}).values():
            rate = deltas.get("new_avg_percent_rate") or {}
            if rate.get("abs_change") is not None:
                add(fmt_number(abs(rate["abs_change"]), 2) + " п.п.", rate["abs_change"])
    return {token: signs.pop() for token, signs in seen.items() if len(signs) == 1}


def check_directions(article: Article, data: dict[str, Any], report: Report) -> None:
    """A change (percent or percentage points) must be described with the right direction word."""
    signed = signed_changes(data)
    for n, sentence in prose_sentences(article):
        found = [(token, sign) for token, sign in signed.items() if token in sentence]
        up, down = bool(UP_RE.search(sentence)), bool(DOWN_RE.search(sentence))
        if len(found) != 1 or up == down:
            continue
        token, sign = found[0]
        if (sign > 0 and down) or (sign < 0 and up):
            report.error(f"{token} is a {'rise' if sign > 0 else 'fall'}; the sentence says the opposite", n)


def check_coverage(article: Article, data: dict[str, Any], report: Report) -> None:
    coverage = data["secondary_market"]["coverage"]
    lines = section_lines(article, "Вторичный рынок")
    text = "\n".join(line.text for line in lines)
    if coverage["status"] == "none":
        if not re.search(r"нет данных|данных нет|данные отсутствуют|не собирал", text):
            report.error("secondary coverage is none: «Вторичный рынок» must say there is no data")
        if any(line.kind == "mermaid" for line in lines):
            report.error("secondary coverage is none: no chart in «Вторичный рынок»")
    elif coverage["status"] == "partial":
        observed = coverage["observed_from"]
        if fmt_date(observed) not in text and fmt_day_month(observed) not in text:
            report.error(f"secondary coverage is partial: name the start date {fmt_date(observed)} in «Вторичный рынок»")


def check_warnings_mentioned(article: Article, data: dict[str, Any], report: Report) -> None:
    body = "\n".join(line.text for line in article.lines).lower()
    hints = {
        "primary.untracked_emissions": r"не отслежива|неизвестн",
        "new_emissions.sales_not_observed": r"не наблюдал|нет данных о продаж",
        "fx.stale_rates": r"курс",
        "fx.stale_issue_rates": r"курс",
        "secondary.source_freshness": r"обновл|актуальн",
        "primary.source_freshness": r"обновл|актуальн",
        "secondary.unknown_operation_types": r"прочи|ины[ех] тип",
        "secondary.coverage": r"покрыти|данные с|с \d",
    }
    for check in ds.checks(data, "warning"):
        pattern = hints.get(check["check"])
        if pattern is None or not re.search(pattern, body):
            report.warn(f"dataset warning {check['check']} is not visibly mentioned: {check['message']}")
    infos = {c["check"]: c for c in ds.checks(data, "info")}
    adjust = infos.get("primary.sold_out_adjustments")
    if adjust and adjust.get("actual"):
        methodology = "\n".join(line.text for line in section_lines(article, "Методика")).lower()
        if not re.search(r"распрод|хвост|корректир", methodology):
            report.warn("«Методика» does not mention the sold-out adjustments (info primary.sold_out_adjustments)")


def check_rates(article: Article, data: dict[str, Any], report: Report) -> None:
    """«Ставки новых выпусков»: the rates table and chart from the facts sheet, verbatim."""
    lines = section_lines(article, RATES_SECTION)
    check_rates_table(split_tables(lines), facts.rate_table(data), report)
    chart = facts.rate_chart(data)
    got_chart = [line.text.strip() for line in lines if line.kind == "mermaid"]
    if chart and got_chart != [line.strip() for line in chart]:
        report.error(f"«{RATES_SECTION}» must contain the rates chart from the facts sheet verbatim")
    if not chart and got_chart:
        report.error(f"«{RATES_SECTION}»: no rates chart this month")


def check_rates_table(
    tables: list[list[tuple[int, list[str]]]], expected: tuple[list[str], list[list[str]]] | None, report: Report
) -> None:
    if expected is None:
        if tables:
            report.error(f"«{RATES_SECTION}»: no comparable rates this month — no table")
        return
    header, rows = expected
    if len(tables) != 1 or not tables[0] or tables[0][0][1] != header:
        report.error(f"«{RATES_SECTION}» must contain one table with header «{' | '.join(header)}»")
        return
    body = tables[0][1:]
    got = [cells for _, cells in body]
    for cells in rows:
        if cells not in got:
            report.error(f"«{RATES_SECTION}»: row «{' | '.join(cells)}» missing or changed")
    for line_no, cells in body:
        if cells not in rows:
            report.error(f"«{RATES_SECTION}»: unexpected row «{' | '.join(cells)}»", line_no)


def check_secondary_detail(article: Article, report: Report) -> None:
    """No per-currency / per-platform breakdown of offers: totals, types, days and top tokens only."""
    for line in section_lines(article, SECONDARY_SECTION):
        if line.kind != "prose":
            continue
        if SECONDARY_DETAIL_RE.search(line.text) or SECONDARY_BREAKDOWN_ITEM_RE.match(line.text):
            report.error("offers are not broken down by currency or platform in «Вторичный рынок»", line.number)
        elif re.match(r"^\s+[-*]\s", line.text):
            report.error("no nested lists in «Вторичный рынок»", line.number)


def check_empty_blocks(article: Article, data: dict[str, Any], report: Report) -> None:
    def says_none(title: str) -> bool:
        return bool(re.search(r"не было|не запуск|нет ", "\n".join(line.text for line in section_lines(article, title))))

    if data["maturities"]["totals"]["ended_emission_count"] == 0 and not says_none("Погашения"):
        report.warn("no maturities this month: say so in «Погашения»")
    if data["new_emissions"]["totals"]["emission_count"] == 0:
        titles = ("Лидирующие отрасли", "Валюты эмиссий", RATES_SECTION, "Платформы для эмиссий", "Сроки обращения токенов")
        for title in titles:
            if not says_none(title):
                report.warn(f"no new emissions this month: say so in «{title}»")


def check_charts(article: Article, data: dict[str, Any], report: Report) -> None:
    blocks: list[list[Line]] = []
    current: list[Line] | None = None
    for line in article.lines:
        if line.kind == "fence" and line.text.strip().startswith("```mermaid"):
            current = []
            blocks.append(current)
        elif line.kind == "fence":
            current = None
        elif current is not None:
            current.append(line)
    if len(blocks) > MAX_CHARTS:
        report.warn(f"{len(blocks)} charts; keep at most {MAX_CHARTS}")
    for block in blocks:
        if not block:
            continue
        first = block[0].text.strip()
        if not first.startswith(("xychart-beta", "pie")):
            report.warn("use xychart-beta or pie charts (see references/charts.md)", block[0].number)
        if "horizontal" in first:
            report.warn("horizontal xychart is too tall on desktop; use vertical bars", block[0].number)
        if first.startswith("pie") and "showData" in first:
            report.warn("pie showData prints raw unformatted numbers; drop it", block[0].number)
        for line in block:
            stripped = line.text.strip()
            if stripped.startswith("x-axis") and stripped.count(",") + 1 > MAX_CHART_POINTS:
                report.warn(f"more than {MAX_CHART_POINTS} points on the x-axis", line.number)


def check_style(article: Article, data: dict[str, Any], report: Report) -> None:
    words = sum(len(re.findall(r"[\wё-]+", line.text)) for line in article.lines if line.kind == "prose")
    if not PROSE_WORDS_MIN <= words <= PROSE_WORDS_MAX:
        report.warn(f"prose has {words} words; aim for {PROSE_WORDS_MIN}–{PROSE_WORDS_MAX}")
    previous = None
    for line in article.lines:
        if line.kind != "prose" or not line.text.strip() or line.text.lstrip().startswith("-"):
            previous = None
            continue
        first = re.findall(r"[\wё]+", line.text.lower())[:1]
        if first and first == previous:
            report.warn(f"two paragraphs in a row start with «{first[0]}»", line.number)
        previous = first
    for line in article.lines:
        if line.kind != "prose":
            continue
        for match in PLURAL_RE.finditer(line.text):
            before, integer, fraction, word = match.groups()
            if before and before.lower() in PREPOSITIONS:
                continue
            noun = next(key for key, forms in NOUNS.items() if word in forms)
            value = dec(integer.replace(" ", "") + ("." + fraction[1:] if fraction else ""))
            expected = plural_form(value, noun)
            few = NOUNS[noun][1]
            n = None if fraction else int(value)
            # «1 эмиссии» / «21 эмитента» are oblique singular cases, not agreement errors.
            oblique_singular = n is not None and n % 10 == 1 and n % 100 != 11 and word == few
            if word != expected and not oblique_singular:
                report.warn(f"«{match.group(0).strip()}»: expected «{expected}»", line.number)


# --- driver ------------------------------------------------------------------


def check_file(path: Path, data: dict[str, Any], location: bool = True) -> Report:
    report = Report()
    article = parse_article(path.read_text(encoding="utf-8"), report)
    if location:
        check_location(path, ds.report_month(data), report)
    check_meta(article.meta, data, report)
    check_structure(article, data, report)
    check_tables(article, data, report)
    check_rates(article, data, report)
    check_secondary_detail(article, report)
    check_numbers(article, data, report)
    check_wording(article, data, report)
    check_comparison_wording(article, data, report)
    check_coverage(article, data, report)
    check_warnings_mentioned(article, data, report)
    check_empty_blocks(article, data, report)
    check_charts(article, data, report)
    check_style(article, data, report)
    return report


def month_from_path(path: Path) -> str | None:
    match = re.search(r"statistika-rynka-tokenov-za-(\d{2})(\d{4})$", path.parent.name)
    return f"{match.group(2)}-{match.group(1)}" if match else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("article", type=Path)
    parser.add_argument("--dataset", type=Path, required=True, help="path to the monthly market dataset JSON file")
    parser.add_argument("--month", help="expected report month YYYY-MM (default: month from the article folder name)")
    parser.add_argument("--no-location", action="store_true", help="skip the content/ path check (reference examples)")
    args = parser.parse_args(argv)
    if not args.article.is_file():
        print(f"ERROR: article not found: {args.article}", file=sys.stderr)
        return ds.EXIT_INPUT
    try:
        ds.check_month_arg(args.month)
        data = ds.load(args.dataset)
        ds.gate(data, args.month or month_from_path(args.article))
    except ds.GateError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return exc.code
    report = check_file(args.article, data, location=not args.no_location)
    for message in report.errors + report.warnings:
        print(message)
    print(f"{len(report.errors)} error(s), {len(report.warnings)} warning(s)")
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
