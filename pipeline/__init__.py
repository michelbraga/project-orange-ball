"""Funções de calendário usadas também no GitHub, onde o nba_api não é instalado."""
from __future__ import annotations

import datetime as dt


def season_str(start_year: int) -> str:
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def current_season_start(today: dt.date | None = None) -> int:
    today = today or dt.date.today()
    # A temporada regular começa em outubro; antes disso, a corrente é a do ano anterior.
    return today.year if today.month >= 10 else today.year - 1
