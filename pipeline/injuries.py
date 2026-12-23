"""Lesões com estimativa de retorno, da ESPN, para o site (CLAUDE.md, seção 32).

Gera `site/data/lesoes.json`. É só informação: não entra no modelo, na nota nem nas projeções.
As datas de `overlays/lesoes.yaml`, tiradas do noticiário, valem no lugar das da ESPN (seção 36).
Roda todo dia no GitHub (.github/workflows/pages.yml).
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

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "site" / "data"
OUT = DATA / "lesoes.json"
OWN = ROOT / "overlays" / "lesoes.yaml"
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


def read_own(text: str) -> list[dict]:
    """Lê e valida a lista própria de datas; um problema por linha na mensagem de erro."""
    items, bad, seen = yaml.safe_load(text) or [], [], set()
    if not isinstance(items, list):
        raise ValueError("overlays/lesoes.yaml: o arquivo precisa ser uma lista")
    for n, x in enumerate(items, 1):
        x = x if isinstance(x, dict) else {}
        who = f"item {n} ({x.get('nome', 'sem nome')})"
        bad += [f"{who}: falta {k}" for k in ("player_id", "nome", "previsao", "fonte", "link") if not x.get(k)]
        bad += [f"{who}: {k} precisa ser uma data AAAA-MM-DD" for k in ("retorno", "publicado", "expira_em") if type(x.get(k)) is not dt.date]
        if not str(x.get("link", "")).startswith("https://"):
            bad.append(f"{who}: link precisa começar com https://")
        if x.get("player_id") in seen:
            bad.append(f"{who}: jogador repetido")
        seen.add(x.get("player_id"))
    if bad:
        raise ValueError("overlays/lesoes.yaml:\n" + "\n".join(bad))
    return items


def apply_own(data: dict, items: list[dict], today: dt.date) -> list[str]:
    """Troca a data da ESPN pela da lista própria. Vencida, ou com notícia mais nova na ESPN, vale a ESPN."""
    log = []
    for x in items:
        p, back = data["jogadores"].get(str(x["player_id"])), x["retorno"].isoformat()
        why = ("venceu" if today > x["expira_em"] or x["retorno"] < today else
               "a ESPN não lista mais como fora" if not p or p["status"] != "fora" else
               "a ESPN dá data mais distante" if p["retorno"] > back else "")
        if not why:
            p.pop("sem_prazo", None)
            p.update(retorno=back, imprensa={"previsao": x["previsao"], "fonte": x["fonte"], "link": x["link"], "data": x["publicado"].isoformat()})
        log.append(f"{x['nome']}: {'ignorada, ' + why if why else 'volta ' + back + ', vale até ' + x['expira_em'].isoformat()}")
    return log


def main() -> None:
    own = read_own(OWN.read_text(encoding="utf-8"))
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
    now = dt.datetime.now(dt.timezone.utc)
    data, missing = build(inj, schedules, names, now)
    for line in apply_own(data, own, now.astimezone(ET).date()):
        print("data própria |", line)
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(data['jogadores'])} jogadores lesionados; {len(missing)} fora da nossa base: {', '.join(missing) or 'nenhum'}")


if __name__ == "__main__":
    main()
