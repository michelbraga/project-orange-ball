/* Valoração dynasty no navegador: a mesma lógica de pipeline/value.py (seção 6 do CLAUDE.md).
 * tests/test_parity.py roda este arquivo e o Python sobre o mesmo JSON e exige os mesmos resultados.
 * Sem dependências e sem módulos: define window.OBValue (ou globalThis.OBValue fora do navegador). */
(function (root) {
  'use strict';

  const ALL_CATS = ['PTS', 'REB', 'AST', 'STL', 'BLK', 'FG3M', 'TOV', 'FG_PCT', 'FT_PCT'];
  const PERCENT = { FG_PCT: ['FGM', 'FGA'], FT_PCT: ['FTM', 'FTA'] };
  const NEGATIVE = { TOV: true };
  const STRATEGIES = {
    titulo: [0.70, 0.20, 0.10, 0, 0, 0],
    equilibrado: [0.27, 0.22, 0.17, 0.14, 0.11, 0.09],
    reconstrucao: [0.10, 0.15, 0.20, 0.20, 0.20, 0.15],
  };
  const HORIZONS = ['t1', 't2', 't3', 't4', 't5', 't6'];

  const DEFAULTS = {
    categories: ALL_CATS.slice(),
    weights: {},
    teams: 24,
    roster: 15,
    starters: 6,
    strategy: 'equilibrado',
    horizonWeights: null,
    minSalaryPct: 0,
    maxSalaryPct: 50,
    zKnee: 2.0,
    zSlope: 0.4,
    uncertainty: [0, 0.1, 0.2, 0.3, 0.4, 0.5],
    uncertaintyAges: [20, 26],
    starPower: 1.2,
  };

  function league(cfg) {
    const lg = Object.assign({}, DEFAULTS, cfg || {});
    lg.weights = Object.assign({}, lg.weights || {});
    return lg;
  }
  const w = (lg, c) => (lg.weights[c] == null ? 1 : Number(lg.weights[c]));
  const hweights = (lg) => {
    const hw = lg.horizonWeights || STRATEGIES[lg.strategy] || STRATEGIES.equilibrado;
    return HORIZONS.map((_, k) => hw[k] || 0);        // pesos antigos tinham só 3 temporadas
  };

  // média e desvio-padrão populacional ignorando valores não finitos (como pandas .mean() / .std(ddof=0))
  function meanStd(xs) {
    let n = 0, s = 0;
    for (const x of xs) if (Number.isFinite(x)) { n++; s += x; }
    if (!n) return [NaN, NaN];
    const m = s / n;
    let v = 0;
    for (const x of xs) if (Number.isFinite(x)) v += (x - m) * (x - m);
    return [m, Math.sqrt(v / n)];
  }

  function soften(z, knee, slope) {
    const a = Math.abs(z);
    const s = a > knee ? knee + slope * (a - knee) : a;
    return Math.sign(z) * s;
  }

  // ordena índices por valor decrescente; empates pelo id, para ser determinístico
  function orderDesc(vals, ids) {
    return vals.map((_, i) => i).sort((a, b) => (vals[b] - vals[a]) || (ids[a] < ids[b] ? -1 : ids[a] > ids[b] ? 1 : 0));
  }

  /* rows: [{id, MIN, JOGOS, JOGOS_DYN, PTS, ..., FGM, FGA, FTM, FTA}] de uma temporada */
  function seasonValue(rows, lg, iterations) {
    iterations = iterations || 10;
    const n = rows.length;
    const ids = rows.map((r) => r.id);
    const nPool = lg.teams * lg.roster;
    const nStart = lg.teams * lg.starters;
    const cats = lg.categories;
    // estatística de cada categoria (contagem por jogo, ou impacto para percentuais)
    const base = {};
    for (const c of cats) {
      if (PERCENT[c]) {
        const [mk, at] = PERCENT[c];
        base[c] = { made: rows.map((r) => r[mk]), att: rows.map((r) => r[at]) };
      } else {
        base[c] = rows.map((r) => r[c]);
      }
    }
    let pool = orderDesc(rows.map((r) => r.MIN), ids).slice(0, nPool);
    let z = null, raw = null, usedPool = pool;
    for (let it = 0; it < iterations; it++) {
      usedPool = pool;
      z = {};
      for (const c of cats) {
        let x;
        if (PERCENT[c]) {
          const { made, att } = base[c];
          let sm = 0, sa = 0;
          for (const i of pool) { sm += made[i] || 0; sa += att[i] || 0; }
          const pctPool = sm / sa;
          x = att.map((a, i) => a * (made[i] / a - pctPool));
        } else {
          x = base[c];
        }
        const [m, s] = meanStd(pool.map((i) => x[i]));
        let zc = x.map((v) => (v - m) / s);
        if (NEGATIVE[c]) zc = zc.map((v) => -v);
        z[c] = zc.map((v) => (Number.isFinite(v) ? soften(v, lg.zKnee, lg.zSlope) : 0));
      }
      raw = new Array(n).fill(0);
      for (const c of cats) { const wc = w(lg, c); for (let i = 0; i < n; i++) raw[i] += wc * z[c][i]; }
      const newPool = orderDesc(raw, ids).slice(0, nPool);
      const same = newPool.length === pool.length && newPool.every((i) => pool.includes(i));
      pool = newPool;
      if (same) break;
    }
    const ranked = orderDesc(raw, ids);
    const reserve = raw[ranked[Math.min(nPool, n - 1)]];
    const eff = rows.map((r, i) => {
      const a = r.JOGOS_DYN;
      return Math.max(a * raw[i] + (1 - a) * reserve, reserve);
    });
    const inPool = rows.map(() => false);
    for (const i of usedPool) inPool[i] = true;       // jogadores que estariam nos elencos (base dos z-scores)
    const effRanked = orderDesc(eff, ids);
    const repl = eff[effRanked[Math.min(nStart, n - 1)]];
    return rows.map((r, i) => {
      const o = { id: r.id, raw: raw[i], eff: eff[i], var: eff[i] - repl, elenco: eff[i] - reserve, inPool: inPool[i] };
      for (const c of cats) o['z_' + c] = z[c][i];
      return o;
    });
  }

  function capShares(pos, total, cap) {
    const share = pos.map(() => 0);
    const free = pos.map((p) => p > 0);
    let remaining = total;
    for (;;) {
      const idx = free.map((f, i) => (f ? i : -1)).filter((i) => i >= 0);
      if (!idx.length) break;
      const sum = idx.reduce((a, i) => a + pos[i], 0);
      const over = idx.filter((i) => pos[i] / sum * remaining > cap);
      if (!over.length) { for (const i of idx) share[i] = pos[i] / sum * remaining; break; }
      for (const i of over) { share[i] = cap; free[i] = false; remaining -= cap; }
    }
    return share;
  }

  function horizonRows(players, h, which) {
    return players.map((p) => {
      const src = (which && p[which]) || p.proj;
      let k = HORIZONS.indexOf(h);
      while (k > 0 && !src[HORIZONS[k]]) k--;          // sem projeção até lá: repete a última que tem
      return Object.assign({ id: p.id }, src[HORIZONS[k]]);
    });
  }

  /* players: data.jogadores do JSON; which: 'proj' (com ajustes) ou 'proj_modelo' (antes do ajuste, quando houver).
   * Devolve o ranking: [{id, nome, time, idade, rank, var_t1 a var_t6, valor_dynasty, pct_teto, contrib}] */
  function rank(players, cfg, which) {
    const lg = league(cfg);
    const hw = hweights(lg);
    const seasons = {};
    for (const h of HORIZONS) {
      const vals = seasonValue(horizonRows(players, h, which), lg);
      seasons[h] = vals;
    }
    const out = players.map((p, i) => {
      const [lo, hi] = lg.uncertaintyAges;
      const young = p.idade == null ? 0 : Math.min(Math.max((hi - p.idade) / (hi - lo), 0), 1);
      const o = { id: p.id, nome: p.nome, time: p.time, idade: p.idade, tags: p.tags || [], contrib: {} };
      let dyn = 0, basis = 0;
      HORIZONS.forEach((h, k) => {
        const f = 1 - lg.uncertainty[k] * young;
        let v = seasons[h][i].var, e = seasons[h][i].elenco;
        if (v > 0) v *= f;
        if (e > 0) e *= f;
        o['var_' + h] = v;
        o['_elenco_' + h] = e;
      });
      HORIZONS.forEach((h, k) => { dyn += hw[k] * o['var_' + h]; basis += hw[k] * o['_elenco_' + h]; });
      o.valor_dynasty = dyn;
      o._basis = basis;
      for (const c of lg.categories) o.contrib[c] = w(lg, c) * seasons.t1[i]['z_' + c];
      o.pool_t1 = seasons.t1[i].inPool;
      return o;
    });
    const pos = out.map((o) => Math.pow(Math.max(o._basis, 0), lg.starPower));
    const shares = capShares(pos, lg.teams * 100, lg.maxSalaryPct);
    out.forEach((o, i) => {
      o.pct_teto = pos[i] > 0 ? shares[i] : lg.minSalaryPct;
      delete o._basis; HORIZONS.forEach((h) => delete o['_elenco_' + h]);
    });
    // mesma ordem do Python: valor arredondado a 9 casas (ruído de ponto flutuante não troca a ordem), depois o id
    const key = (v) => Math.round(v * 1e9) / 1e9;
    out.sort((a, b) => (key(b.valor_dynasty) - key(a.valor_dynasty)) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
    out.forEach((o, i) => { o.rank = i + 1; });
    return out;
  }

  /* Ranking de UMA temporada (realizada ou projetada), sem horizonte dynasty: mesma conta de seasonValue.
   * rows: linhas por jogo com id, nome, time, idade e JOGOS_DYN = fração de jogos a considerar. */
  function rankSeason(rows, cfg) {
    const lg = league(cfg);
    const out = seasonValue(rows, lg).map((s, i) => {
      const r = rows[i], o = { id: r.id, nome: r.nome, time: r.time, idade: r.idade, valor: s.var, raw: s.raw, pool_t1: s.inPool, contrib: {} };
      for (const c of lg.categories) o.contrib[c] = w(lg, c) * s['z_' + c];
      return o;
    });
    const key = (v) => Math.round(v * 1e9) / 1e9;
    out.sort((a, b) => (key(b.valor) - key(a.valor)) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
    out.forEach((o, i) => { o.rank = i + 1; });
    return out;
  }

  root.OBValue = { ALL_CATS, HORIZONS, STRATEGIES, DEFAULTS, league, seasonValue, rank, rankSeason, capShares, soften };
})(typeof window !== 'undefined' ? window : globalThis);
