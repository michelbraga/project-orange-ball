"""Atualização diária pela ESPN: leitura dos jogos e o que acontece quando algo vem incompleto."""
import json

import pytest

from pipeline import daily

TEAMS = {"ORL", "GSW"}


def event(name="STATUS_FINAL", completed=True, kind=2, abbr=("ORL", "GS"), note=""):
    return {"id": "9", "name": "GS at ORL", "season": {"type": kind}, "status": {"type": {"name": name, "completed": completed}},
            "competitions": [{"notes": [{"headline": note}] if note else [],
                              "competitors": [{"homeAway": h, "winner": h == "home", "team": {"id": str(i), "abbreviation": a}}
                                              for i, (h, a) in enumerate(zip(("home", "away"), abbr))]}]}


def box(n=5):
    names = ["MIN", "PTS", "FG", "3PT", "FT", "REB", "AST", "TO", "STL", "BLK"]
    line = ["30", "20", "7-15", "2-5", "4-4", "8", "6", "3", "1", "2"]
    ath = [{"athlete": {"displayName": f"Jogador {'ABCDEFG'[i]}"}, "stats": line} for i in range(n)]
    ath.append({"athlete": {"displayName": "Banco"}, "didNotPlay": True, "stats": []})
    return {"boxscore": {"players": [{"team": {"id": str(i)}, "statistics": [{"names": names, "athletes": ath}]} for i in range(2)]}}


def test_only_finished_regular_season_games():
    ok = lambda *e: len(daily.games_of({"events": list(e)}, TEAMS))
    assert ok(event()) == 1
    assert ok(event(kind=3), event(abbr=("EAST", "WEST")), event(note="NBA Cup - Championship"), event("STATUS_POSTPONED", False)) == 0
    with pytest.raises(RuntimeError):
        ok(event("STATUS_IN_PROGRESS", False))


def test_box_score_becomes_log_rows():
    rows, unknown = daily.rows_of(event(), box(), "2026-12-22", {"jogador a": {7}, "jogador b": {8, 9}})
    assert unknown == {f"Jogador {x}" for x in "BCDE"}         # dois ids ou nenhum: fica de fora
    a = rows[0]
    assert (a["PLAYER_ID"], a["MATCHUP"], a["WL"]) == (7, "ORL vs. GSW", "W") and rows[1]["MATCHUP"] == "GSW @ ORL"
    assert [a[k] for k in ("MIN", "PTS", "REB", "AST", "STL", "BLK", "TOV", "FG3M", "FGM", "FGA", "FTM", "FTA")] == [30, 20, 8, 6, 1, 2, 3, 2, 7, 15, 4, 4]
    with pytest.raises(RuntimeError):
        daily.rows_of(event(), box(3), "2026-12-22", {})


def test_failure_keeps_the_newest_file(tmp_path, monkeypatch, capsys):
    """Se as estatísticas falham, as lesões rodam assim mesmo e fica no lugar o arquivo mais novo."""
    monkeypatch.setattr(daily, "DATA", tmp_path)
    (tmp_path / "temporada.json").write_text('{"data_corte":"2026-12-22"}')
    ran = []

    def boom():
        raise RuntimeError("ESPN fora do ar")

    class Live:
        def __init__(self, day): self.day = day
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({"data_corte": self.day}).encode()

    monkeypatch.setattr(daily, "stats", boom)
    monkeypatch.setattr(daily.injuries, "main", lambda: ran.append(1))
    for live, kept in (("2026-12-20", "2026-12-22"), ("2026-12-25", "2026-12-25")):
        monkeypatch.setattr(daily.urllib.request, "urlopen", lambda *a, day=live, **k: Live(day))
        daily.main()
        assert json.loads((tmp_path / "temporada.json").read_text())["data_corte"] == kept
    assert len(ran) == 2 and "::warning::" in capsys.readouterr().out
