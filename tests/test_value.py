import numpy as np
import pandas as pd
import pytest

from pipeline.value import League, category_z, dynasty, season_value

CATS = ["PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV"]


def players(n=40, seed=0, gfrac=0.8):
    rng = np.random.default_rng(seed)
    df = pd.DataFrame({f"pg_{c}": rng.uniform(0.5, 20, n) for c in CATS}, index=pd.Index(range(n), name="player_id"))
    df["pg_FGA"] = rng.uniform(5, 20, n)
    df["pg_FGM"] = df["pg_FGA"] * rng.uniform(0.4, 0.6, n)
    df["pg_FTA"] = rng.uniform(1, 8, n)
    df["pg_FTM"] = df["pg_FTA"] * rng.uniform(0.6, 0.9, n)
    df["mpg"] = rng.uniform(15, 36, n)
    df["gfrac"] = gfrac
    return df


def small_league(**kw):
    return League(teams=4, roster=5, starters=3, **kw)   # pool 20, linha de reposição no 13º


def test_z_scores_are_standardized_on_the_pool_and_tov_is_inverted():
    df = players()
    pool = df.index[:20]
    z = category_z(df, pool, tuple(CATS))
    assert z.loc[pool, "PTS"].mean() == pytest.approx(0, abs=1e-9)
    assert z.loc[pool, "PTS"].std(ddof=0) == pytest.approx(1)
    worst_tov = df.loc[pool, "pg_TOV"].idxmax()
    assert z.loc[worst_tov, "TOV"] == z.loc[pool, "TOV"].min()


def test_percentage_impact_rewards_volume():
    df = players(n=3)
    df[["pg_FGA", "pg_FGM"]] = [[20, 11], [4, 2.2], [10, 4]]   # 55% em 20, 55% em 4, 40% em 10
    z = category_z(df, df.index, ("FG_PCT",))["FG_PCT"]
    assert z.loc[0] > z.loc[1] > z.loc[2]


def test_replacement_player_has_zero_var_and_unavailable_player_is_worth_the_reserve():
    df = players()
    lg = small_league()
    v = season_value(df, lg)
    ranked = v["var"].sort_values(ascending=False)
    assert ranked.iloc[lg.teams * lg.starters] == pytest.approx(0)
    df.loc[0, "gfrac"] = 0.0
    v0 = season_value(df, lg)
    assert v0.loc[0, "valor_efetivo"] == pytest.approx(v0["reserva"].iloc[0])


def test_punt_removes_category():
    df = players()
    lg = small_league(weights={"BLK": 0.0})
    df2 = df.copy()
    df2["pg_BLK"] = df2["pg_BLK"] * 10
    a, b = season_value(df, lg), season_value(df2, lg)
    assert a["valor_bruto"].round(9).equals(b["valor_bruto"].round(9))


def _proj(df, ages=(24, 25, 26)):
    rows = []
    for t, age_off in zip(("t1", "t2", "t3"), (0, 1, 2)):
        d = df.copy().reset_index()
        d["horizonte"], d["nome"], d["time_atual"] = t, "P" + d.player_id.astype(str), "BOS"
        d["idade"] = 30.0
        d["idade_h"] = 30.0 + age_off
        rows.append(d)
    return pd.concat(rows, ignore_index=True)


def test_dynasty_uses_strategy_weights_and_cap_shares_sum_to_league_cap():
    df = players()
    lg = small_league(strategy="titulo")
    r = dynasty(_proj(df), lg)
    w = (0.70, 0.20, 0.10)
    expected = w[0] * r["var_t1"] + w[1] * r["var_t2"] + w[2] * r["var_t3"]
    assert np.allclose(r["valor_dynasty"], expected)
    assert r["pct_teto"].sum() == pytest.approx(lg.teams * 100)
    assert r["pct_teto"].max() <= lg.max_salary_pct + 1e-9
    paid = r[r.pct_teto > lg.min_salary_pct]
    assert paid["pct_teto"].is_monotonic_decreasing      # mesma ordem do valor dynasty
    assert r["rank"].tolist() == list(range(1, len(r) + 1))


def test_missing_horizons_repeat_the_last_projection_and_old_weights_still_work():
    df = players()
    r = dynasty(_proj(df), small_league(horizon_weights=(0, 0, 0, 0, 0, 1)))      # _proj só vai até t3
    assert np.allclose(r["var_t6"], r["var_t3"])
    assert np.allclose(r["valor_dynasty"], r["var_t3"])
    assert small_league(horizon_weights=(0.5, 0.3, 0.2)).hweights() == (0.5, 0.3, 0.2, 0.0, 0.0, 0.0)


def test_strategy_weights_cover_all_horizons_and_sum_to_one():
    from pipeline.value import HORIZONS, STRATEGIES
    for w in STRATEGIES.values():
        assert len(w) == len(HORIZONS) and sum(w) == pytest.approx(1)


def test_cap_shares_never_exceeds_cap_and_keeps_total():
    from pipeline.value import cap_shares
    pos = pd.Series([100.0, 10, 10, 10, 10])
    s = cap_shares(pos, total=200, cap=50)
    assert s.max() <= 50 + 1e-9
    assert s.sum() == pytest.approx(200)
    assert s.iloc[0] == pytest.approx(50)
    assert s.iloc[1:].tolist() == pytest.approx([37.5] * 4)


def test_soften_compresses_only_beyond_the_knee():
    from pipeline.value import soften
    z = pd.DataFrame({"BLK": [1.0, 2.5, 7.5, -4.5]})
    out = pd.DataFrame(soften(z, 2.5, 0.5), columns=["BLK"])["BLK"].tolist()
    assert out == pytest.approx([1.0, 2.5, 5.0, -3.5])


@pytest.mark.parametrize("cats", [
    ("PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FG_PCT", "FT_PCT"),
    ("PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV"),
    ("PTS", "AST", "FG_PCT"),
    ("BLK",),
])
def test_any_subset_of_the_nine_categories_works(cats):
    df = players()
    r = dynasty(_proj(df), small_league(categories=cats))
    assert set(f"contrib_{c}" for c in cats) <= set(r.columns)
    assert not r["valor_dynasty"].isna().any()
    assert r["pct_teto"].sum() == pytest.approx(4 * 100)


def test_uncertainty_discounts_only_young_players_in_later_seasons():
    df = players()
    proj = _proj(df)                                          # todos com 30 anos
    base = dynasty(proj, small_league())
    best = base.index[0]
    young = proj.copy()
    young.loc[young.player_id == best, "idade"] = 20.0        # desconto inteiro
    mid = proj.copy()
    mid.loc[mid.player_id == best, "idade"] = 23.0            # metade do desconto
    r, h = dynasty(young, small_league()), dynasty(mid, small_league())
    others = base.index[1:]
    assert np.allclose(r.loc[others, "var_t6"], base.loc[others, "var_t6"])
    assert r.loc[best, "var_t1"] == pytest.approx(base.loc[best, "var_t1"])
    assert base.loc[best, "var_t6"] > 0
    assert r.loc[best, "var_t6"] == pytest.approx(base.loc[best, "var_t6"] * 0.5)
    assert h.loc[best, "var_t6"] == pytest.approx(base.loc[best, "var_t6"] * 0.75)


def test_star_power_gives_the_top_player_a_bigger_share_without_changing_order():
    df = players()
    flat = dynasty(_proj(df), small_league(star_power=1.0, max_salary_pct=400.0))   # sem limite: isola o prêmio
    star = dynasty(_proj(df), small_league(star_power=1.3, max_salary_pct=400.0))
    assert star["pct_teto"].iloc[0] > flat["pct_teto"].iloc[0]
    assert star.index.tolist() == flat.index.tolist()
