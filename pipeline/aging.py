"""Curvas de idade pelo método delta (Etapa 2, seção 5.3).

Para cada par de temporadas consecutivas de um jogador (t, t+1), com idade `a` em t:
  - taxa por 36 de cada categoria: razão  Σ h·taxa(t+1) / Σ h·taxa(t)   (só quem jogou nas duas)
  - minutos por jogo:              delta  Σ h·(mpg(t+1) − mpg(t)) / Σ h
  - fração de jogos disputados:    delta  da fração gp / jogos da temporada
h = média harmônica dos minutos nas duas temporadas (dá mais peso a amostras grandes nas duas pontas).

Viés de sobrevivência: quem piora muito tende a sair da liga e some dos pares, o que deixa a curva
otimista. Com `survivor_fix=True`, quem jogou em t e não aparece em t+1 entra na curva de JOGOS com
fração 0 em t+1. Na prática, a curva de jogos passa a embutir a chance de o jogador nem estar na liga,
que é exatamente o risco que importa no dynasty. As curvas de taxa e minutos continuam condicionais
a o jogador estar jogando.

Tendência da liga (`detrend=True`): a liga mudou muito com o tempo (as bolas de 3 por 36 minutos quase
triplicaram desde 2000). Sem correção, o método delta confunde essa tendência com "melhorar com a idade".
Por isso cada taxa é dividida pela média da liga naquela temporada antes de formar a razão: a curva mede
só o efeito da idade, e a projeção assume o ambiente de liga atual.

Minutos por faixa (`mpg_model="banded"`): o delta de minutos é calculado separadamente por faixa de minutos
por jogo, porque quem já joga 36 minutos não tem como ganhar os +2 por ano de um reserva jovem.

Era dos minutos (`mpg_first_season`): os jogadores com mais minutos caíram de ~38 para ~34 por jogo entre
2000 e 2015 e estão estáveis desde então. Treinada desde 1983, a curva de minutos herdaria essa queda.

Suavização: média ponderada com núcleo triangular de ± `smooth` anos de idade. Fora da faixa com dados
suficientes, a curva fica constante no valor da borda.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

RATE_CATS = ["PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FGM", "FGA", "FTM", "FTA"]
AGES = np.arange(18, 46)


@dataclass(frozen=True)
class CurveConfig:
    first_season: int = 1983        # primeira temporada usada no treino (backtest: melhor que 1996)
    half_life: float | None = None  # peso das temporadas antigas cai pela metade a cada N anos
    min_minutes: int = 250          # minutos mínimos em t (e em t+1, para taxas e minutos)
    survivor_fix: bool = True
    smooth: int = 2
    gfrac_role: bool = True         # jogos: transição que também usa os minutos por jogo (papel)
    mpg_model: str = "banded"       # minutos: "delta" (uma curva), "linear" (alpha + beta·mpg) ou "banded" (delta por faixa)
    detrend: bool = True            # tirar a tendência da liga das curvas de taxa
    mpg_first_season: int | None = 2014  # curva de minutos só com a era atual (fim dos minutos pesados)


MPG_BANDS = [0, 16, 22, 28, 33, 99]   # faixas de minutos por jogo da curva "banded"


MIN_SUPPORT = 20_000  # soma mínima de pesos (≈ minutos) por idade, já suavizada, para confiar na curva


def _kernel_smooth(age: pd.Series, num: pd.Series, den: pd.Series, smooth: int, support: pd.Series) -> pd.Series:
    """Agrega num/den por idade com núcleo triangular e estende as bordas onde há pouco dado."""
    k = np.array([smooth + 1 - abs(i) for i in range(-smooth, smooth + 1)], dtype=float)
    conv = lambda s: np.convolve(s.groupby(age).sum().reindex(AGES, fill_value=0.0).to_numpy(), k, mode="same")
    ns, ds, ss = conv(num), conv(den), conv(support) / k.max()
    out = pd.Series(np.where((ss >= MIN_SUPPORT) & (ds != 0), ns / np.where(ds == 0, 1, ds), np.nan), index=AGES)
    return out.ffill().bfill()


def fit_curves(ps: pd.DataFrame, last_season_start: int, cfg: CurveConfig = CurveConfig()) -> pd.DataFrame:
    """Curvas treinadas só com pares (t, t+1) em que t+1 <= last_season_start (sem olhar o futuro).

    Devolve um DataFrame indexado pela idade em t, com colunas ratio_{CAT}, d_mpg e d_gfrac.
    """
    d = ps[(ps.season_start >= cfg.first_season) & (ps.season_start <= last_season_start)
           & ps.idade.notna() & (ps["min"] > 0)].copy()
    d["idade"] = d["idade"].astype(float)
    d["mpg"] = d["min"] / d["gp"]
    d["gfrac"] = d["gp"] / d["season_games"]
    nxt = d.assign(season_start=d.season_start - 1)
    cols = ["player_id", "season_start", "min", "mpg", "gfrac", *RATE_CATS, *[f"{c}_min" for c in RATE_CATS]]
    p = d[(d["min"] >= cfg.min_minutes) & (d.season_start < last_season_start)].merge(
        nxt[cols], on=["player_id", "season_start"], how="left", suffixes=("", "_n"))
    w = (0.5 ** ((last_season_start - p.season_start) / cfg.half_life)) if cfg.half_life else pd.Series(1.0, index=p.index)
    survived = p["min_n"].notna()
    both = survived & (p["min_n"] >= cfg.min_minutes)
    h = 2 / (1 / p["min"] + 1 / p["min_n"].where(both))
    age = p["idade"].round().clip(AGES[0], AGES[-1]).astype(int)

    out = {}
    rot = d[d["min"] >= 500]
    for c in RATE_CATS:
        ok = both & (p[f"{c}_min"] >= cfg.min_minutes / 2) & (p[f"{c}_min_n"] >= cfg.min_minutes / 2)
        r0 = 36 * p[c] / p[f"{c}_min"]
        r1 = 36 * p[f"{c}_n"] / p[f"{c}_min_n"]
        if cfg.detrend:
            lg = rot.groupby("season_start")[c].sum() / rot.groupby("season_start")[f"{c}_min"].sum() * 36
            r0 = r0 / p.season_start.map(lg).to_numpy()
            r1 = r1 / (p.season_start + 1).map(lg).to_numpy()
        ww = (w * h).where(ok, 0.0).fillna(0.0)
        out[f"ratio_{c}"] = _kernel_smooth(age, (ww * r1).fillna(0), (ww * r0).fillna(0), cfg.smooth, ww)
    ww = (w * h).where(both, 0.0).fillna(0.0)
    if cfg.mpg_first_season:
        # ao menos 5 temporadas de pares; antes de 2019 (backtest), usa as 5 mais recentes disponíveis
        start = min(cfg.mpg_first_season, last_season_start - 6)
        ww = ww.where(p.season_start >= start, 0.0)
    _transition(out, "mpg", age, p["mpg"], p["mpg_n"], ww, cfg.smooth)
    band = pd.cut(p["mpg"], MPG_BANDS, labels=False, right=False)
    for b in range(len(MPG_BANDS) - 1):
        wb = ww.where(band == b, 0.0)
        out[f"d_mpg_b{b}"] = _kernel_smooth(age, (wb * (p["mpg_n"] - p["mpg"])).fillna(0), wb, cfg.smooth, wb * 4)

    if cfg.survivor_fix:
        g1 = p["gfrac_n"].fillna(0.0)
        wg = w * p["min"]
    else:
        g1 = p["gfrac_n"]
        wg = (w * p["min"]).where(survived, 0.0)
    _transition(out, "gfrac", age, p["gfrac"], g1, wg.fillna(0.0), cfg.smooth)
    _role_transition(out, age, p["gfrac"], p["mpg"], g1, wg.fillna(0.0), cfg.smooth)
    curves = pd.DataFrame(out)
    curves.index.name = "idade"
    return curves


def _transition(out: dict, name: str, age: pd.Series, x: pd.Series, y: pd.Series, w: pd.Series, smooth: int) -> None:
    """Dois jeitos de descrever a passagem de um ano para o outro (minutos e jogos):

    - delta  d_{name}(a): média de y − x por idade. Mistura idade com regressão à média.
    - linear y ≈ alpha_{name}(a) + beta_{name} · x, com beta comum a todas as idades. O beta absorve a
      regressão à média e o alpha fica com o efeito da idade (e, nos jogos, o risco de sair da liga).
    """
    w = w.where(x.notna() & y.notna(), 0.0)
    x0, y0 = x.fillna(0), y.fillna(0)
    out[f"d_{name}"] = _kernel_smooth(age, w * (y0 - x0), w, smooth, w)
    xm = _kernel_smooth(age, w * x0, w, smooth, w)
    ym = _kernel_smooth(age, w * y0, w, smooth, w)
    a = age.clip(AGES[0], AGES[-1])
    dx, dy = x0 - xm.reindex(a).to_numpy(), y0 - ym.reindex(a).to_numpy()
    beta = float((w * dx * dy).sum() / (w * dx * dx).sum())
    out[f"alpha_{name}"] = ym - beta * xm
    out[f"beta_{name}"] = pd.Series(beta, index=AGES)


def _role_transition(out: dict, age: pd.Series, g: pd.Series, mpg: pd.Series, y: pd.Series, w: pd.Series,
                     smooth: int) -> None:
    """Jogos no ano seguinte: y ≈ alpha_r(a) + beta_r · gfrac + gamma_r · mpg.

    O papel (minutos por jogo) entra porque quem joga muito tem menos risco de perder espaço ou sair da liga.
    Sem esse termo, o backtest mostrou que o modelo subestima os jogos dos titulares e superestima os dos reservas.
    """
    w = w.where(g.notna() & mpg.notna() & y.notna(), 0.0)
    g0, m0, y0 = g.fillna(0), mpg.fillna(0), y.fillna(0)
    gm = _kernel_smooth(age, w * g0, w, smooth, w)
    mm = _kernel_smooth(age, w * m0, w, smooth, w)
    ym = _kernel_smooth(age, w * y0, w, smooth, w)
    a = age.clip(AGES[0], AGES[-1])
    X = np.column_stack([g0 - gm.reindex(a).to_numpy(), m0 - mm.reindex(a).to_numpy()])
    dy = (y0 - ym.reindex(a).to_numpy()).to_numpy()
    sw = w.to_numpy()
    beta, gamma = np.linalg.solve(X.T @ (X * sw[:, None]), X.T @ (dy * sw))
    out["alpha_gfrac_r"] = ym - beta * gm - gamma * mm
    out["beta_gfrac_r"] = pd.Series(float(beta), index=AGES)
    out["gamma_gfrac_r"] = pd.Series(float(gamma), index=AGES)
