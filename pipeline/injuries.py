"""Lesões com estimativa de retorno, da ESPN, para o site (CLAUDE.md, seção 32).

Gera `site/data/lesoes.json`. É só informação: não entra no modelo, na nota nem nas projeções.
Roda todo dia no GitHub (.github/workflows/pages.yml), por isso usa só a biblioteca padrão do Python.
O endereço da ESPN é público, mas não oficial: se mudar ou falhar, o comando termina com erro e não grava nada.

Uso: python -m pipeline.injuries
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import re
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "site" / "data"
OUT = DATA / "lesoes.json"
API = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
ET = ZoneInfo("America/New_York")        # o "dia do jogo" da NBA é o da costa leste
STATUS = {"Out": "fora", "Day-To-Day": "duvida"}
# a ESPN sempre preenche uma data, mesmo quando o texto dela diz que não há prazo; aí a data vale só como mínimo
OPEN = re.compile(r"(?:without an? (?:\w+ )?|(?:is|still) no )time(?:table|line)|week-to-week|indefinitely", re.I)
PART = {"Knee": "joelho", "Ankle": "tornozelo", "Hamstring": "posterior da coxa", "Back": "costas", "Foot": "pé", "Achilles": "tendão de Aquiles",
        "Calf": "panturrilha", "Shoulder": "ombro", "Toe": "dedo do pé", "Illness": "doença", "Groin": "virilha", "Concussion": "concussão",
        "Hip": "quadril", "Neck": "pescoço", "Wrist": "punho", "Personal": "motivo pessoal", "Teeth": "dente", "Hand": "mão", "Heel": "calcanhar",
        "Finger": "dedo da mão", "Thumb": "polegar", "Elbow": "cotovelo", "Abdomen": "abdômen", "Face": "rosto", "Leg": "perna",
        "Pectoral": "peitoral", "Nose": "nariz", "Thigh": "coxa", "Quadriceps": "coxa", "Lower Leg": "perna", "Oblique": "oblíquo", "Eye": "olho",
        "Head": "cabeça", "Ribs": "costela", "Rib": "costela", "Forearm": "antebraço", "Arm": "braço", "Biceps": "bíceps", "Triceps": "tríceps",
        "Suspension": "suspensão", "Rest": "descanso", "Shin": "canela", "Chest": "peito", "Adductor": "adutor", "Hip Flexor": "quadril"}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("-", " ")
    return " ".join(re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", re.sub(r"[^a-z ]", "", s)).split())


def get(path: str) -> dict:
    req = urllib.request.Request(f"{API}/{path}", headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)


def game_days(schedule: dict) -> list[str]:
    """Dias de jogo do time na temporada regular, na data da costa leste."""
    return sorted({dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00")).astimezone(ET).date().isoformat() for e in schedule["events"]})


def build(injuries: dict, schedules: dict[str, dict], names: dict[str, set[str]], now: dt.datetime) -> tuple[dict, list[str]]:
    """`names`: nome normalizado -> ids da nossa base. Quem não casa com exatamente um id fica de fora e é listado."""
    today = now.astimezone(ET).date().isoformat()
    players, agenda, missing, end = {}, {}, [], ""
    for team in injuries["injuries"]:
        days = game_days(schedules[team["id"]])
        end = max([end, *days[-1:]])
        for i in team["injuries"]:
            back, status = (i.get("details") or {}).get("returnDate"), STATUS.get(i.get("status"))
            if not status or not back:
                continue
            ids = names.get(norm(i["athlete"]["displayName"]), set())
            if len(ids) != 1:
                missing.append(i["athlete"]["displayName"])
                continue
            players[next(iter(ids))] = {"status": status, "lesao": PART.get(i["details"].get("type"), ""), "retorno": back, "time": team["id"]}
            if OPEN.search(f"{i.get('shortComment')} {i.get('longComment')}"):
                players[next(iter(ids))]["sem_prazo"] = True
            agenda[team["id"]] = [d for d in days if d >= today]
    return {"schema": 1, "fonte": "ESPN", "atualizado": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "fim": end,
            "jogadores": players, "agenda": agenda}, missing


def main() -> None:
    names: dict[str, set[str]] = {}
    for f in ("current.json", "temporada.json"):
        for p in json.loads((DATA / f).read_text(encoding="utf-8"))["jogadores"]:
            names.setdefault(norm(p["nome"]), set()).add(p["id"])
    inj = get("injuries")
    if inj.get("status") != "success" or not isinstance(inj.get("injuries"), list):
        raise SystemExit("resposta inesperada da ESPN; nada foi gravado")
    ids = [t["id"] for t in inj["injuries"]]
    with ThreadPoolExecutor(4) as ex:
        schedules = dict(zip(ids, ex.map(lambda t: get(f"teams/{t}/schedule?seasontype=2"), ids)))
    data, missing = build(inj, schedules, names, dt.datetime.now(dt.timezone.utc))
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(data['jogadores'])} jogadores lesionados; {len(missing)} fora da nossa base: {', '.join(missing) or 'nenhum'}")


if __name__ == "__main__":
    main()
