"""Base jogador-temporada a partir dos logs de jogos (Etapa 1).

Saída: data/processed/player_seasons.parquet, uma linha por jogador e temporada (temporada regular):
  player_id, nome, season, season_start, idade, times ("BOS/LAL", na ordem), gp, gs, min,
  totais de PTS REB AST STL BLK FG3M TOV FGM FGA FTM FTA OREB DREB,
  {CAT}_min = minutos nos jogos em que a categoria foi registrada (cobertura parcial em eras antigas;
              a taxa por 36 correta é CAT / CAT_min * 36),
  season_games = jogos do time com mais jogos na temporada (82 numa temporada normal, ou até a data de corte),
  gp_blow, min_blow = jogos e minutos em blowouts (margem final ≥ 20), liga_blow = % de jogos-time da liga
              decididos por 20+ naquela temporada.

`build(asof=...)` recorta tudo até uma data. Com isso se reconstrói a situação de qualquer mês de
qualquer temporada: é o recorte mensal da seção 4.3 e a base do backtest no meio da temporada.

Idade = idade completa em 1º de fevereiro do segundo ano da temporada (convenção usual);
sem data de nascimento, usa a idade do LeagueDashPlayerStats (desde 1996-97).
"""
from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"

BLOWOUT = 20   # margem final a partir da qual o jogo conta como blowout

CATS = ["PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FGM", "FGA", "FTM", "FTA", "OREB", "DREB"]


def load_gamelogs(seasons: list[str] | None = None) -> pd.DataFrame:
    files = sorted((RAW / "gamelogs").glob("*.parquet"))
    if seasons:
        files = [f for f in files if f.stem in seasons]
    cols = ["SEASON", "PLAYER_ID", "PLAYER_NAME", "TEAM_ABBREVIATION", "GAME_ID", "GAME_DATE", "MIN", *CATS]
    df = pd.concat([pd.read_parquet(f, columns=cols) for f in files], ignore_index=True)
    df["GAME_DATE"] = pd.to_datetime(df["GAME_DATE"])
    df["MIN"] = pd.to_numeric(df["MIN"], errors="coerce")
    return df


def aggregate(g: pd.DataFrame) -> pd.DataFrame:
    """Logs de jogos -> uma linha por jogador-temporada."""
    g = g.sort_values("GAME_DATE")
    key = ["PLAYER_ID", "SEASON"]
    grp = g.groupby(key, sort=False)
    out = grp.agg(nome=("PLAYER_NAME", "last"), gp=("GAME_ID", "nunique"), min=("MIN", "sum"),
                  primeiro_jogo=("GAME_DATE", "min"), ultimo_jogo=("GAME_DATE", "max"))
    out["times"] = grp["TEAM_ABBREVIATION"].agg(lambda s: "/".join(dict.fromkeys(s)))
    out["time_atual"] = grp["TEAM_ABBREVIATION"].last()
    out["n_times"] = out["times"].str.count("/") + 1
    for c in CATS:
        out[c] = grp[c].sum(min_count=1)                      # NaN se a categoria nunca foi registrada
        out[f"{c}_min"] = g["MIN"].where(g[c].notna()).groupby([g[k] for k in key]).sum()
    # blowouts: margem final do jogo, somando os pontos dos jogadores de cada time
    team_pts = g.groupby(["GAME_ID", "TEAM_ABBREVIATION"]).PTS.transform("sum")
    game_pts = g.groupby("GAME_ID").PTS.transform("sum")
    tp = g.drop_duplicates(["GAME_ID", "TEAM_ABBREVIATION"])
    n_teams = g.groupby("GAME_ID").TEAM_ABBREVIATION.transform("nunique")
    blow = ((2 * team_pts - game_pts).abs() >= BLOWOUT) & (n_teams == 2)
    gb = g[blow]
    out["gp_blow"] = gb.groupby(key).GAME_ID.nunique().reindex(out.index, fill_value=0)
    out["min_blow"] = gb.groupby(key)["MIN"].sum().reindex(out.index, fill_value=0.0)
    # jogos da temporada: o time com mais jogos (até a data de corte)
    team_games = g.groupby(["SEASON", "TEAM_ABBREVIATION"]).GAME_ID.nunique().groupby("SEASON").max()
    out = out.reset_index()
    out["season_games"] = out["SEASON"].map(team_games)
    tb = blow[tp.index].groupby(g.loc[tp.index, "SEASON"]).mean()      # % de jogos-time decididos por 20+
    out["liga_blow"] = out["SEASON"].map(tb)
    return out


def add_gs(ps: pd.DataFrame) -> pd.DataFrame:
    frames = [pd.read_parquet(f, columns=["PLAYER_ID", "GP", "SEASON"])
              for f in sorted((RAW / "starters").glob("*.parquet"))]
    if not frames:
        ps["gs"] = np.nan
        return ps
    st = pd.concat(frames).rename(columns={"GP": "gs"})
    ps = ps.merge(st, on=["PLAYER_ID", "SEASON"], how="left")
    dash_seasons = set(st.SEASON)
    ps.loc[ps.SEASON.isin(dash_seasons) & ps.gs.isna(), "gs"] = 0   # nunca foi titular
    return ps


def add_age(ps: pd.DataFrame) -> pd.DataFrame:
    end_year = ps["SEASON"].str[:4].astype(int) + 1
    ref = pd.to_datetime(end_year.astype(str) + "-02-01")
    info_path = RAW / "players" / "info.parquet"
    if info_path.exists():
        info = pd.read_parquet(info_path, columns=["PERSON_ID", "BIRTHDATE"])
        ps = ps.merge(info.rename(columns={"PERSON_ID": "PLAYER_ID", "BIRTHDATE": "nascimento"}),
                      on="PLAYER_ID", how="left")
    else:
        ps["nascimento"] = pd.NaT
    b = ps["nascimento"]
    age = ref.dt.year - b.dt.year - ((ref.dt.month < b.dt.month) |
                                     ((ref.dt.month == b.dt.month) & (ref.dt.day < b.dt.day))).astype(int)
    ps["idade"] = age.astype("Float64")
    ps["idade_fonte"] = np.where(b.notna(), "nascimento", None)
    dash = [pd.read_parquet(f, columns=["PLAYER_ID", "AGE", "SEASON"]) for f in sorted((RAW / "dash").glob("*.parquet"))]
    if dash:
        d = pd.concat(dash).drop_duplicates(["PLAYER_ID", "SEASON"])
        ps = ps.merge(d, on=["PLAYER_ID", "SEASON"], how="left")
        fill = ps["idade"].isna() & ps["AGE"].notna()
        ps.loc[fill, "idade"] = ps.loc[fill, "AGE"].astype(float).round()
        ps.loc[fill, "idade_fonte"] = "dash"
        ps = ps.drop(columns="AGE")
    return ps


def build(asof: dt.date | None = None, seasons: list[str] | None = None) -> pd.DataFrame:
    return from_gamelogs(load_gamelogs(seasons), asof)


def from_gamelogs(g: pd.DataFrame, asof: dt.date | None = None) -> pd.DataFrame:
    """Mesmo que build(), mas a partir de logs já carregados (o backtest reaproveita a leitura)."""
    if asof is not None:
        g = g[g["GAME_DATE"] <= pd.Timestamp(asof)]
    ps = aggregate(g)
    ps = add_gs(ps)
    if asof is not None:
        ps["gs"] = np.nan   # GS vem de totais da temporada inteira; não vale para recortes
    ps = add_age(ps)
    ps.insert(2, "season_start", ps["SEASON"].str[:4].astype(int))
    ps = ps.rename(columns={"PLAYER_ID": "player_id", "SEASON": "season"})
    return ps.sort_values(["season_start", "player_id"]).reset_index(drop=True)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--asof", type=dt.date.fromisoformat, help="data de corte (AAAA-MM-DD)")
    a = ap.parse_args(argv)
    ps = build(a.asof)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    name = "player_seasons.parquet" if a.asof is None else f"player_seasons_{a.asof}.parquet"
    ps.to_parquet(PROCESSED / name, index=False)
    print(f"{name}: {len(ps)} jogador-temporadas, {ps.season.nunique()} temporadas")


if __name__ == "__main__":
    main()
