"""Tests for the optional offline market-research companion."""

import json
from datetime import date

import pytest

from printguard import market
from printguard.cli import main


def test_markets_cover_kdp_storefronts():
    rows = market.list_markets()
    codes = {row["code"] for row in rows}
    # Union of the 13 Kindle eBook and 14 paperback storefronts
    # (verified 2027-01-01); the two sets differ.
    assert codes == {"US", "UK", "DE", "FR", "ES", "IT", "NL", "IE",
                     "BE", "PL", "SE", "JP", "BR", "CA", "MX", "AU",
                     "IN"}
    assert sum(r["ebook"] for r in rows) == 13
    assert sum(r["paperback"] for r in rows) == 14
    es = market.market_info("es")
    assert es["domain"] == "amazon.es" and es["currency"] == "EUR"
    assert es["ebook"] and es["paperback"]
    assert market.market_info("MX")["currency"] == "MXN"
    assert not market.market_info("MX")["paperback"]  # eBook only
    assert not market.market_info("PL")["ebook"]      # paperback only
    with pytest.raises(ValueError):
        market.market_info("XX")


def test_easter_computus():
    assert market.easter_sunday(2027) == date(2027, 3, 28)
    assert market.easter_sunday(2026) == date(2026, 4, 5)


def test_spanish_calendar_has_reyes_and_book_day():
    result = market.occasion_calendar("ES", 2027)
    by_name = {occ["name"]: occ for occ in result["occasions"]}
    reyes = by_name["Epiphany / Three Kings"]
    assert reyes["date"] == "2027-01-06"
    # 60-90 day publish-by range before 6 January.
    assert reyes["publish_by_latest"] == "2026-11-07"
    assert reyes["publish_by_early"] == "2026-10-08"
    assert by_name["World Book Day / Sant Jordi"]["date"] == "2027-04-23"
    # Spain: Mother's Day first Sunday of May 2027 = 2 May.
    assert by_name["Mother's Day (ES)"]["date"] == "2027-05-02"
    # Father's Day 19 March, not June.
    assert by_name["Father's Day (ES/IT)"]["date"] == "2027-03-19"
    dates = [occ["date"] for occ in result["occasions"]]
    assert dates == sorted(dates)


def test_movable_and_variant_dates():
    us = {o["name"]: o for o in market.occasion_calendar("US", 2027)["occasions"]}
    assert us["Mother's Day"]["date"] == "2027-05-09"      # 2nd Sun May
    assert us["Father's Day"]["date"] == "2027-06-20"      # 3rd Sun Jun
    assert us["Thanksgiving (US)"]["date"] == "2027-11-25"  # 4th Thu Nov
    assert us["Easter"]["date"] == "2027-03-28"
    uk = {o["name"]: o for o in market.occasion_calendar("UK", 2027)["occasions"]}
    assert uk["Mothering Sunday (UK/IE)"]["date"] == "2027-03-07"  # Easter-21d
    # France: last Sunday of May, moved to first Sunday of June when
    # that Sunday is Pentecost (e.g. 2034: Pentecost = 28 May).
    fr27 = {o["name"]: o for o in market.occasion_calendar("FR", 2027)["occasions"]}
    assert fr27["Mother's Day (FR)"]["date"] == "2027-05-30"
    fr34 = {o["name"]: o for o in market.occasion_calendar("FR", 2034)["occasions"]}
    assert fr34["Mother's Day (FR)"]["date"] == "2034-06-04"
    mx = {o["name"]: o for o in market.occasion_calendar("MX", 2027)["occasions"]}
    assert mx["Mother's Day (MX)"]["date"] == "2027-05-10"
    assert mx["Day of the Dead"]["window_end"] == "2027-11-02"
    br = {o["name"]: o for o in market.occasion_calendar("BR", 2027)["occasions"]}
    assert "Valentine's Day" not in br
    assert br["Dia dos Namorados (BR)"]["date"] == "2027-06-12"
    de = {o["name"]: o for o in market.occasion_calendar("DE", 2027)["occasions"]}
    assert de["Ascension / Father's Day (DE)"]["date"] == "2027-05-06"


def test_calendar_lead_days_and_validation():
    result = market.occasion_calendar("ES", 2027, lead_days=45)
    halloween = [o for o in result["occasions"]
                 if o["name"] == "Halloween"][0]
    assert halloween["publish_by_early"] == "2027-09-16"
    assert halloween["publish_by_latest"] == "2027-09-16"
    with pytest.raises(ValueError):
        market.occasion_calendar("ES", 1999)
    with pytest.raises(ValueError):
        market.occasion_calendar("ES", 2027, lead_days=400)


def test_keyword_validator_happy_path():
    result = market.validate_keywords(
        "Dinosaur Coloring Book for Kids",
        ["activity book ages 4-8", "preschool workbook tracing",
         "gift for boys and girls", "travel activity fun",
         "mazes puzzles games", "early learning workbook",
         "rainy day activities"])
    assert result["ok"] and result["errors"] == 0


def test_keyword_validator_flags_problems():
    result = market.validate_keywords(
        "Best Coloring Book",
        ["best coloring book", "coloring book", "x" * 60,
         '"quoted phrase"', "<b>html</b>", "free shipping gift",
         "dup phrase", "dup phrase"])
    codes = {issue["code"] for issue in result["issues"]}
    assert not result["ok"]
    assert {"too_many_slots", "too_long", "quotes", "html",
            "banned_term", "duplicate_phrase",
            "word_in_title"} <= codes


def test_keyword_validator_spanish_banned_terms():
    result = market.validate_keywords(
        "Libro para colorear",
        ["el mejor libro gratis", "actividades para niños"],
        language="es")
    banned = [i for i in result["issues"] if i["code"] == "banned_term"]
    assert banned and not result["ok"]


def test_niche_score_transparent_and_bounded():
    good = market.niche_score(demand=8, competition=800, avg_price=9.99,
                              avg_reviews=25, seasonality=9,
                              difficulty=4, series_potential=8)
    bad = market.niche_score(demand=3, competition=90000, avg_price=4.99,
                             avg_reviews=800, seasonality=2,
                             difficulty=9, series_potential=1)
    assert 0 <= bad["score"] < good["score"] <= 100
    assert good["grade"] in ("A", "B")
    assert set(good["subscores"]) == set(market.NICHE_WEIGHTS)
    assert abs(sum(market.NICHE_WEIGHTS.values()) - 1.0) < 1e-9
    assert "no Amazon" in good["disclaimer"]
    assert any("crowded" in w for w in bad["warnings"])
    with pytest.raises(ValueError):
        market.niche_score(demand=11, competition=1, avg_price=9.99,
                           avg_reviews=1)


def test_spanish_seeds_are_labeled_examples():
    result = market.spanish_seeds("coloring-kids")
    assert "libro para colorear para niños" in result["seeds"]["coloring-kids"]
    assert "NOT search-volume data" in result["note"]
    assert result["vocabulary_notes"]
    with pytest.raises(ValueError):
        market.spanish_seeds("nope")


def test_royalty_estimate():
    result = market.royalty_estimate(price=9.99, print_cost=3.20)
    assert result["royalty_per_copy"] == pytest.approx(2.79, abs=0.01)
    assert result["break_even_price"] == pytest.approx(5.33, abs=0.01)
    assert "50%" in result["note"] and "40%" in result["note"]
    low = market.royalty_estimate(price=8.00, print_cost=3.20, rate=0.50)
    assert low["royalty_per_copy"] == pytest.approx(0.80, abs=0.01)
    with pytest.raises(ValueError):
        market.royalty_estimate(price=0, print_cost=1)


def test_cli_market_commands(capsys):
    assert main(["market", "calendar", "--market", "ES",
                 "--year", "2027"]) == 0
    out = capsys.readouterr().out
    assert "Día de Reyes" in out and "publish by" in out

    assert main(["market", "calendar", "--market", "MX", "--year",
                 "2027", "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["market"]["code"] == "MX"

    assert main(["market", "keywords", "--title", "Coloring Book",
                 "activity ages 4-8"]) == 0
    capsys.readouterr()
    assert main(["market", "keywords", "--lang", "es",
                 "libro gratis"]) == 1
    capsys.readouterr()

    assert main(["market", "niche", "--demand", "8", "--competition",
                 "800", "--avg-price", "9.99", "--avg-reviews",
                 "25"]) == 0
    assert "Niche score" in capsys.readouterr().out

    assert main(["market", "markets"]) == 0
    assert "amazon.es" in capsys.readouterr().out
    assert main(["market", "seeds", "--category", "activity-kids"]) == 0
    assert "sopas de letras" in capsys.readouterr().out
    assert main(["market", "royalty", "--price", "9.99",
                 "--print-cost", "3.20"]) == 0
    capsys.readouterr()
    assert main(["market", "checklist"]) == 0
    capsys.readouterr()
    assert main(["market", "calendar", "--market", "XX",
                 "--year", "2027"]) == 2
    capsys.readouterr()
    assert main(["market"]) == 2
    capsys.readouterr()
