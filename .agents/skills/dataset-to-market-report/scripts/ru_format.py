"""Russian number, plural and date formatting for token-market articles.

Shared by facts.py (what the writer sees) and check_report.py (what the
validator accepts), so both always agree on how a value is spelled.

Conventions follow the published monthly articles: plain spaces between
thousands, a comma as the decimal separator, two decimals for exact money and
percentages, and "~N,N млн/тыс. BYN" for rounded amounts.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

MONTHS = {
    # nominative, genitive, prepositional, instrumental
    1: ("январь", "января", "январе", "январём"),
    2: ("февраль", "февраля", "феврале", "февралём"),
    3: ("март", "марта", "марте", "мартом"),
    4: ("апрель", "апреля", "апреле", "апрелем"),
    5: ("май", "мая", "мае", "маем"),
    6: ("июнь", "июня", "июне", "июнем"),
    7: ("июль", "июля", "июле", "июлем"),
    8: ("август", "августа", "августе", "августом"),
    9: ("сентябрь", "сентября", "сентябре", "сентябрём"),
    10: ("октябрь", "октября", "октябре", "октябрём"),
    11: ("ноябрь", "ноября", "ноябре", "ноябрём"),
    12: ("декабрь", "декабря", "декабре", "декабрём"),
}

# (one, few, many): 1 эмиссия, 2 эмиссии, 5 эмиссий.
NOUNS = {
    "эмиссия": ("эмиссия", "эмиссии", "эмиссий"),
    "эмитент": ("эмитент", "эмитента", "эмитентов"),
    "заявка": ("заявка", "заявки", "заявок"),
    "токен": ("токен", "токена", "токенов"),
    "выпуск": ("выпуск", "выпуска", "выпусков"),
    "платформа": ("платформа", "платформы", "платформ"),
    "валюта": ("валюта", "валюты", "валют"),
    "отрасль": ("отрасль", "отрасли", "отраслей"),
    "день": ("день", "дня", "дней"),
    "погашение": ("погашение", "погашения", "погашений"),
}


def dec(value: float | int | str | Decimal) -> Decimal:
    """Convert a JSON number to Decimal without binary-float noise."""
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def round_half_up(value: float | int | Decimal, places: int) -> Decimal:
    """Round half-up to `places` decimals (the dataset's own rounding rule)."""
    quantum = Decimal(1).scaleb(-places)
    return dec(value).quantize(quantum, rounding=ROUND_HALF_UP)


def _group(integer_digits: str) -> str:
    groups = []
    while len(integer_digits) > 3:
        groups.insert(0, integer_digits[-3:])
        integer_digits = integer_digits[:-3]
    groups.insert(0, integer_digits)
    return " ".join(groups)


def fmt_number(value: float | int | Decimal, places: int = 0) -> str:
    """Format with thousand groups and a comma: 18641725 -> '18 641 725'."""
    rounded = round_half_up(value, places)
    sign = "-" if rounded < 0 else ""
    text = f"{abs(rounded):.{places}f}"
    integer, _, fraction = text.partition(".")
    out = _group(integer)
    if fraction:
        out += "," + fraction
    return sign + out


def fmt_int(value: float | int | Decimal) -> str:
    """Count: '1 035'."""
    return fmt_number(value, 0)


def fmt_money(value: float | int | Decimal) -> str:
    """Exact money: '18 641 725,00'."""
    return fmt_number(value, 2)


def fmt_pct(value: float | int | Decimal, places: int = 2) -> str:
    """Percentage without the sign: '29,93%'."""
    return fmt_number(value, places) + "%"


def fmt_signed_pct(value: float | int | Decimal | None) -> str:
    """Change in percent with an explicit sign: '+71,43%', '−29,41%', '0,00%'."""
    if value is None:
        return "—"
    rounded = round_half_up(value, 2)
    if rounded > 0:
        return "+" + fmt_pct(rounded)
    if rounded < 0:
        return "−" + fmt_pct(-rounded)
    return fmt_pct(rounded)


def fmt_approx(value: float | int | Decimal, currency: str = "BYN") -> str:
    """Rounded amount: '~18,6 млн BYN', '~350,0 тыс. BYN', '~950 BYN'."""
    amount = abs(dec(value))
    if amount >= 1_000_000:
        return f"~{fmt_number(amount / 1_000_000, 1)} млн {currency}"
    if amount >= 1_000:
        return f"~{fmt_number(amount / 1_000, 1)} тыс. {currency}"
    return f"~{fmt_number(amount, 0)} {currency}"


def plural_form(value: float | int | Decimal, noun: str) -> str:
    """Pick the noun form agreeing with the number (fractions take 'few')."""
    one, few, many = NOUNS[noun]
    number = dec(value)
    if number != number.to_integral_value():
        return few
    n = abs(int(number))
    if 11 <= n % 100 <= 14:
        return many
    if n % 10 == 1:
        return one
    if 2 <= n % 10 <= 4:
        return few
    return many


def plural(value: float | int | Decimal, noun: str, places: int = 0) -> str:
    """Number with an agreeing noun: '1 035 заявок', '36,96 заявки'."""
    return f"{fmt_number(value, places)} {plural_form(value, noun)}"


def month_names(month: int) -> dict[str, str]:
    nominative, genitive, prepositional, instrumental = MONTHS[month]
    return {
        "nominative": nominative,
        "genitive": genitive,
        "prepositional": prepositional,
        "instrumental": instrumental,
    }


def about_month(month: int) -> str:
    """'о ноябре' / 'об апреле' — the preposition before a vowel is 'об'."""
    prepositional = MONTHS[month][2]
    return ("об " if prepositional[0] in "аеёиоуыэюя" else "о ") + prepositional


def fmt_day_month(iso_date: str) -> str:
    """'2026-11-26' -> '26 ноября'."""
    year, month, day = (int(part) for part in iso_date[:10].split("-"))
    del year
    return f"{day} {MONTHS[month][1]}"


def fmt_date(iso_date: str) -> str:
    """'2026-11-26' -> '26.11.2026'."""
    year, month, day = iso_date[:10].split("-")
    return f"{day}.{month}.{year}"


def month_year_slug(report_month: str) -> str:
    """'2026-11' -> '112026' (the article slug suffix)."""
    year, month = report_month.split("-")
    return f"{month}{year}"


def month_year_title(report_month: str) -> str:
    """'2026-11' -> '11.2026' (the article title suffix)."""
    year, month = report_month.split("-")
    return f"{month}.{year}"
