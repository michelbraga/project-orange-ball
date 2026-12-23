"""Atualização diária no GitHub: estatísticas da temporada e lesões (CLAUDE.md, seção 33).

O stats.nba.com bloqueia servidores de nuvem, então os jogos novos vêm dos box scores da ESPN. A base são os jogos já
baixados da NBA (`data/processed/gamelogs_current.parquet`, gravado por pipeline/season.py no Mac do autor); daqui saem
só os dias seguintes. Não roda o modelo: projeções e dynasty não mudam.

Cada arquivo é independente e só é trocado se vier completo. Se algo falhar, vale o mais recente entre o do
repositório e o que já está no ar.

Uso: python -m pipeline.daily
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from pipeline import injuries, season
from pipeline.injuries import DATA, ET, get, norm

LIVE = "https://michelbraga.github.io/project-orange-ball/data"
TEAM = {"GS": "GSW", "NO": "NOP", "NY": "NYK", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS"}      # ESPN -> NBA
CANCELED = {"STATUS_POSTPONED", "STATUS_CANCELED"}


def games_of(scoreboard: dict, teams: set[str]) -> list[dict]:
    """Jogos encerrados da temporada regular no dia. Jogo sem resultado, que não foi adiado, é erro: o dia está incompleto."""
    out = []
    for e in scoreboard["events"]:
        c = e["competitions"][0]
        abbr = {TEAM.get(t["team"]["abbreviation"], t["team"]["abbreviation"]) for t in c["competitors"]}
        note = " ".join(n.get("headline", "") for n in c.get("notes", []))
        if e["season"]["type"] != 2 or not abbr <= teams or ("Cup" in note and "Championship" in note):
            continue                                       # playoffs, All-Star e final da NBA Cup não contam na temporada regular
        kind = e["status"]["type"]
        if kind["name"] in CANCELED:
            continue
        if not kind["completed"]:
            raise RuntimeError(f"jogo sem resultado final: {e['name']}")
        out.append(e)
    return out


def rows_of(event: dict, summary: dict, day: str, ids: dict[str, set[int]]) -> tuple[list[dict], set[str]]:
    """Linhas de um box score, com as mesmas colunas dos logs da NBA. Quem não casa com um só id fica de fora e é listado."""
    side = {t["team"]["id"]: t for t in event["competitions"][0]["competitors"]}
    ab = {i: TEAM.get(t["team"]["abbreviation"], t["team"]["abbreviation"]) for i, t in side.items()}
    teams, rows, unknown = summary["boxscore"]["players"], [], set()
    if len(teams) != 2:
        raise RuntimeError(f"box score incompleto: {event['name']}")
    for t in teams:
        tid = t["team"]["id"]
        rival = next(i for i in side if i != tid)
        block, played = t["statistics"][0], 0
        for a in block["athletes"]:
            v = dict(zip(block["names"], a.get("stats") or []))
            if a.get("didNotPlay") or not v.get("MIN", "").isdigit():
                continue
            played += 1
            name, two = a["athlete"]["displayName"], lambda k: [int(x) for x in v[k].split("-")]
            hit = ids.get(norm(name), set())
            if len(hit) != 1:
                unknown.add(name)
                continue
            (fgm, fga), (tpm, _), (ftm, fta) = two("FG"), two("3PT"), two("FT")
            rows.append({"PLAYER_ID": next(iter(hit)), "PLAYER_NAME": name, "TEAM_ABBREVIATION": ab[tid], "GAME_ID": "E" + event["id"], "GAME_DATE": day,
                         "MATCHUP": f"{ab[tid]} {'vs.' if side[tid]['homeAway'] == 'home' else '@'} {ab[rival]}", "WL": "W" if side[tid].get("winner") else "L",
                         "MIN": int(v["MIN"]), "PTS": int(v["PTS"]), "REB": int(v["REB"]), "AST": int(v["AST"]), "STL": int(v["STL"]), "BLK": int(v["BLK"]),
                         "TOV": int(v["TO"]), "FG3M": tpm, "FGM": fgm, "FGA": fga, "FTM": ftm, "FTA": fta})
        if played < 5:
            raise RuntimeError(f"box score incompleto: {event['name']}")
    return rows, unknown


def update(base: pd.DataFrame, today: dt.date) -> pd.DataFrame:
    """Base + jogos da ESPN até ontem. O último dia da base é refeito, porque pode ter sido baixado com jogos em andamento."""
    base = base.assign(GAME_DATE=base["GAME_DATE"].astype(str).str[:10])
    first = dt.date.fromisoformat(base["GAME_DATE"].max())
    days = [(first + dt.timedelta(days=i)).isoformat() for i in range((today - first).days)]
    if not days:
        return base
    ids: dict[str, set[int]] = {}
    names = base.drop_duplicates("PLAYER_ID", keep="last")
    for i, n in zip(names["PLAYER_ID"], names["PLAYER_NAME"]):
        ids.setdefault(norm(n), set()).add(int(i))
    for p in json.loads((DATA / "current.json").read_text(encoding="utf-8"))["jogadores"]:      # quem ainda não tinha jogado
        ids.setdefault(norm(p["nome"]), set()).add(int(p["id"]))
    teams = set(base["TEAM_ABBREVIATION"])
    with ThreadPoolExecutor(4) as ex:
        boards = list(ex.map(lambda d: get("scoreboard?dates=" + d.replace("-", "")), days))
        games = [(d, e) for d, b in zip(days, boards) for e in games_of(b, teams)]
        boxes = list(ex.map(lambda g: get("summary?event=" + g[1]["id"]), games))
    rows, unknown = [], set()
    for (d, e), b in zip(games, boxes):
        r, u = rows_of(e, b, d, ids)
        rows += r
        unknown |= u
    print(f"ESPN: {len(games)} jogos de {days[0]} a {days[-1]}; fora da base: {', '.join(sorted(unknown)) or 'ninguém'}")
    # nome sempre igual ao da NBA, com acentos
    official = dict(zip(names["PLAYER_ID"], names["PLAYER_NAME"]))
    new = pd.DataFrame(rows, columns=season.LOG_COLS)
    new["PLAYER_NAME"] = [official.get(i, n) for i, n in zip(new["PLAYER_ID"], new["PLAYER_NAME"])]
    return pd.concat([base[base["GAME_DATE"] < first.isoformat()], new], ignore_index=True)


def stats() -> None:
    base = pd.read_parquet(season.BASE)
    season.write(update(base, dt.datetime.now(ET).date()))


def keep_newest(name: str, field: str) -> None:
    """Depois de uma falha: entre o arquivo do repositório e o que está no ar, fica o mais recente."""
    try:
        with urllib.request.urlopen(f"{LIVE}/{name}", timeout=30) as r:
            live = r.read()
        mine = DATA / name
        if not mine.exists() or json.loads(live)[field] > json.loads(mine.read_text(encoding="utf-8"))[field]:
            mine.write_bytes(live)
    except Exception as e:  # noqa: BLE001 (sem rede, segue com o do repositório)
        print(f"não consegui ler {name} no ar: {e}")


def main() -> None:
    for name, job, field in (("temporada.json", stats, "data_corte"), ("lesoes.json", injuries.main, "atualizado")):
        try:
            job()
        except (Exception, SystemExit) as e:  # noqa: BLE001 (uma falha aqui não pode impedir a publicação do site)
            print(f"::warning::{name} não foi atualizado: {type(e).__name__}: {e}")
            keep_newest(name, field)


if __name__ == "__main__":
    main()
