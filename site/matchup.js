/* Força do time titular e confronto direto (CLAUDE.md, seção 24). Sem dependências: define OBMatchup.
 * Uma rodada usa UM jogo por jogador, então o resultado varia muito. A variação de cada estatística, jogo a jogo,
 * foi medida nas temporadas 2023-24 a 2025-26 (pipeline/matchup_check.py) e é quase proporcional à média:
 * variância = a × média + b × média². Para FG% e FT%, é um múltiplo da variância binomial. */
(function (root) {
  'use strict';
  const VAR = { PTS: [3.743, -0.042], REB: [1.175, 0.022], AST: [1.176, 0.013], STL: [1.067, -0.007], BLK: [1.011, 0.101],
    FG3M: [1.148, -0.002], TOV: [1.069, -0.024] };
  const PCT = { FG_PCT: ['FGM', 'FGA', 0.911], FT_PCT: ['FTM', 'FTA', 1.018] };
  // correlação entre categorias no mesmo jogo (quem pontua mais naquela noite também acerta mais bolas de 3)
  const ORDER = ['PTS', 'REB', 'AST', 'STL', 'BLK', 'FG3M', 'TOV', 'FG_PCT', 'FT_PCT'];
  const CORR = [
    [1, .27, .17, .13, .07, .65, .10, .62, .11],
    [.27, 1, .21, .07, .09, .11, .13, .02, .01],
    [.17, .21, 1, .11, .05, .09, .08, .04, .01],
    [.13, .07, .11, 1, .03, .06, .07, .04, 0],
    [.07, .09, .05, .03, 1, .03, .03, .01, .01],
    [.65, .11, .09, .06, .03, 1, .05, .42, 0],
    [.10, .13, .08, .07, .03, .05, 1, .04, 0],
    [.62, .02, .04, .04, .01, .42, .04, 1, -.01],
    [.11, .01, .01, 0, .01, 0, 0, -.01, 1]];

  // distribuição normal acumulada (Abramowitz e Stegun 26.2.17, erro < 1e-7)
  function cdf(x) {
    const t = 1 / (1 + 0.2316419 * Math.abs(x));
    const p = Math.exp(-x * x / 2) / Math.sqrt(2 * Math.PI) *
      t * (0.319381530 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))));
    return x >= 0 ? 1 - p : p;
  }

  /* média e variância do time em uma categoria. lines: médias por jogo de cada titular */
  function team(lines, c) {
    if (PCT[c]) {
      const [M, A, k] = PCT[c];
      let m = 0, a = 0, v = 0;
      for (const l of lines) { m += l[M] || 0; a += l[A] || 0; }
      if (!a) return { mean: 0, vari: 0.04 };
      for (const l of lines) if (l[A]) { const p = Math.min(Math.max(l[M] / l[A], 0.02), 0.98); v += k * p * (1 - p) * l[A]; }
      return { mean: m / a, vari: v / (a * a) };
    }
    let mean = 0, vari = 0;
    for (const l of lines) { const x = Math.max(l[c] || 0, 0); mean += x; vari += Math.max(VAR[c][0] * x + VAR[c][1] * x * x, 0.02); }
    return { mean, vari };
  }

  function cholesky(A) {
    const n = A.length, L = A.map(() => new Array(n).fill(0));
    for (let i = 0; i < n; i++) for (let j = 0; j <= i; j++) {
      let s = A[i][j];
      for (let k = 0; k < j; k++) s -= L[i][k] * L[j][k];
      L[i][j] = i === j ? Math.sqrt(Math.max(s, 1e-9)) : s / L[j][j];
    }
    return L;
  }
  function rng(seed) {      // mulberry32: mesma semente, mesmo resultado (o número não "dança" ao reabrir a página)
    return function () {
      seed |= 0; seed = seed + 0x6D2B79F5 | 0;
      let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
      t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
      return ((t ^ t >>> 14) >>> 0) / 4294967296;
    };
  }

  /* Confronto A × B nas categorias dadas. win/tie/loss por categoria e na rodada (quem vence mais categorias). */
  function compare(A, B, cats, sims) {
    sims = sims || 6000;
    const res = {}, mu = [], sd = [], half = [], sign = [];
    for (const c of cats) {
      const a = team(A, c), b = team(B, c), s = c === 'TOV' ? -1 : 1;
      const m = s * (a.mean - b.mean), d = Math.sqrt(a.vari + b.vari), e = PCT[c] ? 0.0005 : 0.5;
      const win = 1 - cdf((e - m) / d), loss = cdf((-e - m) / d);
      res[c] = { a: a.mean, b: b.mean, win, loss, tie: Math.max(1 - win - loss, 0) };
      mu.push(m); sd.push(d); half.push(e); sign.push(s);
    }
    const ix = cats.map((c) => ORDER.indexOf(c));
    const L = cholesky(ix.map((i, r) => ix.map((j, k) => (r === k ? 1 : CORR[i][j] * sign[r] * sign[k]))));
    const rand = rng(20261020), n = cats.length;
    let W = 0, T = 0, net = 0;
    for (let t = 0; t < sims; t++) {
      const e = [];
      for (let i = 0; i < n; i++) e.push(Math.sqrt(-2 * Math.log(1 - rand())) * Math.cos(2 * Math.PI * rand()));
      let s = 0;
      for (let i = 0; i < n; i++) {
        let z = 0;
        for (let k = 0; k <= i; k++) z += L[i][k] * e[k];
        const x = mu[i] + sd[i] * z;
        if (x > half[i]) s++; else if (x < -half[i]) s--;
      }
      net += s;
      if (s > 0) W++; else if (s === 0) T++;
    }
    return { cats: res, win: W / sims, tie: T / sims, loss: 1 - (W + T) / sims };
  }

  // chance de vencer 3 de 5 rodadas, dada a chance p de vencer uma (rodadas independentes)
  const bestOf5 = (p) => p * p * p * (10 - 15 * p + 6 * p * p);
  // nota de 0 a 100: chance de vencer uma melhor de 5 rodadas contra o time titular médio da liga (empate conta meio)
  function score(A, ref, cats) {
    const r = compare(A, ref, cats);
    return { score: 100 * bestOf5(r.win + r.tie / 2), result: r };
  }

  root.OBMatchup = { compare, score, bestOf5, team, cdf };
})(typeof window !== 'undefined' ? window : globalThis);
