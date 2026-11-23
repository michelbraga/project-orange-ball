import numpy as np
import pandas as pd
import pytest

from pipeline.aging import AGES, RATE_CATS
from pipeline.project import Params, _advance, _age_factor, project


def flat_curves(ratio=1.0, alpha=0.0, beta=1.0):
    c = pd.DataFrame(index=pd.Index(AGES, name="idade"))
    for cat in RATE_CATS:
        c[f"ratio_{cat}"] = ratio
    for n in ("mpg", "gfrac"):
        c[f"d_{n}"] = 0.0
        c[f"alpha_{n}"] = alpha
        c[f"beta_{n}"] = beta
    c["alpha_gfrac_r"], c["beta_gfrac_r"], c["gamma_gfrac_r"] = alpha, beta, 0.0
    for b in range(5):
        c[f"d_mpg_b{b}"] = 0.0
    return c


def test_age_factor_multiplies_each_year():
    c = flat_curves()
    c.loc[25, "ratio_PTS"] = 1.10   # 25 -> 26
    c.loc[26, "ratio_PTS"] = 0.90   # 26 -> 27
    f = _age_factor(c, "ratio_PTS", pd.Series([25.0, 25.0, 26.0, 27.0]), pd.Series([26.0, 27.0, 27.0, 27.0]), True)
    assert f.tolist() == pytest.approx([1.10, 0.99, 0.90, 1.0])


def test_advance_linear_transition():
    c = flat_curves(alpha=2.0, beta=0.5)
    x = _advance(c, "mpg", pd.Series([30.0, 30.0]), pd.Series([25.0, 25.0]), pd.Series([1, 2]), "linear")
    assert x.tolist() == pytest.approx([17.0, 10.5])   # 2 + 0.5*30 ; 2 + 0.5*17


def _season(pid, start, idade, gp=70, mpg=30.0, per36=None, sg=82):
    per36 = per36 or {}
    mins = gp * mpg
    row = {"player_id": pid, "season": f"{start}-{str(start + 1)[-2:]}", "season_start": start, "nome": f"P{pid}",
           "time_atual": "BOS", "idade": float(idade), "gp": gp, "min": mins, "season_games": sg,
           "gp_blow": 0, "min_blow": 0.0, "liga_blow": 0.2}
    for c in RATE_CATS:
        row[c] = per36.get(c, 10.0) * mins / 36
        row[f"{c}_min"] = mins
    return row


def test_project_constant_player_without_regression_or_aging():
    hist = pd.DataFrame([_season(1, y, 25 + (y - 2020), per36={"PTS": 24.0}) for y in (2020, 2021, 2022)]
                        + [_season(2, y, 27, per36={"PTS": 12.0}) for y in (2022,)])
    p = Params(k_mult=0.0, k_mpg=0.0, k_gfrac=0.0)
    out = project(hist, 2023, p, flat_curves()).set_index(["player_id", "horizonte"])
    assert out.loc[(1, "t1"), "r36_PTS"] == pytest.approx(24.0)
    assert out.loc[(1, "t1"), "mpg"] == pytest.approx(30.0)
    assert out.loc[(1, "t1"), "pg_PTS"] == pytest.approx(20.0)
    assert out.loc[(1, "t1"), "gfrac"] == pytest.approx(70 / 82)
    assert out.loc[(1, "t3"), "idade_h"] == 30          # 28 na temporada 2023, +2


def test_project_regresses_small_samples_toward_mean():
    hist = pd.DataFrame([_season(1, 2022, 25, gp=70, per36={"STL": 1.0}),
                         _season(2, 2022, 25, gp=2, mpg=10, per36={"STL": 5.0})])
    out = project(hist, 2023, Params(), flat_curves()).set_index(["player_id", "horizonte"])
    # 20 minutos com 5 roubos/36 não podem virar projeção de 5: a regressão puxa para a média da liga
    assert out.loc[(2, "t1"), "r36_STL"] < 2.0


def test_advance_banded_uses_band_of_current_minutes():
    c = flat_curves()
    c.loc[22, "d_mpg_b0"] = 5.0    # reserva (< 16 min) aos 22
    c.loc[22, "d_mpg_b4"] = -1.0   # 33+ min aos 22
    x = _advance(c, "mpg", pd.Series([10.0, 36.0]), pd.Series([22.0, 22.0]), pd.Series([1, 1]), "banded")
    assert x.tolist() == pytest.approx([15.0, 35.0])


def test_rookie_regresses_more():
    hist = pd.DataFrame([_season(1, 2022, 25, per36={"PTS": 15.0}),
                         _season(2, 2023, 20, gp=10, mpg=30, per36={"PTS": 30.0})])
    base = project(hist, 2023, Params(), flat_curves()).set_index(["player_id", "horizonte"])
    strong = project(hist, 2023, Params(k_rookie_mult=4.0), flat_curves()).set_index(["player_id", "horizonte"])
    assert base.loc[(2, "t1"), "novato"]
    assert strong.loc[(2, "t1"), "r36_PTS"] < base.loc[(2, "t1"), "r36_PTS"] < 30.0


def test_neutral_minutes_moves_blowout_share_to_league():
    from pipeline.project import neutral_minutes
    # 70 jogos: 50 normais a 36 min e 20 blowouts a 30 min; liga com 20% de blowouts
    h = pd.DataFrame([{"gp": 70, "min": 50 * 36 + 20 * 30, "gp_blow": 20, "min_blow": 600.0, "liga_blow": 0.2}])
    ratio = pd.Series(30 / 36, index=range(5))
    m = neutral_minutes(h, ratio, keep=0.0) / 70
    assert m.iloc[0] == pytest.approx(0.8 * 36 + 0.2 * 30, abs=0.01)
    assert neutral_minutes(h, ratio, keep=1.0).iloc[0] / 70 == pytest.approx((50 * 36 + 20 * 30) / 70, abs=0.01)
