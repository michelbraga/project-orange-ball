"""Tendência: quem está rendendo muito acima ou muito abaixo da temporada anterior (ícone do site e relatório).

Régua: a variação típica de um ano para o outro, medida na MESMA situação de hoje. Para cada temporada
desde 2014-15, compara o que cada jogador fez até a mesma data do calendário (ex.: 21/nov, ~17 jogos)
com a temporada anterior inteira. Isso embute o ruído de uma amostra curta: no começo da temporada a régua
é mais larga, perto do fim fica mais estreita.

Por categoria (as 9), e por faixa do nível na temporada anterior (quintis; um cestinha de 30 pontos é
comparado com outros cestinhas, não com reservas):
  - variação significativa: além do percentil 95 (alta) ou 5 (queda) da variação histórica   -> força 1
  - variação absurda:       além do percentil 99 ou 1                                         -> força 2
Turnovers ao contrário (subir é piorar). FG% e FT% só contam com volume (5 FGA e 2 FTA por jogo nas duas).

Nível: saldo = soma das forças das altas − soma das forças das quedas.
  saldo 1 -> nível 1 (uma melhora significativa);  2 ou 3 -> nível 2 (várias, ou uma absurda);  4+ -> nível 3.
O mesmo para quedas, com sinal negativo. Saldo 0: sem ícone. Só entra quem tem ao menos uma variação
significativa no sentido do nível.

Elegibilidade: ao menos 200 minutos nesta temporada e 500 na anterior.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.features import aggregate, load_gamelogs
from pipeline.ingest import season_str

ROOT = Path(__file__).resolve().parents[1]
CATS = ["PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FG_PCT", "FT_PCT"]
NEGATIVE = {"TOV"}
VOLUME = {"FG_PCT": ("FGA", 5.0), "FT_PCT": ("FTA", 2.0)}
MIN_CUR, MIN_PREV = 200, 500
FIRST_TRAIN = 2014
Q_SIG, Q_ABS = 0.05, 0.01      # 95% e 99%: com 9 categorias, limites de 90% marcavam 3 em cada 4 jogadores
N_BINS = 5


def per_game(df: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por jogador: médias por jogo, percentuais e volume de arremessos."""
    out = pd.DataFrame(index=df["player_id"].to_numpy())
    gp = df["gp"].to_numpy()
    for c in ["PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FGA", "FTA"]:
        out[c] = df[c].to_numpy() / gp
    out["FG_PCT"] = (df["FGM"] / df["FGA"].where(df["FGA"] > 0)).to_numpy()
    out["FT_PCT"] = (df["FTM"] / df["FTA"].where(df["FTA"] > 0)).to_numpy()
    out["min"] = df["min"].to_numpy()
    return out


def pairs(cur: pd.DataFrame, prev: pd.DataFrame) -> pd.DataFrame:
    """Junta temporada atual (parcial) e anterior; devolve base (anterior) e variação por categoria."""
    a, b = per_game(prev), per_game(cur)
    ids = a.index[a["min"] >= MIN_PREV].intersection(b.index[b["min"] >= MIN_CUR])
    a, b = a.loc[ids], b.loc[ids]
    out = pd.DataFrame(index=ids)
    for c in CATS:
        base, d = a[c], b[c] - a[c]
        if c in VOLUME:
            att, mn = VOLUME[c]
            ok = (a[att] >= mn) & (b[att] >= mn)
            base, d = base.where(ok), d.where(ok)
        out[f"base_{c}"], out[f"d_{c}"] = base, d
        out[f"antes_{c}"], out[f"agora_{c}"] = a[c], b[c]
    return out


def cutoff_for(season_start: int, asof: dt.date) -> pd.Timestamp:
    """A mesma data do calendário na temporada `season_start`."""
    year = season_start if asof.month >= 7 else season_start + 1
    day = min(asof.day, 28) if asof.month == 2 else asof.day
    return pd.Timestamp(dt.date(year, asof.month, day))


def fit_thresholds(ps: pd.DataFrame, current_start: int, asof: dt.date) -> pd.DataFrame:
    """Percentis da variação histórica por categoria e faixa de nível, na situação equivalente a `asof`."""
    seasons = [y for y in range(FIRST_TRAIN, current_start)]
    g = load_gamelogs([season_str(y) for y in seasons])
    frames = []
    for y in seasons:
        gs = g[(g.SEASON == season_str(y)) & (g.GAME_DATE <= cutoff_for(y, asof))]
        if gs.GAME_ID.nunique() < 50:          # temporada que ainda não tinha começado nessa data (ex.: 2020-21)
            continue
        cur = aggregate(gs).rename(columns={"PLAYER_ID": "player_id"})
        prev = ps[ps.season_start == y - 1]
        frames.append(pairs(cur, prev))
    hist = pd.concat(frames, ignore_index=True)
    rows = []
    for c in CATS:
        d = hist[[f"base_{c}", f"d_{c}"]].dropna()
        edges = np.unique(np.quantile(d[f"base_{c}"], np.linspace(0, 1, N_BINS + 1)))
        edges[0], edges[-1] = -np.inf, np.inf
        b = pd.cut(d[f"base_{c}"], edges, labels=False, include_lowest=True)
        for k in range(len(edges) - 1):
            x = d.loc[b == k, f"d_{c}"]
            rows.append({"cat": c, "faixa": k, "de": edges[k], "ate": edges[k + 1], "n": len(x),
                         "q025": x.quantile(Q_ABS), "q10": x.quantile(Q_SIG),
                         "q90": x.quantile(1 - Q_SIG), "q975": x.quantile(1 - Q_ABS)})
    return pd.DataFrame(rows)


def level(net: int) -> int:
    a = abs(net)
    lv = 0 if a == 0 else 1 if a == 1 else 2 if a <= 3 else 3
    return int(np.sign(net)) * lv


def classify(pr: pd.DataFrame, th: pd.DataFrame) -> pd.DataFrame:
    """pr: saída de pairs() da temporada atual. Devolve nível (−3 a 3) e os itens que contam, por jogador."""
    res = []
    for pid, r in pr.iterrows():
        itens, net = [], 0
        for c in CATS:
            base, d = r[f"base_{c}"], r[f"d_{c}"]
            if pd.isna(d):
                continue
            t = th[(th.cat == c) & (th.de < base) & (base <= th.ate)]
            if t.empty:
                t = th[th.cat == c].iloc[[0 if base <= th[th.cat == c].ate.iloc[0] else -1]]
            t = t.iloc[0]
            up = 2 if d >= t.q975 else 1 if d >= t.q90 else 0
            down = 2 if d <= t.q025 else 1 if d <= t.q10 else 0
            if c in NEGATIVE:
                up, down = down, up          # menos turnovers = melhora
            if up or down:
                forca = up or down
                sentido = 1 if up else -1
                net += sentido * forca
                itens.append({"cat": c, "antes": round(float(r[f"antes_{c}"]), 3), "agora": round(float(r[f"agora_{c}"]), 3),
                              "sentido": "alta" if sentido > 0 else "queda", "forca": forca})
        lv = level(net)
        if lv:
            res.append({"player_id": pid, "nivel": lv, "saldo": net, "itens": itens})
    return pd.DataFrame(res, columns=["player_id", "nivel", "saldo", "itens"])


def current_trends(ps: pd.DataFrame, current_start: int, asof: dt.date) -> tuple[pd.DataFrame, pd.DataFrame]:
    th = fit_thresholds(ps, current_start, asof)
    pr = pairs(ps[ps.season_start == current_start], ps[ps.season_start == current_start - 1])
    return classify(pr, th), th
