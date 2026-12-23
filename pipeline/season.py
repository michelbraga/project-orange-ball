"""Estatísticas REALIZADAS da temporada corrente para o site (CLAUDE.md, seção 24).

Gera `site/data/temporada.json`: por jogador, as médias por jogo em quatro janelas (temporada, último mês,
última semana e último jogo). São fatos, não projeções: não passam pelo modelo nem mexem nos snapshots, e por isso
podem ser atualizados com mais frequência que o ranking.

Uso:
  python -m pipeline.season            # usa os logs já baixados
  python -m pipeline.season --baixar   # baixa antes só os jogos da temporada corrente (cerca de 1 minuto)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

import pandas as pd

from pipeline import current_season_start, season_str

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "site" / "data" / "temporada.json"
STATS = ["MIN", "PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FGM", "FGA", "FTM", "FTA"]
BASE = ROOT / "data" / "processed" / "gamelogs_current.parquet"     # jogos da temporada, no git: ponto de partida de pipeline/daily.py
LOG_COLS = ["PLAYER_ID", "PLAYER_NAME", "TEAM_ABBREVIATION", "GAME_ID", "GAME_DATE", "MATCHUP", "WL", *STATS]
WINDOWS = {"mes": 30, "semana": 7}       # dias corridos, contando o último dia com jogos


def _means(g: pd.DataFrame) -> pd.DataFrame:
    by = g.groupby("PLAYER_ID")
    out = by[STATS].mean().round(3)
    out.insert(0, "J", by.size())
    return out


def build(logs: pd.DataFrame, season: str, ages: dict | None = None) -> dict:
    """`logs`: um registro por jogador-jogo da temporada. Só conta jogo em que o jogador entrou em quadra."""
    d = logs.copy()
    d["GAME_DATE"] = pd.to_datetime(d["GAME_DATE"])
    last = d["GAME_DATE"].max()
    team_games = d.groupby("TEAM_ABBREVIATION")["GAME_ID"].nunique()
    team_dates = d.drop_duplicates(["TEAM_ABBREVIATION", "GAME_ID"]).groupby("TEAM_ABBREVIATION")["GAME_DATE"]
    team_dates = {t: x.to_numpy() for t, x in team_dates}
    d = d[d["MIN"] > 0].sort_values(["GAME_DATE", "GAME_ID"])
    latest = d.groupby("PLAYER_ID").tail(1).set_index("PLAYER_ID")
    frames = {"temporada": _means(d)}
    for k, days in WINDOWS.items():
        frames[k] = _means(d[d["GAME_DATE"] > last - pd.Timedelta(days=days)])
    frames["jogo"] = _means(latest.reset_index())
    records = {k: f.to_dict("index") for k, f in frames.items()}
    ages = ages or {}
    players = []
    # jogos do time em cada janela: a parte que o jogador disputou é a disponibilidade dele no ranking do período
    in_window = {k: {t: int((x > (last - pd.Timedelta(days=n)).to_datetime64()).sum()) for t, x in team_dates.items()} for k, n in WINDOWS.items()}
    for pid, r in latest.iterrows():
        p = {"id": str(pid), "nome": r["PLAYER_NAME"], "time": r["TEAM_ABBREVIATION"], "idade": ages.get(str(pid)),
             "jogos_time": int(team_games[r["TEAM_ABBREVIATION"]]),
             "jogos_periodo": {k: in_window[k][r["TEAM_ABBREVIATION"]] for k in WINDOWS},
             "fora": int((team_dates[r["TEAM_ABBREVIATION"]] > r["GAME_DATE"].to_datetime64()).sum()),   # jogos seguidos que perdeu
             "ultimo": {"data": r["GAME_DATE"].date().isoformat(), "partida": r["MATCHUP"], "resultado": r["WL"]}}
        for k in frames:
            if pid in records[k]:
                p[k] = records[k][pid]
        players.append(p)
    return {"schema": 1, "temporada": season, "data_corte": last.date().isoformat(), "jogadores": players}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--baixar", action="store_true", help="baixa os jogos da temporada corrente antes")
    a = ap.parse_args(argv)
    start = current_season_start(dt.date.today())
    if a.baixar:
        from pipeline.ingest import ingest_seasons
        ingest_seasons(start, start, start)
    logs = pd.read_parquet(RAW / "gamelogs" / f"{season_str(start)}.parquet")[LOG_COLS]
    logs.to_parquet(BASE, index=False)
    write(logs)


def write(logs: pd.DataFrame) -> None:
    first = pd.to_datetime(logs["GAME_DATE"]).min()
    start = current_season_start(first.date())
    ps = pd.read_parquet(ROOT / "data" / "processed" / "player_seasons.parquet")
    ps = ps[ps.season_start == start]
    ages = {str(i): int(x) for i, x in zip(ps.player_id, ps.idade) if pd.notna(x)}
    data = build(logs, season_str(start), ages)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(data['jogadores'])} jogadores, jogos até {data['data_corte']}, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
