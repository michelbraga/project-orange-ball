"""Valoração dynasty (Etapa 3, seção 6). A mesma lógica será reimplementada em JS no site (Etapa 5).

Entrada: projeções por jogo de cada jogador em t1, t2 e t3 (pipeline.project), mais a configuração da liga.

Por temporada (horizonte):
  1. Pool = times × elenco jogadores, escolhido de forma iterativa (o pool depende do valor e vice-versa).
  2. z-score de cada categoria em relação ao pool. TOV entra com sinal invertido. FG% e FT%, se usados,
     entram pelo método de impacto: tentativas por jogo × (percentual − percentual do pool).
  3. Valor bruto = soma ponderada dos z-scores (peso 0 = punt).
  2b. z-scores além de ±2 valem 40% (amortece especialistas de cauda longa, como tocos e roubos).
  4. Disponibilidade (média de vários anos, não a da temporada em andamento): valor efetivo = % de jogos × valor bruto + (1 − % de jogos) × valor do reserva.
     Reserva = o jogador na posição times × elenco + 1 (o melhor que sobra fora dos elencos).
     O valor efetivo nunca fica abaixo do reserva: um jogador pior que ele seria simplesmente trocado.
  5. VAR (valor acima da reposição) = valor efetivo − valor efetivo do jogador na posição times × titulares + 1.
     Na liga do autor (24 × 6), a linha é o 145º jogador.

Categorias: qualquer subconjunto das 9 (PTS, REB, AST, STL, BLK, 3PM, TOV, FG%, FT%), com peso por categoria.

Valor dynasty = soma ponderada do VAR em t1, t2 e t3 pelos pesos da estratégia, mais um termo pequeno
de valor residual para jovens (o que ainda devem render depois de t3). Incerteza: o VAR positivo de t2 e t3
de quem tem pouca experiência na NBA é descontado (até 8% e 15%), e o desconto some aos 5.000 minutos de carreira.

% do teto justo: o teto da liga (times × 100%) é repartido entre os jogadores de elenco, na proporção do valor
dynasty acima do 361º jogador (o melhor fora dos elencos) elevado a `star_power` (1,2): uma estrela concentra
num só lugar do elenco o que exigiria vários jogadores medianos, por isso vale mais que o proporcional. A spec original repartia só
entre os titulares (VAR acima do 145º), o que punha estrelas acima de 100% do teto (`cap_basis="titulares"`).
Quem não tem valor acima do 361º vale o salário mínimo da liga (`min_salary_pct`). Ninguém passa de `max_salary_pct`
(50% por padrão): o excedente é redistribuído entre os demais na mesma proporção.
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
ALL_CATS = ("PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FG_PCT", "FT_PCT")   # as 9 categorias
LABELS = {"FG3M": "3PM", "FG_PCT": "FG%", "FT_PCT": "FT%"}
PERCENT = {"FG_PCT": ("FGM", "FGA"), "FT_PCT": ("FTM", "FTA")}
NEGATIVE = {"TOV"}
STRATEGIES = {
    "titulo": (0.70, 0.20, 0.10),
    "equilibrado": (0.45, 0.30, 0.25),
    "reconstrucao": (0.20, 0.35, 0.45),
}


@dataclass(frozen=True)
class League:
    categories: tuple = ALL_CATS                     # qualquer subconjunto das 9 (a liga escolhe)
    weights: dict = field(default_factory=dict)      # categoria -> peso (padrão 1,0; 0 = punt)
    teams: int = 24
    roster: int = 15
    starters: int = 6
    strategy: str = "equilibrado"
    horizon_weights: tuple | None = None             # sobrepõe a estratégia (modo avançado)
    residual_weight: float = 0.04                    # valor residual: fração do VAR de t3 para jovens
    residual_age: float = 26.0                       # idade em t3 a partir da qual o residual some
    min_salary_pct: float = 0.0                      # salário mínimo, em % do teto de um time
    cap_basis: str = "elenco"                        # % do teto: valor acima do 361º ("elenco") ou do 145º ("titulares")
    max_salary_pct: float = 50.0                     # nenhum jogador vale mais que isso do teto de um time
    z_knee: float = 2.0                              # a partir daqui, cada z-score extra vale menos...
    z_slope: float = 0.4                             # ...só esta fração (amortece especialistas de cauda longa)
    dynasty_availability: bool = True                # usar a disponibilidade de vários anos (gfrac_dyn)
    uncertainty: tuple = (0.0, 0.08, 0.15)           # desconto máximo do VAR positivo em t1, t2, t3...
    uncertainty_full_min: float = 5000.0             # ...que some ao chegar a este total de minutos na NBA
    star_power: float = 1.2                          # % do teto ∝ valor^star_power: estrelas valem mais que o linear

    def w(self, c: str) -> float:
        return float(self.weights.get(c, 1.0))

    def hweights(self) -> tuple:
        return self.horizon_weights or STRATEGIES[self.strategy]


def soften(z: pd.DataFrame, knee: float, slope: float) -> pd.DataFrame:
    """Comprime os z-scores além de ±knee: z' = knee + slope·(z − knee). Uma categoria de cauda longa
    (tocos, roubos) não deve valer o dobro das outras só porque sua distribuição é mais esticada."""
    a = z.abs()
    return np.sign(z) * np.where(a > knee, knee + slope * (a - knee), a)


def cap_shares(pos: pd.Series, total: float, cap: float) -> pd.Series:
    """Reparte `total` proporcionalmente a `pos`, sem que ninguém passe de `cap`; o excedente vai para os demais."""
    share = pd.Series(0.0, index=pos.index)
    free = pos > 0
    remaining = total
    while free.any():
        s = pos[free] / pos[free].sum() * remaining
        over = s > cap
        if not over.any():
            share[free] = s
            break
        idx = s[over].index
        share[idx] = cap
        remaining -= cap * len(idx)
        free[idx] = False
    return share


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
    order = df["mpg"].sort_values(ascending=False).index
    pool = order[:n_pool]
    avail = df["gfrac_dyn"] if lg.dynasty_availability and "gfrac_dyn" in df else df["gfrac"]
    for _ in range(iterations):
        z = soften(category_z(df, pool, lg.categories), lg.z_knee, lg.z_slope)
        z = pd.DataFrame(z, index=df.index, columns=list(lg.categories))
        raw = sum(lg.w(c) * z[c] for c in lg.categories)
        new_pool = raw.sort_values(ascending=False).index[:n_pool]
        if set(new_pool) == set(pool):
            break
        pool = new_pool
    ranked = raw.sort_values(ascending=False)
    reserve = ranked.iloc[n_pool] if len(ranked) > n_pool else ranked.iloc[-1]
    eff = avail * raw + (1 - avail) * reserve
    eff = eff.clip(lower=reserve)
    eff_ranked = eff.sort_values(ascending=False)
    repl = eff_ranked.iloc[n_start] if len(eff_ranked) > n_start else eff_ranked.iloc[-1]
    out = z.add_prefix("z_")
    out["valor_bruto"] = raw
    out["valor_efetivo"] = eff
    out["var"] = eff - repl
    out["acima_elenco"] = eff - reserve          # valor acima do melhor jogador fora dos elencos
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
        out[f"elenco_{t}"] = seasons[t]["acima_elenco"]
    # incerteza: projeção longa de quem jogou pouco na NBA é menos confiável; só reduz VAR positivo
    inexp = (1 - t1["min_carreira"] / lg.uncertainty_full_min).clip(0, 1) if "min_carreira" in t1 else 0.0
    out["incerteza_t3"] = lg.uncertainty[2] * inexp
    for u, t in zip(lg.uncertainty, ("t1", "t2", "t3")):
        f = 1 - u * inexp
        for col in (f"var_{t}", f"elenco_{t}"):
            out[col] = np.where(out[col] > 0, out[col] * f, out[col])
    young = ((lg.residual_age - t3["idade_h"].astype(float)) / 4).clip(0, 1).fillna(0)
    out["residual"] = lg.residual_weight * out["var_t3"].clip(lower=0) * young
    out["valor_dynasty"] = sum(w * out[f"var_{t}"] for w, t in zip(hw, ("t1", "t2", "t3"))) + out["residual"]
    for c in lg.categories:
        out[f"contrib_{c}"] = lg.w(c) * seasons["t1"][f"z_{c}"]
    if lg.cap_basis == "elenco":
        # o teto de cada time paga os 15 do elenco, não só os titulares: reparte pelo valor acima do 361º.
        # A ordem é a mesma do valor dynasty (as duas medidas diferem por uma constante em cada temporada).
        basis = sum(w * out[f"elenco_{t}"] for w, t in zip(hw, ("t1", "t2", "t3"))) + out["residual"]
    else:
        basis = out["valor_dynasty"]
    pos = basis.clip(lower=0) ** lg.star_power
    out["pct_teto"] = np.where(pos > 0, cap_shares(pos, lg.teams * 100, lg.max_salary_pct), lg.min_salary_pct)
    out = out.drop(columns=[f"elenco_{t}" for t in ("t1", "t2", "t3")])
    # empates (reservas no piso) desempatam pelo id em texto, igual ao site/value.js
    # (a chave é arredondada a 9 casas para que ruído de ponto flutuante não troque a ordem entre as linguagens)
    out = out.assign(_v=out["valor_dynasty"].round(9), _k=out.index.astype(str))
    out = out.sort_values(["_v", "_k"], ascending=[False, True]).drop(columns=["_v", "_k"])
    out.insert(0, "rank", range(1, len(out) + 1))
    return out


def universe(proj: pd.DataFrame) -> pd.DataFrame:
    """Jogadores valorados: num elenco da NBA hoje (PlayerIndex), que já jogaram nesta temporada
    ou prospectos incluídos pelo analista."""
    idx = RAW / "players" / "index.parquet"
    active = set()
    if idx.exists():
        i = pd.read_parquet(idx, columns=["PERSON_ID", "ROSTER_STATUS"])
        active = set(i.loc[i.ROSTER_STATUS == 1, "PERSON_ID"])
    keep = set(proj.loc[proj.min_cur > 0, "player_id"]) | active
    if "prospecto" in proj:
        keep |= set(proj.loc[proj.prospecto.fillna(False).astype(bool), "player_id"])   # vindos dos ajustes
    return proj[proj.player_id.isin(keep)]


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--estrategia", default="equilibrado", choices=list(STRATEGIES))
    ap.add_argument("--categorias", default=",".join(ALL_CATS),
                    help="categorias da liga, separadas por vírgula (padrão: as 9). Ex.: PTS,REB,AST,STL,BLK,FG3M,TOV")
    a = ap.parse_args(argv)
    cats = tuple(c.strip() for c in a.categorias.split(",") if c.strip())
    bad = [c for c in cats if c not in ALL_CATS]
    if bad:
        raise SystemExit(f"categoria desconhecida: {bad}; use {', '.join(ALL_CATS)}")
    lg = League(categories=cats, strategy=a.estrategia)
    proj = universe(pd.read_parquet(PROCESSED / "projections_model.parquet"))
    r = dynasty(proj, lg)
    r.reset_index().to_parquet(PROCESSED / "ranking_model.parquet", index=False)
    cols = ["rank", "nome", "time_atual", "idade", "var_t1", "var_t2", "var_t3", "valor_dynasty", "pct_teto"]
    print(r[cols].head(30).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
