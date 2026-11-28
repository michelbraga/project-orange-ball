"""Monta o snapshot do mês e o JSON do site (Etapa 4, seção 8, passo 5).

  1. Lê as projeções do modelo (`make model`) e aplica os ajustes do analista (`overlays/ajustes.yaml`).
  2. Grava `snapshots/AAAA-MM/projections.json` e copia para `site/data/current.json`.

O JSON traz PROJEÇÕES, não valores: o site recalcula o ranking no navegador para cada configuração de liga.
Para jogadores com ajuste, também traz a projeção do modelo antes do ajuste, para o site mostrar
o valor antes e depois.

Um snapshot já commitado no git é um snapshot publicado e nunca é sobrescrito (seção 8).

Uso:
  python -m pipeline.build                 # snapshot com a data de corte das projeções (make model)

O snapshot vai para snapshots/AAAA-MM/; se o do mês já foi publicado, para snapshots/AAAA-MM-DD/.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import overlay
from pipeline.trend import current_trends
from pipeline.value import League, dynasty, universe

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
SNAPSHOTS = ROOT / "snapshots"
SITE_DATA = ROOT / "site" / "data"

STATS = ["PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FGM", "FGA", "FTM", "FTA"]
SCHEMA = 1


def _horizon(row) -> dict:
    d = {"MIN": row["mpg"], "JOGOS": row["gfrac"], "JOGOS_DYN": row["gfrac_dyn"]}
    d.update({c: row[f"pg_{c}"] for c in STATS})
    return {k: (None if pd.isna(v) else round(float(v), 4)) for k, v in d.items()}


HIST_STATS = ["PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV"]


def history(ps: pd.DataFrame, season_start: int, ids: set) -> dict:
    """Médias por jogo das últimas 4 temporadas (a corrente até a data de corte) de cada jogador."""
    h = ps[(ps.season_start >= season_start - 3) & (ps.season_start <= season_start) & ps.player_id.isin(ids)
           & (ps.gp > 0)].sort_values("season_start")
    out: dict = {}
    for r in h.itertuples(index=False):
        d = {"temporada": r.season, "times": r.times, "jogos": int(r.gp), "MIN": round(r.min / r.gp, 1)}
        d.update({c: round(getattr(r, c) / r.gp, 2) for c in HIST_STATS})
        d["FG_PCT"] = round(r.FGM / r.FGA, 3) if r.FGA else None
        d["FT_PCT"] = round(r.FTM / r.FTA, 3) if r.FTA else None
        out.setdefault(str(r.player_id), []).append(d)
    return out


def snapshot_dir(data_date: dt.date) -> Path:
    """Pasta do snapshot: AAAA-MM; se a do mês já foi publicada, AAAA-MM-DD (atualização no meio do mês)."""
    month = SNAPSHOTS / data_date.strftime("%Y-%m")
    if (month / "projections.json").exists() and is_published(month / "projections.json"):
        return SNAPSHOTS / data_date.strftime("%Y-%m-%d")
    return month


def to_json(adjusted: pd.DataFrame, model: pd.DataFrame, valid: list[dict], asof: dt.date, season: str,
            hist: dict | None = None, trends: dict | None = None) -> dict:
    players = []
    hist = hist or {}
    trends = trends or {}
    model_idx = model.set_index(["player_id", "horizonte"])
    for pid, g in adjusted.groupby("player_id", sort=False):
        g = g.set_index("horizonte")
        t1 = g.loc["t1"] if "t1" in g.index else g.iloc[0]
        adj_ids = sorted({i for lst in g["ajustes"] for i in lst})
        p = {
            "id": str(pid),
            "nome": t1["nome"],
            "time": t1["time_atual"] or "",
            "idade": None if pd.isna(t1["idade"]) else int(t1["idade"]),
            "novato": bool(t1.get("novato", False)),
            "prospecto": bool(t1.get("prospecto", False)),
            "min_carreira": round(float(t1.get("min_carreira", 0) or 0)),
            "tags": sorted({t for i in adj_ids for t in valid[i].get("tags", [])}),
            "proj": {h: _horizon(g.loc[h]) for h in ("t1", "t2", "t3") if h in g.index},
            "historico": hist.get(str(pid), []),
        }
        if str(pid) in trends:
            p["tendencia"] = trends[str(pid)]
        if adj_ids:
            p["ajustes"] = [{k: (str(v) if isinstance(v, (dt.date, dt.datetime)) else v)
                             for k, v in valid[i].items() if k not in ("efeito", "player_id")}
                            | {"efeito": valid[i]["efeito"]} for i in adj_ids]
            if not p["prospecto"]:
                p["proj_modelo"] = {h: _horizon(model_idx.loc[(pid, h)]) for h in ("t1", "t2", "t3")
                                    if (pid, h) in model_idx.index}
        players.append(p)
    return {
        "schema": SCHEMA,
        "snapshot": asof.strftime("%Y-%m"),
        "data_corte": asof.isoformat(),
        "temporada": season,
        "gerado_em": dt.datetime.now().isoformat(timespec="seconds"),
        "fonte": "stats.nba.com via nba_api; projeções do Project Orange Ball",
        "liga_padrao": {"times": 24, "elenco": 15, "titulares": 6, "estrategia": "equilibrado"},
        "jogadores": players,
    }


def from_json(data: dict, which: str = "proj") -> pd.DataFrame:
    """Reconstrói o DataFrame de projeções (formato de pipeline.project) a partir do JSON publicado."""
    rows = []
    for p in data["jogadores"]:
        src = p.get(which) or p["proj"]
        for k, (h, v) in enumerate(src.items()):
            r = {"player_id": p["id"], "nome": p["nome"], "time_atual": p["time"], "horizonte": h,
                 "idade": p["idade"], "idade_h": None if p["idade"] is None else p["idade"] + int(h[1]) - 1,
                 "min_carreira": p.get("min_carreira", 0), "min_cur": 1.0, "prospecto": p.get("prospecto", False),
                 "mpg": v["MIN"], "gfrac": v["JOGOS"], "gfrac_dyn": v["JOGOS_DYN"]}
            for c in STATS:
                r[f"pg_{c}"] = v[c]
            r["pg_FG_PCT"] = v["FGM"] / v["FGA"] if v["FGA"] else np.nan
            r["pg_FT_PCT"] = v["FTM"] / v["FTA"] if v["FTA"] else np.nan
            rows.append(r)
    return pd.DataFrame(rows)


def is_published(path: Path) -> bool:
    r = subprocess.run(["git", "ls-files", "--error-unmatch", str(path)], cwd=ROOT, capture_output=True)
    return r.returncode == 0


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--asof", type=dt.date.fromisoformat, default=dt.date.today())
    a = ap.parse_args(argv)
    src = PROCESSED / "projections_model.parquet"
    if not src.exists():
        raise SystemExit("Faltam as projeções do modelo: rode `make model` antes.")
    model = pd.read_parquet(src)
    model_date = pd.Timestamp(model["asof"].iloc[0]).date()
    try:
        adjusted, checked = overlay.run(model, a.asof)
    except overlay.OverlayError as e:
        raise SystemExit(str(e))
    adjusted = universe(adjusted)
    out_dir = snapshot_dir(model_date)
    target = out_dir / "projections.json"
    if target.exists() and is_published(target):
        raise SystemExit(f"{target.relative_to(ROOT)} já foi publicado (está no git) e não pode ser sobrescrito.")
    season = f"{model_date.year if model_date.month >= 10 else model_date.year - 1}"
    season = f"{season}-{str(int(season) + 1)[-2:]}"
    ps = pd.read_parquet(PROCESSED / "player_seasons.parquet")
    hist = history(ps, int(season[:4]), set(adjusted.player_id))
    tr, _ = current_trends(ps, int(season[:4]), model_date)
    trends = {str(r.player_id): {"nivel": int(r.nivel), "itens": r.itens} for r in tr.itertuples()}
    data = to_json(adjusted, model, checked.valid, model_date, season, hist, trends)
    out_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(target, SITE_DATA / "current.json")
    r = dynasty(from_json(data), League())
    print(f"{target.relative_to(ROOT)}: {len(data['jogadores'])} jogadores, "
          f"{len(checked.valid)} ajustes aplicados, {len(checked.expired)} vencidos ignorados")
    if checked.expiring:
        print("Ajustes que vencem em até 30 dias:", ", ".join(x["nome"] for x in checked.expiring))
    print("Top 10 (liga padrão):", ", ".join(r.nome.head(10)))


if __name__ == "__main__":
    main()
