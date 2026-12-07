import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ru_format as rf  # noqa: E402


class NumberFormatTest(unittest.TestCase):
    def test_money_matches_published_articles(self):
        self.assertEqual(rf.fmt_money(18641725.0), "18 641 725,00")
        self.assertEqual(rf.fmt_money(5590693.72), "5 590 693,72")
        self.assertEqual(rf.fmt_money(950), "950,00")

    def test_counts_group_thousands_with_plain_space(self):
        self.assertEqual(rf.fmt_int(1035), "1 035")
        self.assertEqual(rf.fmt_int(12), "12")

    def test_half_up_rounding(self):
        self.assertEqual(rf.fmt_number(0.125, 2), "0,13")
        self.assertEqual(rf.fmt_number(2.5, 0), "3")

    def test_percent(self):
        self.assertEqual(rf.fmt_pct(29.93), "29,93%")
        self.assertEqual(rf.fmt_pct(100.0), "100,00%")

    def test_signed_percent_uses_true_minus(self):
        self.assertEqual(rf.fmt_signed_pct(71.43), "+71,43%")
        self.assertEqual(rf.fmt_signed_pct(-29.41), "−29,41%")
        self.assertEqual(rf.fmt_signed_pct(0.0), "0,00%")
        self.assertEqual(rf.fmt_signed_pct(None), "—")

    def test_approx_amounts(self):
        self.assertEqual(rf.fmt_approx(18641725.0), "~18,6 млн BYN")
        self.assertEqual(rf.fmt_approx(350000.0), "~350,0 тыс. BYN")
        self.assertEqual(rf.fmt_approx(950), "~950 BYN")
        self.assertEqual(rf.fmt_approx(4550000, "USD"), "~4,6 млн USD")


class PluralTest(unittest.TestCase):
    def test_integer_forms(self):
        self.assertEqual(rf.plural(1, "эмиссия"), "1 эмиссия")
        self.assertEqual(rf.plural(2, "эмиссия"), "2 эмиссии")
        self.assertEqual(rf.plural(5, "эмиссия"), "5 эмиссий")
        self.assertEqual(rf.plural(11, "эмитент"), "11 эмитентов")
        self.assertEqual(rf.plural(21, "эмитент"), "21 эмитент")
        self.assertEqual(rf.plural(1035, "заявка"), "1 035 заявок")
        self.assertEqual(rf.plural(112, "токен"), "112 токенов")

    def test_fraction_takes_genitive_singular(self):
        self.assertEqual(rf.plural(34.5, "заявка", 2), "34,50 заявки")


class DateTest(unittest.TestCase):
    def test_month_names_and_preposition(self):
        self.assertEqual(rf.about_month(11), "о ноябре")
        self.assertEqual(rf.about_month(4), "об апреле")
        self.assertEqual(rf.about_month(8), "об августе")
        self.assertEqual(rf.about_month(10), "об октябре")
        self.assertEqual(rf.month_names(10)["instrumental"], "октябрём")

    def test_dates(self):
        self.assertEqual(rf.fmt_day_month("2026-11-26"), "26 ноября")
        self.assertEqual(rf.fmt_date("2026-11-26"), "26.11.2026")
        self.assertEqual(rf.month_year_slug("2026-11"), "112026")
        self.assertEqual(rf.month_year_title("2026-11"), "11.2026")


if __name__ == "__main__":
    unittest.main()
