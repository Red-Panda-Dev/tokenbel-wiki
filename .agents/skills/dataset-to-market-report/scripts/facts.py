#!/usr/bin/env python3
"""Gate a market dataset and print a compact facts sheet for the article writer.

Usage:
    python3 facts.py DATASET_JSON [--month YYYY-MM] [--allow-existing]

DATASET_JSON is the monthly market dataset file supplied by the user; --month,
when given, must match meta.report_month.

The sheet replaces reading the 90 KB JSON: every value is pre-formatted the way
the article must spell it, ties and leaders are marked, plural forms agree.
It does not write the article. Exit codes: 0 ok, 2 refuse (input/schema/month/
target exists), 3 dataset validation failed.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import report_data as ds
from ru_format import (
    about_month,
    dec,
    fmt_approx,
    fmt_date,
    fmt_day_month,
    fmt_int,
    fmt_money,
    fmt_number,
    fmt_pct,
    fmt_signed_pct,
    month_names,
    plural,
    round_half_up,
)

MINSK = timezone(timedelta(hours=3))


# --- shared with check_report.py -----------------------------------------


def approx_or_zero(value: Any) -> str:
    if value is None:
        return "—"
    return "0 BYN" if dec(value) == 0 else fmt_approx(value)


def pct_or_dash(value: Any) -> str:
    return "—" if value is None else fmt_pct(value)


def month_in_numbers(data: dict[str, Any]) -> list[tuple[str, str]]:
    """Exact rows of the «Месяц в цифрах» table, in order."""
    k = data["kpis"]
    rows = [
        ("Новых токенов", fmt_int(k["new_emission_count"])),
        ("Эмитентов", fmt_int(k["new_issuer_count"])),
        ("Объём выпусков", approx_or_zero(k["new_issue_volume_byn"])),
        ("Продано до конца месяца", approx_or_zero(k["new_sold_volume_byn"])),
        ("Доля проданного объёма", pct_or_dash(k["new_sold_share_of_issue_percent"])),
        ("Продажи на первичном рынке", approx_or_zero(k["primary_sold_volume_byn"])),
        ("Непогашенных выпусков", fmt_int(k["active_emission_count"])),
        ("Эмитентов с непогашенными выпусками", fmt_int(k["active_issuer_count"])),
        ("Погашено выпусков", fmt_int(k["ended_emission_count"])),
    ]
    if k.get("secondary_offer_count") is None:
        rows.append(("Заявок вторичного рынка", "нет данных"))
        return rows
    stats = data["secondary_market"]["daily_stats"]
    peak_dates = ", ".join(fmt_date(d) for d in stats["max_offer_dates"])
    rows += [
        ("Заявок вторичного рынка", fmt_int(k["secondary_offer_count"])),
        ("Заявок на продажу", fmt_int(k["secondary_sell_count"])),
        ("Заявок на покупку", fmt_int(k["secondary_buy_count"])),
        ("Среднее заявок за календарный день", fmt_number(k["secondary_avg_offers_per_covered_day"], 2)),
        ("Максимум заявок за день", f"{fmt_int(k['secondary_max_offers_per_day'])}, {peak_dates}"),
    ]
    return rows


COMPARISON_ROWS = (
    ("Новых токенов", "new_emission_count"),
    ("Эмитентов новых токенов", "new_issuer_count"),
    ("Объём выпусков", "new_issue_volume_byn"),
    ("Доля проданного объёма", "new_sold_share_of_issue_percent"),
    ("Продажи на первичном рынке", "primary_sold_volume_byn"),
    ("Непогашенных выпусков", "active_emission_count"),
    ("Размещено по непогашенным выпускам", "active_placed_volume_byn"),
    ("Погашено выпусков", "ended_emission_count"),
    ("Заявок вторичного рынка", "secondary_offer_count"),
)


def kpi_cell(key: str, value: Any) -> str:
    """One KPI value as the comparison table spells it."""
    if value is None:
        return "нет данных"
    if key.endswith("_percent"):
        return fmt_pct(value)
    if key.endswith("_byn"):
        return approx_or_zero(value).removesuffix(" BYN")
    return fmt_int(value)


def delta_cell(key: str, delta: dict[str, Any]) -> str:
    """Comparison value with its change: '7 (+71,43%)', '63,64% (−33,71 п.п.)'."""
    previous = kpi_cell(key, delta.get("comparison"))
    if delta.get("comparison") is None or delta.get("current") is None:
        return previous
    if key.endswith("_percent"):
        change = round_half_up(delta["abs_change"], 2)
        sign = "+" if change > 0 else "−" if change < 0 else ""
        return f"{previous} ({sign}{fmt_number(abs(change), 2)} п.п.)"
    if delta.get("pct_change") is None:
        return previous
    return f"{previous} ({fmt_signed_pct(delta['pct_change'])})"


ComparisonTable = tuple[str, list[str], list[list[str]]]


def comparison_tables(data: dict[str, Any]) -> list[ComparisonTable]:
    """«Сравнение с прошлыми периодами»: one (caption, header, rows) per available period.

    Three columns per table keep it inside a 320 px screen; a single table with
    both periods overflows it.
    """

    def label(month: str) -> str:
        return f"{month_names(int(month[5:]))['nominative'].capitalize()} {month[:4]}"

    tables = []
    for comparison in ds.available_comparisons(data).values():
        month = comparison["report_month"]
        caption = f"С {month_names(int(month[5:]))['instrumental']} {month[:4]} года:"
        header = ["Показатель", label(ds.report_month(data)), label(month)]
        rows = [
            [row_label, kpi_cell(kpi, data["kpis"][kpi]), delta_cell(kpi, comparison["deltas"][kpi])]
            for row_label, kpi in COMPARISON_ROWS
        ]
        tables.append((caption, header, rows))
    return tables


def period_label(month: str) -> str:
    """'2026-11' -> 'Ноябрь 2026' (table headers, chart legend)."""
    return f"{month_names(int(month[5:]))['nominative'].capitalize()} {month[:4]}"


def rate_periods(data: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """(month, kpis_by_currency) for the report month and each available comparison, newest first."""
    periods = [(ds.report_month(data), data.get("kpis_by_currency") or {})]
    periods += [(c["report_month"], c.get("kpis_by_currency") or {}) for c in ds.available_comparisons(data).values()]
    return periods


def avg_rate(kpis_by_currency: dict[str, Any], currency: str) -> Any:
    return (kpis_by_currency.get(currency) or {}).get("new_avg_percent_rate")


def rate_currencies(data: dict[str, Any]) -> list[str]:
    """Report-month currencies first (dataset order), then currencies seen only in comparisons."""
    order = [row["currency"] for row in data["new_emissions"]["by_currency"] if row.get("avg_percent_rate") is not None]
    for _, kpis in rate_periods(data)[1:]:
        order += [cur for cur in kpis if cur not in order and avg_rate(kpis, cur) is not None]
    return order


def rate_table(data: dict[str, Any]) -> tuple[list[str], list[list[str]]] | None:
    """«Ставки новых выпусков»: average coupon rate per currency, report month vs comparisons.

    None without new-emission rates this month or without an available comparison.
    """
    periods = rate_periods(data)
    current = [cur for cur in rate_currencies(data) if avg_rate(periods[0][1], cur) is not None]
    if not current or len(periods) < 2:
        return None
    header = ["Валюта"] + [period_label(month) for month, _ in periods]
    rows = [[cur] + [pct_or_dash(avg_rate(kpis, cur)) for _, kpis in periods] for cur in rate_currencies(data)]
    return header, rows


def rate_chart(data: dict[str, Any]) -> list[str] | None:
    """Mermaid grouped bars: x = currencies with a rate in every period, one series per period (oldest first).

    Pele cannot draw a missing value, so a currency absent from any period stays in
    the table only.
    """
    if rate_table(data) is None:
        return None
    periods = list(reversed(rate_periods(data)))
    currencies = [cur for cur in rate_currencies(data) if all(avg_rate(k, cur) is not None for _, k in periods)]
    if not currencies:
        return None
    values = [dec(avg_rate(k, cur)) for _, k in periods for cur in currencies]
    top = (int(max(values)) // 5 + 1) * 5
    lines = [
        "xychart-beta",
        '  title "Средняя ставка новых выпусков, % годовых"',
        f"  x-axis [{', '.join(currencies)}]",
        f'  y-axis "% годовых" 0 --> {top}',
    ]
    for month, kpis in periods:
        series = ", ".join(f"{dec(avg_rate(kpis, cur)):.2f}" for cur in currencies)
        lines.append(f'  bar "{period_label(month)}" [{series}]')
    return lines


def suggested_dates(data: dict[str, Any], today: datetime | None = None) -> tuple[str, str]:
    """Front matter: date = first day after the month, lastmod = today (not earlier)."""
    date = data["meta"]["period"]["end_exclusive"]
    now = (today or datetime.now(MINSK)).date().isoformat()
    return date, max(date, now)


# --- helpers ---------------------------------------------------------------


def ranked(rows: list[dict[str, Any]], keys: tuple[str, ...]) -> list[tuple[str, dict[str, Any]]]:
    """Competition ranking ('1', '2', '3=', '3=') over the given count keys."""
    out: list[tuple[str, dict[str, Any]]] = []
    previous_key = None
    rank = 0
    for position, row in enumerate(rows, start=1):
        sort_key = tuple(row.get(key) for key in keys)
        if sort_key != previous_key:
            rank = position
        previous_key = sort_key
        out.append((str(rank), row))
    counts: dict[str, int] = {}
    for label, _ in out:
        counts[label] = counts.get(label, 0) + 1
    return [(label + ("=" if counts[label] > 1 else ""), row) for label, row in out]


def leaders(rows: list[dict[str, Any]], key: str, label_key: str) -> str:
    if not rows:
        return "—"
    best = max(row[key] for row in rows)
    names = [str(row[label_key]) for row in rows if row[key] == best]
    tie = " (ничья)" if len(names) > 1 else ""
    return ", ".join(names) + tie


def value_text(key: str, value: Any) -> str:
    if value is None:
        return "—"
    if key.endswith("_percent") or "percent_rate" in key:
        return fmt_pct(value)
    if key.endswith(("_byn", "_native")):
        return fmt_money(value)
    if isinstance(value, float) and value != int(value):
        return fmt_number(value, 2)
    return fmt_int(value)


def change_text(key: str, change: Any) -> str:
    """Absolute difference; a change of a percentage is in percentage points."""
    if change is None:
        return "—"
    if key.endswith("_percent"):
        return f"{fmt_number(abs(change), 2)} п.п."
    return value_text(key, abs(change))


def sign_word(delta: dict[str, Any]) -> str:
    change = delta.get("abs_change")
    if change is None:
        return "нет сравнения"
    if change > 0:
        return "больше"
    if change < 0:
        return "меньше"
    return "без изменений"


# --- sections ------------------------------------------------------------------


def head(data: dict[str, Any], target_exists: bool, out: list[str]) -> None:
    meta = data["meta"]
    period = meta["period"]
    month = meta["report_month"]
    names = month_names(int(month[5:]))
    date, lastmod = suggested_dates(data)
    out += [
        f"# Факты для статьи: {names['nominative']} {period['year']} ({month})",
        "",
        f"- Датасет: validation={data['validation']['status']}, schema v{meta['schema_version']}, "
        f"generated_at={meta['generated_at']}",
        f"- Файл статьи: {ds.article_path(month).relative_to(ds.REPO_ROOT)}"
        + (" — УЖЕ СУЩЕСТВУЕТ" if target_exists else " (новый)"),
        f'- title: "{ds.article_title(month)}"',
        f'- date: "{date}"; lastmod: "{lastmod}"',
        f"- Заголовок раздела 1: ## Кратко {about_month(int(month[5:]))} {period['year']}",
        f"- Формы месяца: {names['nominative']} / {names['genitive']} / {names['prepositional']} / "
        f"{names['instrumental']}; дней в месяце: {period['calendar_days']}",
        f"- description: 120–155 символов, содержит «{names['nominative']} {period['year']}»",
        "",
    ]
    warnings = ds.checks(data, "warning")
    out.append("## Предупреждения датасета (каждое упомянуть в тексте)")
    out += [f"- {c['check']}: {c['message']}" for c in warnings] or ["- нет"]
    out.append("")
    out.append("## Info-проверки (для раздела «Методика»)")
    for check in ds.checks(data, "info"):
        details = check.get("details") or {}
        extra = f", {fmt_money(details['tail_volume_byn'])} BYN" if "tail_volume_byn" in details else ""
        out.append(f"- {check['check']}: {check.get('actual')}{extra} — {check['message']}")
    fx = ", ".join(
        f"{r['currency']} {fmt_number(r['rate_to_byn'], 4)} ({fmt_date(r['rate_date'])})"
        for r in meta["fx"]["rates"]
        if r["rate_date"]
    )
    out += [f"- Курсы на конец месяца (BYN за единицу): {fx}", ""]


def new_emissions(data: dict[str, Any], out: list[str]) -> None:
    block = data["new_emissions"]
    t = block["totals"]
    out.append("## Новые выпуски (new_emissions)")
    if t["emission_count"] == 0:
        out += ["- Новых выпусков в месяце не было.", ""]
        return
    out += [
        f"- {plural(t['emission_count'], 'токен')} / {plural(t['emission_count'], 'эмиссия')}, "
        f"{plural(t['issuer_count'], 'эмитент')}, {plural(t['platform_count'], 'платформа')}, "
        f"{plural(t['currency_count'], 'валюта')}, {plural(t['industry_count'], 'отрасль')}",
        f"- Объём выпусков: {fmt_money(t['issue_volume_byn'])} BYN ({fmt_approx(t['issue_volume_byn'])}), "
        "курс на дату начала продаж",
        f"- Продано за месяц: {fmt_money(t['sold_volume_byn'])} BYN ({fmt_approx(t['sold_volume_byn'])}), "
        f"доля выпуска {pct_or_dash(t['sold_share_of_issue_percent'])} (бери только это поле)",
        f"- Средний выпуск: {fmt_money(t['avg_issue_volume_byn'])} BYN; эмиссий на эмитента: "
        f"{fmt_number(t['emissions_per_issuer'], 2)}; повторных эмитентов: {t['repeat_issuer_count']}; "
        f"максимум у одного эмитента: {t['max_emissions_by_one_issuer']}",
        "",
        "### Отрасли (ранг: эмитенты → эмиссии; «=» — ничья)",
    ]
    for rank, row in ranked(block["by_industry"], ("issuer_count", "emission_count")):
        missing = " [сведения отсутствуют]" if row["industry_missing"] else ""
        out.append(
            f"{rank}. {row['industry']}{missing} — {plural(row['issuer_count'], 'эмитент')}, "
            f"{plural(row['emission_count'], 'эмиссия')}; {fmt_money(row['issue_volume_byn'])} BYN "
            f"({fmt_pct(row['issue_share_percent'])} объёма); продано {fmt_money(row['sold_volume_byn'])} BYN "
            f"({pct_or_dash(row['sold_share_of_issue_percent'])} выпуска)"
        )
    rows = block["by_industry"]
    out += [
        f"- Лидер по эмитентам: {leaders(rows, 'issuer_count', 'industry')}; по эмиссиям: "
        f"{leaders(rows, 'emission_count', 'industry')}; по объёму: {leaders(rows, 'issue_volume_byn', 'industry')}",
        "",
        "### Валюты (ранг: эмиссии; ставки только внутри валюты)",
    ]
    for rank, row in ranked(block["by_currency"], ("emission_count",)):
        out.append(
            f"{rank}. {row['currency_label']} ({row['currency']}) — {plural(row['emission_count'], 'эмиссия')}, "
            f"{plural(row['issuer_count'], 'эмитент')}; {fmt_money(row['issue_volume_native'])} {row['currency']} = "
            f"{fmt_money(row['issue_volume_byn'])} BYN ({fmt_pct(row['issue_share_percent'])} объёма); "
            f"средний выпуск {fmt_money(row['avg_issue_volume_native'])} {row['currency']}; "
            f"продано {fmt_money(row['sold_volume_native'])} {row['currency']} = {fmt_money(row['sold_volume_byn'])} BYN "
            f"({pct_or_dash(row['sold_share_of_issue_percent'])} выпуска)"
        )
        out.append(
            f"   ставка: средняя {pct_or_dash(row['avg_percent_rate'])}, мин {pct_or_dash(row['min_percent_rate'])}, "
            f"макс {pct_or_dash(row['max_percent_rate'])}, взвешенная по объёму "
            f"{pct_or_dash(row['issue_weighted_avg_percent_rate'])} годовых"
        )
    rows = block["by_currency"]
    out += [
        f"- Лидер по эмиссиям: {leaders(rows, 'emission_count', 'currency')}; по объёму: "
        f"{leaders(rows, 'issue_volume_byn', 'currency')}",
        "",
        "### Платформы (ранг: эмиссии)",
    ]
    for rank, row in ranked(block["by_platform"], ("emission_count",)):
        out.append(
            f"{rank}. {row['platform_label']} — {plural(row['emission_count'], 'эмиссия')} "
            f"({fmt_pct(row['emission_share_percent'])}), {plural(row['issuer_count'], 'эмитент')}; "
            f"{fmt_money(row['issue_volume_byn'])} BYN ({fmt_approx(row['issue_volume_byn'])}, "
            f"{fmt_pct(row['issue_share_percent'])} объёма); продано {fmt_money(row['sold_volume_byn'])} BYN "
            f"({fmt_approx(row['sold_volume_byn'])}), {pct_or_dash(row['sold_share_of_issue_percent'])} объёма платформы"
        )
    rows = block["by_platform"]
    out += [
        f"- Лидер по эмиссиям: {leaders(rows, 'emission_count', 'platform_label')}; по объёму: "
        f"{leaders(rows, 'issue_volume_byn', 'platform_label')}",
        "",
        "### Сроки обращения (только ненулевые корзины)",
    ]
    overall = [f"{b['label']} — {b['emission_count']}" for b in block["circulation_terms"]["overall"] if b["emission_count"]]
    out.append(f"- Всего: {'; '.join(overall)}")
    for platform in block["circulation_terms"]["by_platform"]:
        buckets = "; ".join(f"{b['label']} — {b['emission_count']}" for b in platform["buckets"])
        out.append(f"- {platform['platform_label']} ({platform['emission_count']}): {buckets}")
    out += ["", "### Выпуски месяца (tokens; status_now — на дату подготовки датасета, в статью не писать)"]
    for tok in block["tokens"]:
        observed = "" if tok["sales_observed"] else " [продажи не наблюдались]"
        out.append(
            f"- {fmt_date(tok['selling_start_date'])} {tok['emission_name']} — {tok['company_name']} ({tok['industry']}), "
            f"{tok['platform']}, {fmt_money(tok['issue_volume_native'])} {tok['currency']} "
            f"({fmt_money(tok['issue_volume_byn'])} BYN), ставка {pct_or_dash(tok['percent_rate'])}, "
            f"срок {tok['circulation_months']} мес. ({data['meta']['labels']['term_buckets'][tok['term_bucket']]}), "
            f"продано {pct_or_dash(tok['sold_share_of_issue_percent'])}{observed}"
        )
    out.append("")


def rates(data: dict[str, Any], out: list[str]) -> None:
    """Coupon rates of new emissions: this month per currency and vs comparison months."""
    out.append("## Ставки новых выпусков (только внутри валюты; изменения — в п.п.)")
    rows = [row for row in data["new_emissions"]["by_currency"] if row.get("avg_percent_rate") is not None]
    if not rows:
        out += ["- Новых выпусков со ставкой в месяце не было — так и написать.", ""]
        return
    for row in rows:
        cur = row["currency"]
        out.append(
            f"- {cur} ({row['currency_label']}): {plural(row['emission_count'], 'выпуск')}; средняя "
            f"{fmt_pct(row['avg_percent_rate'])}, от {pct_or_dash(row['min_percent_rate'])} "
            f"до {pct_or_dash(row['max_percent_rate'])}, "
            f"взвешенная по объёму {pct_or_dash(row['issue_weighted_avg_percent_rate'])} годовых"
        )
        for comparison in ds.available_comparisons(data).values():
            month = comparison["report_month"]
            names = month_names(int(month[5:]))
            then = (comparison.get("kpis_by_currency") or {}).get(cur) or {}
            delta = (comparison.get("deltas_by_currency") or {}).get(cur, {}).get("new_avg_percent_rate") or {}
            when = f"в {names['prepositional']} {month[:4]} года"
            if then.get("new_avg_percent_rate") is None:
                out.append(f"  - {when}: новых выпусков в {cur} не было — не сравнивать")
                continue
            change = round_half_up(delta.get("abs_change") or 0, 2)
            word = "выше" if change > 0 else "ниже" if change < 0 else "та же"
            diff = f"на {fmt_number(abs(change), 2)} п.п. {word}" if change else "без изменений"
            out.append(
                f"  - {when}: {fmt_pct(then['new_avg_percent_rate'])} ({plural(then['new_emission_count'], 'выпуск')}); "
                f"сейчас {diff}"
            )
    others = [cur for cur in rate_currencies(data) if cur not in {row["currency"] for row in rows}]
    if others:
        out.append(f"- Валюты только в прошлых периодах (в таблице с «—»): {', '.join(others)}")
    table_ = rate_table(data)
    if table_ is None:
        out += ["- Сравнения недоступны — таблицу и график ставок не писать.", ""]
        return
    header, table_rows = table_
    out += ["", "Таблица ставок дословно («—» — новых выпусков в валюте не было):", ""]
    out += ["| " + " | ".join(header) + " |", "| --- " + "| ---: " * (len(header) - 1) + "|"]
    out += ["| " + " | ".join(cells) + " |" for cells in table_rows]
    chart = rate_chart(data)
    if chart:
        out += [
            "",
            "График ставок дословно (столбцы по валютам, серии — периоды; легенда из названий):",
            "",
            "```mermaid",
            *chart,
            "```",
        ]
    out.append("")


def primary(data: dict[str, Any], out: list[str]) -> None:
    block = data["primary_market"]
    t = block["totals"]
    launch = block["by_launch"]
    new, earlier = launch["new_in_month"], launch["launched_earlier"]
    out += [
        "## Первичный рынок (primary_market: продажи всех выпусков за месяц)",
        f"- Продано: {fmt_money(t['sold_volume_byn'])} BYN ({fmt_approx(t['sold_volume_byn'])}); "
        f"{plural(t['emissions_with_sales'], 'выпуск')} с продажами, {plural(t['issuers_with_sales'], 'эмитент')}; "
        f"неотслеживаемых: {t['untracked_emission_count']}",
        f"- Новые выпуски месяца: {plural(new['emissions_with_sales'], 'выпуск')}, "
        f"{fmt_money(new['sold_volume_byn'])} BYN ({fmt_pct(new['share_percent'])}); "
        f"выпущенные ранее: {plural(earlier['emissions_with_sales'], 'выпуск')}, "
        f"{fmt_money(earlier['sold_volume_byn'])} BYN ({fmt_pct(earlier['share_percent'])})",
        "- По платформам:",
    ]
    for row in block["by_platform"]:
        out.append(
            f"  - {row['platform_label']} — {fmt_money(row['sold_volume_byn'])} BYN ({fmt_approx(row['sold_volume_byn'])}), "
            f"{fmt_pct(row['share_percent'])}; {plural(row['emissions_with_sales'], 'выпуск')}, "
            f"{plural(row['issuers_with_sales'], 'эмитент')}"
        )
    out.append("- По валютам:")
    for row in block["by_currency"]:
        out.append(
            f"  - {row['currency']} — {fmt_money(row['sold_volume_native'])} {row['currency']} = "
            f"{fmt_money(row['sold_volume_byn'])} BYN, {fmt_pct(row['share_percent'])}; "
            f"{plural(row['emissions_with_sales'], 'выпуск')}"
        )
    out.append("- Топ выпусков по продажам (new = выпущен в этом месяце):")
    for i, row in enumerate(block["top_emissions"], start=1):
        mark = " [new]" if row["launched_in_month"] else ""
        out.append(
            f"  {i}. {row['emission_name']} — {row['company_name']}, {row['platform']}, "
            f"{fmt_money(row['sold_volume_native'])} {row['currency']} = {fmt_money(row['sold_volume_byn'])} BYN{mark}"
        )
    if block["untracked_emissions"]:
        out.append("- Неотслеживаемые выпуски (продажи неизвестны, исключены):")
        out += [f"  - {row['emission_name']} ({row['platform']})" for row in block["untracked_emissions"]]
    out.append("")


def snapshot(data: dict[str, Any], out: list[str]) -> None:
    block = data["market_snapshot"]
    launched = block["launched_to_date"]
    circ = block["in_circulation"]
    derived = ds.derived_values(data)
    as_of = fmt_date(block["as_of"])
    out += [
        f"## Рынок на конец месяца (market_snapshot, as_of {as_of})",
        f"- Смысл in_circulation: продажи начались до {as_of} и дата погашения (плановая или "
        f"досрочная) — не раньше {as_of}. Это НЕПОГАШЕННЫЕ выпуски по датам, а не «в обращении» "
        "и не «активные»: состояние продаж не учитывается (есть распроданные, с завершённой и "
        "приостановленной продажей), is_active — технический фильтр. См. dataset-map.md «Состояния выпусков».",
        f"- Непогашенные: {plural(circ['emission_count'], 'выпуск')}, {plural(circ['issuer_count'], 'эмитент')}; "
        f"объём выпусков {fmt_money(circ['issue_volume_byn'])} BYN ({fmt_approx(circ['issue_volume_byn'])}); "
        f"размещено {fmt_money(circ['placed_volume_byn'])} BYN ({fmt_approx(circ['placed_volume_byn'])}), "
        f"{fmt_pct(derived['market_snapshot.in_circulation.placed_share_of_issue_percent'])} объёма (производная)"
        if circ["issue_volume_byn"]
        else f"- Непогашенные: {plural(circ['emission_count'], 'выпуск')}",
        f"- Всего запущено к концу месяца: {plural(launched['emission_count'], 'токен')}, "
        f"{plural(launched['issuer_count'], 'эмитент')}; выпуск {fmt_money(launched['issue_volume_byn'])} BYN "
        f"({fmt_approx(launched['issue_volume_byn'])}); размещено {fmt_money(launched['placed_volume_byn'])} BYN "
        f"({fmt_approx(launched['placed_volume_byn'])}), {pct_or_dash(launched['placed_share_of_issue_percent'])}",
        "- Непогашенные по платформам (доля — от их размещённого объёма):",
    ]
    for row in circ["by_platform"]:
        out.append(
            f"  - {row['platform_label']} — {plural(row['emission_count'], 'выпуск')}, {plural(row['issuer_count'], 'эмитент')}; "
            f"выпуск {fmt_approx(row['issue_volume_byn'])}, размещено {fmt_approx(row['placed_volume_byn'])} "
            f"({fmt_pct(row['placed_share_percent'])})"
        )
    out.append("- Непогашенные по валютам:")
    for row in circ["by_currency"]:
        out.append(
            f"  - {row['currency']} — {plural(row['emission_count'], 'выпуск')}; размещено "
            f"{fmt_approx(row['placed_volume_native'], row['currency'])} = {fmt_approx(row['placed_volume_byn'])} "
            f"({fmt_pct(row['placed_share_percent'])})"
        )
    out.append("")


def maturities(data: dict[str, Any], out: list[str]) -> None:
    block = data["maturities"]
    t = block["totals"]
    labels = data["meta"]["labels"]["end_kinds"]
    out.append("## Погашения (maturities)")
    if t["ended_emission_count"] == 0:
        out += ["- Погашений в месяце не было.", ""]
        return
    derived = ds.derived_values(data)
    out.append(
        f"- {plural(t['ended_emission_count'], 'выпуск')}, эмитентов: {t['issuer_count']}; плановых "
        f"{t['planned_count']}, досрочных {t['early_redemption_count']}; выпуск {fmt_money(t['issue_volume_byn'])} BYN, "
        f"размещено {fmt_money(t['placed_volume_byn'])} BYN "
        f"({fmt_pct(derived['maturities.placed_share_of_issue_percent'])}, производная)"
    )
    for row in block["emissions"]:
        planned = f", плановая дата {fmt_date(row['emission_stop_date'])}" if row["end_kind"] == "early_redemption" else ""
        out.append(
            f"  - {fmt_date(row['end_date'])} {row['emission_name']} — {row['company_name']}, {row['platform']}, "
            f"{row['currency']}: {labels[row['end_kind']]}{planned}; размещено {fmt_money(row['placed_volume_byn'])} BYN"
        )
    out.append("")


def secondary(data: dict[str, Any], out: list[str]) -> None:
    block = data["secondary_market"]
    coverage = block["coverage"]
    meta_cov = data["meta"]["coverage"]
    out.append("## Вторичный рынок (secondary_market: заявки, не сделки)")
    first_seen = fmt_date(meta_cov["secondary_first_at"]) if meta_cov.get("secondary_first_at") else "—"
    if coverage["status"] == "none":
        out += [
            f"- Покрытие: none — данных нет; заявки собираются с {first_seen}. Писать «данных нет», НЕ «не зафиксированы».",
            "",
        ]
        return
    t = block["totals"]
    s = block["daily_stats"]
    derived = ds.derived_values(data)
    partial = ""
    if coverage["status"] == "partial":
        partial = f" — данные с {fmt_date(coverage['observed_from'])}, {plural(coverage['covered_days'], 'день')}"
    peaks = ", ".join(f"{fmt_day_month(d)} ({fmt_date(d)})" for d in s["max_offer_dates"])
    out += [
        f"- Покрытие: {coverage['status']}{partial}",
        f"- Всего {plural(t['offer_count'], 'заявка')}: продажа {fmt_int(t['sell_count'])}, покупка "
        f"{fmt_int(t['buy_count'])}, прочие {t['other_count']}; токенов с заявками: {fmt_int(t['tokens_with_offers'])}, "
        f"эмитентов: {t['issuers_with_offers']}, платформ: {t['platforms_with_offers']}",
        f"- На новые выпуски месяца: {fmt_int(t['offers_on_new_emissions'])} "
        f"({fmt_pct(derived['secondary.offers_on_new_share_percent'])}); на выпущенные ранее: "
        f"{fmt_int(t['offers_on_earlier_emissions'])} ({fmt_pct(derived['secondary.offers_on_earlier_share_percent'])})",
        f"- Заявленный объём (цена × количество): {fmt_money(t['proposed_volume_byn'])} BYN "
        f"({fmt_approx(t['proposed_volume_byn'])})",
        f"- В среднем ЗА КАЛЕНДАРНЫЙ ДЕНЬ: {fmt_number(s['avg_offers_per_covered_day'], 2)} "
        f"(«{plural(s['avg_offers_per_covered_day'], 'заявка', 2)} за календарный день»)",
        f"- За день с заявками: {fmt_number(s['avg_offers_per_active_day'], 2)} — только с подписью «за день с заявками»; "
        f"дней с заявками {s['active_days']} из {s['covered_days']}, без заявок "
        f"{derived['secondary.days_without_offers']}; медиана {fmt_number(s['median_offers_per_covered_day'], 2)}",
        f"- Максимум: {plural(s['max_offers_per_day'], 'заявка')} — {peaks}",
        "- По типу:",
    ]
    for row in block["by_operation"]:
        out.append(
            f"  - {row['label']} — {plural(row['offer_count'], 'заявка')}, {fmt_pct(row['share_percent'])}; "
            f"заявлено {fmt_money(row['proposed_volume_byn'])} BYN"
        )
    platforms = ", ".join(row["platform_label"] for row in block["by_platform"])
    out.append(
        f"- Платформы с заявками: {platforms} — только названия в общей фразе. Разбивку заявок по валютам "
        "и платформам (secondary_market.by_currency / by_platform) в статью не писать."
    )
    out.append("- Топ токенов по числу заявок:")
    for i, row in enumerate(block["top_tokens"], start=1):
        new = " [new]" if row["launched_in_month"] else ""
        out.append(
            f"  {i}. {row['emission_name']} — {row['company_name']}, {row['platform']}, {row['currency']}: "
            f"{plural(row['offer_count'], 'заявка')} (продажа {row['sell_count']}, покупка {row['buy_count']}){new}"
        )
    out.append("")


COMPARISON_KPIS = (
    "new_emission_count",
    "new_issuer_count",
    "new_issue_volume_byn",
    "new_sold_share_of_issue_percent",
    "new_avg_issue_volume_byn",
    "primary_sold_volume_byn",
    "active_emission_count",
    "active_issuer_count",
    "active_placed_volume_byn",
    "cumulative_emission_count",
    "ended_emission_count",
    "early_redemption_count",
    "secondary_offer_count",
    "secondary_avg_offers_per_covered_day",
    "secondary_max_offers_per_day",
    "secondary_proposed_volume_byn",
)


def comparisons(data: dict[str, Any], out: list[str]) -> None:
    derived = ds.derived_values(data)
    out.append("## Сравнения (только available; формулировки роста/снижения — только по ним)")
    for key, title in (("previous_month", "M-1"), ("previous_year_month", "M-12")):
        comparison = data["comparisons"][key]
        month = comparison["report_month"]
        names = month_names(int(month[5:]))
        if not comparison.get("available"):
            out.append(f"### {title} {month}: НЕДОСТУПНО — {comparison.get('reason', '')}. Не сравнивать.")
            continue
        out.append(
            f"### {title} {month} ({names['nominative']} {month[:4]}, «по сравнению с {names['instrumental']}»), "
            f"validation={comparison['validation_status']}"
        )
        out.append("| kpi | сейчас | тогда | разница | изменение | во сколько раз | слово |")
        for kpi in COMPARISON_KPIS:
            delta = comparison["deltas"].get(kpi)
            if not delta:
                continue
            ratio = derived.get(f"{key}.{kpi}.ratio")
            out.append(
                f"| {kpi} | {value_text(kpi, delta['current'])} | {value_text(kpi, delta['comparison'])} | "
                f"{change_text(kpi, delta['abs_change'])} | "
                f"{fmt_signed_pct(delta['pct_change'])} | "
                f"{fmt_number(ratio, 2) if ratio is not None else '—'} | {sign_word(delta)} |"
            )
        for cur, deltas in comparison["deltas_by_currency"].items():
            parts = []
            for kpi in ("new_emission_count", "new_issue_volume_native", "new_avg_percent_rate"):
                d = deltas.get(kpi) or {}
                parts.append(
                    f"{kpi}: {value_text(kpi, d.get('current'))} vs {value_text(kpi, d.get('comparison'))} "
                    f"({fmt_signed_pct(d.get('pct_change'))})"
                )
            out.append(f"- {cur}: " + "; ".join(parts))
        for note in comparison.get("notes", []):
            out.append(f"- note: {note}")
        if comparison["kpis"].get("secondary_offer_count") is None:
            out.append("- Вторичный рынок в этом периоде без данных — сравнение заявок НЕ писать.")
    out.append("")


def chart_series(data: dict[str, Any], out: list[str]) -> None:
    out.append("## Ряды для Mermaid (числа с точкой; млн BYN — округление до 0,01)")
    secondary_block = data["secondary_market"]
    if secondary_block.get("daily"):
        days = [str(int(row["date"][8:])) for row in secondary_block["daily"]]
        counts = [str(row["offer_count"]) for row in secondary_block["daily"]]
        top = max(row["offer_count"] for row in secondary_block["daily"])
        out += [
            f"- Заявки по дням: x-axis [{', '.join(days)}]",
            f"  bar [{', '.join(counts)}]  (максимум {top})",
        ]

    def millions(value: Any) -> str:
        return str(round_half_up(dec(value) / Decimal(1_000_000), 2))

    by_currency = data["new_emissions"]["by_currency"]
    if by_currency:
        pairs = ", ".join(f'"{row["currency_label"]}" : {millions(row["issue_volume_byn"])}' for row in by_currency)
        out.append(f"- Объём новых выпусков по валютам, млн BYN (pie): {pairs}")
    by_platform = data["primary_market"]["by_platform"]
    if by_platform:
        labels = ", ".join(row["platform_label"] for row in by_platform)
        values = ", ".join(millions(row["sold_volume_byn"]) for row in by_platform)
        out.append(f"- Продажи на первичном рынке по платформам, млн BYN: x-axis [{labels}] bar [{values}]")
    out.append("")


def table(data: dict[str, Any], out: list[str]) -> None:
    out += ["## «Месяц в цифрах» — строки таблицы дословно", "| Показатель | Значение |", "| --- | ---: |"]
    out += [f"| {label} | {value} |" for label, value in month_in_numbers(data)]
    out.append("")
    tables = comparison_tables(data)
    out.append("## «Сравнение с прошлыми периодами» — подписи и таблицы дословно")
    if not tables:
        out += ["- Сравнения недоступны — раздел не писать.", ""]
        return
    for caption, header, rows in tables:
        out += [caption, "", "| " + " | ".join(header) + " |", "| --- | ---: | ---: |"]
        out += ["| " + " | ".join(cells) + " |" for cells in rows]
        out.append("")


def build_sheet(data: dict[str, Any], target_exists: bool = False) -> str:
    out: list[str] = []
    head(data, target_exists, out)
    new_emissions(data, out)
    rates(data, out)
    primary(data, out)
    snapshot(data, out)
    maturities(data, out)
    secondary(data, out)
    comparisons(data, out)
    chart_series(data, out)
    table(data, out)
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", type=Path, help="path to the monthly market dataset JSON file")
    parser.add_argument("--month", help="expected report month YYYY-MM (must match meta.report_month)")
    parser.add_argument(
        "--allow-existing", action="store_true", help="do not refuse when the article already exists (user approved)"
    )
    args = parser.parse_args(argv)
    try:
        ds.check_month_arg(args.month)
        data = ds.load(args.dataset)
        ds.gate(data, args.month)
    except ds.GateError as exc:
        print(f"REFUSE: {exc}", file=sys.stderr)
        return exc.code
    target = ds.article_path(ds.report_month(data))
    exists = target.exists()
    print(build_sheet(data, exists))
    if exists and not args.allow_existing:
        print(
            f"\nREFUSE: {target.relative_to(ds.REPO_ROOT)} already exists; the skill creates new months only. "
            "Ask the user; rerun with --allow-existing only after explicit approval.",
            file=sys.stderr,
        )
        return ds.EXIT_INPUT
    return ds.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
