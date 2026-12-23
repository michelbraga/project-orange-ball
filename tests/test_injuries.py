"""Lesões da ESPN: nomes, dias de jogo e o formato lido pelo site."""
import datetime as dt

from pipeline.injuries import OPEN, build, norm


def inj(name, status, back, part="Knee"):
    return {"athlete": {"displayName": name}, "status": status, "details": {"type": part, "returnDate": back}}


def test_names_match_despite_accents_and_suffixes():
    assert norm("Luka Dončić") == norm("Luka Doncic")
    assert norm("Jimmy Butler III") == norm("Jimmy Butler")
    assert norm("Nickeil Alexander-Walker") == norm("Nickeil Alexander Walker")


def test_open_ended_comment_marks_the_date_as_a_minimum():
    for text, hit in (("remains without a firm timetable to return.", True), ("should be considered week-to-week", True), ("there is still no timetable", True),
                      ("can be considered out indefinitely", True), ("The timeline for a return is likely to keep him out", False), ("is progressing well", False)):
        assert bool(OPEN.search(text)) == hit, text


def test_build_uses_east_coast_days_and_skips_unknown_players():
    now = dt.datetime(2026, 12, 23, 18, tzinfo=dt.timezone.utc)
    # 02:00 UTC do dia 27 ainda é dia 26 na costa leste
    days = ("2026-12-20T23:00Z", "2026-12-23T23:00Z", "2026-12-27T02:00Z", "2026-12-29T23:00Z")
    team = {"id": "19", "injuries": [inj("A B Jr.", "Out", "2026-12-29", "Ankle"), inj("X Y", "Out", "2026-12-29"),
                                     inj("C D", "Day-To-Day", "2026-12-23", "Algo Novo"), inj("E F", "Out", None)]}
    data, missing = build({"injuries": [team]}, {"19": {"events": [{"date": d} for d in days]}},
                          {"a b": {"1"}, "c d": {"2"}, "e f": {"3"}}, now)
    assert data["jogadores"] == {"1": {"status": "fora", "lesao": "tornozelo", "retorno": "2026-12-29", "time": "19"},
                                 "2": {"status": "duvida", "lesao": "", "retorno": "2026-12-23", "time": "19"}}
    assert missing == ["X Y"]
    assert data["agenda"]["19"] == ["2026-12-23", "2026-12-26", "2026-12-29"] and data["fim"] == "2026-12-29"
