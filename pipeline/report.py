"""Relatório mensal de mudanças (Etapa 4, seção 8, passo 3): `snapshots/AAAA-MM/report.md`.

Roda depois de `make model` e antes de o autor revisar os ajustes. Serve para apontar onde vale olhar:
  1. maiores altas e quedas no ranking em relação ao último snapshot publicado (liga padrão);
  2. jogadores que trocaram de time;
  3. mudanças de papel: minutos por jogo e proporção de jogos como titular;
  4. tendência: desempenho muito diferente da temporada anterior (mesma régua do ícone do site);
  5. ajustes vencidos ou que vencem em até 30 dias;
  6. (fase 2) desvios entre projetado e realizado: ainda não implementado.

Uso:
  python -m pipeline.report
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline import overlay
from pipeline.build import SNAPSHOTS, from_json, snapshot_dir
from pipeline.trend import CATS as TREND_CATS, current_trends
from pipeline.value import League, dynasty, universe

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"

ROLE_MPG_DELTA = 5.0        # minutos por jogo
ROLE_GS_DELTA = 0.4         # proporção de jogos como titular
MIN_CUR = 200               # minutos mínimos na temporada atual para entrar nas listas de papel e desempenho
TOP = 15


def previous_snapshot(name: str) -> tuple[str, dict] | None:
    months = sorted(p.parent.name for p in SNAPSHOTS.glob("*/projections.json") if p.parent.name < name)
    if not months:
        return None
    m = months[-1]
    return m, json.loads((SNAPSHOTS / m / "projections.json").read_text(encoding="utf-8"))


def fmt(v, nd=1):
    return "—" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:.{nd}f}".replace(".", ",")


def table(df: pd.DataFrame, cols: dict) -> list[str]:
    head = "| " + " | ".join(cols.values()) + " |"
    sep = "|" + "---|" * len(cols)
    rows = []
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            cells.append(fmt(v) if isinstance(v, (float, np.floating)) else str(v))
        rows.append("| " + " | ".join(cells) + " |")
    return [head, sep, *rows]


def season_compare(ps: pd.DataFrame, season_start: int) -> pd.DataFrame:
    cur = ps[ps.season_start == season_start].set_index("player_id")
    last = ps[ps.season_start == season_start - 1].set_index("player_id")
    ids = cur.index.intersection(last.index)
    c, l = cur.loc[ids], last.loc[ids]
    out = pd.DataFrame({"nome": c["nome"], "time": c["time_atual"], "times": c["times"], "time_antes": l["time_atual"],
                        "min_cur": c["min"], "mpg_cur": c["min"] / c["gp"], "mpg_antes": l["min"] / l["gp"],
                        "gs_cur": c["gs"] / c["gp"], "gs_antes": l["gs"] / l["gp"]})
    return out


def build_report(today: dt.date) -> str:
    model = pd.read_parquet(PROCESSED / "projections_model.parquet")
    asof = pd.Timestamp(model["asof"].iloc[0]).date()
    month = snapshot_dir(asof).name
    items = overlay.load()
    try:
        checked = overlay.validate(items, set(model.player_id), today)
        adjusted = overlay.apply(model, checked.valid)
        problem = None
    except overlay.OverlayError as e:
        checked, adjusted, problem = overlay.Checked(), model.assign(ajustes=[[]] * len(model)), str(e)
    rank = dynasty(universe(adjusted), League())
    season_start = asof.year if asof.month >= 10 else asof.year - 1

    L = [f"# Relatório mensal: {month}", "",
         f"Dados até {asof:%d/%m/%Y}. Gerado em {today:%d/%m/%Y} por `make report`. "
         "Ranking na liga padrão (24 times, 15 no elenco, 6 titulares, 9 categorias, estratégia equilibrada), "
         "já com os ajustes válidos do analista.", ""]
    if problem:
        L += ["> ⚠️ **O arquivo de ajustes tem problemas e foi ignorado neste relatório:**", ">",
              *[f"> {line}" for line in problem.splitlines()], ""]

    # 1. altas e quedas
    L += ["## 1. Maiores altas e quedas", ""]
    prev = previous_snapshot(month)
    if prev is None:
        L += ["Primeiro snapshot: ainda não há mês anterior para comparar.", ""]
    else:
        pm, pdata = prev
        prank = dynasty(from_json(pdata), League())
        cur = rank[["rank", "nome", "time_atual", "valor_dynasty"]].copy()
        cur.index = cur.index.astype(str)
        prank.index = prank.index.astype(str)
        j = cur.join(prank[["rank", "valor_dynasty"]].rename(columns={"rank": "rank_antes", "valor_dynasty": "valor_antes"}),
                     how="inner")
        j = j[(j["rank"] <= 200) | (j["rank_antes"] <= 200)]
        j["delta"] = j["valor_dynasty"] - j["valor_antes"]
        j["posições"] = (j["rank_antes"] - j["rank"]).astype(int)
        cols = {"nome": "Jogador", "time_atual": "Time", "rank_antes": f"Posição em {pm}", "rank": "Posição agora",
                "posições": "Variação", "delta": "Δ valor"}
        L += [f"Comparado ao snapshot {pm}.", "", "### Altas", "",
              *table(j.sort_values("delta", ascending=False).head(TOP), cols), "",
              "### Quedas", "", *table(j.sort_values("delta").head(TOP), cols), ""]

    ps = pd.read_parquet(PROCESSED / "player_seasons.parquet")
    sc = season_compare(ps, season_start)
    ranked = rank["rank"].rename("posição")
    sc = sc.join(ranked)

    # 2. trocas
    L += ["## 2. Jogadores que trocaram de time", "",
          "Mudaram de time desde a temporada passada ou durante esta temporada.", ""]
    tr = sc[(sc["time"] != sc["time_antes"]) | sc["times"].str.contains("/")].sort_values("posição")
    tr = tr[tr["posição"].notna()].head(40)
    L += (table(tr.assign(de=tr["time_antes"]), {"nome": "Jogador", "de": "Antes", "times": "Nesta temporada",
                                                  "posição": "Posição"}) if len(tr) else ["Nenhum."]) + [""]

    # 3. papel
    L += ["## 3. Mudanças de papel", "",
          f"Variação de pelo menos {fmt(ROLE_MPG_DELTA, 0)} minutos por jogo ou de {int(ROLE_GS_DELTA * 100)} pontos "
          f"percentuais na proporção de jogos como titular, com ao menos {MIN_CUR} minutos nesta temporada.", ""]
    rl = sc[(sc.min_cur >= MIN_CUR) & (((sc.mpg_cur - sc.mpg_antes).abs() >= ROLE_MPG_DELTA)
                                       | ((sc.gs_cur - sc.gs_antes).abs() >= ROLE_GS_DELTA))].copy()
    rl["Δ min"] = rl.mpg_cur - rl.mpg_antes
    rl["titular antes"] = (100 * rl.gs_antes).round(0).astype("Int64").astype(str) + "%"
    rl["titular agora"] = (100 * rl.gs_cur).round(0).astype("Int64").astype(str) + "%"
    rl = rl.reindex(rl["Δ min"].abs().sort_values(ascending=False).index).head(40)
    L += (table(rl, {"nome": "Jogador", "time": "Time", "mpg_antes": "Min antes", "mpg_cur": "Min agora",
                     "Δ min": "Δ min", "titular antes": "Titular antes", "titular agora": "Titular agora",
                     "posição": "Posição"}) if len(rl) else ["Nenhuma."]) + [""]

    # 4. desempenho (mesma régua do ícone de tendência do site: pipeline/trend.py)
    L += ["## 4. Tendência: desempenho muito diferente da temporada passada", "",
          "Mesma régua do ícone do site: uma variação conta se for maior que a de 95% dos jogadores de nível parecido, "
          "na mesma altura da temporada, nos anos anteriores (▲▲/▼▼: maior que a de 99%). Nível 1: uma variação; "
          "2: várias ou uma muito acima do normal; 3: fortes em várias. Pode ser papel novo (persiste) ou fase (regride).", ""]
    tr, _ = current_trends(ps, season_start, asof)
    if len(tr):
        tr = tr.set_index("player_id").join(ranked).join(sc[["nome", "time"]], how="left")
        tr["nome"] = tr["nome"].fillna(ps.drop_duplicates("player_id", keep="last").set_index("player_id")["nome"])
        lab = lambda c: {"FG3M": "3PM", "FG_PCT": "FG%", "FT_PCT": "FT%"}.get(c, c)
        def txt(it):
            pctc = it["cat"] in ("FG_PCT", "FT_PCT")
            f = (lambda v: f"{100 * v:.1f}%".replace(".", ",")) if pctc else (lambda v: fmt(v, 2 if it["cat"] in ("STL", "BLK", "FG3M", "TOV") else 1))
            return f"{lab(it['cat'])} {f(it['antes'])}→{f(it['agora'])} {('▲' if it['sentido'] == 'alta' else '▼') * it['forca']}"
        tr["categorias"] = tr["itens"].map(lambda xs: "; ".join(txt(x) for x in xs))
        tr["Nível"] = tr["nivel"].map(lambda v: ("▲" if v > 0 else "▼") * abs(int(v)))
        for title, part in (("### Em alta", tr[tr.nivel > 0]), ("### Em queda", tr[tr.nivel < 0])):
            part = part.assign(o=-part.nivel.abs()).sort_values(["o", "posição"]).head(40)
            L += [title, "", *(table(part, {"nome": "Jogador", "time": "Time", "Nível": "Nível", "categorias": "Categorias",
                                            "posição": "Posição"}) if len(part) else ["Nenhum."]), ""]
    else:
        L += ["Nenhum.", ""]

    # 5. ajustes
    L += ["## 5. Ajustes do analista", ""]
    L += [f"- Válidos e aplicados: {len(checked.valid)}"]
    L += [f"- **Vencidos (ignorados):** " + (", ".join(f"{x['nome']} (venceu em {x['expira_em']})" for x in checked.expired)
                                              or "nenhum")]
    L += [f"- Vencem em até 30 dias: " + (", ".join(f"{x['nome']} ({x['expira_em']})" for x in checked.expiring)
                                          or "nenhum"), ""]

    L += ["## 6. Projetado × realizado (fase 2)", "",
          "Ainda não implementado. Os snapshots mensais e os logs de jogo já guardam o necessário (seção 9).", ""]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hoje", type=dt.date.fromisoformat, default=dt.date.today())
    a = ap.parse_args(argv)
    text = build_report(a.hoje)
    asof = pd.Timestamp(pd.read_parquet(PROCESSED / "projections_model.parquet", columns=["asof"])["asof"].iloc[0]).date()
    out = snapshot_dir(asof) / "report.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"{out.relative_to(ROOT)} escrito")


if __name__ == "__main__":
    main()
