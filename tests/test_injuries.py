"""Lesões da ESPN: nomes, dias de jogo e o formato lido pelo site."""
import datetime as dt

import pytest

from pipeline.injuries import OPEN, OWN, apply_own, build, norm, read_own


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


def own(**k):
    return {"player_id": 1, "nome": "A B", "retorno": dt.date(2027, 1, 20), "previsao": "fim de janeiro", "fonte": "Jornal", "link": "https://x.com/a",
            "publicado": dt.date(2026, 12, 23), "expira_em": dt.date(2027, 1, 10)} | k


@pytest.mark.parametrize("item, status, espn, today, used", [
    (own(), "fora", "2026-12-28", "2026-12-23", True),
    (own(), "fora", "2026-12-28", "2027-01-10", True),
    (own(), "fora", "2026-12-28", "2027-01-11", False),          # venceu
    (own(), "duvida", "2026-12-28", "2026-12-23", False),        # voltou antes do previsto
    (own(), "fora", "2027-10-01", "2026-12-23", False),          # a ESPN tem notícia pior
    (own(retorno=dt.date(2026, 12, 22)), "fora", "2026-12-28", "2026-12-23", False),
    (own(player_id=9), "fora", "2026-12-28", "2026-12-23", False)])
def test_own_date_replaces_espn_only_while_it_is_the_better_news(item, status, espn, today, used):
    data = {"jogadores": {"1": {"status": status, "lesao": "", "retorno": espn, "time": "19", "sem_prazo": True}}}
    apply_own(data, [item], dt.date.fromisoformat(today))
    p = data["jogadores"]["1"]
    assert p["retorno"] == ("2027-01-20" if used else espn)
    assert ("imprensa" in p) == used and ("sem_prazo" in p) != used


def test_own_list_reports_every_problem():
    with pytest.raises(ValueError) as e:
        read_own("- {player_id: 1, nome: A, retorno: amanhã, previsao: x, fonte: y, link: 'http://a', publicado: 2026-12-23, expira_em: 2027-01-10}\n- {nome: B}")
    assert "retorno precisa ser uma data" in str(e.value) and "https" in str(e.value) and "item 2 (B): falta player_id" in str(e.value)
    assert read_own("") == []


def test_published_own_list_is_valid():
    read_own(OWN.read_text(encoding="utf-8"))
