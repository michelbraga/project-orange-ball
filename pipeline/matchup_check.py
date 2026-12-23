"""Confere se as chances de vitória de `site/matchup.js` batem com jogos reais (CLAUDE.md, seção 24).

Sorteia confrontos 6 × 6 entre jogadores de rotação de temporadas passadas. A previsão usa só as médias até a véspera;
o resultado é o jogo real seguinte de cada um. Se o site diz 70%, o time deve vencer cerca de 70% das vezes.

Uso: python -m pipeline.matchup_check
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
STATS = ["MIN", "PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FGM", "FGA", "FTM", "FTA"]
CATS = ["PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FG_PCT", "FT_PCT"]


def total(x: np.ndarray, c: str) -> float:
    t = dict(zip(STATS, x.sum(axis=0)))
    if c == "FG_PCT":
        return t["FGM"] / t["FGA"] if t["FGA"] else 0.0
    if c == "FT_PCT":
        return t["FTM"] / t["FTA"] if t["FTA"] else 0.0
    return -t[c] if c == "TOV" else t[c]


def run(seasons=("2024-25", "2025-26"), n=3000, size=6, seed=7) -> pd.DataFrame:
    from py_mini_racer import MiniRacer
    ctx = MiniRacer()
    ctx.eval((ROOT / "site" / "matchup.js").read_text(encoding="utf-8"))
    rng = np.random.default_rng(seed)
    out = []
    for s in seasons:
        d = pd.read_parquet(ROOT / "data" / "raw" / "gamelogs" / f"{s}.parquet")
        d = d[d.MIN > 0].sort_values(["PLAYER_ID", "GAME_DATE"])
        g = d.groupby("PLAYER_ID")[STATS]
        prior = g.transform(lambda x: x.shift().expanding().mean())
        k = d.groupby("PLAYER_ID").cumcount()
        ok = (k >= 20) & (prior.MIN >= 22)
        P, A = prior[ok].to_numpy(float), d.loc[ok, STATS].to_numpy(float)
        # times de níveis diferentes: cada time sorteia mais ou menos jogadores de muitos pontos
        rank = pd.Series(P[:, 1]).rank(pct=True).to_numpy()
        for _ in range(n // len(seasons)):
            idx = []
            for _team in range(2):
                w = np.exp(rng.normal(0, 2) * rank)
                idx.append(rng.choice(len(P), size, replace=False, p=w / w.sum()))
            lines = [[dict(zip(STATS, map(float, r))) for r in P[i]] for i in idx]
            r = json.loads(ctx.eval(f"JSON.stringify(OBMatchup.compare({json.dumps(lines[0])},{json.dumps(lines[1])},{json.dumps(CATS)},1500))"))
            net = 0
            for c in CATS:
                a, b = total(A[idx[0]], c), total(A[idx[1]], c)
                net += np.sign(a - b)
                out.append((c, r["cats"][c]["win"] + r["cats"][c]["tie"] / 2, (np.sign(a - b) + 1) / 2, r["cats"][c]["tie"], a == b))
            out.append(("RODADA", r["win"] + r["tie"] / 2, (np.sign(net) + 1) / 2, r["tie"], net == 0))
    return pd.DataFrame(out, columns=["cat", "previsto", "real", "empate_prev", "empate_real"])


def main() -> None:
    d = run()
    d["faixa"] = pd.cut(d.previsto, [0, .1, .2, .3, .4, .5, .6, .7, .8, .9, 1], include_lowest=True)
    for name, x in (("Todas as categorias", d[d.cat != "RODADA"]), ("Rodada inteira", d[d.cat == "RODADA"])):
        print(f"\n{name}\n", x.groupby("faixa", observed=True).agg(n=("real", "size"), previsto=("previsto", "mean"), real=("real", "mean")).round(3))
    d["brier"], d["brier50"] = (d.previsto - d.real) ** 2, (.5 - d.real) ** 2
    d["empate_real"] = d.empate_real.astype(float)
    print("\nPor categoria (brier menor que brier50 = melhor que cara ou coroa)\n",
          d.groupby("cat")[["empate_prev", "empate_real", "brier", "brier50"]].mean().round(3))


if __name__ == "__main__":
    main()
