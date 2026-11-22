import numpy as np
import pandas as pd

from pipeline.features import CATS, aggregate
from pipeline.ingest import current_season_start, season_str


def _game(pid, team, gid, date, mn, **stats):
    row = {"SEASON": "2025-26", "PLAYER_ID": pid, "PLAYER_NAME": f"P{pid}", "TEAM_ABBREVIATION": team,
           "GAME_ID": gid, "GAME_DATE": pd.Timestamp(date), "MIN": mn}
    row.update({c: stats.get(c, 1.0) for c in CATS})
    return row


def test_aggregate_traded_player_and_partial_coverage():
    g = pd.DataFrame([
        _game(1, "BOS", "g1", "2025-11-01", 30, PTS=20),
        _game(1, "BOS", "g2", "2025-11-03", 20, PTS=10, STL=np.nan),  # roubo não registrado neste jogo
        _game(1, "LAL", "g3", "2025-12-01", 25, PTS=15),
        _game(2, "BOS", "g1", "2025-11-01", 10, PTS=2),
        _game(2, "BOS", "g2", "2025-11-03", 10, PTS=2),
        _game(2, "BOS", "g4", "2025-11-05", 10, PTS=2),
    ])
    ps = aggregate(g).set_index("PLAYER_ID")
    p1 = ps.loc[1]
    assert p1.gp == 3 and p1["min"] == 75 and p1.PTS == 45
    assert p1.times == "BOS/LAL" and p1.time_atual == "LAL" and p1.n_times == 2
    assert p1.STL == 2 and p1.STL_min == 55          # só os jogos com roubo registrado
    assert p1.PTS_min == 75
    assert ps.loc[2].season_games == 3                # BOS jogou 3 jogos


def test_category_never_recorded_is_nan():
    g = pd.DataFrame([_game(1, "BOS", "g1", "1965-11-01", 30, STL=np.nan)])
    assert np.isnan(aggregate(g).iloc[0].STL)


def test_season_helpers():
    import datetime as dt
    assert season_str(1996) == "1996-97" and season_str(1999) == "1999-00"
    assert current_season_start(dt.date(2026, 11, 22)) == 2026
    assert current_season_start(dt.date(2027, 3, 1)) == 2026
