import contextlib
import copy
import io
import unittest
from datetime import datetime
from pathlib import Path

import facts  # noqa: E402
import report_data as ds  # noqa: E402
from helpers import (
    comparisons_unavailable,
    coverage_none,
    coverage_partial,
    failed,
    no_maturities,
    no_new_emissions,
    real,
)


class GateTest(unittest.TestCase):
    def test_real_dataset_passes(self):
        ds.gate(real(), "2026-11")

    def test_failed_validation_is_refused_with_exit_3(self):
        with self.assertRaises(ds.GateError) as ctx:
            ds.gate(failed(real()))
        self.assertEqual(ctx.exception.code, ds.EXIT_FAILED)
        self.assertIn("primary.sales_non_negative", str(ctx.exception))

    def test_other_schema_version_is_refused(self):
        data = real()
        data["meta"]["schema_version"] = 3
        with self.assertRaises(ds.GateError) as ctx:
            ds.gate(data)
        self.assertEqual(ctx.exception.code, ds.EXIT_INPUT)

    def test_month_mismatch_is_refused(self):
        with self.assertRaises(ds.GateError):
            ds.gate(real(), "2026-10")

    def test_paths(self):
        self.assertEqual(ds.article_slug("2026-11"), "statistika-rynka-tokenov-za-112026")
        self.assertEqual(ds.article_title("2026-11"), "Статистика рынка токенов за 11.2026")

    def test_dataset_must_be_a_file_path(self):
        with self.assertRaises(ds.GateError) as ctx:
            ds.load(Path("2026-11"))
        self.assertIn("not a month", str(ctx.exception))
        with self.assertRaises(ds.GateError):
            ds.check_month_arg("11.2026")
        ds.check_month_arg("2026-11")
        ds.check_month_arg(None)


class MonthInNumbersTest(unittest.TestCase):
    def test_rows_of_real_month(self):
        rows = dict(facts.month_in_numbers(real()))
        self.assertEqual(rows["Новых токенов"], "12")
        self.assertEqual(rows["Объём выпусков"], "~18,6 млн BYN")
        self.assertEqual(rows["Доля проданного объёма"], "29,93%")
        self.assertEqual(rows["Продажи на первичном рынке"], "~13,3 млн BYN")
        self.assertEqual(rows["Заявок вторичного рынка"], "1 035")
        # Calendar-day average, not the 36,96 active-day average of the old articles.
        self.assertEqual(rows["Среднее заявок за календарный день"], "34,50")
        self.assertEqual(rows["Максимум заявок за день"], "240, 26.11.2026")

    def test_no_secondary_data_is_not_zero(self):
        rows = dict(facts.month_in_numbers(coverage_none(real())))
        self.assertEqual(rows["Заявок вторичного рынка"], "нет данных")
        self.assertNotIn("Заявок на продажу", rows)

    def test_zero_new_emissions(self):
        rows = dict(facts.month_in_numbers(no_new_emissions(real())))
        self.assertEqual(rows["Новых токенов"], "0")
        self.assertEqual(rows["Объём выпусков"], "0 BYN")
        self.assertEqual(rows["Доля проданного объёма"], "—")


class SheetTest(unittest.TestCase):
    def test_real_sheet_is_compact_and_marks_traps(self):
        sheet = facts.build_sheet(real())
        self.assertLessEqual(len(sheet.splitlines()), 280)
        self.assertIn("## Кратко о ноябре 2026", sheet)
        self.assertIn("3=. аренда недвижимости", sheet)
        self.assertIn("3=. торговля", sheet)
        self.assertIn("USD, BYN (ничья)", sheet)
        self.assertIn("34,50 заявки за календарный день", sheet)
        self.assertIn("«по сравнению с октябрём»", sheet)
        self.assertIn("сравнение заявок НЕ писать", sheet)
        self.assertIn("33,71 п.п.", sheet)
        self.assertIn("НЕПОГАШЕННЫЕ", sheet)
        self.assertNotIn("доля внутри валюты", sheet)
        self.assertNotIn("внутри платформы", sheet)
        self.assertIn("Платформы с заявками: Finstore, Fainex", sheet)
        self.assertIn("сейчас на 0,80 п.п. ниже", sheet)
        self.assertIn("сейчас на 0,42 п.п. выше", sheet)

    def test_coverage_none_says_no_data(self):
        sheet = facts.build_sheet(coverage_none(real()))
        self.assertIn("данных нет", sheet)
        self.assertIn("13.12.2025", sheet)
        self.assertNotIn("ЗА КАЛЕНДАРНЫЙ ДЕНЬ", sheet)

    def test_coverage_partial_names_covered_days(self):
        sheet = facts.build_sheet(coverage_partial(real()))
        self.assertIn("данные с 13.11.2026, 18 дней", sheet)
        self.assertIn("secondary.coverage", sheet)

    def test_unavailable_comparisons(self):
        sheet = facts.build_sheet(comparisons_unavailable(real()))
        self.assertEqual(sheet.count("НЕДОСТУПНО"), 2)

    def test_empty_blocks(self):
        self.assertIn("Погашений в месяце не было", facts.build_sheet(no_maturities(real())))
        self.assertIn("Новых выпусков в месяце не было", facts.build_sheet(no_new_emissions(real())))


class RankingTest(unittest.TestCase):
    def test_competition_ranking_marks_ties(self):
        rows = [{"n": 3}, {"n": 2}, {"n": 2}, {"n": 1}]
        self.assertEqual([r for r, _ in facts.ranked(rows, ("n",))], ["1", "2=", "2=", "4"])


class DatesTest(unittest.TestCase):
    def test_lastmod_never_before_date(self):
        data = copy.deepcopy(real())
        date, lastmod = facts.suggested_dates(data, datetime(2026, 11, 15, tzinfo=facts.MINSK))
        self.assertEqual((date, lastmod), ("2026-12-01", "2026-12-01"))
        _, lastmod = facts.suggested_dates(data, datetime(2026, 12, 7, tzinfo=facts.MINSK))
        self.assertEqual(lastmod, "2026-12-07")


class CliTest(unittest.TestCase):
    def test_existing_article_is_refused_without_flag(self):
        from helpers import FIXTURE

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(facts.main([str(FIXTURE)]), ds.EXIT_INPUT)
            self.assertEqual(facts.main([str(FIXTURE), "--allow-existing"]), ds.EXIT_OK)
            self.assertEqual(facts.main([str(FIXTURE), "--month", "2026-11", "--allow-existing"]), ds.EXIT_OK)
            self.assertEqual(facts.main([str(FIXTURE), "--month", "2026-10"]), ds.EXIT_INPUT)
            self.assertEqual(facts.main(["2026-11"]), ds.EXIT_INPUT)


if __name__ == "__main__":
    unittest.main()


class RatesTest(unittest.TestCase):
    def test_rate_table_of_real_month(self):
        table = facts.rate_table(real())
        assert table is not None
        header, rows = table
        self.assertEqual(header, ["Валюта", "Ноябрь 2026", "Октябрь 2026", "Ноябрь 2025"])
        self.assertEqual(rows[0], ["USD", "4,78%", "5,58%", "9,00%"])
        self.assertEqual(rows[1], ["BYN", "17,75%", "17,33%", "21,95%"])
        self.assertEqual(rows[2], ["EUR", "—", "—", "6,75%"])

    def test_rate_chart_skips_currency_with_a_gap(self):
        chart = facts.rate_chart(real())
        assert chart is not None
        self.assertIn("  x-axis [USD, BYN]", chart)
        self.assertEqual(
            chart[-3:],
            [
                '  bar "Ноябрь 2025" [9.00, 21.95]',
                '  bar "Октябрь 2026" [5.58, 17.33]',
                '  bar "Ноябрь 2026" [4.78, 17.75]',
            ],
        )
        self.assertIn('  y-axis "% годовых" 0 --> 25', chart)

    def test_no_rates_without_comparisons_or_new_emissions(self):
        self.assertIsNone(facts.rate_table(comparisons_unavailable(real())))
        self.assertIsNone(facts.rate_chart(comparisons_unavailable(real())))
        self.assertIsNone(facts.rate_table(no_new_emissions(real())))

    def test_relabelled_state_rows(self):
        rows = dict(facts.month_in_numbers(real()))
        self.assertEqual(rows["Непогашенных выпусков"], "313")
        self.assertEqual(rows["Эмитентов с непогашенными выпусками"], "81")
        labels = [label for label, _ in facts.COMPARISON_ROWS]
        self.assertNotIn("Токенов в обращении", labels)
