"""Backtest do modelo de projeção (Etapa 2, seção 5.5).

Para cada temporada-alvo T e horizonte h (t1 = restante da temporada, t2, t3):
  - a projeção é feita na temporada S = T − (h − 1), em 4 datas: pré-temporada (1/out), 22/nov, 15/jan e 1/mar,
    usando só os dados disponíveis naquela data (curvas de idade incluídas);
  - compara com o realizado: o restante da temporada S depois da data (t1) ou a temporada T inteira (t2, t3).

Métodos comparados:
  modelo   pipeline.project
  ultima   última temporada completa
  media3   média simples das 3 últimas temporadas completas, sem curva de idade
  ritmo    (só t1) o que o jogador fez na temporada até a data; sem jogos, cai para `ultima`

Métrica: erro absoluto médio (MAE) do total por jogo de cada categoria, ponderado pelos minutos realizados,
entre veteranos (com ao menos uma temporada completa antes) que jogaram ≥ 300 min (t1) ou ≥ 500 min (t2, t3).
Fração de jogos: MAE entre todos com ≥ 500 min na última temporada completa, contando 0 para quem não jogou.

Validação (ajuste de parâmetros): alvos 2014-15 a 2018-19. Teste (resultado oficial): alvos 2021-22 a 2025-26.

Uso:
  python -m pipeline.backtest            # ajusta na validação, avalia no teste e escreve backtest/RESULTS.md
  python -m pipeline.backtest --no-tune  # só avalia os parâmetros padrão de project.Params
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from dataclasses import asdict, replace
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from pipeline.aging import CurveConfig, fit_curves
from pipeline.features import PROCESSED, aggregate, from_gamelogs, load_gamelogs
from pipeline.ingest import season_str
from pipeline.project import Params, project

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backtest"
CATS7 = ["PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV"]
SHOTS = ["FGM", "FGA", "FTM", "FTA"]
PCTS = {"FG%": ("FG_PCT", "FGA"), "FT%": ("FT_PCT", "FTA")}   # coluna exibida: (percentual, tentativas que pesam)


def _pcts(out: pd.DataFrame, df: pd.DataFrame) -> pd.DataFrame:
    out["pg_FG_PCT"] = (df["FGM"] / df["FGA"].where(df["FGA"] > 0)).to_numpy()
    out["pg_FT_PCT"] = (df["FTM"] / df["FTA"].where(df["FTA"] > 0)).to_numpy()
    return out
VALID = list(range(2014, 2019))
TEST = list(range(2021, 2026))
DATES = [("pre", 10, 1, 0), ("22/nov", 11, 22, 0), ("15/jan", 1, 15, 1), ("1/mar", 3, 1, 1)]
MIN_ACT = {1: 300, 2: 500, 3: 500}
TOP_N = 150   # ≈ 24 times × 6 titulares

_full: pd.DataFrame | None = None
_g: pd.DataFrame | None = None


def data():
    global _full, _g
    if _full is None:
        _full = pd.read_parquet(PROCESSED / "player_seasons.parquet")
        _g = load_gamelogs([season_str(y) for y in range(2008, 2027)])
    return _full, _g


@lru_cache(maxsize=None)
def snapshot(S: int, label: str):
    """Histórico disponível na data e o realizado no restante da temporada S."""
    full, g = data()
    _, m, d, add = next(x for x in DATES if x[0] == label)
    D = dt.date(S + add, m, d)
    gs = g[g.SEASON == season_str(S)]
    before = gs[gs.GAME_DATE <= pd.Timestamp(D)]
    cur = from_gamelogs(before, None) if len(before) else full.iloc[:0]
    cur = cur.assign(gs=np.nan)
    hist = pd.concat([full[full.season_start < S], cur], ignore_index=True)
    rest = aggregate(gs[gs.GAME_DATE > pd.Timestamp(D)]).rename(columns={"PLAYER_ID": "player_id"})
    return hist, rest


@lru_cache(maxsize=None)
def curves_for(S: int, cfg: CurveConfig) -> pd.DataFrame:
    full, _ = data()
    return fit_curves(full, S - 1, cfg)


def baselines(hist: pd.DataFrame, S: int) -> dict[str, pd.DataFrame]:
    past = hist[(hist.season_start < S) & (hist.season_start >= S - 3) & (hist.gp > 0)]
    cur = hist[(hist.season_start == S) & (hist.gp > 0)]

    def per_game(df):
        out = pd.DataFrame({f"pg_{c}": df[c] / df["gp"] for c in CATS7})
        out["mpg"] = df["min"] / df["gp"]
        out["gfrac"] = df["gp"] / df["season_games"]
        out = _pcts(out, df)
        out.index = df["player_id"].to_numpy()
        return out

    last = past.sort_values("season_start").groupby("player_id").tail(1)
    tot = past.groupby("player_id")[[*CATS7, *SHOTS, "min", "gp", "season_games"]].sum().reset_index()
    b = {"ultima": per_game(last), "media3": per_game(tot)}
    ritmo = per_game(cur) if len(cur) else b["ultima"].iloc[:0]
    b["ritmo"] = pd.concat([ritmo, b["ultima"][~b["ultima"].index.isin(ritmo.index)]])
    return b


def actuals(h: int, S: int, rest: pd.DataFrame) -> pd.DataFrame:
    full, _ = data()
    a = rest if h == 1 else full[full.season_start == S + h - 1]
    out = pd.DataFrame({f"pg_{c}": a[c] / a["gp"] for c in CATS7})
    out["min"] = a["min"].to_numpy()
    out["mpg"] = (a["min"] / a["gp"]).to_numpy()
    out["gp"] = a["gp"].to_numpy()
    out["gfrac"] = (a["gp"] / a["season_games"]).to_numpy()
    out = _pcts(out, a)
    out["att_FGA"], out["att_FTA"] = a["FGA"].to_numpy(), a["FTA"].to_numpy()
    out.index = a["player_id"].to_numpy()
    return out


def evaluate(p: Params, targets: list[int], horizons=(1, 2, 3)) -> pd.DataFrame:
    """Uma linha por (horizonte, data, método, jogador) com erros absolutos e pesos."""
    rows = []
    for T in targets:
        for h in horizons:
            S = T - (h - 1)
            for label, *_ in DATES:
                hist, rest = snapshot(S, label)
                proj = project(hist, S, p, curves_for(S, p.curves))
                proj = proj[proj.horizonte == f"t{h}"].set_index("player_id")
                vets = proj.index[proj.min_hist > 0]
                act = actuals(h, S, rest)
                meths = {"modelo": proj, **baselines(hist, S)}
                if h > 1:
                    meths.pop("ritmo")   # na pré-temporada, `ritmo` já é igual a `ultima`
                common = set(vets)
                for m in meths.values():
                    common &= set(m.index)
                # taxas e minutos: quem jogou o suficiente no período realizado
                ids = sorted(common & set(act.index[act["min"] >= MIN_ACT[h]]))
                # fração de jogos: quem tinha ≥ 500 min na última temporada completa (0 se não jogou)
                lastfull = hist[(hist.season_start == S - 1) & (hist["min"] >= 500)].player_id
                gids = sorted(common & set(lastfull))
                ga = act["gfrac"].reindex(gids).fillna(0.0)
                # topo: os TOP_N veteranos com mais minutos projetados (selecionados pela projeção,
                # o que mede calibração: entre quem o modelo acha que vai jogar muito, ele erra para cima?)
                top = set(proj.loc[ids, "mpg"].nlargest(TOP_N).index)
                for name, m in meths.items():
                    e = _stat_errors(m, act, ids)
                    e["top"] = [i in top for i in ids]
                    e = e.assign(kind="stat")
                    eg = pd.DataFrame({"e_gfrac": (m.loc[gids, "gfrac"].clip(0, 1) - ga).abs(), "a_gfrac": ga,
                                       "kind": "games"})
                    for df in (e, eg):
                        df["T"], df["h"], df["data"], df["metodo"] = T, h, label, name
                        rows.append(df.reset_index(names="player_id"))
                # novatos: sem temporada completa antes, já com ≥ 100 min na corrente (só no meio da temporada)
                if label != "pre":
                    cur = hist[(hist.season_start == S) & (hist.gp > 0)].set_index("player_id")
                    rk = proj.index[proj.novato & (proj.min_cur >= 100)]
                    rids = sorted(set(rk) & set(cur.index) & set(act.index[act["min"] >= MIN_ACT[h]]))
                    pace = pd.DataFrame({f"pg_{c}": cur[c] / cur["gp"] for c in CATS7})
                    pace["mpg"] = cur["min"] / cur["gp"]
                    pace = _pcts(pace, cur)
                    for name, m in {"modelo": proj, "ritmo": pace}.items():
                        e = _stat_errors(m, act, rids).assign(kind="rookie", top=False)
                        e["T"], e["h"], e["data"], e["metodo"] = T, h, label, name
                        rows.append(e.reset_index(names="player_id"))
    return pd.concat(rows, ignore_index=True)


def _stat_errors(m: pd.DataFrame, act: pd.DataFrame, ids: list) -> pd.DataFrame:
    e = pd.DataFrame({f"e_{c}": (m.loc[ids, f"pg_{c}"] - act.loc[ids, f"pg_{c}"]).abs() for c in CATS7})
    for c in CATS7:
        e[f"s_{c}"] = m.loc[ids, f"pg_{c}"] - act.loc[ids, f"pg_{c}"]
        e[f"a_{c}"] = act.loc[ids, f"pg_{c}"]
    e["e_mpg"] = (m.loc[ids, "mpg"] - act.loc[ids, "mpg"]).abs()
    e["s_mpg"] = m.loc[ids, "mpg"] - act.loc[ids, "mpg"]
    e["w_min"], e["w_gp"] = act.loc[ids, "min"], act.loc[ids, "gp"]
    for lab, (col, att) in PCTS.items():
        diff = (m.loc[ids, f"pg_{col}"] - act.loc[ids, f"pg_{col}"]) * 100      # pontos percentuais
        ok = diff.notna()
        e[f"e_{col}"], e[f"s_{col}"] = diff.abs().fillna(0), diff.fillna(0)
        e[f"w_{att}"] = act.loc[ids, f"att_{att}"].where(ok, 0).fillna(0)
    return e


def _pct_avg(d: pd.DataFrame, col: str, att: str, signed: bool = False) -> float:
    w = d[f"w_{att}"]
    return float(np.average(d[f"{'s' if signed else 'e'}_{col}"], weights=w)) if w.sum() > 0 else np.nan


def bias(ev: pd.DataFrame, kind: str = "stat", top_only: bool = True) -> pd.DataFrame:
    """Erro com sinal (projetado − real), ponderado por minutos, por horizonte e método."""
    d = ev[ev.kind == kind]
    if top_only:
        d = d[d.top.astype(bool)]
    out = []
    for (h, m), g in d.groupby(["h", "metodo"]):
        r = {"h": h, "metodo": m, **{c: np.average(g[f"s_{c}"], weights=g["w_min"]) for c in CATS7}}
        r.update({lab: _pct_avg(g, col, att, signed=True) for lab, (col, att) in PCTS.items()})
        r["MPG"] = np.average(g["s_mpg"], weights=g["w_gp"])
        r["n"] = len(g)
        out.append(r)
    return pd.DataFrame(out).set_index(["h", "metodo"])


def summarize(ev: pd.DataFrame, kind: str = "stat", top_only: bool = False) -> pd.DataFrame:
    """MAE ponderado por horizonte e método; colunas por categoria, mpg e gfrac."""
    out = []
    for (h, m), d in ev.groupby(["h", "metodo"]):
        s = d[d.kind == kind]
        if top_only:
            s = s[s.top.astype(bool)]
        if not len(s):
            continue
        g = d[d.kind == "games"]
        r = {"h": h, "metodo": m}
        for c in CATS7:
            r[c] = np.average(s[f"e_{c}"], weights=s["w_min"])
        for lab, (col, att) in PCTS.items():
            r[lab] = _pct_avg(s, col, att)
        r["MPG"] = np.average(s["e_mpg"], weights=s["w_gp"])
        r["JOGOS"] = g["e_gfrac"].mean() if len(g) else np.nan
        r["n"] = s.player_id.size
        out.append(r)
    return pd.DataFrame(out).set_index(["h", "metodo"])


def score(ev: pd.DataFrame) -> float:
    """Objetivo da validação, por horizonte (média dos três), tudo normalizado pela média realizada:
    erro de todos os veteranos + erro do topo + |viés| do topo + erro da fração de jogos
    + metade do erro dos novatos."""
    mod = ev[ev.metodo == "modelo"]
    st = mod[mod.kind == "stat"]
    scale = {c: np.average(st[f"a_{c}"], weights=st["w_min"]) for c in CATS7}
    gscale = mod[mod.kind == "games"].a_gfrac.mean()
    s_all, s_top = summarize(mod), summarize(mod, top_only=True)
    b_top = bias(mod)
    s_rk = summarize(mod, kind="rookie")
    parts = []
    for i, h in enumerate(s_all.index.get_level_values(0)):
        n = lambda tab: np.mean([abs(tab.loc[(h, "modelo"), c]) / scale[c] for c in CATS7])
        v = n(s_all) + n(s_top) + n(b_top) + s_all.loc[(h, "modelo"), "JOGOS"] / gscale
        if (h, "modelo") in s_rk.index:
            v += 0.5 * n(s_rk)
        parts.append(v)
    return float(np.mean(parts))


GRID = [
    ("curves.first_season", [1983, 1996, 2005]),
    ("curves.half_life", [None, 10.0, 20.0]),
    ("curves.survivor_fix", [True, False]),
    ("curves.detrend", [True, False]),
    ("curves.mpg_model", ["banded", "delta", "linear"]),
    ("curves.gfrac_role", [True, False]),
    ("k_mult", [0.0, 0.25, 0.5, 1.0, 2.0]),
    ("w_cur", [1.0, 1.5, 2.5, 4.0]),
    ("w_cur_mpg", [1.5, 3.0, 6.0, 10.0]),
    ("k_mpg", [0.0, 10.0, 30.0]),
    ("k_gfrac", [20.0, 40.0, 80.0, 160.0]),
    ("w_prev", [(1.0, 0.6, 0.4), (1.0, 0.8, 0.6), (1.0, 0.4, 0.2), (1.0, 0.0, 0.0)]),
    ("age_adjust_past", [True, False]),
    ("w_cur_long", [None, 1.0, 2.0]),
    ("w_cur_mpg_long", [None, 2.0, 4.0]),
    ("k_rookie_mult", [1.0, 2.0, 4.0, 8.0]),
    ("rookie_prior", [False, True]),
]


def set_param(p: Params, key: str, v) -> Params:
    if key.startswith("curves."):
        return replace(p, curves=replace(p.curves, **{key.split(".")[1]: v}))
    return replace(p, **{key: v})


def get_param(p: Params, key: str):
    return getattr(p.curves, key.split(".")[1]) if key.startswith("curves.") else getattr(p, key)


def tune(p: Params, rounds: int = 2) -> tuple[Params, list[str]]:
    """Busca coordenada a coordenada na validação: troca um parâmetro por vez se melhorar o objetivo."""
    best = score(evaluate(p, VALID))
    log = [f"ponto de partida: {best:.5f}"]
    print(log[-1], flush=True)
    for r in range(rounds):
        changed = False
        for key, vals in GRID:
            for v in vals:
                if v == get_param(p, key):
                    continue
                q = set_param(p, key, v)
                sc = score(evaluate(q, VALID))
                if sc < best - 1e-5:
                    best, p, changed = sc, q, True
                    log.append(f"rodada {r + 1}: {key} = {v} -> {sc:.5f}")
                    print(log[-1], flush=True)
        if not changed:
            break
    return p, log


def fmt_table(s: pd.DataFrame, h: int) -> str:
    d = s.loc[h]
    cols = [*CATS7, *PCTS, "MPG", "JOGOS"]
    base = [m for m in d.index if m != "modelo"]
    lines = ["| Método | " + " | ".join(cols) + " | n |", "|" + "---|" * (len(cols) + 2)]
    for m in ["modelo", *base]:
        cells = []
        for c in cols:
            v = d.loc[m, c]
            best_base = min(d.loc[b, c] for b in base)
            mark = " ✅" if m == "modelo" and v < best_base else (" ❌" if m == "modelo" else "")
            cells.append(f"{v:.3f}{mark}")
        lines.append(f"| {m} | " + " | ".join(cells) + f" | {int(d.loc[m, 'n'])} |")
    return "\n".join(lines)


def verdict(s: pd.DataFrame, h: int) -> tuple[bool, str]:
    d = s.loc[h]
    base = [m for m in d.index if m != "modelo"]
    ratios = {c: d.loc["modelo", c] / min(d.loc[b, c] for b in base) for c in CATS7}
    lost = [c for c, r in ratios.items() if r >= 1]
    agg = np.mean(list(ratios.values()))
    ok = agg < 1 and len(lost) <= 2
    pct = {c: d.loc["modelo", c] / min(d.loc[b, c] for b in base) for c in PCTS}
    pct_txt = "; ".join(f"{c}: {(1 - r) * 100:+.1f}%" for c, r in pct.items())
    return ok, (f"erro relativo ao melhor baseline, média das 7 categorias: {agg:.3f} "
                f"({(1 - agg) * 100:+.1f}% de melhora); categorias perdidas: {', '.join(lost) or 'nenhuma'}; "
                f"percentuais (fora do critério): {pct_txt}")


def write_results(p: Params, log: list[str], s_valid: pd.DataFrame, s_test: pd.DataFrame, by_date: pd.DataFrame,
                  extra: list[str] = ()) -> None:
    OUT.mkdir(exist_ok=True)
    L = ["# Resultados do backtest", "",
         f"Gerado por `python -m pipeline.backtest` em {dt.date.today()}.", "",
         "Erro absoluto médio (MAE) do **total por jogo**, ponderado pelos minutos realizados. "
         "FG% e FT% = erro em pontos percentuais, ponderado pelas tentativas realizadas. "
         "MPG = minutos por jogo. JOGOS = fração dos jogos da temporada disputados. "
         "✅/❌ = modelo melhor/pior que o melhor baseline naquela coluna.", "",
         "## Critério (seção 5.5)", "",
         "O modelo vence se, em t1 e t2, o erro médio relativo ao melhor baseline nas 7 categorias for < 1 "
         "e ele perder em no máximo 2 categorias.", ""]
    for name, s in [("Teste: alvos 2021-22 a 2025-26 (resultado oficial)", s_test),
                    ("Validação: alvos 2014-15 a 2018-19 (usada para ajustar os parâmetros)", s_valid)]:
        L += [f"## {name}", ""]
        for h in (1, 2, 3):
            ok, txt = verdict(s, h)
            L += [f"### t{h} {'(restante da temporada)' if h == 1 else ''}", "",
                  fmt_table(s, h), "", f"**{'Vence' if ok else 'Não vence'}**: {txt}.", ""]
    L += ["## t1 por data da projeção (teste)", "",
          "Erro médio relativo ao melhor baseline nas 7 categorias (abaixo de 1 = modelo melhor).", "",
          md_table(by_date), "", *extra,
          "## Parâmetros escolhidos", "", "```json", json.dumps(asdict(p), indent=2, default=str), "```", "",
          "## Ajuste na validação", "", *[f"- {x}" for x in log], ""]
    (OUT / "RESULTS.md").write_text("\n".join(L), encoding="utf-8")
    (OUT / "best_params.json").write_text(json.dumps(asdict(p), indent=2, default=str))


def md_table(df: pd.DataFrame, first: str = "Data", fmt: str = "{:.3f}") -> str:
    head = f"| {first} | " + " | ".join(map(str, df.columns)) + " |"
    sep = "|" + "---|" * (len(df.columns) + 1)
    cell = lambda v: str(int(v)) if isinstance(v, (int, np.integer)) else fmt.format(v)
    body = ["| " + str(i) + " | " + " | ".join(cell(v) for v in r) + " |" for i, r in df.iterrows()]
    return "\n".join([head, sep, *body])


def t1_by_date(ev: pd.DataFrame) -> pd.DataFrame:
    rows = {}
    for label, *_ in DATES:
        d = ev[(ev.h == 1) & (ev.data == label)]
        s = summarize(d).loc[1]
        base = [m for m in s.index if m != "modelo"]
        rows[label] = {**{c: s.loc["modelo", c] / min(s.loc[b, c] for b in base) for c in CATS7}}
    out = pd.DataFrame(rows).T
    out["média"] = out.mean(axis=1)
    return out.round(3)


# Modelo anterior à revisão do autor (2026-11-22), para comparar o viés no topo.
PREVIOUS = Params(w_cur=4.0, w_prev=(1.0, 0.4, 0.2), w_cur_mpg=10.0, k_mult=0.5, k_mpg=10.0, k_gfrac=20.0,
                  curves=CurveConfig(detrend=False, mpg_model="delta"))


def bias_section(ev_new: pd.DataFrame, ev_old: pd.DataFrame) -> list[str]:
    L = ["## Viés no topo (teste)", "",
         f"Erro com sinal (projetado − real) entre os {TOP_N} veteranos com mais minutos projetados em cada data. "
         "Positivo = o modelo superestima. \"Antes\" = modelo anterior à revisão do autor.", ""]
    bn, bo = bias(ev_new), bias(ev_old)
    for h in (1, 2, 3):
        t = pd.DataFrame({"antes": bo.loc[(h, "modelo")], "agora": bn.loc[(h, "modelo")]}).T.drop(columns="n")
        L += [f"### t{h}", "", md_table(t, "Modelo", "{:+.2f}"), ""]
    sr = summarize(ev_new, kind="rookie")
    br = bias(ev_new, kind="rookie", top_only=False)
    L += ["## Novatos (teste)", "",
          "Jogadores sem temporada completa, projetados no meio da sua primeira temporada (≥ 100 min). "
          "Comparação com o ritmo da temporada até a data. MAE e erro com sinal do total por jogo.", ""]
    for h in (1, 2, 3):
        if (h, "modelo") not in sr.index:
            continue
        t = sr.loc[h][[*CATS7, *PCTS, "MPG", "n"]].copy()
        t.loc["viés do modelo"] = [*br.loc[(h, "modelo"), [*CATS7, *PCTS, "MPG"]], np.nan]
        L += [f"### t{h}", "", md_table(t.drop(columns="n"), "Método", "{:.2f}"), "",
              f"{int(sr.loc[(h, 'modelo'), 'n'])} projeções de novatos.", ""]
    return L


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-tune", action="store_true")
    a = ap.parse_args(argv)
    p = Params()
    log = ["sem ajuste (parâmetros padrão)"]
    if not a.no_tune:
        p, log = tune(p)
    ev_valid = evaluate(p, VALID)
    ev_test = evaluate(p, TEST)
    ev_old = evaluate(PREVIOUS, TEST)
    s_valid, s_test = summarize(ev_valid), summarize(ev_test)
    write_results(p, log, s_valid, s_test, t1_by_date(ev_test), bias_section(ev_test, ev_old))
    for h in (1, 2, 3):
        print(f"teste t{h}:", verdict(s_test, h))
    print(bias(ev_test).round(2).to_string())


if __name__ == "__main__":
    main()
