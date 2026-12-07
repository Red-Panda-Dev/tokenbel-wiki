import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import check_report as cr
import facts
import report_data as ds
from helpers import EXAMPLE, FIXTURE, comparisons_unavailable, coverage_none, failed, real

EXAMPLE_TEXT = EXAMPLE.read_text(encoding="utf-8")


def run(text: str, data=None, location: bool = False) -> cr.Report:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "statistika-rynka-tokenov-za-112026" / "index.md"
        path.parent.mkdir()
        path.write_text(text, encoding="utf-8")
        return cr.check_file(path, data or real(), location=location)


def mutate(old: str, new: str, text: str = EXAMPLE_TEXT) -> str:
    assert old in text, f"fixture text changed: {old!r} not found"
    return text.replace(old, new, 1)


class ExampleTest(unittest.TestCase):
    def test_reference_example_is_clean(self):
        report = run(EXAMPLE_TEXT)
        self.assertEqual(report.errors, [])
        self.assertEqual(report.warnings, [])

    def test_published_article_location_is_enforced(self):
        report = run(EXAMPLE_TEXT, location=True)
        self.assertTrue(any("must live in" in e for e in report.errors))


class NumbersTest(unittest.TestCase):
    def assertError(self, text: str, needle: str, data=None):
        errors = run(text, data).errors
        self.assertTrue(any(needle in e for e in errors), f"no error containing {needle!r}: {errors}")

    def test_month_end_fx_issue_volume_is_rejected(self):
        # The old article converted issue volume at the month-end rate.
        self.assertError(mutate("18 641 725,00 BYN. К концу", "18 679 575,00 BYN. К концу"), "«18 679 575,00»")

    def test_self_computed_share_is_rejected(self):
        self.assertError(mutate("или 29,93% этого объёма", "или 29,99% этого объёма"), "«29,99%»")

    def test_rounded_amount_must_round_a_dataset_value(self):
        self.assertError(mutate("~12,0 млн BYN, или 64,39%", "~12,1 млн BYN, или 64,39%"), "«12,1 млн»")

    def test_date_outside_dataset(self):
        self.assertError(mutate("пришёлся на 26 ноября", "пришёлся на 31 ноября"), "31 ноября")

    def test_chart_value(self):
        self.assertError(mutate("bar [7.52, 4.44", "bar [7.53, 4.44"), "chart value 7.53")


class TablesTest(unittest.TestCase):
    def test_month_in_numbers_row(self):
        text = mutate("| Среднее заявок за календарный день | 34,50 |", "| Среднее заявок за календарный день | 36,96 |")
        self.assertTrue(any("«Месяц в цифрах»" in e for e in run(text).errors))

    def test_comparison_row(self):
        text = mutate("| Новых токенов | 12 | 7 (+71,43%)", "| Новых токенов | 12 | 7 (+70,00%)")
        self.assertTrue(any("Сравнение с прошлыми периодами" in e for e in run(text).errors))

    def test_comparison_caption(self):
        text = mutate("С ноябрём 2025 года:\n", "")
        self.assertTrue(any("caption line" in e for e in run(text).errors))

    def test_tables_match_facts_sheet(self):
        sheet = facts.build_sheet(real())
        for label, value in facts.month_in_numbers(real()):
            self.assertIn(f"| {label} | {value} |", sheet)


class StructureTest(unittest.TestCase):
    def test_missing_section(self):
        errors = run(mutate("### Погашения\n", "")).errors
        self.assertTrue(any("missing: ### Погашения" in e for e in errors))

    def test_comparison_section_requires_available_comparison(self):
        errors = run(EXAMPLE_TEXT, comparisons_unavailable(real())).errors
        self.assertTrue(any("unexpected: ### Сравнение" in e for e in errors))
        self.assertTrue(any("change wording without an available comparison" in e for e in errors))

    def test_front_matter(self):
        text = mutate('date: "2026-12-01"', 'date: "2026-11-01"')
        text = mutate("12 новых токенов на ~18,6 млн BYN, продажи первичного рынка на ~13,3 млн BYN и ", "", text)
        errors = run(text).errors
        self.assertTrue(any("date must be" in e for e in errors))
        self.assertTrue(any("description is" in e for e in errors))
        self.assertTrue(any("tags" in e for e in run(mutate('  - "вторичный рынок"\n', "")).errors))


class WordingTest(unittest.TestCase):
    def assertError(self, text: str, needle: str, data=None):
        errors = run(text, data).errors
        self.assertTrue(any(needle in e for e in errors), f"no error containing {needle!r}: {errors}")

    def test_active_day_average_labelled_as_calendar_day(self):
        text = mutate("в среднем 34,50 заявки за календарный день", "в среднем 36,96 заявки за календарный день")
        self.assertError(text, "avg_offers_per_covered_day")
        self.assertError(text, "за день с заявками")

    def test_trades(self):
        self.assertError(mutate("Заявки касались", "Сделки касались"), "сделка")

    def test_capital_month(self):
        self.assertError(mutate("В ноябре 2026 года запущено", "В Ноябре 2026 года запущено"), "lowercase")

    def test_wrong_direction(self):
        self.assertError(mutate("заявок стало на 70,18% меньше", "заявок стало на 70,18% больше"), "opposite")

    def test_offers_compared_with_period_without_data(self):
        text = mutate(
            "Заявки собираются с 13.12.2025; ноябрь покрыт данными полностью.", "Заявок стало больше, чем в ноябре 2025 года."
        )
        self.assertError(text, "no secondary data in 2025-11")

    def test_rate_without_currency(self):
        text = mutate(
            "Средняя ставка новых выпусков в долларах США — 4,78% годовых, на 0,80 п.п. ниже, чем в октябре; "
            "в белорусских рублях — 17,75% годовых, на 0,42 п.п. выше.",
            "Средняя ставка новых выпусков — 4,78% годовых.",
        )
        self.assertError(text, "coupon rates are per currency")

    def test_rate_change_direction_in_points(self):
        text = mutate(
            "Средняя ставка новых выпусков в долларах США — 4,78% годовых, на 0,80 п.п. ниже, чем в октябре; "
            "в белорусских рублях — 17,75% годовых, на 0,42 п.п. выше.",
            "Средняя ставка в долларах США на 0,80 п.п. выше, чем в октябре.",
        )
        self.assertError(text, "0,80 п.п. is a fall")

    def test_state_wording(self):
        for wrong in ("в обращении находятся 313 токенов", "313 активных выпусков", "313 выпусков торгуются"):
            text = mutate("не погашены 313 выпусков 81 эмитента", wrong)
            self.assertError(text, "emission state wording")
        # «неактивные» (excluded technical rows) and «срок обращения» stay allowed.
        clean = mutate("тестовые и отозванные выпуски", "неактивные выпуски")
        self.assertEqual([e for e in run(clean).errors if "state wording" in e], [])

    def test_placeholder_and_field_names(self):
        self.assertError(mutate("### Методика\n", "### Методика\n\n<месяц> new_emission_count\n"), "placeholder")
        self.assertError(mutate("### Методика\n", "### Методика\n\nnew_emission_count\n"), "raw dataset field name")

    def test_coverage_none(self):
        data = coverage_none(real())
        text = mutate("За ноябрь на вторичном рынке создано", "Заявки не зафиксированы. Создано")
        errors = run(text, data).errors
        self.assertTrue(any("not «не зафиксированы»" in e for e in errors))
        self.assertTrue(any("must say there is no data" in e for e in errors))
        self.assertTrue(any("no chart" in e for e in errors))


class SecondaryDetailTest(unittest.TestCase):
    def test_breakdown_by_currency_is_rejected(self):
        block = "\n\nПо валютам:\n\n- **BYN** — 713 заявок, 68,89% от всех заявок:\n  - продажа — 665, 93,27% внутри валюты;\n"
        text = mutate("\n\nБольше всего заявок пришлось", block + "\nБольше всего заявок пришлось")
        errors = [e for e in run(text).errors if "Вторичный рынок" in e]
        self.assertGreaterEqual(len(errors), 3)

    def test_breakdown_by_platform_is_rejected(self):
        block = "\n\n- **Finstore** — 606 заявок, 58,55% от всех заявок.\n"
        text = mutate("\n\nБольше всего заявок пришлось", block + "\nБольше всего заявок пришлось")
        self.assertTrue(any("broken down" in e for e in run(text).errors))


class RatesTest(unittest.TestCase):
    def test_rates_section_is_required(self):
        start = EXAMPLE_TEXT.index("### Ставки новых выпусков")
        end = EXAMPLE_TEXT.index("### Платформы для эмиссий")
        errors = run(EXAMPLE_TEXT[:start] + EXAMPLE_TEXT[end:]).errors
        self.assertTrue(any("missing: ### Ставки новых выпусков" in e for e in errors))
        self.assertTrue(any("must contain one table" in e for e in errors))
        self.assertTrue(any("rates chart" in e for e in errors))

    def test_rates_table_row(self):
        text = mutate("| USD | 4,78% | 5,58% | 9,00% |", "| USD | 4,78% | 5,58% | 9,10% |")
        self.assertTrue(any("row «USD | 4,78% | 5,58% | 9,00%» missing" in e for e in run(text).errors))

    def test_rates_chart_verbatim(self):
        text = mutate('bar "Октябрь 2026" [5.58, 17.33]', 'bar "Октябрь 2026" [5.58, 17.35]')
        self.assertTrue(any("rates chart from the facts sheet" in e for e in run(text).errors))

    def test_no_comparison_means_no_rates_table(self):
        errors = run(EXAMPLE_TEXT, comparisons_unavailable(real())).errors
        self.assertTrue(any("no comparable rates this month" in e for e in errors))
        self.assertTrue(any("no rates chart this month" in e for e in errors))


class WarningsTest(unittest.TestCase):
    def test_chart_style(self):
        text = mutate("pie\n", "pie showData\n")
        self.assertTrue(any("showData" in w for w in run(text).warnings))

    def test_plural_agreement(self):
        text = mutate("создано 1 035 заявок", "создано 1 035 заявки")
        self.assertTrue(any("expected «заявок»" in w for w in run(text).warnings))

    def test_sold_out_adjustment_mentioned(self):
        text = mutate("этот «хвост» на 175 049,80 BYN отнесён к месяцу последнего наблюдения", "сумма отнесена к месяцу")
        text = mutate("распроданных", "", text)
        text = mutate(" до полной распродажи", "", text)
        self.assertTrue(any("sold-out" in w for w in run(text).warnings))


class UniverseTest(unittest.TestCase):
    def test_every_number_of_the_facts_sheet_is_accepted(self):
        data = real()
        universe = cr.NumberUniverse(data)
        report = cr.Report()
        for i, text in enumerate(facts.build_sheet(data).splitlines(), start=1):
            if text.startswith(
                (
                    "- Датасет",
                    "- Файл статьи",
                    "- description",
                    "# ",
                    "## Ряды",
                    "  bar",
                    "- Заявки по дням",
                    "- Объём новых",
                    "- Продажи на",
                )
            ):
                continue
            line = cr.Line(i, text, "prose", "")
            cr.check_number_tokens(cr.strip_known(text, universe, line, report), universe, line, report)
        self.assertEqual(report.errors, [])


class CliTest(unittest.TestCase):
    def test_exit_codes(self):
        quiet = (contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()))
        with quiet[0], quiet[1]:
            self.assertEqual(cr.main([str(EXAMPLE), "--dataset", str(FIXTURE), "--no-location"]), 0)
            self.assertEqual(cr.main([str(EXAMPLE), "--dataset", "2026-11", "--no-location"]), ds.EXIT_INPUT)
            self.assertEqual(
                cr.main([str(EXAMPLE), "--dataset", str(FIXTURE), "--month", "2026-10", "--no-location"]), ds.EXIT_INPUT
            )
            with self.assertRaises(SystemExit):
                cr.main([str(EXAMPLE), "--no-location"])
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "failed.json"
            import json

            bad.write_text(json.dumps(failed(real())), encoding="utf-8")
            with quiet[0], quiet[1]:
                self.assertEqual(cr.main([str(EXAMPLE), "--dataset", str(bad), "--no-location"]), ds.EXIT_FAILED)


if __name__ == "__main__":
    unittest.main()
