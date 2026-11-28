"""Ingestão de dados do stats.nba.com via nba_api (Etapa 1).

O que baixa, por temporada regular:
  - data/raw/gamelogs/{temporada}.parquet   todos os jogos de todos os jogadores (LeagueGameLog).
    Disponível desde 1946-47. É a base de tudo: totais por temporada, times, e o recorte
    mensal da temporada corrente (basta filtrar por GAME_DATE).
  - data/raw/dash/{temporada}.parquet       totais por jogador com idade (LeagueDashPlayerStats), desde 1996-97.
  - data/raw/starters/{temporada}.parquet   os mesmos totais só nos jogos como titular -> GS, desde 1996-97.
Por jogador:
  - data/raw/players/index.parquet          PlayerIndex histórico: posição, altura, draft (uma chamada).
  - data/cache/player_info/{id}.json         CommonPlayerInfo: data de nascimento (uma chamada por jogador).
  - data/raw/players/info.parquet            consolidado do cache acima.

Temporadas encerradas já baixadas não são baixadas de novo. A temporada corrente é sempre
rebaixada, e uma cópia datada fica em data/raw/current/ (permite comparar com o snapshot mais tarde).

Uso:
  python -m pipeline.ingest                     # tudo (temporadas + jogadores)
  python -m pipeline.ingest --skip-players      # só temporadas
  python -m pipeline.ingest --players-only      # só datas de nascimento (lento, retomável)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

import pandas as pd
from nba_api.stats.endpoints import (
    commonplayerinfo,
    leaguedashplayerstats,
    leaguegamelog,
    playerindex,
)

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
CACHE = ROOT / "data" / "cache"

FIRST_SEASON = 1946          # 1946-47: primeira temporada com log de jogos
FIRST_DASH_SEASON = 1996     # 1996-97: primeira com LeagueDashPlayerStats (idade, titular)
PAUSE = 0.8                  # segundos entre requisições
TIMEOUT = 60
RETRIES = 5


def season_str(start_year: int) -> str:
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def current_season_start(today: dt.date | None = None) -> int:
    today = today or dt.date.today()
    # A temporada regular começa em outubro; antes disso, a corrente é a do ano anterior.
    return today.year if today.month >= 10 else today.year - 1


def call(fn, what: str):
    """Chama um endpoint com pausa, novas tentativas e espera crescente."""
    last = None
    for attempt in range(1, RETRIES + 1):
        try:
            time.sleep(PAUSE)
            return fn()
        except Exception as e:  # noqa: BLE001 - qualquer falha de rede/JSON merece nova tentativa
            last = e
            wait = PAUSE * 2 ** attempt
            print(f"  ! {what}: tentativa {attempt}/{RETRIES} falhou ({type(e).__name__}); esperando {wait:.0f}s",
                  file=sys.stderr, flush=True)
            time.sleep(wait)
    raise RuntimeError(f"Falhou depois de {RETRIES} tentativas: {what}") from last


def save(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)  # gravação atômica: um arquivo nunca fica pela metade


def ingest_seasons(first: int, last: int, current: int) -> None:
    for y in range(first, last + 1):
        s = season_str(y)
        is_current = y == current
        jobs = [("gamelogs", lambda s=s: leaguegamelog.LeagueGameLog(
            season=s, player_or_team_abbreviation="P",
            season_type_all_star="Regular Season", timeout=TIMEOUT).get_data_frames()[0])]
        if y >= FIRST_DASH_SEASON:
            jobs += [
                ("dash", lambda s=s: leaguedashplayerstats.LeagueDashPlayerStats(
                    season=s, per_mode_detailed="Totals", timeout=TIMEOUT).get_data_frames()[0]),
                ("starters", lambda s=s: leaguedashplayerstats.LeagueDashPlayerStats(
                    season=s, per_mode_detailed="Totals", starter_bench_nullable="Starters",
                    timeout=TIMEOUT).get_data_frames()[0]),
            ]
        for kind, fn in jobs:
            path = RAW / kind / f"{s}.parquet"
            if path.exists() and not is_current:
                continue
            df = call(fn, f"{kind} {s}")
            df["SEASON"] = s
            save(df, path)
            if is_current:
                save(df, RAW / "current" / f"{kind}_{s}_{dt.date.today():%Y-%m-%d}.parquet")
            print(f"{kind:9s} {s}: {len(df):6d} linhas", flush=True)


def ingest_player_index() -> pd.DataFrame:
    path = RAW / "players" / "index.parquet"
    df = call(lambda: playerindex.PlayerIndex(
        historical_nullable="1", season=season_str(current_season_start()),
        timeout=TIMEOUT).get_data_frames()[0], "player index")
    save(df, path)
    print(f"player index: {len(df)} jogadores", flush=True)
    return df


def ingest_player_info() -> None:
    """Datas de nascimento, uma chamada por jogador que aparece nos logs. Retomável."""
    ids: set[int] = set()
    for f in sorted((RAW / "gamelogs").glob("*.parquet")):
        ids.update(pd.read_parquet(f, columns=["PLAYER_ID"]).PLAYER_ID.astype(int))
    cache = CACHE / "player_info"
    cache.mkdir(parents=True, exist_ok=True)
    # .sem_dados marca quem o endpoint nunca devolve (ex.: 79635, 200603): não tenta de novo a cada mês
    todo = sorted(i for i in ids if not (cache / f"{i}.json").exists() and not (cache / f"{i}.sem_dados").exists())
    print(f"player info: {len(ids)} jogadores, {len(todo)} a baixar", flush=True)
    for n, pid in enumerate(todo, 1):
        try:
            df = call(lambda pid=pid: commonplayerinfo.CommonPlayerInfo(
                player_id=pid, timeout=TIMEOUT).get_data_frames()[0], f"player {pid}")
            rec = df.iloc[0].to_dict() if len(df) else {"PERSON_ID": pid}
        except RuntimeError as e:
            if isinstance(e.__cause__, KeyError):      # o endpoint respondeu, mas sem os dados do jogador
                (cache / f"{pid}.sem_dados").write_text(str(e))
                print(f"  ! {e}; sem dados no endpoint, não será tentado de novo", file=sys.stderr)
            else:                                       # falha de rede: tenta de novo na próxima execução
                print(f"  ! {e}; segue para o próximo (rode de novo para retomar)", file=sys.stderr)
            continue
        (cache / f"{pid}.json").write_text(json.dumps(rec, default=str))
        if n % 100 == 0:
            print(f"  {n}/{len(todo)}", flush=True)
    consolidate_player_info()


def consolidate_player_info() -> None:
    recs = [json.loads(p.read_text()) for p in (CACHE / "player_info").glob("*.json")]
    if not recs:
        return
    df = pd.DataFrame(recs)
    keep = [c for c in ["PERSON_ID", "DISPLAY_FIRST_LAST", "BIRTHDATE", "COUNTRY", "HEIGHT", "WEIGHT",
                        "POSITION", "FROM_YEAR", "TO_YEAR", "DRAFT_YEAR", "DRAFT_ROUND", "DRAFT_NUMBER"]
            if c in df.columns]
    df = df[keep].astype({"PERSON_ID": int})
    df["BIRTHDATE"] = pd.to_datetime(df["BIRTHDATE"], errors="coerce")
    save(df, RAW / "players" / "info.parquet")
    print(f"player info consolidado: {len(df)} jogadores, {df.BIRTHDATE.notna().sum()} com nascimento", flush=True)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--first", type=int, default=FIRST_SEASON, help="ano de início da primeira temporada")
    ap.add_argument("--skip-players", action="store_true")
    ap.add_argument("--players-only", action="store_true")
    a = ap.parse_args(argv)
    current = current_season_start()
    if not a.players_only:
        ingest_seasons(a.first, current, current)
    if not a.skip_players:
        ingest_player_index()
        ingest_player_info()


if __name__ == "__main__":
    main()
