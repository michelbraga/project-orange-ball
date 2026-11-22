"""Projeções t1 (restante da temporada corrente), t2 e t3 (Etapa 2, seção 5).

Unidade: taxa por 36 minutos de cada categoria, minutos por jogo (mpg) e fração de jogos disputados
(gfrac = jogos do jogador / jogos da temporada). Total por jogo = taxa × mpg / 36.

Ponto de partida (t1):
  1. Pega a temporada corrente até a data de corte (peso `w_cur`) e as 3 temporadas completas anteriores
     (pesos `w_prev`, padrão 5/3/2 normalizado para 1/0,6/0,4).
  2. Leva cada temporada passada para a idade atual com as curvas de idade (taxas e minutos).
  3. Média ponderada pelos minutos (taxas) ou pelos jogos (mpg), com regressão à média:
     a média da liga entra como `k` minutos (ou jogos) "fictícios" de um jogador médio.
t2 e t3: aplicam a curva de idade a partir da idade atual, um ano por vez.

`project(history, season_start, params, curves)` é pura (só depende do que recebe), e o backtest a usa
com o histórico recortado em datas passadas.
"""
from __future__ import annotations

import argparse
import datetime as dt
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd

from pipeline.aging import AGES, RATE_CATS, CurveConfig, fit_curves
from pipeline.features import PROCESSED, from_gamelogs, load_gamelogs
from pipeline.ingest import current_season_start, season_str

# Minutos "fictícios" de regressão por categoria: quanto mais ruidosa a categoria, mais regressão.
K_RATE = {"PTS": 300, "REB": 300, "AST": 300, "STL": 800, "BLK": 600, "FG3M": 500, "TOV": 500,
          "FGM": 300, "FGA": 200, "FTM": 400, "FTA": 300}


@dataclass(frozen=True)
class Params:
    w_cur: float = 4.0                     # peso da temporada corrente (parcial) nas taxas (backtest)
    w_prev: tuple = (1.0, 0.4, 0.2)        # pesos das 3 temporadas completas anteriores (backtest; spec sugeria 5/3/2)
    w_cur_mpg: float = 10.0                # peso da temporada corrente nos minutos (papel atual pesa mais)
    k_mult: float = 0.5                    # multiplicador de K_RATE
    k_mpg: float = 10.0                    # jogos fictícios de regressão do mpg
    k_gfrac: float = 20.0                  # jogos de temporada fictícios de regressão da fração de jogos
    age_adjust_past: bool = True           # levar temporadas passadas para a idade atual
    curves: CurveConfig = field(default_factory=CurveConfig)


def _age_factor(curves: pd.DataFrame, col: str, a_from: pd.Series, a_to: pd.Series, mult: bool) -> pd.Series:
    """Efeito acumulado da curva da idade a_from até a_to (a_to >= a_from)."""
    vals = curves[col]
    cum = (np.log(vals) if mult else vals).cumsum()
    cum = pd.concat([pd.Series([0.0], index=[AGES[0] - 1]), cum])
    lo = (a_from.clip(AGES[0], AGES[-1]) - 1).astype(int)
    hi = (a_to.clip(AGES[0], AGES[-1]) - 1).astype(int)
    eff = cum.reindex(hi).to_numpy() - cum.reindex(lo).to_numpy()
    eff = np.where(a_to > a_from, eff, 0.0)
    return pd.Series(np.exp(eff) if mult else eff, index=a_from.index)


def _advance(curves: pd.DataFrame, name: str, x: pd.Series, age: pd.Series, years: pd.Series,
             linear: bool) -> pd.Series:
    """Avança mpg ou gfrac `years` anos (0 a 3) a partir da idade `age`, um ano por vez."""
    x = x.astype(float).copy()
    a = age.astype(float).copy()
    for k in range(1, int(years.max()) + 1 if len(years) else 1):
        m = years >= k
        if not m.any():
            break
        ai = a[m].clip(AGES[0], AGES[-1]).astype(int)
        if linear:
            x[m] = curves[f"alpha_{name}"].reindex(ai).to_numpy() + curves[f"beta_{name}"].reindex(ai).to_numpy() * x[m]
        else:
            x[m] = x[m] + curves[f"d_{name}"].reindex(ai).to_numpy()
        a[m] = a[m] + 1
    return x


def league_means(full: pd.DataFrame, season_start: int) -> dict:
    """Médias da liga na última temporada completa, entre jogadores de rotação (≥ 500 min)."""
    last = full[(full.season_start == season_start - 1) & (full["min"] >= 500)]
    m = {c: 36 * last[c].sum() / last[f"{c}_min"].sum() for c in RATE_CATS}
    m["mpg"] = last["min"].sum() / last["gp"].sum()
    m["gfrac"] = (last["gp"] / last["season_games"]).mean()
    return m


def project(history: pd.DataFrame, season_start: int, p: Params, curves: pd.DataFrame) -> pd.DataFrame:
    """history: jogador-temporadas com season_start <= season_start (a corrente pode ser parcial ou ausente)."""
    h = history[(history.season_start >= season_start - 3) & (history.season_start <= season_start)
                & (history["gp"] > 0)].copy()
    lag = season_start - h.season_start
    w_rate = lag.map({0: p.w_cur, 1: p.w_prev[0], 2: p.w_prev[1], 3: p.w_prev[2]})
    w_mpg = lag.map({0: p.w_cur_mpg, 1: p.w_prev[0], 2: p.w_prev[1], 3: p.w_prev[2]})

    # idade na temporada corrente
    h["idade_atual"] = h["idade"].astype(float) + lag
    age_now = h.groupby("player_id")["idade_atual"].transform("median").round()
    age_then = h["idade"].astype(float).round()
    age_known = age_now.notna() & age_then.notna()
    adjust = p.age_adjust_past & age_known
    a_from = age_then.fillna(0)
    a_to = age_now.fillna(0)

    means = league_means(history, season_start)
    g = pd.DataFrame(index=pd.Index(h.player_id.unique(), name="player_id"))
    for c in RATE_CATS:
        f = _age_factor(curves, f"ratio_{c}", a_from, a_to, mult=True).where(adjust, 1.0)
        num = (w_rate * h[c].fillna(0) * f).groupby(h.player_id).sum()
        den = (w_rate * h[f"{c}_min"].fillna(0)).groupby(h.player_id).sum()
        k = K_RATE[c] * p.k_mult
        g[f"r36_{c}"] = 36 * (num + k * means[c] / 36) / (den + k)

    years_back = (a_to - a_from).clip(lower=0).where(adjust, 0).astype(int)
    mpg_adj = _advance(curves, "mpg", h["min"] / h["gp"], a_from, years_back, p.curves.linear)
    mins_adj = mpg_adj.clip(lower=0) * h["gp"]
    num = (w_mpg * mins_adj).groupby(h.player_id).sum()
    den = (w_mpg * h["gp"]).groupby(h.player_id).sum()
    g["mpg"] = ((num + p.k_mpg * means["mpg"]) / (den + p.k_mpg)).clip(lower=1.0)

    num = (w_mpg * h["gp"]).groupby(h.player_id).sum()
    den = (w_mpg * h["season_games"]).groupby(h.player_id).sum()
    g["gfrac"] = ((num + p.k_gfrac * means["gfrac"]) / (den + p.k_gfrac)).clip(0, 1)

    last = h.sort_values("season_start").groupby("player_id").last()
    g["nome"] = last["nome"]
    g["time_atual"] = last["time_atual"]
    g["idade"] = age_now.groupby(h.player_id).first()
    g["min_cur"] = h[lag == 0].groupby("player_id")["min"].sum().reindex(g.index, fill_value=0)
    g["min_hist"] = h[lag > 0].groupby("player_id")["min"].sum().reindex(g.index, fill_value=0)

    rows = []
    prev_mpg, prev_gf = g["mpg"], g["gfrac"]
    for t in (1, 2, 3):
        out = g[["nome", "time_atual", "idade", "min_cur", "min_hist"]].copy()
        out["horizonte"] = f"t{t}"
        out["idade_h"] = g["idade"] + (t - 1)
        a0 = g["idade"].fillna(27)
        a1 = a0 + (t - 1)
        known = g["idade"].notna()
        for c in RATE_CATS:
            out[f"r36_{c}"] = g[f"r36_{c}"] * _age_factor(curves, f"ratio_{c}", a0, a1, True).where(known, 1.0)
        yrs = pd.Series(np.where(known, t - 1, 0), index=g.index)
        out["mpg"] = _advance(curves, "mpg", g["mpg"], a0, yrs, p.curves.linear).clip(lower=1.0)
        if p.curves.gfrac_role and t > 1:
            ai = (a0 + t - 2).clip(AGES[0], AGES[-1]).astype(int)
            c = curves.reindex(ai)
            gf = (c["alpha_gfrac_r"].to_numpy() + c["beta_gfrac_r"].to_numpy() * prev_gf
                  + c["gamma_gfrac_r"].to_numpy() * prev_mpg)
            out["gfrac"] = gf.where(known, prev_gf).clip(0, 1)
        elif not p.curves.gfrac_role:
            out["gfrac"] = _advance(curves, "gfrac", g["gfrac"], a0, yrs, p.curves.linear).clip(0, 1)
        else:
            out["gfrac"] = g["gfrac"]
        prev_mpg, prev_gf = out["mpg"], out["gfrac"]
        for c in RATE_CATS:
            out[f"pg_{c}"] = out[f"r36_{c}"] * out["mpg"] / 36
        rows.append(out)
    return pd.concat(rows).reset_index()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--asof", type=dt.date.fromisoformat, default=dt.date.today())
    a = ap.parse_args(argv)
    s = current_season_start(a.asof)
    full = pd.read_parquet(PROCESSED / "player_seasons.parquet")
    cur = from_gamelogs(load_gamelogs([season_str(s)]), a.asof)
    hist = pd.concat([full[full.season_start < s], cur], ignore_index=True)
    p = Params()
    curves = fit_curves(full, s - 1, p.curves)
    proj = project(hist, s, p, curves)
    proj.insert(0, "asof", pd.Timestamp(a.asof))
    proj.to_parquet(PROCESSED / "projections_model.parquet", index=False)
    print(f"projections_model.parquet: {proj.player_id.nunique()} jogadores, data de corte {a.asof}")


if __name__ == "__main__":
    main()
