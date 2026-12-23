"""Camada de análise do autor (Etapa 4, seção 7): valida e aplica `overlays/ajustes.yaml` às projeções.

Os ajustes entram DEPOIS da projeção estatística e ANTES da valoração. Cada um é explícito, datado,
tem prazo de validade e uma nota pública. Formato de cada item:

    - player_id: 1641705            # obrigatório, exceto em prospectos sem id na NBA
      nome: "Exemplo Jogador"
      data: 2026-12-01
      tipo: papel                   # troca | papel | lesao | uso | prospecto | outro
      efeito:
        minutos_delta: +6           # minutos por jogo (soma)
        jogos: 60                   # jogos esperados na temporada, de 82 (substitui a disponibilidade)
        multiplicadores:            # por categoria, sobre a taxa por 36 (FG_PCT/FT_PCT: sobre o percentual)
          AST: 1.10
      temporadas: [t1]              # quais temporadas futuras o ajuste afeta (padrão: [t1])
      expira_em: 2027-03-01         # depois disso o ajuste é ignorado e aparece no relatório
      confianca: media              # baixa | media | alta
      nota_publica: "Virou titular após a troca do armador."
      tags: [novo_titular]          # opcional; para filtros futuros (seção 12)

Prospectos (`tipo: prospecto`) não têm projeção do modelo: o efeito informa a projeção por jogo de cada temporada.

    efeito:
      projecao:
        t1: {MIN: 28, JOGOS: 70, PTS: 15, REB: 4, AST: 3, STL: 1, BLK: 0.4, FG3M: 1.5, TOV: 2,
             FGA: 13, FG_PCT: 0.44, FTA: 3, FT_PCT: 0.78}
        t2: {...}
        t3: {...}                   # até t6; as que faltarem repetem a última informada
      idade: 19

Ajustes de um mesmo jogador são aplicados na ordem do arquivo.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from pipeline.aging import RATE_CATS

ROOT = Path(__file__).resolve().parents[1]
OVERLAYS = ROOT / "overlays" / "ajustes.yaml"

TIPOS = {"troca", "papel", "lesao", "uso", "prospecto", "outro"}
CONFIANCA = {"baixa", "media", "alta"}
HORIZONS = ("t1", "t2", "t3", "t4", "t5", "t6")
MULT_KEYS = set(RATE_CATS) | {"FG_PCT", "FT_PCT"}
PROSPECT_KEYS = {"MIN", "JOGOS", "PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FGA", "FG_PCT", "FTA", "FT_PCT"}
SEASON_GAMES = 82
EXPIRING_DAYS = 30


class OverlayError(ValueError):
    """Erro no arquivo de ajustes, com uma mensagem por problema encontrado."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("Ajustes com problema:\n" + "\n".join(f"  - {p}" for p in problems))


@dataclass
class Checked:
    valid: list[dict] = field(default_factory=list)
    expired: list[dict] = field(default_factory=list)
    expiring: list[dict] = field(default_factory=list)


def _date(v, what: str, where: str, problems: list[str]) -> dt.date | None:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v))
    except ValueError:
        problems.append(f"{where}: {what} '{v}' não é uma data AAAA-MM-DD")
        return None


def slug(nome: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", nome.lower()).strip("-")
    return f"prospecto-{s}"


def load(path: Path = OVERLAYS) -> list[dict]:
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    if not isinstance(data, list):
        raise OverlayError([f"{path.name}: o arquivo deve ser uma lista de ajustes (itens começando com '- ')"])
    return data


def validate(items: list[dict], known_ids: set, today: dt.date) -> Checked:
    """Confere campos, tipos, ids e datas. Falha com todas as mensagens de uma vez."""
    problems: list[str] = []
    out = Checked()
    for i, a in enumerate(items, 1):
        where = f"ajuste {i} ({a.get('nome', 'sem nome') if isinstance(a, dict) else '?'})"
        if not isinstance(a, dict):
            problems.append(f"{where}: cada ajuste deve ser um bloco de campos")
            continue
        for k in ("nome", "data", "tipo", "efeito", "expira_em", "confianca", "nota_publica"):
            if a.get(k) in (None, ""):
                problems.append(f"{where}: falta o campo obrigatório '{k}'")
        tipo = a.get("tipo")
        if tipo is not None and tipo not in TIPOS:
            problems.append(f"{where}: tipo '{tipo}' inválido; use {', '.join(sorted(TIPOS))}")
        if a.get("confianca") is not None and a.get("confianca") not in CONFIANCA:
            problems.append(f"{where}: confianca '{a.get('confianca')}' inválida; use baixa, media ou alta")
        data = _date(a.get("data"), "data", where, problems) if a.get("data") else None
        exp = _date(a.get("expira_em"), "expira_em", where, problems) if a.get("expira_em") else None
        if data and exp and exp <= data:
            problems.append(f"{where}: expira_em ({exp}) deve ser depois de data ({data})")
        temporadas = a.get("temporadas", ["t1"])
        if not isinstance(temporadas, list) or not temporadas or any(t not in HORIZONS for t in temporadas):
            problems.append(f"{where}: temporadas deve ser uma lista com temporadas de t1 a t6")
        tags = a.get("tags", [])
        if not isinstance(tags, list) or any(not isinstance(t, str) for t in tags):
            problems.append(f"{where}: tags deve ser uma lista de palavras, como [buy_low, novo_titular]")
        ef = a.get("efeito") or {}
        if not isinstance(ef, dict):
            problems.append(f"{where}: efeito deve ser um bloco de campos")
            ef = {}
        if tipo == "prospecto":
            proj = ef.get("projecao")
            if not isinstance(proj, dict) or not proj:
                problems.append(f"{where}: prospecto precisa de efeito.projecao com temporadas de t1 a t6")
            else:
                for t, vals in proj.items():
                    if t not in HORIZONS:
                        problems.append(f"{where}: projecao.{t} não é uma temporada de t1 a t6")
                        continue
                    missing = PROSPECT_KEYS - set(vals or {})
                    if missing:
                        problems.append(f"{where}: projecao.{t} sem {', '.join(sorted(missing))}")
            if ef.get("idade") is None:
                problems.append(f"{where}: prospecto precisa de efeito.idade")
            if a.get("player_id") is not None and a.get("player_id") in known_ids:
                problems.append(f"{where}: o jogador já tem projeção do modelo; use outro tipo de ajuste")
        else:
            pid = a.get("player_id")
            if pid is None:
                problems.append(f"{where}: falta player_id (só prospectos podem não ter)")
            elif pid not in known_ids:
                problems.append(f"{where}: player_id {pid} não existe nas projeções do modelo")
            if not any(k in ef for k in ("minutos_delta", "jogos", "multiplicadores")):
                problems.append(f"{where}: efeito precisa de minutos_delta, jogos e/ou multiplicadores")
            md = ef.get("minutos_delta")
            if md is not None and (not isinstance(md, (int, float)) or abs(md) > 40):
                problems.append(f"{where}: minutos_delta deve ser um número entre -40 e +40")
            jg = ef.get("jogos")
            if jg is not None and (not isinstance(jg, (int, float)) or not 0 <= jg <= SEASON_GAMES):
                problems.append(f"{where}: jogos deve estar entre 0 e {SEASON_GAMES}")
            for k, v in (ef.get("multiplicadores") or {}).items():
                if k not in MULT_KEYS:
                    problems.append(f"{where}: multiplicador de categoria desconhecida '{k}'")
                elif not isinstance(v, (int, float)) or not 0 < v <= 3:
                    problems.append(f"{where}: multiplicador de {k} deve ser maior que 0 e no máximo 3")
        if exp is not None:
            if exp < today:
                out.expired.append(a)
                continue
            if (exp - today).days <= EXPIRING_DAYS:
                out.expiring.append(a)
        out.valid.append(a)
    if problems:
        raise OverlayError(problems)
    return out


def _recompute(df: pd.DataFrame, m: pd.Series) -> None:
    for c in RATE_CATS:
        df.loc[m, f"pg_{c}"] = df.loc[m, f"r36_{c}"] * df.loc[m, "mpg"] / 36
    df.loc[m, "pg_FG_PCT"] = df.loc[m, "r36_FGM"] / df.loc[m, "r36_FGA"]
    df.loc[m, "pg_FT_PCT"] = df.loc[m, "r36_FTM"] / df.loc[m, "r36_FTA"]


def _prospect_rows(a: dict) -> pd.DataFrame:
    ef = a["efeito"]
    pid = a.get("player_id") or slug(a["nome"])
    rows = []
    for k, t in enumerate(HORIZONS):
        v = ef["projecao"].get(t)
        if v is None:
            continue
        mpg = float(v["MIN"])
        r = {"player_id": pid, "nome": a["nome"], "time_atual": a.get("time", ""), "horizonte": t,
             "idade": float(ef["idade"]), "idade_h": float(ef["idade"]) + k, "min_cur": 0.0, "min_hist": 0.0,
             "min_carreira": 0.0, "novato": True, "prospecto": True, "mpg": mpg,
             "gfrac": v["JOGOS"] / SEASON_GAMES, "gfrac_dyn": v["JOGOS"] / SEASON_GAMES}
        made = {"FGM": v["FGA"] * v["FG_PCT"], "FTM": v["FTA"] * v["FT_PCT"]}
        per_game = {**{c: v[c] for c in ("PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FGA", "FTA")}, **made}
        for c in RATE_CATS:
            pg = per_game.get(c, np.nan)
            r[f"pg_{c}"] = pg
            r[f"r36_{c}"] = pg * 36 / mpg if mpg else np.nan
        r["pg_FG_PCT"], r["pg_FT_PCT"] = v["FG_PCT"], v["FT_PCT"]
        rows.append(r)
    return pd.DataFrame(rows)


def apply(proj: pd.DataFrame, valid: list[dict]) -> pd.DataFrame:
    """Aplica os ajustes válidos. Devolve as projeções ajustadas, com a coluna `ajustes` (índices no arquivo)."""
    df = proj.copy()
    df["ajustes"] = [[] for _ in range(len(df))]
    if "prospecto" not in df:
        df["prospecto"] = False
    extra = []
    for i, a in enumerate(valid):
        if a["tipo"] == "prospecto":
            rows = _prospect_rows(a)
            rows["ajustes"] = [[i] for _ in range(len(rows))]
            extra.append(rows)
            continue
        ef = a["efeito"]
        m = (df.player_id == a["player_id"]) & df.horizonte.isin(a.get("temporadas", ["t1"]))
        if "minutos_delta" in ef:
            df.loc[m, "mpg"] = (df.loc[m, "mpg"] + ef["minutos_delta"]).clip(lower=0)
        if "jogos" in ef:
            df.loc[m, "gfrac"] = df.loc[m, "gfrac_dyn"] = ef["jogos"] / SEASON_GAMES
        for c, v in (ef.get("multiplicadores") or {}).items():
            if c == "FG_PCT":
                df.loc[m, "r36_FGM"] *= v
            elif c == "FT_PCT":
                df.loc[m, "r36_FTM"] *= v
            else:
                df.loc[m, f"r36_{c}"] *= v
        _recompute(df, m)
        for j in df.index[m]:
            df.at[j, "ajustes"] = df.at[j, "ajustes"] + [i]
    if extra:
        df = pd.concat([df, *extra], ignore_index=True)
    return df


def run(proj: pd.DataFrame, today: dt.date, path: Path = OVERLAYS) -> tuple[pd.DataFrame, Checked]:
    checked = validate(load(path), set(proj.player_id), today)
    return apply(proj, checked.valid), checked
