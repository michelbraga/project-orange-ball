"""Valoração dynasty (Etapa 3, seção 6). A mesma lógica será reimplementada em JS no site (Etapa 5).

Entrada: projeções por jogo de cada jogador em t1, t2 e t3 (pipeline.project), mais a configuração da liga.

Por temporada (horizonte):
  1. Pool = times × elenco jogadores, escolhido de forma iterativa (o pool depende do valor e vice-versa).
  2. z-score de cada categoria em relação ao pool. TOV entra com sinal invertido. FG% e FT%, se usados,
     entram pelo método de impacto: tentativas por jogo × (percentual − percentual do pool).
  3. Valor bruto = soma ponderada dos z-scores (peso 0 = punt).
  4. Disponibilidade: valor efetivo = % de jogos × valor bruto + (1 − % de jogos) × valor do reserva.
     Reserva = o jogador na posição times × elenco + 1 (o melhor que sobra fora dos elencos).
     O valor efetivo nunca fica abaixo do reserva: um jogador pior que ele seria simplesmente trocado.
  5. VAR (valor acima da reposição) = valor efetivo − valor efetivo do jogador na posição times × titulares + 1.
     Na liga do autor (24 × 6), a linha é o 145º jogador.

Valor dynasty = soma ponderada do VAR em t1, t2 e t3 pelos pesos da estratégia, mais um termo pequeno
de valor residual para jovens (o que ainda devem render depois de t3).

% do teto justo = VAR dynasty ÷ soma dos VAR dynasty positivos × (times × 100%), em % do teto de um time.
Quem tem VAR dynasty ≤ 0 vale o salário mínimo da liga (`min_salary_pct`).
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
RAW = ROOT / "data" / "raw"

COUNTING = ["PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV"]
PERCENT = {"FG_PCT": ("FGM", "FGA"), "FT_PCT": ("FTM", "FTA")}
NEGATIVE = {"TOV"}
STRATEGIES = {
    "titulo": (0.70, 0.20, 0.10),
    "equilibrado": (0.45, 0.30, 0.25),
    "reconstrucao": (0.20, 0.35, 0.45),
}


@dataclass(frozen=True)
class League:
    categories: tuple = ("PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV")
    weights: dict = field(default_factory=dict)      # categoria -> peso (padrão 1,0; 0 = punt)
    teams: int = 24
    roster: int = 15
    starters: int = 6
    strategy: str = "equilibrado"
    horizon_weights: tuple | None = None             # sobrepõe a estratégia (modo avançado)
    residual_weight: float = 0.15                    # valor residual: fração do VAR de t3 para jovens
    residual_age: float = 26.0                       # idade em t3 a partir da qual o residual some
    min_salary_pct: float = 0.0                      # salário mínimo, em % do teto de um time

    def w(self, c: str) -> float:
        return float(self.weights.get(c, 1.0))

    def hweights(self) -> tuple:
        return self.horizon_weights or STRATEGIES[self.strategy]


def category_z(df: pd.DataFrame, pool: pd.Index, cats: tuple) -> pd.DataFrame:
    """z-score por categoria em relação ao pool. df tem pg_{CAT}, e para percentuais pg_FGM/pg_FGA etc."""
    z = pd.DataFrame(index=df.index)
    P = df.loc[pool]
    for c in cats:
        if c in PERCENT:
            made, att = PERCENT[c]
            pct_pool = P[f"pg_{made}"].sum() / P[f"pg_{att}"].sum()
            impact = df[f"pg_{att}"] * (df[f"pg_{made}"] / df[f"pg_{att}"] - pct_pool)
            ref = impact.loc[pool]
            z[c] = (impact - ref.mean()) / ref.std(ddof=0)
        else:
            x = df[f"pg_{c}"]
            ref = x.loc[pool]
            z[c] = (x - ref.mean()) / ref.std(ddof=0)
        if c in NEGATIVE:
            z[c] = -z[c]
    return z.fillna(0.0)


def season_value(df: pd.DataFrame, lg: League, iterations: int = 10) -> pd.DataFrame:
    """Valor de uma temporada. df: uma linha por jogador (índice player_id) com pg_* e gfrac."""
    n_pool = lg.teams * lg.roster
    n_start = lg.teams * lg.starters
    # pool inicial: quem mais joga minutos efetivos
    order = (df["mpg"] * df["gfrac"]).sort_values(ascending=False).index
    pool = order[:n_pool]
    for _ in range(iterations):
        z = category_z(df, pool, lg.categories)
        raw = sum(lg.w(c) * z[c] for c in lg.categories)
        new_pool = raw.sort_values(ascending=False).index[:n_pool]
        if set(new_pool) == set(pool):
            break
        pool = new_pool
    ranked = raw.sort_values(ascending=False)
    reserve = ranked.iloc[n_pool] if len(ranked) > n_pool else ranked.iloc[-1]
    eff = df["gfrac"] * raw + (1 - df["gfrac"]) * reserve
    eff = eff.clip(lower=reserve)
    eff_ranked = eff.sort_values(ascending=False)
    repl = eff_ranked.iloc[n_start] if len(eff_ranked) > n_start else eff_ranked.iloc[-1]
    out = z.add_prefix("z_")
    out["valor_bruto"] = raw
    out["valor_efetivo"] = eff
    out["var"] = eff - repl
    out["reserva"], out["reposicao"] = reserve, repl
    return out


def dynasty(proj: pd.DataFrame, lg: League) -> pd.DataFrame:
    """proj: saída de pipeline.project (uma linha por jogador e horizonte)."""
    hw = lg.hweights()
    seasons = {}
    for t in ("t1", "t2", "t3"):
        d = proj[proj.horizonte == t].set_index("player_id")
        seasons[t] = season_value(d, lg)
    t1 = proj[proj.horizonte == "t1"].set_index("player_id")
    t3 = proj[proj.horizonte == "t3"].set_index("player_id")
    out = t1[["nome", "time_atual", "idade"]].copy()
    for t in ("t1", "t2", "t3"):
        out[f"var_{t}"] = seasons[t]["var"]
    young = ((lg.residual_age - t3["idade_h"].astype(float)) / 4).clip(0, 1).fillna(0)
    out["residual"] = lg.residual_weight * out["var_t3"].clip(lower=0) * young
    out["valor_dynasty"] = sum(w * out[f"var_{t}"] for w, t in zip(hw, ("t1", "t2", "t3"))) + out["residual"]
    for c in lg.categories:
        out[f"contrib_{c}"] = lg.w(c) * seasons["t1"][f"z_{c}"]
    pos = out["valor_dynasty"].clip(lower=0)
    out["pct_teto"] = np.where(pos > 0, pos / pos.sum() * lg.teams * 100, lg.min_salary_pct)
    out = out.sort_values("valor_dynasty", ascending=False)
    out.insert(0, "rank", range(1, len(out) + 1))
    return out


def universe(proj: pd.DataFrame) -> pd.DataFrame:
    """Jogadores valorados: num elenco da NBA hoje (PlayerIndex) ou que já jogaram nesta temporada."""
    idx = RAW / "players" / "index.parquet"
    active = set()
    if idx.exists():
        i = pd.read_parquet(idx, columns=["PERSON_ID", "ROSTER_STATUS"])
        active = set(i.loc[i.ROSTER_STATUS == 1, "PERSON_ID"])
    keep = set(proj.loc[proj.min_cur > 0, "player_id"]) | active
    return proj[proj.player_id.isin(keep)]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--estrategia", default="equilibrado", choices=list(STRATEGIES))
    ap.add_argument("--percentuais", action="store_true", help="incluir FG% e FT%")
    a = ap.parse_args(argv)
    cats = League().categories + (("FG_PCT", "FT_PCT") if a.percentuais else ())
    lg = League(categories=cats, strategy=a.estrategia)
    proj = universe(pd.read_parquet(PROCESSED / "projections_model.parquet"))
    r = dynasty(proj, lg)
    r.reset_index().to_parquet(PROCESSED / "ranking_model.parquet", index=False)
    cols = ["rank", "nome", "time_atual", "idade", "var_t1", "var_t2", "var_t3", "valor_dynasty", "pct_teto"]
    print(r[cols].head(30).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
