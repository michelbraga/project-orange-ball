"""Estatísticas da temporada por janela, nota do time titular e confronto (CLAUDE.md, seção 24)."""
import json
from pathlib import Path

import pandas as pd
import pytest
from py_mini_racer import MiniRacer

from pipeline.season import STATS, build

ROOT = Path(__file__).resolve().parents[1]
BASE = {"PTS": 15, "REB": 6, "AST": 4, "STL": 1, "BLK": .6, "FG3M": 1.6, "TOV": 2, "FGM": 5.5, "FGA": 12, "FTM": 2.6, "FTA": 3.3}


@pytest.fixture(scope="module")
def ctx():
    c = MiniRacer()
    for f in ("value.js", "matchup.js"):
        c.eval((ROOT / "site" / f).read_text(encoding="utf-8"))
    return c


def call(ctx, expr):
    return json.loads(ctx.eval(f"JSON.stringify({expr})"))


def compare(ctx, a, b, cats="OBValue.ALL_CATS"):
    return call(ctx, f"OBMatchup.compare({json.dumps([a] * 6)},{json.dumps([b] * 6)},{cats})")


def test_equal_teams_are_even(ctx):
    r = compare(ctx, BASE, BASE)
    assert abs(r["win"] - r["loss"]) < 0.04
    for c in r["cats"].values():
        assert c["win"] == pytest.approx(c["loss"], abs=1e-6)
        assert c["win"] + c["tie"] + c["loss"] == pytest.approx(1)


def test_better_stat_helps_and_turnovers_are_inverted(ctx):
    r = compare(ctx, {**BASE, "PTS": 20, "TOV": 3}, BASE)
    assert r["cats"]["PTS"]["win"] > .8
    assert r["cats"]["TOV"]["win"] < .3
    assert r["cats"]["REB"]["win"] == pytest.approx(r["cats"]["REB"]["loss"], abs=1e-6)


def test_single_category_round_equals_category_chance(ctx):
    r = compare(ctx, {**BASE, "PTS": 17}, BASE, '["PTS"]')
    assert r["win"] == pytest.approx(r["cats"]["PTS"]["win"], abs=0.02)


def test_score_extremes(ctx):
    great = {k: v * (0.5 if k == "TOV" else 2) for k, v in BASE.items()} | {"FGM": 14, "FTM": 6.2}
    awful = {k: v * (2 if k == "TOV" else 0.3) for k, v in BASE.items()} | {"FGM": 1, "FTM": .4}
    ref = json.dumps([BASE] * 6)
    s = [call(ctx, f"OBMatchup.score({json.dumps([t] * 6)},{ref},OBValue.ALL_CATS).score") for t in (great, BASE, awful)]
    assert s[0] > 95 and 45 < s[1] < 55 and s[2] < 5


def test_score_is_a_best_of_five(ctx):
    assert call(ctx, "[0, .5, 1].map(OBMatchup.bestOf5)") == pytest.approx([0, .5, 1])
    p = .7
    brute = sum(p**3 * (1 - p)**k * m for k, m in ((0, 1), (1, 3), (2, 6)))     # vence em 3, 4 ou 5 rodadas
    assert call(ctx, f"OBMatchup.bestOf5({p})") == pytest.approx(brute)
    good = json.dumps([{**BASE, "PTS": 18}] * 6)
    r = call(ctx, f"OBMatchup.score({good},{json.dumps([BASE] * 6)},OBValue.ALL_CATS)")
    one = r["result"]["win"] + r["result"]["tie"] / 2
    assert r["score"] / 100 > one > .5


def test_team_without_free_throws_does_not_break(ctx):
    r = compare(ctx, {**BASE, "FTM": 0, "FTA": 0}, BASE)
    assert all(c["win"] == c["win"] and c["win"] is not None for c in r["cats"].values())


def test_rank_season_matches_dynasty_with_only_this_season(ctx):
    """Com o peso todo em t1, o ranking dynasty e o de uma temporada só são a mesma conta."""
    data = json.loads((ROOT / "site/data/current.json").read_text(encoding="utf-8"))["jogadores"]
    ctx.eval(f"globalThis.P = {json.dumps(data)}")
    a = call(ctx, "OBValue.rank(P, {horizonWeights:[1,0,0]}).map(r => [r.id, r.valor_dynasty])")
    b = call(ctx, "OBValue.rankSeason(P.map(p => Object.assign({id:p.id}, p.proj.t1)), {}).map(r => [r.id, r.valor])")
    assert [x[0] for x in a] == [x[0] for x in b]
    assert [x[1] for x in a] == pytest.approx([x[1] for x in b])


def logs():
    rows = []
    for i, (day, mins, pts) in enumerate([("2026-11-01", 30, 10), ("2026-12-01", 30, 20), ("2026-12-20", 30, 30), ("2026-12-22", 0, 0)]):
        rows.append({"PLAYER_ID": 1, "PLAYER_NAME": "A", "TEAM_ABBREVIATION": "BOS", "GAME_ID": str(i), "GAME_DATE": day,
                     "MATCHUP": "BOS vs. NYK", "WL": "W", **{s: 0 for s in STATS}, "MIN": mins, "PTS": pts})
    return pd.DataFrame(rows)


def test_windows_and_games_without_playing():
    d = build(logs(), "2026-27", {"1": 25})
    p = d["jogadores"][0]
    assert d["data_corte"] == "2026-12-22" and p["jogos_time"] == 4
    assert (p["temporada"]["J"], p["temporada"]["PTS"]) == (3, 20)     # o jogo com 0 minuto não entra na média
    assert (p["mes"]["J"], p["mes"]["PTS"]) == (2, 25)
    assert (p["semana"]["J"], p["semana"]["PTS"]) == (1, 30)
    assert p["ultimo"]["data"] == "2026-12-20" and p["jogo"]["PTS"] == 30
    assert p["fora"] == 1                                              # o time jogou uma vez depois do último jogo dele
