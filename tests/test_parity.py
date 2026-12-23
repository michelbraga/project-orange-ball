"""O site recalcula o ranking em JS (site/value.js). Este teste exige que o JS e o Python dêem o mesmo resultado."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from py_mini_racer import MiniRacer

from pipeline.build import from_json
from pipeline.value import ALL_CATS, HORIZONS, League, dynasty

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "site" / "value.js").read_text(encoding="utf-8")

CONFIGS = [
    ({}, {}),
    ({"categories": ["PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV"]},
     {"categories": ("PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV")}),
    ({"weights": {"BLK": 0, "FT_PCT": 0.5}}, {"weights": {"BLK": 0, "FT_PCT": 0.5}}),
    ({"teams": 12, "roster": 13, "starters": 10, "strategy": "titulo"},
     {"teams": 12, "roster": 13, "starters": 10, "strategy": "titulo"}),
    ({"strategy": "reconstrucao", "categories": ["PTS", "AST", "FG_PCT"]},
     {"strategy": "reconstrucao", "categories": ("PTS", "AST", "FG_PCT")}),
    ({"horizonWeights": [1, 0, 0]}, {"horizon_weights": (1, 0, 0)}),
    ({"horizonWeights": [0, 0, 0, 0, 0, 1]}, {"horizon_weights": (0, 0, 0, 0, 0, 1)}),
]


def synthetic(n=60, seed=1):
    rng = np.random.default_rng(seed)
    players = []
    for i in range(n):
        proj = {}
        for h in HORIZONS:
            fga, fta = rng.uniform(3, 20), rng.uniform(0, 8)
            proj[h] = {"MIN": rng.uniform(10, 37), "JOGOS": rng.uniform(0.3, 1), "JOGOS_DYN": rng.uniform(0.3, 1),
                       **{c: rng.uniform(0.1, 25) for c in ("PTS", "REB", "AST", "STL", "BLK", "FG3M", "TOV")},
                       "FGA": fga, "FGM": fga * rng.uniform(0.38, 0.62), "FTA": fta, "FTM": fta * rng.uniform(0.5, 0.92)}
        players.append({"id": str(1000 + i), "nome": f"P{i}", "time": "BOS", "idade": int(rng.integers(19, 36)),
                        "min_carreira": float(rng.choice([0, 800, 3000, 9000])), "tags": [], "proj": proj})
    players[0]["proj"]["t1"]["FTA"] = players[0]["proj"]["t1"]["FTM"] = 0.0      # sem lances livres
    for h in ("t4", "t5", "t6"):
        del players[1]["proj"][h]                                               # prospecto só até t3: repete a última
    return {"jogadores": players}


def js_rank(ctx, data, cfg):
    return json.loads(ctx.eval(f"JSON.stringify(OBValue.rank({json.dumps(data['jogadores'])}, {json.dumps(cfg)}))"))


@pytest.fixture(scope="module")
def ctx():
    c = MiniRacer()
    c.eval(JS)
    return c


def compare(ctx, data, js_cfg, py_cfg):
    py = dynasty(from_json(data), League(**{"categories": ALL_CATS, **py_cfg}))
    py.index = py.index.astype(str)
    js = pd.DataFrame(js_rank(ctx, data, js_cfg)).set_index("id")
    assert set(js.index) == set(py.index)
    js = js.loc[py.index]
    for col in (*(f"var_{t}" for t in HORIZONS), "valor_dynasty", "pct_teto"):
        assert np.allclose(js[col].astype(float), py[col].astype(float), atol=1e-6), col
    assert (js["rank"].to_numpy() == py["rank"].to_numpy()).all()


@pytest.mark.parametrize("js_cfg,py_cfg", CONFIGS)
def test_js_matches_python_on_synthetic_league(ctx, js_cfg, py_cfg):
    data = synthetic()
    small_js = {"teams": 4, "roster": 6, "starters": 3, **js_cfg}
    small_py = {"teams": 4, "roster": 6, "starters": 3, **py_cfg}
    compare(ctx, data, small_js, small_py)


@pytest.mark.parametrize("js_cfg,py_cfg", CONFIGS)
def test_js_matches_python_on_published_snapshot(ctx, js_cfg, py_cfg):
    path = ROOT / "site" / "data" / "current.json"
    if not path.exists():
        pytest.skip("sem site/data/current.json (rode make build)")
    compare(ctx, json.loads(path.read_text(encoding="utf-8")), js_cfg, py_cfg)
