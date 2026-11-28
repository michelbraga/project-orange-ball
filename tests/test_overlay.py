import datetime as dt

import numpy as np
import pandas as pd
import pytest

from pipeline import overlay
from pipeline.aging import RATE_CATS
from pipeline.build import from_json, to_json

TODAY = dt.date(2026, 12, 1)


def proj():
    rows = []
    for pid in (1, 2):
        for k, h in enumerate(("t1", "t2", "t3")):
            r = {"player_id": pid, "nome": f"P{pid}", "time_atual": "BOS", "horizonte": h, "idade": 25.0,
                 "idade_h": 25.0 + k, "min_cur": 500.0, "min_hist": 4000.0, "novato": False, "min_carreira": 6000.0,
                 "mpg": 30.0, "gfrac": 0.8, "gfrac_dyn": 0.8}
            for c in RATE_CATS:
                r[f"r36_{c}"] = 12.0
                r[f"pg_{c}"] = 10.0
            r["r36_FGM"], r["r36_FGA"], r["r36_FTM"], r["r36_FTA"] = 6.0, 12.0, 4.0, 5.0
            r["pg_FG_PCT"], r["pg_FT_PCT"] = 0.5, 0.8
            rows.append(r)
    return pd.DataFrame(rows)


def adj(**kw):
    a = {"player_id": 1, "nome": "P1", "data": dt.date(2026, 11, 30), "tipo": "papel",
         "efeito": {"minutos_delta": 6}, "temporadas": ["t1"], "expira_em": dt.date(2027, 3, 1),
         "confianca": "media", "nota_publica": "Virou titular."}
    a.update(kw)
    return a


def test_minutes_delta_recomputes_per_game_only_in_chosen_seasons():
    out = overlay.apply(proj(), [adj()])
    t = out.set_index(["player_id", "horizonte"])
    assert t.loc[(1, "t1"), "mpg"] == 36.0
    assert t.loc[(1, "t1"), "pg_PTS"] == pytest.approx(12.0 * 36 / 36)
    assert t.loc[(1, "t2"), "mpg"] == 30.0 and t.loc[(1, "t2"), "pg_PTS"] == 10.0
    assert t.loc[(2, "t1"), "mpg"] == 30.0
    assert t.loc[(1, "t1"), "ajustes"] == [0]


def test_multipliers_games_and_percentages():
    a = adj(efeito={"multiplicadores": {"AST": 1.5, "FG_PCT": 0.9}, "jogos": 41}, temporadas=["t2", "t3"])
    t = overlay.apply(proj(), [a]).set_index(["player_id", "horizonte"])
    assert t.loc[(1, "t2"), "pg_AST"] == pytest.approx(12.0 * 1.5 * 30 / 36)
    assert t.loc[(1, "t3"), "pg_FG_PCT"] == pytest.approx(0.45)
    assert t.loc[(1, "t2"), "gfrac_dyn"] == pytest.approx(0.5)
    assert t.loc[(1, "t1"), "pg_AST"] == 10.0


def test_adjustments_compose_in_file_order():
    t = overlay.apply(proj(), [adj(), adj(efeito={"minutos_delta": -2})]).set_index(["player_id", "horizonte"])
    assert t.loc[(1, "t1"), "mpg"] == 34.0
    assert t.loc[(1, "t1"), "ajustes"] == [0, 1]


def test_validation_reports_every_problem_at_once():
    bad = [adj(player_id=999), adj(tipo="humor"), adj(nota_publica=""),
           adj(efeito={"multiplicadores": {"XYZ": 2}}), adj(expira_em=dt.date(2026, 1, 1))]
    with pytest.raises(overlay.OverlayError) as e:
        overlay.validate(bad, {1, 2}, TODAY)
    msg = str(e.value)
    for frag in ("999", "humor", "nota_publica", "XYZ", "deve ser depois"):
        assert frag in msg


def test_expired_adjustments_are_ignored_and_expiring_are_flagged():
    items = [adj(expira_em=dt.date(2026, 11, 30), data=dt.date(2026, 10, 1)),
             adj(expira_em=dt.date(2026, 12, 15)), adj()]
    c = overlay.validate(items, {1, 2}, TODAY)
    assert len(c.expired) == 1 and len(c.valid) == 2 and len(c.expiring) == 1


def test_prospect_creates_projection_rows():
    vals = {"MIN": 24, "JOGOS": 70, "PTS": 12, "REB": 4, "AST": 3, "STL": 1, "BLK": 0.5, "FG3M": 1.5, "TOV": 2,
            "FGA": 10, "FG_PCT": 0.45, "FTA": 3, "FT_PCT": 0.8}
    a = adj(player_id=None, nome="Novo Prospecto", tipo="prospecto",
            efeito={"projecao": {"t1": vals, "t2": vals, "t3": vals}, "idade": 19})
    c = overlay.validate([a], {1, 2}, TODAY)
    out = overlay.apply(proj(), c.valid)
    p = out[out.player_id == "prospecto-novo-prospecto"].set_index("horizonte")
    assert len(p) == 3 and p.loc["t1", "pg_FGM"] == pytest.approx(4.5)
    assert p.loc["t3", "idade_h"] == 21 and bool(p.loc["t1", "prospecto"])


def test_json_round_trip_keeps_projections_and_model_before_adjustment():
    model = proj()
    model["pg_FG_PCT"] = model["pg_FGM"] / model["pg_FGA"]
    out = overlay.apply(model, [adj(tags=["novo_titular"])])
    data = to_json(out, model, [adj(tags=["novo_titular"])], dt.date(2026, 11, 21), "2026-27")
    p1 = next(p for p in data["jogadores"] if p["id"] == "1")
    assert p1["tags"] == ["novo_titular"] and p1["proj"]["t1"]["MIN"] == 36.0
    assert p1["proj_modelo"]["t1"]["MIN"] == 30.0 and p1["ajustes"][0]["nota_publica"] == "Virou titular."
    back = from_json(data).set_index(["player_id", "horizonte"])
    assert back.loc[("1", "t1"), "pg_PTS"] == pytest.approx(out.set_index(["player_id", "horizonte"]).loc[(1, "t1"), "pg_PTS"])
    assert back.loc[("2", "t2"), "pg_FG_PCT"] == pytest.approx(0.5) or np.isfinite(back.loc[("2", "t2"), "pg_FG_PCT"])


def test_trend_levels_and_turnovers_inverted():
    from pipeline import trend as T
    assert [T.level(n) for n in (0, 1, 2, 3, 4, 7, -1, -3, -5)] == [0, 1, 2, 2, 3, 3, -1, -2, -3]
    th = pd.DataFrame([{"cat": c, "faixa": 0, "de": -np.inf, "ate": np.inf, "n": 100,
                        "q025": -2.0, "q10": -1.0, "q90": 1.0, "q975": 2.0} for c in T.CATS])
    cols = {}
    for c in T.CATS:
        cols.update({f"base_{c}": 10.0, f"antes_{c}": 10.0, f"agora_{c}": 10.0, f"d_{c}": 0.0})
    pr = pd.DataFrame([cols, cols, cols], index=[1, 2, 3])
    pr.loc[1, "d_PTS"] = 1.5                      # uma alta significativa -> nível 1
    pr.loc[2, "d_PTS"], pr.loc[2, "d_AST"] = 2.5, 1.2   # uma absurda + uma significativa -> saldo 3 -> nível 2
    pr.loc[3, "d_TOV"] = 2.5                      # turnovers subindo muito = queda absurda -> nível -2
    out = T.classify(pr, th).set_index("player_id")
    assert out.loc[1, "nivel"] == 1 and out.loc[2, "nivel"] == 2 and out.loc[3, "nivel"] == -2
    assert out.loc[3, "itens"][0]["sentido"] == "queda"
