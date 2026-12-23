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

from pipeline.aging import AGES, MPG_BANDS, RATE_CATS, CurveConfig, fit_curves
from pipeline.features import PROCESSED, from_gamelogs, load_gamelogs
from pipeline.ingest import current_season_start, season_str

# Minutos "fictícios" de regressão por categoria: quanto mais ruidosa a categoria, mais regressão.
K_RATE = {"PTS": 300, "REB": 300, "AST": 300, "STL": 800, "BLK": 600, "FG3M": 500, "TOV": 500,
          "FGM": 300, "FGA": 200, "FTM": 400, "FTA": 300}


N_HORIZONS = 6   # t1 (restante da temporada) a t6; t4 a t6 só entram no valor dynasty


@dataclass(frozen=True)
class Params:
    w_cur: float = 4.0                     # peso da temporada corrente (parcial) nas taxas (backtest)
    w_prev: tuple = (1.0, 0.4, 0.2)        # pesos das 3 temporadas completas anteriores (backtest; spec sugeria 5/3/2)
    w_cur_mpg: float = 10.0                # peso da temporada corrente nos minutos (papel atual pesa mais)
    k_mult: float = 0.5                    # multiplicador de K_RATE
    k_mpg: float = 0.0                     # jogos fictícios de regressão do mpg
    k_gfrac: float = 20.0                  # jogos de temporada fictícios de regressão da fração de jogos
    age_adjust_past: bool = True           # levar temporadas passadas para a idade atual
    w_cur_long: float | None = 2.0         # peso da temporada corrente no ponto de partida de t2/t3 (None = w_cur)
    w_cur_mpg_long: float | None = 4.0     # idem para os minutos (None = w_cur_mpg)
    k_rookie_mult: float = 2.0             # regressão extra para quem ainda não tem temporada completa
    rookie_prior: bool = False             # novatos regridem à média de novatos (True) ou à da liga (False)
    blowout_adj: bool = True               # minutos "neutros de blowout" (taxa de blowouts do time → média da liga)
    blow_keep_t1: float = 0.5              # em t1, quanto da taxa de blowouts do próprio time se mantém (0 a 1)
    blow_keep_long: float = 0.0            # idem no ponto de partida de t2/t3
    w_cur_gfrac_dyn: float = 0.5           # disponibilidade dynasty: peso da temporada em andamento (baixo)
    w_prev_gfrac_dyn: tuple = (1.0, 0.8, 0.6)   # ...e das 3 completas anteriores (quase iguais: suaviza exceções)
    k_gfrac_dyn: float = 60.0              # jogos fictícios de regressão à média da liga
    role_prior: bool = False               # regredir as taxas à média de quem tem papel parecido (faixa de minutos)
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
             mode: str) -> pd.Series:
    """Avança mpg ou gfrac `years` anos (0 a 3) a partir da idade `age`, um ano por vez.

    mode: "delta" (soma a curva da idade), "linear" (alpha + beta·x) ou "banded" (soma a curva da faixa de x;
    só para minutos)."""
    x = x.astype(float).copy()
    a = age.astype(float).copy()
    for k in range(1, int(years.max()) + 1 if len(years) else 1):
        m = years >= k
        if not m.any():
            break
        ai = a[m].clip(AGES[0], AGES[-1]).astype(int)
        if mode == "linear":
            x[m] = curves[f"alpha_{name}"].reindex(ai).to_numpy() + curves[f"beta_{name}"].reindex(ai).to_numpy() * x[m]
        elif mode == "banded" and name == "mpg":
            band = pd.cut(x[m], MPG_BANDS, labels=False, right=False).fillna(0).astype(int).to_numpy()
            ai_np = ai.to_numpy()
            delta = np.array([curves.at[a_, f"d_mpg_b{b}"] for a_, b in zip(ai_np, band)])
            x[m] = x[m] + delta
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


def role_means(full: pd.DataFrame, season_start: int) -> pd.DataFrame:
    """Taxas médias por 36 na última temporada completa, por faixa de minutos por jogo (≥ 300 min)."""
    last = full[(full.season_start == season_start - 1) & (full["min"] >= 300)].copy()
    last["band"] = pd.cut(last["min"] / last["gp"], MPG_BANDS, labels=False, right=False)
    g = last.groupby("band")
    out = pd.DataFrame({c: 36 * g[c].sum() / g[f"{c}_min"].sum() for c in RATE_CATS})
    return out.reindex(range(len(MPG_BANDS) - 1)).ffill().bfill()


BLOW_K = 5.0   # jogos fictícios ao estimar os minutos do jogador em blowouts (poucos jogos = usa a razão da liga)


def blowout_ratio(history: pd.DataFrame, season_start: int) -> pd.Series:
    """Minutos em blowouts ÷ minutos em jogos normais, por faixa de minutos em jogos normais (3 últimas temporadas).
    Titulares jogam menos nos blowouts; reservas, mais."""
    d = history[(history.season_start >= season_start - 3) & (history.season_start < season_start)
                & (history.gp - history.gp_blow > 5) & (history.gp_blow > 0)].copy()
    d["mpg_close"] = (d["min"] - d["min_blow"]) / (d["gp"] - d["gp_blow"])
    d["band"] = pd.cut(d["mpg_close"], MPG_BANDS, labels=False, right=False)
    g = d.groupby("band")
    r = (g["min_blow"].sum() / g["gp_blow"].sum()) / ((g["min"].sum() - g["min_blow"].sum()) / (g["gp"].sum() - g["gp_blow"].sum()))
    return r.reindex(range(len(MPG_BANDS) - 1)).ffill().bfill().fillna(1.0)


def neutral_minutes(h: pd.DataFrame, ratio: pd.Series, keep: float) -> pd.Series:
    """Minutos de cada temporada recalculados como se o time tivesse a taxa de blowouts
    keep·(a do próprio jogador) + (1 − keep)·(a da liga naquela temporada)."""
    gp, mins = h["gp"], h["min"]
    gpb, minb = h["gp_blow"].fillna(0), h["min_blow"].fillna(0)
    gpc = (gp - gpb)
    mpg_close = ((mins - minb) / gpc.where(gpc > 0)).fillna(mins / gp)
    band = pd.cut(mpg_close, MPG_BANDS, labels=False, right=False).fillna(0).astype(int)
    r = ratio.reindex(band).to_numpy()
    mpg_blow = (minb + BLOW_K * r * mpg_close) / (gpb + BLOW_K)
    b_own = gpb / gp
    b_star = keep * b_own + (1 - keep) * h["liga_blow"].fillna(b_own)
    return ((1 - b_star) * mpg_close + b_star * mpg_blow) * gp


def rookie_means(history: pd.DataFrame, season_start: int) -> dict:
    """Taxas médias por 36 de jogadores na primeira temporada (≥ 300 min), nas 5 temporadas anteriores."""
    first = history.groupby("player_id").season_start.transform("min")
    r = history[(history.season_start == first) & (history.season_start >= season_start - 5)
                & (history.season_start < season_start) & (history["min"] >= 300)]
    return {c: 36 * r[c].sum() / r[f"{c}_min"].sum() for c in RATE_CATS}


def _base(h: pd.DataFrame, lag: pd.Series, p: Params, curves: pd.DataFrame, adjust, a_from, a_to,
          w_cur: float, w_cur_mpg: float, means: dict, rmeans: dict, rookie: pd.Series,
          blow_keep: float = 1.0) -> pd.DataFrame:
    """Ponto de partida: taxas por 36, minutos e fração de jogos na idade atual."""
    w_rate = lag.map({0: w_cur, 1: p.w_prev[0], 2: p.w_prev[1], 3: p.w_prev[2]})
    w_mpg = lag.map({0: w_cur_mpg, 1: p.w_prev[0], 2: p.w_prev[1], 3: p.w_prev[2]})
    g = pd.DataFrame(index=pd.Index(h.player_id.unique(), name="player_id"))
    rk = rookie.reindex(g.index, fill_value=False)
    # minutos primeiro: a faixa de minutos define a média de referência da regressão das taxas
    years_back = (a_to - a_from).clip(lower=0).where(adjust, 0).astype(int)
    mins_raw = neutral_minutes(h, means["blow_ratio"], blow_keep) if p.blowout_adj else h["min"]
    mpg_adj = _advance(curves, "mpg", mins_raw / h["gp"], a_from, years_back, p.curves.mpg_model)
    mins_adj = mpg_adj.clip(lower=0) * h["gp"]
    num = (w_mpg * mins_adj).groupby(h.player_id).sum()
    den = (w_mpg * h["gp"]).groupby(h.player_id).sum()
    g["mpg"] = ((num + p.k_mpg * means["mpg"]) / (den + p.k_mpg)).clip(lower=1.0)
    band = pd.cut(g["mpg"], MPG_BANDS, labels=False, right=False).fillna(0).astype(int)
    for c in RATE_CATS:
        f = _age_factor(curves, f"ratio_{c}", a_from, a_to, mult=True).where(adjust, 1.0)
        num = (w_rate * h[c].fillna(0) * f).groupby(h.player_id).sum()
        den = (w_rate * h[f"{c}_min"].fillna(0)).groupby(h.player_id).sum()
        k = K_RATE[c] * p.k_mult * np.where(rk, p.k_rookie_mult, 1.0)
        league = means["role"][c].reindex(band).to_numpy() if p.role_prior else means[c]
        target = np.where(rk & p.rookie_prior, rmeans[c], league)
        g[f"r36_{c}"] = 36 * (num + k * target / 36) / (den + k)

    num = (w_mpg * h["gp"]).groupby(h.player_id).sum()
    den = (w_mpg * h["season_games"]).groupby(h.player_id).sum()
    g["gfrac"] = ((num + p.k_gfrac * means["gfrac"]) / (den + p.k_gfrac)).clip(0, 1)
    return g


def dynasty_gfrac(h: pd.DataFrame, lag: pd.Series, p: Params, means: dict) -> pd.Series:
    """Disponibilidade de vários anos para o ranking dynasty: a temporada em andamento pesa pouco e as
    anteriores quase igual, para que uma lesão recente ou uma temporada de exceção mexa pouco no valor."""
    w = lag.map({0: p.w_cur_gfrac_dyn, 1: p.w_prev_gfrac_dyn[0], 2: p.w_prev_gfrac_dyn[1], 3: p.w_prev_gfrac_dyn[2]})
    num = (w * h["gp"]).groupby(h.player_id).sum()
    den = (w * h["season_games"]).groupby(h.player_id).sum()
    return ((num + p.k_gfrac_dyn * means["gfrac"]) / (den + p.k_gfrac_dyn)).clip(0, 1)


def project(history: pd.DataFrame, season_start: int, p: Params, curves: pd.DataFrame) -> pd.DataFrame:
    """history: jogador-temporadas com season_start <= season_start (a corrente pode ser parcial ou ausente)."""
    h = history[(history.season_start >= season_start - 3) & (history.season_start <= season_start)
                & (history["gp"] > 0)].copy()
    lag = season_start - h.season_start
    seen_before = set(history.loc[history.season_start < season_start, "player_id"])
    rookie = pd.Series({pid: pid not in seen_before for pid in h.player_id.unique()}, dtype=bool)

    # idade na temporada corrente
    h["idade_atual"] = h["idade"].astype(float) + lag
    age_now = h.groupby("player_id")["idade_atual"].transform("median").round()
    age_then = h["idade"].astype(float).round()
    age_known = age_now.notna() & age_then.notna()
    adjust = p.age_adjust_past & age_known
    a_from = age_then.fillna(0)
    a_to = age_now.fillna(0)

    means = league_means(history, season_start)
    means["role"] = role_means(history, season_start)
    means["blow_ratio"] = blowout_ratio(history, season_start) if p.blowout_adj else None
    rmeans = rookie_means(history, season_start)
    args = (h, lag, p, curves, adjust, a_from, a_to)
    g = _base(*args, p.w_cur, p.w_cur_mpg, means, rmeans, rookie, p.blow_keep_t1)
    wl, wlm = p.w_cur_long or p.w_cur, p.w_cur_mpg_long or p.w_cur_mpg
    same = (wl, wlm, p.blow_keep_long) == (p.w_cur, p.w_cur_mpg, p.blow_keep_t1)
    gl = g if same else _base(*args, wl, wlm, means, rmeans, rookie, p.blow_keep_long)

    last = h.sort_values("season_start").groupby("player_id").last()
    g["nome"] = last["nome"]
    g["time_atual"] = last["time_atual"]
    g["idade"] = age_now.groupby(h.player_id).first()
    g["min_cur"] = h[lag == 0].groupby("player_id")["min"].sum().reindex(g.index, fill_value=0)
    g["min_hist"] = h[lag > 0].groupby("player_id")["min"].sum().reindex(g.index, fill_value=0)
    g["novato"] = rookie.reindex(g.index, fill_value=False)
    career = history[(history.season_start <= season_start) & history.player_id.isin(g.index)]
    g["min_carreira"] = career.groupby("player_id")["min"].sum().reindex(g.index, fill_value=0)

    gdyn = dynasty_gfrac(h, lag, p, means).reindex(g.index)
    rows = []
    prev_mpg, prev_gf, prev_dyn = gl["mpg"], gl["gfrac"], gdyn
    for t in range(1, N_HORIZONS + 1):
        b = g if t == 1 else gl      # t2 em diante partem do ponto de partida "de longo prazo"
        out = g[["nome", "time_atual", "idade", "min_cur", "min_hist", "novato", "min_carreira"]].copy()
        out["horizonte"] = f"t{t}"
        out["idade_h"] = g["idade"] + (t - 1)
        a0 = g["idade"].fillna(27)
        a1 = a0 + (t - 1)
        known = g["idade"].notna()
        for c in RATE_CATS:
            out[f"r36_{c}"] = b[f"r36_{c}"] * _age_factor(curves, f"ratio_{c}", a0, a1, True).where(known, 1.0)
        yrs = pd.Series(np.where(known, t - 1, 0), index=g.index)
        out["mpg"] = _advance(curves, "mpg", b["mpg"], a0, yrs, p.curves.mpg_model).clip(lower=1.0)
        if p.curves.gfrac_role and t > 1:
            ai = (a0 + t - 2).clip(AGES[0], AGES[-1]).astype(int)
            c = curves.reindex(ai)
            step = lambda x: (c["alpha_gfrac_r"].to_numpy() + c["beta_gfrac_r"].to_numpy() * x
                              + c["gamma_gfrac_r"].to_numpy() * prev_mpg)
            out["gfrac"] = step(prev_gf).where(known, prev_gf).clip(0, 1)
            out["gfrac_dyn"] = step(prev_dyn).where(known, prev_dyn).clip(0, 1)
        elif not p.curves.gfrac_role:
            out["gfrac"] = _advance(curves, "gfrac", b["gfrac"], a0, yrs, "delta").clip(0, 1)
        else:
            out["gfrac"] = g["gfrac"]
        if "gfrac_dyn" not in out:
            out["gfrac_dyn"] = gdyn if t == 1 else out["gfrac"]
        prev_mpg, prev_gf, prev_dyn = out["mpg"], out["gfrac"], out["gfrac_dyn"]
        for c in RATE_CATS:
            out[f"pg_{c}"] = out[f"r36_{c}"] * out["mpg"] / 36
        # percentuais: razão das projeções de convertidos e tentados (cada um com regressão e curva próprias)
        out["pg_FG_PCT"] = out["r36_FGM"] / out["r36_FGA"]
        out["pg_FT_PCT"] = out["r36_FTM"] / out["r36_FTA"]
        rows.append(out)
    return pd.concat(rows).reset_index()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--asof", type=dt.date.fromisoformat, default=None,
                    help="data de corte (padrão: o dia do último jogo baixado)")
    a = ap.parse_args(argv)
    s = current_season_start(a.asof or dt.date.today())
    full = pd.read_parquet(PROCESSED / "player_seasons.parquet")
    logs = load_gamelogs([season_str(s)])
    a.asof = a.asof or logs["GAME_DATE"].max().date()
    cur = from_gamelogs(logs, a.asof)
    hist = pd.concat([full[full.season_start < s], cur], ignore_index=True)
    p = Params()
    curves = fit_curves(full, s - 1, p.curves)
    proj = project(hist, s, p, curves)
    proj.insert(0, "asof", pd.Timestamp(a.asof))
    proj.to_parquet(PROCESSED / "projections_model.parquet", index=False)
    print(f"projections_model.parquet: {proj.player_id.nunique()} jogadores, data de corte {a.asof}")


if __name__ == "__main__":
    main()
