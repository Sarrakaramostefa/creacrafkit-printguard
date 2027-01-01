"""Optional market-research companion for PrintGuard.

Everything in this module is local and offline:

- No scraping, no network calls, no Amazon API.
- No sales, rank, or demand figures are invented.  The niche scorer only
  combines numbers *you* supply (from your own manual research) with a
  transparent formula, and labels the result as an estimate.
- The occasion calendar encodes well-known fixed/movable public dates
  (Valentine's Day, Mother's Day variants, Halloween, ...) plus a
  publish-by lead time so seasonal books are ready before the season.
- The keyword validator applies Amazon KDP's published metadata
  guidance (up to 7 keywords/short phrases, a per-field character
  limit KDP tells you to watch in the form - commonly reported as
  ~50 characters - and no subjective or time-sensitive claims;
  verified 2027-01-01, see docs/market.md) to phrases you provide.

This companion never changes the PDF checker: ``printguard check``
behaves exactly as before whether or not you use ``printguard market``.
"""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, timedelta
from typing import Optional

DISCLAIMER = (
    "Estimate only: computed locally from numbers you supplied. "
    "PrintGuard has no Amazon sales/rank data and does not scrape Amazon."
)

# ---------------------------------------------------------------------------
# KDP marketplaces
# ---------------------------------------------------------------------------
# Verified 2027-01-01 against KDP help: the Kindle eBook storefronts
# and the paperback storefronts are different sets.  Paperback is
# supported on 14 stores (incl. IE/BE/PL/SE) and NOT on BR/MX/IN;
# eBooks are on the other 13 (incl. BR/MX/IN, not IE/BE/PL/SE).
# Sources: Paperback Printing Cost (G201834340), Groundwood Paper
# (G99WKT9FARBGHBJF), KDP Categories (G200652170) - see docs/market.md.
# code -> (country, domain, main language(s), currency, ebook, paperback)
MARKETS = {
    "US": ("United States", "amazon.com", "English", "USD", True, True),
    "UK": ("United Kingdom", "amazon.co.uk", "English", "GBP", True, True),
    "DE": ("Germany", "amazon.de", "German", "EUR", True, True),
    "FR": ("France", "amazon.fr", "French", "EUR", True, True),
    "ES": ("Spain", "amazon.es", "Spanish", "EUR", True, True),
    "IT": ("Italy", "amazon.it", "Italian", "EUR", True, True),
    "NL": ("Netherlands", "amazon.nl", "Dutch", "EUR", True, True),
    "IE": ("Ireland", "amazon.ie", "English", "EUR", False, True),
    "BE": ("Belgium", "amazon.com.be", "Dutch / French", "EUR", False, True),
    "PL": ("Poland", "amazon.pl", "Polish", "PLN", False, True),
    "SE": ("Sweden", "amazon.se", "Swedish", "SEK", False, True),
    "JP": ("Japan", "amazon.co.jp", "Japanese", "JPY", True, True),
    "BR": ("Brazil", "amazon.com.br", "Portuguese", "BRL", True, False),
    "CA": ("Canada", "amazon.ca", "English / French", "CAD", True, True),
    "MX": ("Mexico", "amazon.com.mx", "Spanish", "MXN", True, False),
    "AU": ("Australia", "amazon.com.au", "English", "AUD", True, True),
    "IN": ("India", "amazon.in", "English / Hindi", "INR", True, False),
}


# Spanish is not one market: vocabulary differs between Spain and Mexico
# (and the US Spanish-language storefront).  Verify seeds per marketplace.
SPANISH_VOCABULARY_NOTES = [
    ("computer", "ordenador (ES)", "computadora (MX)"),
    ("car", "coche (ES)", "carro / auto (MX)"),
    ("juice", "zumo (ES)", "jugo (MX)"),
    ("glasses", "gafas (ES)", "lentes (MX)"),
    ("mobile phone", "móvil (ES)", "celular (MX)"),
    ("kids (colloquial)", "niños / críos (ES)", "niños / chamacos (MX)"),
]


def market_info(code: str) -> dict:
    code = code.upper()
    if code not in MARKETS:
        raise ValueError(
            "unknown market %r (choose from %s)"
            % (code, ", ".join(sorted(MARKETS))))
    country, domain, language, currency, ebook, paperback = MARKETS[code]
    return {"code": code, "country": country, "domain": domain,
            "language": language, "currency": currency,
            "ebook": ebook, "paperback": paperback}


def list_markets() -> list:
    return [market_info(code) for code in sorted(MARKETS)]


# ---------------------------------------------------------------------------
# Occasion calendar
# ---------------------------------------------------------------------------

def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """n-th weekday of a month (weekday: Mon=0 .. Sun=6, n>=1)."""
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    if month == 12:
        last = date(year, 12, 31)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def easter_sunday(year: int) -> date:
    """Western (Gregorian) Easter Sunday, anonymous computus."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


SUN, MON, THU = 6, 0, 3
ALL = tuple(sorted(MARKETS))
WESTERN = ("US", "UK", "DE", "FR", "ES", "IT", "NL", "IE", "BE",
           "PL", "SE", "BR", "CA", "MX", "AU")


def _occasions_for_year(year: int) -> list:
    """Raw occasion rows: (name, local name, date, window_end, markets,
    category, note).  Dates are the public occasion; publish-by is
    computed by the caller."""
    easter = easter_sunday(year)
    rows = []

    def add(name, local, when, markets, category, note="", window_end=None):
        rows.append({"name": name, "local_name": local, "date": when,
                     "window_end": window_end, "markets": tuple(markets),
                     "category": category, "note": note})

    add("New Year / planners & journals", "Año Nuevo / Neujahr",
        date(year, 1, 1), ALL, "planner",
        "Planner/journal buyers shop Nov-Dec; publish by October.")
    add("Epiphany / Three Kings", "Día de Reyes", date(year, 1, 6),
        ("ES", "MX"), "gift",
        "Major gift day for children in Spain and Mexico.")
    add("Australia Day", "Australia Day", date(year, 1, 26), ("AU",),
        "national")
    add("Valentine's Day", "San Valentín / Saint-Valentin",
        date(year, 2, 14),
        ("US", "UK", "DE", "FR", "ES", "IT", "NL", "IE", "BE", "PL",
         "SE", "JP", "CA", "MX", "AU", "IN"), "gift",
        "Brazil celebrates Dia dos Namorados on 12 June instead.")
    add("White Day", "ホワイトデー", date(year, 3, 14), ("JP",), "gift")
    add("St Patrick's Day", "St Patrick's Day", date(year, 3, 17),
        ("US", "UK", "CA", "AU"), "seasonal")
    add("International Women's Day", "Día de la Mujer / Festa della Donna",
        date(year, 3, 8), ALL, "gift",
        "Especially strong in ES/IT; mimosa tradition in Italy.")
    add("World Book Day (UK)", "World Book Day",
        _nth_weekday(year, 3, THU, 1), ("UK",), "books",
        "First Thursday of March; schools dress up as book characters.")
    add("Father's Day (ES/IT)", "Día del Padre / Festa del Papà",
        date(year, 3, 19), ("ES", "IT"), "gift", "San José / San Giuseppe.")
    add("Easter", "Pascua / Ostern / Pâques", easter, WESTERN, "seasonal",
        "Movable: computed Western Easter Sunday.")
    add("King's Day (NL)", "Koningsdag", date(year, 4, 27), ("NL",),
        "national")
    add("World Book Day / Sant Jordi", "Día del Libro / Sant Jordi",
        date(year, 4, 23), ("ES",), "books",
        "Books-and-roses day in Catalonia; strong book-gift date in Spain.")
    add("Golden Week", "ゴールデンウィーク", date(year, 4, 29), ("JP",),
        "holiday", "Holiday cluster; travel/activity books.",
        window_end=date(year, 5, 5))
    add("Cinco de Mayo", "Cinco de Mayo", date(year, 5, 5), ("US", "MX"),
        "seasonal", "Bigger retail moment in the US than in Mexico.")
    add("Mother's Day (ES)", "Día de la Madre",
        _nth_weekday(year, 5, SUN, 1), ("ES",), "gift",
        "First Sunday of May in Spain.")
    add("Mother's Day (MX)", "Día de las Madres", date(year, 5, 10),
        ("MX",), "gift", "Fixed 10 May in Mexico.")
    add("Mother's Day", "Muttertag / Festa della Mamma / Dia das Mães",
        _nth_weekday(year, 5, SUN, 2),
        ("US", "DE", "IT", "NL", "BE", "JP", "BR", "CA", "AU", "IN"),
        "gift", "Second Sunday of May in these markets.")
    # France (Code de l'action sociale, art. D215-2): last Sunday of
    # May, moved to the first Sunday of June if that is Pentecost.
    fr_mothers = _last_weekday(year, 5, SUN)
    if fr_mothers == easter + timedelta(days=49):  # Pentecost
        fr_mothers += timedelta(days=7)
    add("Mother's Day (FR)", "Fête des Mères", fr_mothers, ("FR",),
        "gift", "Last Sunday of May; first Sunday of June if that "
        "Sunday is Pentecost.")
    add("Mother's Day (SE)", "Mors dag", _last_weekday(year, 5, SUN),
        ("SE",), "gift", "Last Sunday of May in Sweden.")
    add("Mother's Day (PL)", "Dzień Matki", date(year, 5, 26), ("PL",),
        "gift", "Fixed 26 May in Poland.")
    add("Mothering Sunday (UK/IE)", "Mothering Sunday",
        easter - timedelta(days=21), ("UK", "IE"), "gift",
        "Fourth Sunday of Lent, three weeks before Easter.")
    add("Ascension / Father's Day (DE)", "Vatertag",
        easter + timedelta(days=39), ("DE",), "gift",
        "German Father's Day is Ascension Day.")
    add("Dia dos Namorados (BR)", "Dia dos Namorados",
        date(year, 6, 12), ("BR",), "gift",
        "Brazil's Valentine's equivalent.")
    add("Father's Day", "Día del Padre / Fête des Pères",
        _nth_weekday(year, 6, SUN, 3),
        ("US", "UK", "IE", "FR", "NL", "JP", "CA", "MX", "IN"), "gift",
        "Third Sunday of June in these markets.")
    add("Father's Day (BE)", "Vaderdag / Fête des Pères",
        _nth_weekday(year, 6, SUN, 2), ("BE",), "gift",
        "Second Sunday of June in Belgium.")
    add("Father's Day (PL)", "Dzień Ojca", date(year, 6, 23), ("PL",),
        "gift", "Fixed 23 June in Poland.")
    add("Father's Day (SE)", "Fars dag", _nth_weekday(year, 11, SUN, 2),
        ("SE",), "gift", "Second Sunday of November in Sweden.")
    add("Canada Day", "Canada Day", date(year, 7, 1), ("CA",), "national")
    add("Independence Day (US)", "Fourth of July", date(year, 7, 4),
        ("US",), "national")
    add("Bastille Day (FR)", "Fête nationale", date(year, 7, 14), ("FR",),
        "national")
    add("Independence Day (IN)", "Independence Day", date(year, 8, 15),
        ("IN",), "national")
    add("Father's Day (BR)", "Dia dos Pais",
        _nth_weekday(year, 8, SUN, 2), ("BR",), "gift")
    add("Independence Day (BR)", "Dia da Independência",
        date(year, 9, 7), ("BR",), "national")
    add("Father's Day (AU)", "Father's Day",
        _nth_weekday(year, 9, SUN, 1), ("AU",), "gift",
        "First Sunday of September in Australia.")
    add("Independence Day (MX)", "Día de la Independencia",
        date(year, 9, 16), ("MX",), "national")
    add("German Unity Day", "Tag der Deutschen Einheit",
        date(year, 10, 3), ("DE",), "national")
    add("Thanksgiving (CA)", "Thanksgiving",
        _nth_weekday(year, 10, MON, 2), ("CA",), "seasonal")
    add("National Day (ES)", "Día de la Hispanidad",
        date(year, 10, 12), ("ES",), "national")
    add("Halloween", "Halloween / Noche de Brujas", date(year, 10, 31),
        ("US", "UK", "IE", "DE", "FR", "ES", "IT", "NL", "BE", "PL",
         "SE", "CA", "MX", "AU"), "seasonal",
        "Coloring/activity peak; publish by August.")
    add("Day of the Dead", "Día de Muertos", date(year, 11, 1),
        ("MX", "US"), "seasonal", "1-2 November; coloring books do well.",
        window_end=date(year, 11, 2))
    add("Thanksgiving (US)", "Thanksgiving",
        _nth_weekday(year, 11, THU, 4), ("US",), "seasonal")
    add("Black Friday / Cyber Monday window", "Black Friday",
        _nth_weekday(year, 11, THU, 4) + timedelta(days=1), ALL, "gift",
        "Gift-buying window; books must already be live and reviewed.")
    add("Sinterklaas (NL)", "Sinterklaas", date(year, 12, 5), ("NL",),
        "gift", "Main children's gift day in the Netherlands.")
    add("St Nicholas (DE)", "Nikolaus", date(year, 12, 6), ("DE",),
        "gift")
    add("Christmas", "Navidad / Weihnachten / Noël", date(year, 12, 25),
        ALL, "gift",
        "Gift season starts late November; publish by September-October.")

    # Back-to-school and summer windows differ by hemisphere/calendar.
    add("Back to school (US/CA)", "Back to School", date(year, 7, 20),
        ("US", "CA"), "school", "Shopping window late July-August.",
        window_end=date(year, 8, 20))
    add("Back to school (Europe)", "Vuelta al cole / Rentrée",
        date(year, 8, 20), ("UK", "IE", "DE", "FR", "ES", "IT", "NL",
                            "BE", "PL", "SE"),
        "school", "Shopping window late August-early September.",
        window_end=date(year, 9, 10))
    add("Back to school (MX)", "Regreso a clases", date(year, 8, 1),
        ("MX",), "school", window_end=date(year, 8, 25))
    add("Back to school (JP)", "新学期", date(year, 4, 1), ("JP",),
        "school", "Japanese school year starts in April.",
        window_end=date(year, 4, 10))
    add("Back to school (BR)", "Volta às aulas", date(year, 1, 15),
        ("BR",), "school", window_end=date(year, 2, 10))
    add("Back to school (AU)", "Back to School", date(year, 1, 10),
        ("AU",), "school", "Australian school year starts late January.",
        window_end=date(year, 2, 5))
    add("Summer vacation activity window", "Vacaciones de verano",
        date(year, 6, 1), ("US", "UK", "IE", "DE", "FR", "ES", "IT",
                            "NL", "BE", "PL", "SE", "CA", "MX"),
        "seasonal",
        "Travel/activity books for children; publish by April.",
        window_end=date(year, 8, 31))
    add("Graduation season (US)", "Graduation", date(year, 5, 1),
        ("US",), "gift", window_end=date(year, 6, 15))
    return rows


def occasion_calendar(market: str, year: int,
                      lead_days: Optional[int] = None) -> dict:
    """Occasions for one marketplace/year with publish-by dates.

    ``lead_days``: single lead time.  Default reports a 60-90 day range:
    aim to publish between ``publish_by_early`` (90 days before) and
    ``publish_by_latest`` (60 days before) so the book is indexed and
    reviewed before shoppers arrive.
    """
    info = market_info(market)
    if not 2000 <= year <= 2100:
        raise ValueError("year must be between 2000 and 2100")
    if lead_days is not None and not 0 <= lead_days <= 365:
        raise ValueError("lead_days must be between 0 and 365")
    occasions = []
    for row in _occasions_for_year(year):
        if info["code"] not in row["markets"]:
            continue
        when = row["date"]
        if lead_days is None:
            early, latest = when - timedelta(days=90), when - timedelta(days=60)
        else:
            early = latest = when - timedelta(days=lead_days)
        occasions.append({
            "name": row["name"],
            "local_name": row["local_name"],
            "date": when.isoformat(),
            "window_end": (row["window_end"].isoformat()
                           if row["window_end"] else None),
            "category": row["category"],
            "publish_by_early": early.isoformat(),
            "publish_by_latest": latest.isoformat(),
            "note": row["note"],
        })
    occasions.sort(key=lambda item: item["date"])
    return {"market": info, "year": year, "occasions": occasions,
            "note": ("Fixed/movable public dates; lunar observances "
                     "(Ramadan/Eid, Diwali, Hanukkah) move each year and "
                     "are not computed - check them manually.")}


# ---------------------------------------------------------------------------
# Keyword validation
# ---------------------------------------------------------------------------
# KDP guidance verified 2027-01-01: "Use up to seven keywords or short
# phrases. Keep an eye on the character limit in the text field"
# (Make Your Book More Discoverable with Keywords, G201298500) - KDP
# does not publish the numeric limit there; ~50 characters per slot is
# the commonly reported form limit, so the form counter is
# authoritative.  Avoid: metadata/category repeats, subjective claims
# ("best novel ever"), time-sensitive statements ("new", "on sale"),
# Amazon program names ("Kindle+", formerly Kindle Unlimited, and
# "KDP Select"), quotation marks, HTML; sales-rank/promotion references
# ("bestselling", "free") are prohibited (Metadata Guidelines for
# Books, G201097560).  Lists below are starter basics for EN/ES/FR/DE
# derived from those categories, not exhaustive and not KDP-published
# word lists.
BANNED_TERMS = {
    "en": ["best seller", "bestseller", "number one", "#1", "best",
           "amazing", "free shipping", "free", "on sale", "sale",
           "discount", "cheap", "limited time", "new release",
           "kindle unlimited", "kdp select", "prime",
           "amazon"],
    "es": ["más vendido", "mas vendido", "el mejor", "mejor", "gratis",
           "oferta", "descuento", "barato", "nuevo", "novedad",
           "envío gratis", "envio gratis"],
    "fr": ["meilleure vente", "meilleur", "gratuit", "promo",
           "promotion", "solde", "pas cher", "nouveau", "nouveauté"],
    "de": ["bestseller", "beste", "bestes", "kostenlos", "gratis",
           "angebot", "rabatt", "günstig", "neu", "neuheit",
           "versandkostenfrei"],
}

MAX_SLOTS = 7
MAX_SLOT_CHARS = 50


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    stripped = "".join(ch for ch in decomposed
                       if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9# ]+", " ", stripped).strip()


def validate_keywords(title: str, phrases, language: str = "en") -> dict:
    """Validate backend keyword phrases against KDP rules of thumb."""
    language = language.lower()
    banned = [_normalize(term) for term in
              BANNED_TERMS.get(language, BANNED_TERMS["en"])]
    title_words = set(_normalize(title).split()) if title else set()
    issues = []

    def issue(slot, level, code, message):
        issues.append({"slot": slot, "level": level, "code": code,
                       "message": message})

    phrases = list(phrases)
    if len(phrases) > MAX_SLOTS:
        issue(None, "error", "too_many_slots",
              "%d phrases given; KDP has %d backend slots."
              % (len(phrases), MAX_SLOTS))
    if len(phrases) < MAX_SLOTS:
        issue(None, "info", "unused_slots",
              "%d of %d slots used; empty slots are wasted discovery."
              % (len(phrases), MAX_SLOTS))

    seen_phrases = {}
    word_slots = {}
    for index, phrase in enumerate(phrases, start=1):
        text = phrase.strip()
        if not text:
            issue(index, "error", "empty", "Slot is empty.")
            continue
        if len(text) > MAX_SLOT_CHARS:
            issue(index, "warning", "too_long",
                  "%d characters; backend slots are commonly limited "
                  "to about %d characters - check the counter in the "
                  "KDP form." % (len(text), MAX_SLOT_CHARS))
        if "<" in text or ">" in text:
            issue(index, "error", "html", "HTML tags are not allowed.")
        if '"' in text or "'" in text or "“" in text:
            issue(index, "warning", "quotes",
                  "Quotes are ignored by Amazon search; remove them.")
        if any(ch in text for ch in ",;:"):
            issue(index, "warning", "punctuation",
                  "Commas/semicolons waste characters; use plain phrases.")
        normalized = _normalize(text)
        if normalized in seen_phrases:
            issue(index, "error", "duplicate_phrase",
                  "Duplicates slot %d." % seen_phrases[normalized])
        else:
            seen_phrases[normalized] = index
        words = normalized.split()
        if len(words) == 1:
            issue(index, "info", "single_word",
                  "Single word; a 3-5 word phrase usually matches more "
                  "specific searches.")
        for term in banned:
            if term and re.search(r"(^| )%s( |$)" % re.escape(term),
                                  normalized):
                issue(index, "error", "banned_term",
                      "Contains %r: subjective/temporary claims and "
                      "Amazon program names are against KDP metadata "
                      "rules." % term)
        if "kindle+" in text.lower():
            issue(index, "error", "banned_term",
                  "Contains 'kindle+': Amazon program names are "
                  "against KDP metadata rules.")
        wasted = [w for w in words if w in title_words and len(w) > 2]
        if wasted:
            issue(index, "warning", "word_in_title",
                  "Word(s) already in the title are indexed anyway: %s. "
                  "Use the slot for new terms." % ", ".join(sorted(set(wasted))))
        for word in set(words):
            word_slots.setdefault(word, []).append(index)
    for word, slots in sorted(word_slots.items()):
        if len(slots) >= 3 and len(word) > 2:
            issue(None, "info", "repeated_word",
                  "Word %r repeats in slots %s; repetition adds little."
                  % (word, ", ".join(str(s) for s in slots)))
    errors = sum(1 for i in issues if i["level"] == "error")
    warnings = sum(1 for i in issues if i["level"] == "warning")
    return {"title": title, "language": language, "slots": phrases,
            "issues": issues, "errors": errors, "warnings": warnings,
            "ok": errors == 0, "disclaimer": DISCLAIMER}


# ---------------------------------------------------------------------------
# Niche scoring from user-supplied inputs only
# ---------------------------------------------------------------------------
NICHE_WEIGHTS = {
    "demand": 0.30,
    "competition": 0.25,
    "reviews_barrier": 0.15,
    "price": 0.10,
    "difficulty": 0.10,
    "seasonality": 0.05,
    "series_potential": 0.05,
}


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _log_score(count: float, easy_at: float, hard_at: float) -> float:
    """100 at/below easy_at, 0 at/above hard_at, log-linear between."""
    if count <= easy_at:
        return 100.0
    if count >= hard_at:
        return 0.0
    span = math.log10(hard_at) - math.log10(easy_at)
    return _clamp(100.0 * (1 - (math.log10(count) - math.log10(easy_at)) / span))


def _price_score(price: float) -> float:
    """Paperback sweet spot roughly 6.99-14.99 (currency units)."""
    if price <= 0:
        raise ValueError("avg_price must be positive")
    if 6.99 <= price <= 14.99:
        return 100.0
    if price < 6.99:
        return _clamp(100.0 * price / 6.99)
    return _clamp(100.0 - (price - 14.99) * 4)


def niche_score(demand: float, competition: int, avg_price: float,
                avg_reviews: float, seasonality: float = 5.0,
                difficulty: float = 5.0,
                series_potential: float = 5.0) -> dict:
    """Transparent weighted score from *your* research numbers.

    demand / seasonality / difficulty / series_potential: your 0-10
    ratings (seasonality 10 = sells all year, difficulty 10 = hardest
    to produce well).  competition: number of search results you saw.
    avg_reviews: average review count of the top results you inspected.
    avg_price: average price of comparable books, in market currency.
    """
    for name, value in (("demand", demand), ("seasonality", seasonality),
                        ("difficulty", difficulty),
                        ("series_potential", series_potential)):
        if not 0 <= value <= 10:
            raise ValueError("%s must be between 0 and 10" % name)
    if competition < 0 or avg_reviews < 0:
        raise ValueError("competition and avg_reviews cannot be negative")

    subscores = {
        "demand": _clamp(demand * 10),
        "competition": _log_score(max(competition, 1), 100, 100000),
        "reviews_barrier": _log_score(max(avg_reviews, 0.1), 10, 1000),
        "price": _price_score(avg_price),
        "difficulty": _clamp(100 - difficulty * 10),
        "seasonality": _clamp(seasonality * 10),
        "series_potential": _clamp(series_potential * 10),
    }
    total = sum(subscores[key] * NICHE_WEIGHTS[key] for key in subscores)
    grade = ("A" if total >= 75 else "B" if total >= 60 else
             "C" if total >= 45 else "D" if total >= 30 else "E")
    explanation = [
        "demand %.0f/100 (your rating %.1f/10, weight 30%%)"
        % (subscores["demand"], demand),
        "competition %.0f/100 (%d results you counted; 100 at <=100, "
        "0 at >=100k, weight 25%%)" % (subscores["competition"], competition),
        "reviews barrier %.0f/100 (top results average %.0f reviews; "
        "100 at <=10, 0 at >=1000, weight 15%%)"
        % (subscores["reviews_barrier"], avg_reviews),
        "price %.0f/100 (average %.2f; sweet spot 6.99-14.99, weight 10%%)"
        % (subscores["price"], avg_price),
        "difficulty %.0f/100 (your rating %.1f/10, easier scores higher, "
        "weight 10%%)" % (subscores["difficulty"], difficulty),
        "seasonality %.0f/100 (10 = evergreen, weight 5%%)"
        % subscores["seasonality"],
        "series potential %.0f/100 (weight 5%%)"
        % subscores["series_potential"],
    ]
    warnings = []
    if competition >= 20000:
        warnings.append("Very crowded search results; differentiation "
                        "must be obvious on the cover thumbnail.")
    if avg_reviews >= 300:
        warnings.append("Top books carry hundreds of reviews; expect a "
                        "slow start without an audience or ads.")
    if seasonality <= 3:
        warnings.append("Highly seasonal: check the occasion calendar "
                        "and publish 60-90 days before the season.")
    if avg_price < 5.99:
        warnings.append("Low average price leaves little royalty after "
                        "printing costs; run the royalty estimate.")
    return {"score": round(total, 1), "grade": grade,
            "subscores": {k: round(v, 1) for k, v in subscores.items()},
            "weights": NICHE_WEIGHTS, "explanation": explanation,
            "warnings": warnings, "disclaimer": DISCLAIMER}


# ---------------------------------------------------------------------------
# Spanish seed phrases (examples to verify manually, not search data)
# ---------------------------------------------------------------------------
SPANISH_SEEDS = {
    "coloring-kids": [
        "libro para colorear para niños",
        "libro para colorear para niñas",
        "cuaderno para colorear animales",
        "libro para colorear de dinosaurios",
        "libro para colorear unicornios",
        "libro de colorear navidad niños",
        "libro para colorear halloween niños",
    ],
    "activity-kids": [
        "libro de actividades para niños de 4 a 8 años",
        "cuaderno de actividades preescolar",
        "libro de pasatiempos para niños",
        "sopas de letras para niños",
        "laberintos para niños",
        "actividades para niños en vacaciones",
        "libro de juegos para niños viaje",
    ],
    "coloring-adults": [
        "libro para colorear para adultos relajante",
        "mandalas para colorear adultos",
        "libro para colorear antiestrés",
    ],
    "learning": [
        "cuaderno para aprender a escribir letras",
        "libro para aprender los números niños",
        "actividades de matemáticas para niños",
        "cuaderno de caligrafía para niños",
    ],
}


def spanish_seeds(category: Optional[str] = None) -> dict:
    if category is not None and category not in SPANISH_SEEDS:
        raise ValueError("unknown category %r (choose from %s)"
                         % (category, ", ".join(sorted(SPANISH_SEEDS))))
    seeds = ({category: SPANISH_SEEDS[category]} if category
             else dict(SPANISH_SEEDS))
    return {"language": "es", "seeds": seeds,
            "vocabulary_notes": [
                {"concept": c, "spain": es, "mexico": mx}
                for c, es, mx in SPANISH_VOCABULARY_NOTES],
            "note": ("Seed phrases only - NOT search-volume data. Type "
                     "each into amazon.es and amazon.com.mx search and "
                     "note the autocomplete suggestions yourself; ES and "
                     "MX vocabulary differs (see notes).")}


# ---------------------------------------------------------------------------
# Extras: royalty estimate + pre-publish metadata checklist
# ---------------------------------------------------------------------------

def royalty_estimate(price: float, print_cost: float,
                     rate: float = 0.60) -> dict:
    """KDP paperback royalty = rate x list price - printing cost.

    Verified 2027-01-01 (Paperback Royalty, G201834330): on Amazon
    marketplaces the rate is 50% at/below a per-marketplace list-price
    threshold and 60% at/above it (e.g. US 9.98/9.99 USD, euro stores
    9.98/9.99 EUR, UK 7.98/7.99 GBP, JP 999/1000 JPY, PL 39/40 PLN,
    SE 109/110 SEK); Expanded Distribution pays 40%.  Pass the rate
    that applies to your price/marketplace/channel - the 0.60 default
    is NOT universal.  ``print_cost`` must come from KDP's own
    calculator for your trim, page count, ink and marketplace;
    PrintGuard does not know it.
    """
    if price <= 0 or print_cost < 0:
        raise ValueError("price must be positive and print_cost >= 0")
    if not 0 < rate <= 1:
        raise ValueError("rate must be between 0 and 1")
    royalty = rate * price - print_cost
    return {"price": price, "print_cost": print_cost, "rate": rate,
            "royalty_per_copy": round(royalty, 2),
            "break_even_price": round(print_cost / rate, 2),
            "note": ("Estimate at the %.0f%% rate you selected. KDP "
                     "paperback rates are 50%% at/below and 60%% "
                     "at/above a per-marketplace price threshold "
                     "(e.g. 9.99 USD/EUR), and 40%% for Expanded "
                     "Distribution - verify rate and print cost in "
                     "your KDP dashboard (verified 2027-01-01)."
                     % (rate * 100))}


METADATA_CHECKLIST = [
    "Title/subtitle: main keyword phrase + who it is for (age range), "
    "no subjective or temporary claims.",
    "Up to 7 backend keywords/short phrases, within the form's "
    "character limit (~50/slot commonly reported), no words repeated "
    "from title/categories (run: printguard market keywords).",
    "Categories: choose up to 3 of the most specific categories "
    "available for your primary marketplace/audience in title setup.",
    "Description: benefit first, contents list, page count/size, "
    "age range; simple HTML only (<b>, <br>, lists).",
    "Cover thumbnail test: title readable at small size, one clear "
    "subject, contrast against competing covers.",
    "A+ Content (if eligible): comparison chart / inside pages, "
    "no pricing or review quotes.",
    "Series page: consistent series title across volumes if planned.",
    "Seasonal timing: published 60-90 days before the occasion "
    "(run: printguard market calendar).",
    "Proof copy ordered and checked before announcing (bleed, margins, "
    "spine) - run printguard check on the final PDF first.",
    "Price checked against comparable books in each marketplace "
    "currency, not just converted from USD.",
]
