"""Relatório de cobertura dos dados por temporada e categoria (Etapa 1).

Gera data/processed/coverage.md e coverage.csv. Para cada temporada:
  jogos, jogadores, % das linhas de jogo com cada categoria registrada, % com minutos > 0,
  se há totais com idade/titular (1996-97+) e % dos jogadores com data de nascimento.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from pipeline.features import CATS, PROCESSED, RAW, load_gamelogs

SHOW = ["MIN", "PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV", "FTA"]


def coverage() -> pd.DataFrame:
    g = load_gamelogs()
    g["MIN"] = g["MIN"].where(g["MIN"] > 0)          # antes de 1951-52 os minutos vêm como 0
    rows = g.groupby("SEASON").agg(jogos=("GAME_ID", "nunique"), jogadores=("PLAYER_ID", "nunique"),
                                   linhas=("GAME_ID", "size"))
    for c in ["MIN", *CATS]:
        rows[c] = g[c].notna().groupby(g["SEASON"]).mean()
    dash = {f.stem for f in (RAW / "dash").glob("*.parquet")}
    starters = {f.stem for f in (RAW / "starters").glob("*.parquet")}
    rows["idade_dash"] = rows.index.isin(dash)
    rows["titular"] = rows.index.isin(starters)
    info_path = RAW / "players" / "info.parquet"
    if info_path.exists():
        info = pd.read_parquet(info_path, columns=["PERSON_ID", "BIRTHDATE"])
        with_birth = set(info.loc[info.BIRTHDATE.notna(), "PERSON_ID"])
        rows["nascimento"] = g.groupby("SEASON").PLAYER_ID.agg(lambda s: s.drop_duplicates().isin(with_birth).mean())
    else:
        rows["nascimento"] = float("nan")
    return rows


def to_markdown(rows: pd.DataFrame) -> str:
    pct = lambda x: "—" if pd.isna(x) else ("100" if x >= 0.9995 else ("0" if x == 0 else f"{100 * x:.1f}"))
    lines = [
        "# Cobertura dos dados por temporada",
        "",
        "Gerado por `python -m pipeline.coverage`. Valores em % das linhas jogador-jogo da temporada regular "
        "com a estatística registrada (MIN conta só minutos > 0).",
        "",
        "| Temporada | Jogos | Jogadores | " + " | ".join(SHOW) + " | Idade/titular | Nascimento |",
        "|" + "---|" * (len(SHOW) + 5),
    ]
    for s, r in rows.iterrows():
        lines.append(f"| {s} | {r.jogos} | {r.jogadores} | " + " | ".join(pct(r[c]) for c in SHOW)
                     + f" | {'sim' if r.idade_dash and r.titular else 'não'} | {pct(r.nascimento)} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    rows = coverage()
    PROCESSED.mkdir(parents=True, exist_ok=True)
    rows.to_csv(PROCESSED / "coverage.csv")
    (PROCESSED / "coverage.md").write_text(to_markdown(rows), encoding="utf-8")
    print(f"coverage.md: {len(rows)} temporadas")


if __name__ == "__main__":
    main()
