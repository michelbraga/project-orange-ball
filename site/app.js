/* Orange Ball: interface do ranking. A valoração em si fica em value.js (igual ao pipeline/value.py). */
(function () {
  'use strict';
  const V = window.OBValue;
  const HORIZONS = V.HORIZONS || ['t1', 't2', 't3'];   // tolera um value.js antigo no cache do navegador
  const CFG_KEY = 'ob.liga.v1';
  const SAL_KEY = 'ob.salarios.v1';
  const VIEW_KEY = 'ob.vista.v1';

  const CAT_LABEL = { PTS: 'PTS', REB: 'REB', AST: 'AST', STL: 'STL', BLK: 'BLK', FG3M: '3PM', TOV: 'TOV', FG_PCT: 'FG%', FT_PCT: 'FT%' };
  const CAT_NAME = { PTS: 'Pontos', REB: 'Rebotes', AST: 'Assistências', STL: 'Roubos', BLK: 'Tocos', FG3M: 'Bolas de 3',
    TOV: 'Turnovers', FG_PCT: 'Aproveitamento de arremessos', FT_PCT: 'Aproveitamento de lances livres' };
  const STRAT_LABEL = { titulo: 'Brigando pelo título', equilibrado: 'Equilibrado', reconstrucao: 'Reconstruindo' };
  const TIPO_LABEL = { troca: 'Troca', papel: 'Mudança de papel', lesao: 'Lesão', uso: 'Uso', prospecto: 'Prospecto', outro: 'Outro' };
  const CONF_LABEL = { baixa: 'baixa', media: 'média', alta: 'alta' };

  const state = { data: null, season: null, sById: {}, byId: {}, cfg: null, view: null, salaries: {}, cache: {}, tab: 'temporada', leagueId: null };
  // as três listas públicas: o que mudou, o que esperar daqui para a frente e o valor de longo prazo
  const TABS = {
    temporada: { path: '#/', title: () => `Ranking da temporada ${state.data.temporada}`, gc: ['/', 'Ranking da temporada'],
      value: 'quanto o jogador rendeu acima do último titular da liga no período escolhido, pelas médias por jogo. Jogos perdidos não descontam. ',
      stats: 'As médias são as reais, por jogo. ', medias: 'Médias reais por jogo na temporada', contrib: 'na temporada' },
    projecao: { path: '#/projecao', title: () => `Projeção para o resto da temporada ${state.data.temporada}`, gc: ['/projecao', 'Projeção da temporada'],
      value: 'quanto o jogador deve render acima do último titular da liga até o fim desta temporada, pelas médias por jogo. Jogos perdidos não descontam. ',
      stats: '', medias: 'Médias por jogo projetadas para o restante da temporada', contrib: 'no restante da temporada' },
    dynasty: { path: '#/dynasty', title: () => 'Ranking dynasty', gc: ['/dynasty', 'Ranking dynasty'],
      value: 'quanto o jogador rende acima do último titular da liga, somando as próximas temporadas pelos pesos da estratégia. ',
      stats: 'As médias são a projeção para o restante da temporada. ', medias: 'Médias por jogo projetadas para o restante da temporada', contrib: 'no restante da temporada' },
  };

  // ---------- utilidades ----------
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else if (k === 'html') continue;           // nunca injetamos HTML
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid instanceof Node ? kid : String(kid));
    return el;
  }
  const nf = (d) => new Intl.NumberFormat('pt-BR', { minimumFractionDigits: d, maximumFractionDigits: d });
  const F = { 0: nf(0), 1: nf(1), 2: nf(2) };
  const fmt = (v, d = 1) => (v == null || !Number.isFinite(v) ? '—' : F[d].format(v));
  const pct = (v, d = 1) => (v == null || !Number.isFinite(v) ? '—' : F[d].format(v * 100) + '%');
  const store = {
    get(k, fb) { try { const v = JSON.parse(localStorage.getItem(k)); return v == null ? fb : v; } catch (e) { return fb; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* modo privado ou cota cheia: segue sem salvar */ } },
  };
  const norm = (s) => (s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

  // ---------- configuração da liga (validada: um valor estranho no navegador nunca quebra o site) ----------
  const int = (v, lo, hi, fb) => { const n = Math.round(Number(v)); return Number.isFinite(n) && n >= lo && n <= hi ? n : fb; };
  function cleanCfg(c) {
    const d = V.DEFAULTS;
    c = c && typeof c === 'object' ? c : {};
    const cats = Array.isArray(c.categories) ? V.ALL_CATS.filter((x) => c.categories.includes(x)) : d.categories.slice();
    const weights = {};
    for (const k of V.ALL_CATS) {
      const w = Number((c.weights || {})[k]);
      if (Number.isFinite(w) && w >= 0 && w <= 3 && w !== 1) weights[k] = w;
    }
    const teams = int(c.teams, 2, 40, d.teams);
    const roster = int(c.roster, 1, 30, d.roster);
    const starters = Math.min(int(c.starters, 1, 20, d.starters), roster);
    const strategy = V.STRATEGIES[c.strategy] ? c.strategy : d.strategy;
    let hw = null;
    if (Array.isArray(c.horizonWeights) && [3, HORIZONS.length].includes(c.horizonWeights.length)) {
      const xs = HORIZONS.map((_, i) => Number(c.horizonWeights[i] || 0));   // configuração antiga tinha 3 pesos
      if (xs.every((x) => Number.isFinite(x) && x >= 0) && xs.some((x) => x > 0)) {
        const s = xs.reduce((a, b) => a + b, 0);
        hw = xs.map((x) => x / s);
      }
    }
    return { categories: cats.length ? cats : d.categories.slice(), weights, teams, roster, starters, strategy,
      horizonWeights: hw, showCap: c.showCap !== false };
  }
  function setCfg(patch) {
    state.cfg = cleanCfg(Object.assign({}, state.cfg, patch));
    if (!state.leagueId) store.set(CFG_KEY, state.cfg);
    else {                                   // com liga salva, só as preferências que não são da liga ficam guardadas
      const { strategy, horizonWeights, showCap } = state.cfg;
      store.set(CFG_KEY, Object.assign(cleanCfg(store.get(CFG_KEY, {})), { strategy, horizonWeights, showCap }));
    }
    gcEvent('configurou-liga', 'Mudou a configuração da liga');
    renderTable();
    renderConfigSummary();
  }
  // ---------- liga salva como ponto de partida dos rankings ----------
  // state.leagueId: liga em uso (null = configuração própria deste navegador). Mudar a configuração na página do ranking
  // mexe só em state.cfg; a liga salva só muda em Minhas ligas > Ajustes.
  const leagueInUse = () => window.OBLeague.saved().find((l) => l.id === state.leagueId) || null;
  // marca dos jogadores do elenco da liga em uso (rankings e página do jogador)
  function mineIcon(id) {
    const l = leagueInUse(), t = l && l.elenco.includes(id) ? `No seu time (${l.nome})` : null;
    return t && h('span', { class: 'mine', role: 'img', 'aria-label': t, title: t });
  }
  // ---------- lesões (ESPN, pipeline/injuries.py): só informação, não mexem em nota nem em projeção ----------
  // jogos fora = jogos do time de hoje até a véspera do retorno estimado, no calendário da costa leste dos EUA
  const todayET = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  function injury(id) {
    const L = state.injuries, p = L && L.jogadores[id];
    if (!p || Date.now() - Date.parse(L.atualizado) > 4 * 864e5) return null;      // dado velho engana mais do que ajuda
    const today = todayET(), over = p.retorno > L.fim, games = (L.agenda[p.time] || []).filter((d) => d >= today && d < p.retorno).length;
    if (p.retorno < today) return null;
    const open = !!p.sem_prazo && !over && p.status === 'fora', day = dataBR(p.retorno).slice(0, 5);
    // sem prazo definido, a data da ESPN é só o mínimo: "3G+"
    // data tirada do noticiário (overlays/lesoes.yaml), no lugar da estimativa da ESPN
    const news = p.imprensa || null;
    return { games, open, news, tag: games ? `${games}G${open ? '+' : ''}` : '', part: p.lesao, out: p.status === 'fora',
      miss: games ? `deve perder ${open ? 'pelo menos' : 'cerca de'} ${games} ${games > 1 ? 'jogos' : 'jogo'}` : '',
      back: over ? 'fora da temporada' : open ? `sem prazo definido, não antes de ~${day}` : p.retorno === today ? 'pode voltar hoje' : `volta ~${day}` };
  }
  const gamesTag = (x) => (x.tag ? h('span', { class: 'gout', title: x.miss }, x.tag) : null);
  // versão curta, para listas
  function injuryTag(id) {
    const x = injury(id);
    return x && h('span', { class: 'absent', title: x.back }, gamesTag(x), `${x.out ? 'Fora' : 'Dúvida'}${x.part ? ': ' + x.part : ''} · ${x.open ? 'sem prazo definido' : x.back}`);
  }
  // etiqueta mínima, para os rankings: "3G", ou "Fora"/"Dúvida" quando não há jogo a perder na conta; o resto aparece ao passar o mouse
  function injuryBadge(id) {
    const x = injury(id);
    if (!x) return null;
    const t = `${x.out ? 'Fora' : 'Dúvida'}${x.part ? ': ' + x.part : ''} · ${x.back}${x.miss ? ' · ' + x.miss : ''} (${x.news ? `imprensa: ${x.news.previsao}` : 'estimativa da ESPN'})`;
    return h('span', { class: 'gout inj' + (x.out ? '' : ' doubt'), title: t, 'aria-label': t, role: 'img' }, x.tag || (x.out ? 'Fora' : 'Dúvida'));
  }
  // versão completa, para a página do jogador
  function injuryNote(id) {
    const x = injury(id);
    return x && h('p', { class: 'injury' }, gamesTag(x), h('b', {}, x.out ? 'Fora' : 'Dúvida'), `${x.part ? ': ' + x.part : ''} · ${x.back}`,
      x.miss ? ' · ' + x.miss : '', '. ',
      x.news ? h('span', { class: 'muted small' }, `Previsão da imprensa: ${x.news.previsao}. Fonte: `, h('a', { href: x.news.link, rel: 'noopener' }, x.news.fonte), `, ${dataBR(x.news.data)}.`)
        : h('span', { class: 'muted small' }, 'Estimativa da ', h('a', { href: 'https://www.espn.com/nba/injuries', rel: 'noopener' }, 'ESPN'), `, atualizada em ${dataBR(state.injuries.atualizado)}.`));
  }
  function useLeague(id) {
    const l = window.OBLeague.saved().find((x) => x.id === id), own = cleanCfg(store.get(CFG_KEY, {}));
    state.leagueId = l ? l.id : null;
    state.cfg = l ? cleanCfg(Object.assign({}, l.config, { strategy: own.strategy, horizonWeights: own.horizonWeights, showCap: own.showCap })) : own;
  }
  const useDefaultLeague = () => { const d = window.OBLeague.defaultLeague(); if (d) useLeague(d.id); };
  function leagueEdited() {
    const l = leagueInUse(), c = state.cfg;
    return !!l && (['teams', 'roster', 'starters'].some((k) => l.config[k] !== c[k]) || l.config.categories.join() !== c.categories.join() || Object.keys(c.weights).length > 0);
  }
  // Minhas ligas criou, editou, apagou ou trocou a padrão
  function leagueChanged(id, asDefault) {
    if (asDefault || (state.leagueId && !leagueInUse())) { if (window.OBLeague.defaultLeague()) useDefaultLeague(); else useLeague(null); }
    else if (id === state.leagueId) useLeague(id);
  }
  let pickHost = null;
  function drawLeaguePick() {
    if (!pickHost) return;
    const ls = window.OBLeague.saved(), def = window.OBLeague.defaultLeague();
    if (!ls.length) { pickHost.replaceChildren(); return; }
    const l = leagueInUse(), note = h('span', { class: 'small', role: 'status' });
    pickHost.replaceChildren(h('label', {}, h('span', { class: 'sumlabel' }, 'Liga'),
      h('select', { onchange: (e) => { useLeague(e.target.value); route(); } },
        ls.map((x) => h('option', { value: x.id, selected: x === l }, x.nome + (x === def ? ' ★ padrão' : ''))), h('option', { value: '', selected: !l }, 'Outra configuração'))),
      l && l !== def ? h('button', { type: 'button', class: 'btn small', onclick: async () => {
        try { await window.OBLeague.setDefault(l); drawLeaguePick(); } catch (e) { note.textContent = e.message; } } }, '★ Tornar padrão') : '',
      leagueEdited() ? h('span', { class: 'small edited' }, 'Alterada só nos rankings. ', h('button', { type: 'button', class: 'btn small', onclick: () => { useLeague(l.id); route(); } }, `Voltar para ${l.nome}`)) : '', note);
  }
  const valueCfg = () => {
    const { showCap, ...rest } = state.cfg;
    return rest;
  };

  function ranking(which) {
    const key = (which || 'proj') + JSON.stringify(valueCfg());
    if (!state.cache[key]) state.cache[key] = V.rank(state.data.jogadores, valueCfg(), which);
    return state.cache[key];
  }

  // linhas da lista aberta: mesmas colunas nas três, muda de onde vêm as médias e o valor
  // período do ranking da temporada; nas outras listas não se aplica
  const PERIODS = {
    temporada: { label: 'Temporada inteira', medias: 'Médias reais por jogo na temporada', contrib: 'na temporada' },
    mes: { label: 'Último mês', medias: 'Médias reais por jogo nos últimos 30 dias', contrib: 'nos últimos 30 dias', out: 'Quem não jogou no período não aparece. ' },
    semana: { label: 'Última semana', medias: 'Médias reais por jogo nos últimos 7 dias', contrib: 'nos últimos 7 dias', out: 'Quem não jogou no período não aparece. ' },
    jogo: { label: 'Último jogo', medias: 'Números do último jogo de cada time', contrib: 'no último jogo', out: 'Quem não atuou no último jogo do time não aparece. ' },
  };
  const periodKey = () => (PERIODS[state.view.period] ? state.view.period : 'temporada');
  // jogou no período? em "Último jogo", conta o último jogo do time, não uma partida antiga do jogador
  const inPeriod = (p, k) => !!p[k] && !(k === 'jogo' && p.fora > 0);
  // JOGOS_DYN = 1: ausências não descontam nestas duas listas (decisão do autor); só no dynasty
  function board() {
    if (state.tab === 'dynasty') return ranking();
    const k = periodKey(), key = state.tab + (state.tab === 'temporada' ? k : '') + JSON.stringify(valueCfg());
    if (!state.cache[key]) {
      const rows = state.tab === 'temporada'
        ? state.season.jogadores.filter((p) => inPeriod(p, k)).map((p) => Object.assign({ id: p.id, nome: p.nome, time: p.time, idade: p.idade }, p[k],
          { JOGOS_DYN: 1 }))
        : state.data.jogadores.map((p) => Object.assign({ id: p.id, nome: p.nome, time: p.time, idade: p.idade }, p.proj.t1,
          { JOGOS_DYN: 1 }));
      state.cache[key] = V.rankSeason(rows, valueCfg());
    }
    return state.cache[key];
  }
  const lineOf = (id) => (state.tab === 'temporada' ? state.sById[id][periodKey()] : state.byId[id].proj.t1);

  // ---------- estatísticas (GoatCounter: anônimo, sem cookies) ----------
  // O site muda de tela pelo "#", que o contador ignora; por isso cada tela é contada aqui, com um caminho próprio.
  // O script do contador carrega de forma assíncrona: o que for contado antes dele fica numa fila curta.
  const gcQueue = [];
  function gc(opts) {
    if (window.goatcounter && window.goatcounter.count) {
      while (gcQueue.length) window.goatcounter.count(gcQueue.shift());
      window.goatcounter.count(opts);
    } else if (gcQueue.length < 20) gcQueue.push(opts);
  }
  // quando o script do contador terminar de carregar, envia o que ficou na fila (tenta por até 15 s)
  (function flushWhenReady(tries) {
    if (window.goatcounter && window.goatcounter.count) { while (gcQueue.length) window.goatcounter.count(gcQueue.shift()); return; }
    if (tries > 0) setTimeout(() => flushWhenReady(tries - 1), 500);
  })(30);
  const gcOnce = new Set();
  function gcEvent(name, title) {             // eventos contados uma vez por visita
    if (gcOnce.has(name)) return;
    gcOnce.add(name);
    gc({ path: name, title: title || name, event: true });
  }

  // ---------- roteamento ----------
  function route() {
    const hash = location.hash.replace(/^#\/?/, '');
    const isLeague = hash.startsWith('liga') || hash.startsWith('conta');
    const tab = hash.startsWith('dynasty') ? 'dynasty' : hash.startsWith('projecao') ? 'projecao' : 'temporada';
    const on = hash.startsWith('como') ? 'como' : isLeague ? 'liga' : hash.startsWith('jogador/') ? '' : tab;
    document.querySelectorAll('[data-nav]').forEach((a) => a.classList.toggle('on', a.dataset.nav === on));
    const app = document.getElementById('app');
    app.replaceChildren();
    if (hash.startsWith('jogador/')) {
      const id = decodeURIComponent(hash.slice(8));
      renderPlayer(app, id);
      gc({ path: '/jogador/' + id, title: (state.byId[id] || state.sById[id] || {}).nome || 'Jogador não encontrado' });
    } else if (hash.startsWith('como-funciona')) {
      renderHow(app);
      gc({ path: '/como-funciona', title: 'Como funciona' });
    } else if (isLeague) {
      window.OBLeague.render(app, hash);
    } else {
      state.tab = tab;
      document.title = TABS[tab].title() + ' · Orange Ball';
      renderRanking(app);
      gc({ path: TABS[tab].gc[0], title: TABS[tab].gc[1] });
    }
    window.scrollTo(0, 0);
  }

  // ---------- ranking ----------
  let tableHost = null, headHost = null, summaryHost = null, countHost = null;

  // "2026-27" para a temporada atual (i = 0), "2027-28" para a próxima...
  const seasonName = (i) => { const y = parseInt(state.data.temporada, 10) + i; return `${y}-${String(y + 1).slice(-2)}`; };

  // aviso logo abaixo do título de todas as telas; se as estatísticas forem mais novas que as projeções, mostra as duas datas
  function dateNote() {
    const dStats = state.season && state.season.data_corte, dProj = state.data.data_corte;
    return h('p', { class: 'datanote' }, !dStats || dStats === dProj ? `Conteúdo com dados da NBA atualizados até ${dataBR(dProj)}.`
      : `Conteúdo com dados da NBA: estatísticas até ${dataBR(dStats)} e projeções até ${dataBR(dProj)}.`);
  }

  function renderRanking(app) {
    const T = TABS[state.tab];
    if (state.tab === 'temporada' && !state.season) {
      app.append(h('h1', {}, T.title()), dateNote(), h('p', { class: 'error' }, 'Não foi possível carregar as estatísticas da temporada. Tente recarregar a página.'));
      return;
    }
    app.append(
      h('div', { class: 'headline' },
        h('div', {}, h('h1', {}, T.title()), dateNote()),
        h('div', { class: 'tools' },
          h('input', { type: 'search', placeholder: 'Buscar jogador ou time', 'aria-label': 'Buscar jogador ou time',
            value: state.view.q || '', oninput: (e) => { state.view.q = e.target.value; renderTable(); } }),
          viewToggle(),
          countHost = h('span', { class: 'count' }))),
      configPanel(),
      window.OBLeague.invite() || '',
      periodToggle() || '',
      h('div', {}, headHost = h('div', { class: 'floathead', 'aria-hidden': 'true', hidden: true }), tableHost = h('div', { class: 'tablewrap', onscroll: syncHead })),
      h('p', { class: 'hint' }, 'Valor = ' + T.value + T.stats,
        `Dados até ${dataBR(state.tab === 'temporada' ? state.season.data_corte : state.data.data_corte)}. `, h('a', { href: '#/como-funciona' }, 'Como funciona')));
    renderConfigSummary();
    renderTable();
  }

  function periodToggle() {
    if (state.tab !== 'temporada') return null;
    const seg = h('div', { class: 'seg', role: 'group', 'aria-label': 'Período das estatísticas' });
    const paint = () => seg.replaceChildren(...Object.entries(PERIODS).map(([k, x]) => h('button', { type: 'button', class: periodKey() === k ? 'on' : '',
      'aria-pressed': String(periodKey() === k), onclick: () => { state.view.period = k; store.set(VIEW_KEY, state.view); paint(); renderTable(); } }, x.label)));
    paint();
    return h('div', { class: 'tools period' }, seg);
  }
  function viewToggle() {
    const seg = h('div', { class: 'seg', role: 'group', 'aria-label': 'O que mostrar nas colunas' });
    for (const [k, label] of [['medias', 'Médias'], ['contrib', 'Contribuição']]) {
      seg.append(h('button', { type: 'button', class: state.view.mode === k ? 'on' : '', 'aria-pressed': String(state.view.mode === k),
        onclick: () => { state.view.mode = k; store.set(VIEW_KEY, state.view); seg.querySelectorAll('button').forEach((b) => {
          const on = b.textContent === label; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); }); renderTable(); } }, label));
    }
    return seg;
  }

  function renderConfigSummary() {
    drawLeaguePick();
    if (!summaryHost) return;
    const c = state.cfg;
    const cats = c.categories.length === 9 ? '9 categorias' : c.categories.map((x) => CAT_LABEL[x]).join(', ');
    summaryHost.textContent = `${c.teams} times · ${c.roster} no elenco · ${c.starters} titulares · ${cats}` +
      (state.tab !== 'dynasty' ? '' : ` · ${STRAT_LABEL[c.strategy]}` + (c.horizonWeights ? ' (pesos próprios)' : ''));
  }

  function configPanel() {
    const c = state.cfg;
    const dyn = state.tab === 'dynasty';      // estratégia, cap e peso das temporadas só existem no dynasty
    // faixa no topo: resumo da liga sempre visível; os campos abrem abaixo, na largura inteira
    const wrap = h('section', { class: 'panel config', 'aria-label': 'Configuração da liga' });
    const det = h('details', {});
    pickHost = h('div', { class: 'leaguepick' });
    wrap.append(pickHost);
    const inUse = leagueInUse();
    det.append(h('summary', {}, window.OBLeague.saved().length ? null : h('span', { class: 'sumlabel' }, 'Sua liga'),
      summaryHost = h('span', { class: 'sumtext' }), h('span', { class: 'btn editbtn' }, window.OBLeague.saved().length ? 'Ajustar aqui' : 'Editar liga')));

    // categorias
    const cats = h('div', { class: 'cats' });
    for (const k of V.ALL_CATS) {
      const on = c.categories.includes(k);
      const chip = h('label', { class: 'chip' + (on ? ' on' : ''), title: CAT_NAME[k] },
        h('input', { type: 'checkbox', checked: on, onchange: (e) => {
          const set = new Set(state.cfg.categories);
          if (e.target.checked) set.add(k); else set.delete(k);
          if (!set.size) { e.target.checked = true; return; }   // ao menos uma categoria
          chip.classList.toggle('on', e.target.checked);
          setCfg({ categories: V.ALL_CATS.filter((x) => set.has(x)) });
        } }), CAT_LABEL[k]);
      cats.append(chip);
    }
    det.append(h('div', { class: 'field' }, h('span', { class: 'lbl' }, 'Categorias'), cats));

    // formato
    const num = (key, label, lo, hi) => h('label', {}, label, h('input', { type: 'number', min: lo, max: hi, value: c[key], inputmode: 'numeric',
      onchange: (e) => { setCfg({ [key]: e.target.value }); e.target.value = state.cfg[key]; } }));
    det.append(h('div', { class: 'field' }, h('span', { class: 'lbl' }, 'Formato'),
      h('div', { class: 'row3' }, num('teams', 'Times', 2, 40), num('roster', 'Elenco', 1, 30), num('starters', 'Titulares', 1, 20))));

    // estratégia
    const seg = h('div', { class: 'seg', role: 'group', 'aria-label': 'Estratégia do seu time' });
    for (const k of ['titulo', 'equilibrado', 'reconstrucao']) {
      seg.append(h('button', { type: 'button', class: c.strategy === k && !c.horizonWeights ? 'on' : '', title: STRAT_LABEL[k],
        onclick: () => { setCfg({ strategy: k, horizonWeights: null }); seg.querySelectorAll('button').forEach((b) => b.classList.toggle('on', b.title === STRAT_LABEL[k])); } },
        { titulo: 'Título', equilibrado: 'Equilibrado', reconstrucao: 'Reconstrução' }[k]));
    }
    if (dyn) det.append(h('div', { class: 'field' }, h('span', { class: 'lbl' }, 'Estratégia do seu time'), seg,
      h('p', { class: 'hint' }, 'Muda o peso desta temporada e das próximas no valor.')));

    if (dyn) det.append(h('div', { class: 'field' }, h('label', { class: 'toggle' },
      h('input', { type: 'checkbox', checked: c.showCap, onchange: (e) => setCfg({ showCap: e.target.checked }) }),
      'Mostrar % justo do cap')));

    // modo avançado
    const adv = h('details', {});
    adv.append(h('summary', { class: 'small' }, 'Avançado'));
    const wgrid = h('div', { class: 'weights' });
    for (const k of V.ALL_CATS) {
      wgrid.append(h('label', {}, CAT_LABEL[k], h('input', { type: 'number', min: 0, max: 3, step: 0.1,
        value: c.weights[k] == null ? 1 : c.weights[k], onchange: (e) => { setCfg({ weights: Object.assign({}, state.cfg.weights, { [k]: e.target.value }) }); } })));
    }
    adv.append(h('div', { class: 'field' }, h('span', { class: 'lbl' }, 'Peso por categoria'), wgrid,
      h('p', { class: 'hint' }, '0 = punt (a categoria não conta). 1 = padrão.')));
    const hw = c.horizonWeights || V.STRATEGIES[c.strategy];
    const hwInputs = HORIZONS.map((_, i) => h('input', { type: 'number', min: 0, max: 1, step: 0.05, value: Math.round(hw[i] * 100) / 100 }));
    const applyHw = () => setCfg({ horizonWeights: hwInputs.map((x) => x.value) });
    hwInputs.forEach((x) => x.addEventListener('change', applyHw));
    if (dyn) adv.append(h('div', { class: 'field' }, h('span', { class: 'lbl' }, 'Peso de cada temporada'),
      h('div', { class: 'row3' }, hwInputs.map((x, i) => h('label', {}, seasonName(i), x))),
      h('p', { class: 'hint' }, 'Os pesos são normalizados para somar 1. Escolher uma estratégia acima volta ao padrão dela.')));
    det.append(adv);
    det.append(h('div', { class: 'field actions' },
      h('button', { class: 'btn primary', type: 'button', onclick: () => { det.open = false; } }, 'Pronto'),
      h('button', { class: 'btn', type: 'button', onclick: () => {
        if (inUse) useLeague(inUse.id); else { state.cfg = cleanCfg({}); store.set(CFG_KEY, state.cfg); }
        route(); } }, inUse ? `Voltar para ${inUse.nome}` : 'Voltar ao padrão'),
      inUse ? h('span', { class: 'hint' }, 'O que você muda aqui vale só para os rankings. A liga salva não é alterada.') : null));
    // os campos ficam numa grade, lado a lado
    const grid = h('div', { class: 'configgrid' });
    [...det.children].slice(1).forEach((el) => grid.append(el));
    det.append(grid);
    wrap.append(det);
    return wrap;
  }

  function columns() {
    const c = state.cfg;
    const dyn = state.tab === 'dynasty';
    const cols = [
      { key: 'rank', label: '#', cls: 'rank sticky1', get: (r) => r.rank },
      { key: 'nome', label: 'Jogador', cls: 'l name sticky2', get: (r) => r.nome, text: true },
      { key: 'valor', label: 'Valor', cls: 'value', get: (r) => (dyn ? r.valor_dynasty : r.valor), fmt: (v) => fmt(v, 2) },
    ];
    if (dyn && c.showCap) cols.push({ key: 'teto', label: '% cap', title: '% justo do cap: quanto do cap de um time faz sentido gastar no jogador', get: (r) => r.pct_teto, fmt: (v) => fmt(v, 1) });
    cols.push({ key: 'time', label: 'Time', cls: 'l', get: (r) => r.time, text: true },
      { key: 'idade', label: 'Idade', get: (r) => r.idade, fmt: (v) => (v == null ? '—' : v) });
    if (state.tab === 'temporada') cols.push({ key: 'J', label: 'J', title: 'Jogos disputados', get: (r) => lineOf(r.id).J, fmt: (v) => fmt(v, 0) });
    if (state.tab === 'projecao') cols.push({ key: 'JOGOS', label: '% jogos', title: 'Parte dos jogos restantes que ele deve disputar', get: (r) => lineOf(r.id).JOGOS, fmt: (v) => pct(v, 0) });
    if (state.view.mode === 'contrib') {
      for (const k of c.categories) cols.push({ key: 'z_' + k, label: CAT_LABEL[k], get: (r) => r.contrib[k], z: true });
    } else {
      cols.push({ key: 'MIN', label: 'MIN', get: (r) => lineOf(r.id).MIN, fmt: (v) => fmt(v, 1) });
      for (const k of c.categories) {
        if (k === 'FG_PCT') cols.push({ key: k, label: 'FG%', cat: k, get: (r) => ratio(r.id, 'FGM', 'FGA'), fmt: (v) => pct(v, 1) });
        else if (k === 'FT_PCT') cols.push({ key: k, label: 'FT%', cat: k, get: (r) => ratio(r.id, 'FTM', 'FTA'), fmt: (v) => pct(v, 1) });
        else cols.push({ key: k, label: CAT_LABEL[k], cat: k, get: (r) => lineOf(r.id)[k],
          fmt: (v) => fmt(v, ['STL', 'BLK', 'FG3M', 'TOV'].includes(k) ? 2 : 1) });
      }
    }
    return cols;
  }
  const ratio = (id, m, a) => { const t = lineOf(id); return t[a] ? t[m] / t[a] : null; };

  // ---------- cabeçalho congelado ----------
  // A tabela rola de lado, e por isso o CSS sozinho não prende o cabeçalho dela à tela. Uma cópia fica presa logo abaixo
  // do menu enquanto o original está fora da vista; clicar na cópia ordena pelo original.
  function buildHead() {
    const src = tableHost.querySelector('table');
    headHost.replaceChildren();
    if (src) {
      const copy = h('table', {}, src.tHead.cloneNode(true)), ths = src.tHead.rows[0].cells;
      [...copy.tHead.rows[0].cells].forEach((c, i) => c.addEventListener('click', () => {
        ths[i].click();
        window.scrollBy(0, tableHost.getBoundingClientRect().top - headTop());      // nova ordem: volta ao começo da lista
      }));
      headHost.append(copy);
    }
    sizeHead();
  }
  const headTop = () => Math.max(0, Math.round(document.querySelector('.top').getBoundingClientRect().bottom));
  function sizeHead() {
    const src = tableHost && tableHost.querySelector('table'), copy = headHost && headHost.firstChild;
    if (!src || !copy) return;
    copy.style.width = src.offsetWidth + 'px';
    [...src.tHead.rows[0].cells].forEach((c, i) => { copy.tHead.rows[0].cells[i].style.width = c.getBoundingClientRect().width + 'px'; });
    syncHead();
  }
  function syncHead() {
    if (!tableHost || !tableHost.isConnected || !headHost.firstChild) return;
    const src = tableHost.querySelector('table'), top = headTop(), b = src.getBoundingClientRect(), w = tableHost.getBoundingClientRect();
    headHost.hidden = !(b.top < top && b.bottom > top + 2 * src.tHead.offsetHeight);
    if (headHost.hidden) return;
    Object.assign(headHost.style, { position: 'fixed', overflow: 'hidden', top: top + 'px', left: w.left + 'px', width: w.width + 'px' });
    headHost.scrollLeft = tableHost.scrollLeft;
  }
  window.addEventListener('scroll', syncHead, { passive: true });
  window.addEventListener('resize', sizeHead);

  // mesma escala de cor nos dois modos: verde = ajuda o time naquela categoria, vermelho = atrapalha
  function zColor(v) {
    const a = Math.min(Math.abs(v) / 2.5, 1);
    return v >= 0 ? `rgba(47,125,79,${0.12 + 0.45 * a})` : `rgba(179,54,31,${0.12 + 0.45 * a})`;
  }
  function zCell(v) {
    const s = h('span', { class: 'z' }, (v > 0 ? '+' : '') + fmt(v, 1));
    s.style.background = zColor(v);
    return s;
  }

  function renderTable() {
    if (!tableHost) return;
    const rows = board();
    const cols = columns();
    const q = norm(state.view.q);
    const counts = {};
    for (const r of rows) { const t = trend(state.byId[r.id] || {}); if (t) counts[t.nivel] = (counts[t.nivel] || 0) + 1; }
    const tsel = new Set(state.view.trend || []);
    let list = rows.filter((r) => !q || norm(r.nome).includes(q) || norm(r.time).includes(q));
    if (tsel.size) list = list.filter((r) => { const t = trend(state.byId[r.id] || {}); return t && tsel.has(t.nivel); });
    const sc = cols.find((x) => x.key === state.view.sort) || cols[0];
    if (sc.key !== 'rank') {
      const dir = state.view.dir || (sc.text ? 1 : -1);
      list = list.slice().sort((a, b) => {
        const x = sc.get(a), y = sc.get(b);
        if (sc.text) return dir * String(x).localeCompare(String(y), 'pt');
        return dir * ((Number.isFinite(x) ? x : -1e9) - (Number.isFinite(y) ? y : -1e9));
      });
    } else if (state.view.dir === -1) list = list.slice().reverse();
    countHost.textContent = `${list.length} jogadores`;

    const thead = h('tr', {}, cols.map((col) => h('th', {
      class: (col.cls || '').replace('name', '') + (col.key === sc.key ? ' sorted' : '') + (col.text ? ' l' : ''),
      scope: 'col', 'aria-sort': col.key === sc.key ? ((state.view.dir || (col.text || col.key === 'rank' ? 1 : -1)) > 0 ? 'ascending' : 'descending') : null,
      title: col.title || CAT_NAME[col.key.replace('z_', '')] || null,
      onclick: () => {
        if (state.view.sort === col.key) state.view.dir = -(state.view.dir || (col.text || col.key === 'rank' ? 1 : -1));
        else { state.view.sort = col.key; state.view.dir = null; }
        store.set(VIEW_KEY, state.view); renderTable();
      } }, col.label, col.key === sc.key ? ((state.view.dir || (col.text || col.key === 'rank' ? 1 : -1)) > 0 ? ' ↑' : ' ↓') : '')));

    const body = h('tbody');
    const sal = state.salaries;
    for (const r of list) {
      const p = state.byId[r.id] || {};
      // a linha inteira leva à página do jogador (o nome continua sendo o link, para teclado e "abrir em nova aba")
      const tr = h('tr', { class: 'rowlink', onclick: (e) => {
        if (e.target.closest('a, button, input') || window.getSelection().toString()) return;
        location.hash = '#/jogador/' + encodeURIComponent(r.id);
      } });
      for (const col of cols) {
        const v = col.get(r);
        let cell;
        if (col.key === 'nome') {
          cell = h('td', { class: col.cls }, mineIcon(r.id), h('a', { href: '#/jogador/' + encodeURIComponent(r.id) }, r.nome), injuryBadge(r.id),
            trend(p) ? trendIcon(trend(p)) : null,
            p.ajustes ? h('span', { class: 'badge', title: 'Ajuste do analista: ' + p.ajustes.map((a) => a.nota_publica).join(' / ') }, 'A') : null,
            (p.tags || []).slice(0, 2).map((t) => h('span', { class: 'tag' }, t.replace(/_/g, ' '))));
        } else if (col.z) {
          cell = h('td', {}, zCell(v));
        } else if (col.cat) {
          const z = r.contrib[col.cat];
          const s = h('span', { class: 'z', title: `${CAT_NAME[col.cat]}: ${z >= 0 ? 'ajuda' : 'atrapalha'} o time (contribuição ${z > 0 ? '+' : ''}${fmt(z, 1)})` },
            col.fmt ? col.fmt(v) : v);
          s.style.background = zColor(z);
          cell = h('td', {}, s);
        } else if (col.key === 'teto' && sal[r.id] != null) {
          const d = r.pct_teto - sal[r.id];
          cell = h('td', { title: `Salário informado: ${fmt(sal[r.id], 1)}%` }, fmt(v, 1), ' ',
            h('span', { class: d >= 0 ? 'cheap small' : 'pricey small' }, (d >= 0 ? '▲' : '▼')));
        } else {
          cell = h('td', { class: col.cls || '' }, col.fmt ? col.fmt(v) : (v == null ? '—' : v));
        }
        tr.append(cell);
      }
      body.append(tr);
    }
    const T = state.tab === 'temporada' ? PERIODS[periodKey()] : TABS[state.tab];
    const capText = state.view.mode === 'contrib'
      ? `Contribuição de cada categoria ${T.contrib} (0 = média dos jogadores de elenco; verde ajuda, vermelho atrapalha). `
      : T.medias + ' (verde ajuda o seu time, vermelho atrapalha). ';
    const table = h('table', { 'aria-describedby': 'tcap' }, h('thead', {}, thead), body);
    // a legenda fica fora da tabela para quebrar linha na largura da tela (a tabela pode rolar de lado)
    const cap = h('p', { class: 'tcap muted small', id: 'tcap' }, capText, T.out || '', h('b', {}, 'Clique em um jogador para ver a análise completa.'),
      leagueInUse() && leagueInUse().elenco.length ? [' ', h('span', { class: 'mine', 'aria-hidden': 'true' }), ` = no seu time (${leagueInUse().nome}).`] : null,
      state.injuries ? [' ', h('span', { class: 'gout', 'aria-hidden': 'true' }, '3G'), '= lesionado, deve perder cerca de 3 jogos.'] : null);
    tableHost.replaceChildren(trendFilterBar(counts), cap, list.length ? table : h('p', { class: 'empty' }, 'Nenhum jogador encontrado.'));
    buildHead();
  }

  // ---------- tendência (calculada no pipeline/trend.py; aqui só exibimos) ----------
  // nivel: −3 a 3. Força de cada item: 1 = variação significativa, 2 = muito acima do normal.
  function prevSeasonLabel(t) { const y = Number(t.slice(0, 4)) - 1; return `${y}-${String(y + 1).slice(-2)}`; }
  function seasonPair(p) {
    const hs = p.historico || [];
    const cur = hs.find((x) => x.temporada === state.data.temporada);
    const prev = hs.find((x) => x.temporada === prevSeasonLabel(state.data.temporada));
    return cur && prev ? { cur, prev } : null;
  }
  const trend = (p) => p.tendencia || null;
  const isPctCat = (k) => k === 'FG_PCT' || k === 'FT_PCT';
  function trendItemText(it) {
    const nd = ['STL', 'BLK', 'FG3M', 'TOV'].includes(it.cat) ? 2 : 1;
    const f = (v) => (isPctCat(it.cat) ? fmt(v * 100, 1) + '%' : fmt(v, nd));
    const d = it.agora - it.antes;
    const dTxt = isPctCat(it.cat) ? `${d > 0 ? '+' : ''}${fmt(d * 100, 1)} p.p.` : `${d > 0 ? '+' : ''}${fmt(d, nd)}`;
    return `${CAT_LABEL[it.cat]} ${f(it.antes)} → ${f(it.agora)} (${dTxt}${it.forca === 2 ? ', muito acima do normal' : ''})`;
  }
  const LEVEL_TEXT = { 1: 'uma melhora significativa', 2: 'várias melhoras, ou uma muito acima do normal', 3: 'melhoras fortes em várias categorias' };
  const LEVEL_TEXT_DOWN = { 1: 'uma queda significativa', 2: 'várias quedas, ou uma muito acima do normal', 3: 'quedas fortes em várias categorias' };
  function triangles(n, up) {
    const NS = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(NS, 'svg');
    const w = 7 * n + (n - 1) * 1.5;
    svg.setAttribute('viewBox', `0 0 ${w} 8`); svg.setAttribute('width', String(w * 1.6)); svg.setAttribute('height', '12.8');
    svg.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < n; i++) {
      const x = i * 8.5;
      const poly = document.createElementNS(NS, 'polygon');
      poly.setAttribute('points', up ? `${x},8 ${x + 7},8 ${x + 3.5},1` : `${x},1 ${x + 7},1 ${x + 3.5},8`);
      poly.setAttribute('fill', 'currentColor');
      svg.append(poly);
    }
    return svg;
  }
  function trendLabel(t) {
    const up = t.nivel > 0, n = Math.abs(t.nivel);
    const main = t.itens.filter((x) => (x.sentido === 'alta') === up), other = t.itens.filter((x) => (x.sentido === 'alta') !== up);
    return [`${up ? 'Em alta' : 'Em queda'} (nível ${n}: ${(up ? LEVEL_TEXT : LEVEL_TEXT_DOWN)[n]}) em relação à temporada passada:`,
      ...main.map(trendItemText), ...other.map((x) => (up ? '(em queda) ' : '(em alta) ') + trendItemText(x))].join('\n');
  }
  function trendIcon(t) {
    const label = trendLabel(t);
    return h('span', { class: 'trend ' + (t.nivel > 0 ? 'trend-up' : 'trend-down'), tabindex: '0', role: 'img', 'aria-label': label, title: label },
      triangles(Math.abs(t.nivel), t.nivel > 0));
  }
  const LEVELS = [-3, -2, -1, 1, 2, 3];
  function trendFilterBar(counts) {
    const sel = new Set(state.view.trend || []);
    const bar = h('div', { class: 'trendbar', role: 'group', 'aria-label': 'Filtrar por tendência' },
      h('span', { class: 'lbl' }, 'Tendência'));
    for (const lv of LEVELS) {
      const up = lv > 0, n = Math.abs(lv);
      bar.append(h('button', { type: 'button', class: 'tbtn ' + (up ? 'trend-up' : 'trend-down') + (sel.has(lv) ? ' on' : ''),
        'aria-pressed': String(sel.has(lv)), title: `${up ? 'Em alta' : 'Em queda'}, nível ${n}: ${(up ? LEVEL_TEXT : LEVEL_TEXT_DOWN)[n]}`,
        onclick: () => {
          if (sel.has(lv)) sel.delete(lv); else sel.add(lv);
          gcEvent('filtro-tendencia', 'Usou o filtro de tendência');
          state.view.trend = [...sel]; store.set(VIEW_KEY, state.view); renderTable();
        } }, triangles(n, up), h('span', { class: 'n' }, String(counts[lv] || 0))));
    }
    if (sel.size) bar.append(h('button', { type: 'button', class: 'btn small', onclick: () => { state.view.trend = []; store.set(VIEW_KEY, state.view); renderTable(); } }, 'Limpar'));
    return bar;
  }

  // percentil de cada categoria entre os jogadores que estariam nos elencos da liga (escala mais simples que o z-score)
  function percentiles() {
    const key = 'pct' + JSON.stringify(valueCfg());
    if (state.cache[key]) return state.cache[key];
    const rows = ranking();
    const pool = rows.filter((r) => r.pool_t1);
    const out = {};
    for (const c of state.cfg.categories) {
      const vals = pool.map((r) => r.contrib[c]).sort((a, b) => a - b);
      for (const r of rows) {
        const v = r.contrib[c];
        let lo = 0, hi = vals.length;
        while (lo < hi) { const m = (lo + hi) >> 1; if (vals[m] < v) lo = m + 1; else hi = m; }
        (out[r.id] = out[r.id] || {})[c] = vals.length ? lo / vals.length : 0.5;
      }
    }
    out._n = pool.length;
    state.cache[key] = out;
    return out;
  }
  function tier(pc) {
    if (pc >= 0.9) return ['Elite', 'var(--good)'];
    if (pc >= 0.75) return ['Muito bom', 'var(--good)'];
    if (pc >= 0.55) return ['Bom', '#7fb08f'];
    if (pc >= 0.45) return ['Na média', 'var(--muted)'];
    if (pc >= 0.25) return ['Abaixo da média', '#d89a8c'];
    return ['Fraco', 'var(--bad)'];
  }

  const WINDOWS = [['temporada', 'Temporada'], ['mes', 'Último mês'], ['semana', 'Última semana'], ['jogo', 'Último jogo']];
  function windowTable(s) {
    const cs = ['MIN', ...V.ALL_CATS];
    return h('div', { class: 'tablewrap' }, h('table', {}, h('thead', {}, h('tr', {}, ['Período', 'Jogos', ...cs.map((k) => CAT_LABEL[k] || k)].map((x, i) => h('th', { class: 'nosort' + (i ? '' : ' l') }, x)))),
      h('tbody', {}, WINDOWS.filter(([k]) => s[k]).map(([k, label]) => h('tr', {}, h('td', { class: 'l' }, label), h('td', {}, s[k].J), cs.map((c) => h('td', {}, statText(s[k], c))))))));
  }
  function statText(line, c) {
    if (!line) return '—';
    if (c === 'FG_PCT') return pct(line.FGA ? line.FGM / line.FGA : null);
    if (c === 'FT_PCT') return pct(line.FTA ? line.FTM / line.FTA : null);
    return fmt(line[c], ['STL', 'BLK', 'FG3M', 'TOV'].includes(c) ? 2 : 1);
  }

  // ---------- jogador ----------
  function renderPlayer(app, id) {
    const p = state.byId[id];
    const back = TABS[state.tab];
    if (!p && state.sById[id]) {             // estreou depois do último snapshot: ainda sem projeção
      const s = state.sById[id];
      document.title = `${s.nome} · Orange Ball`;
      app.append(h('a', { class: 'back', href: back.path }, '← Ranking'), h('div', { class: 'player-head' }, h('div', {}, h('h1', {}, mineIcon(id), s.nome),
        h('p', { class: 'muted' }, [s.time, s.idade != null ? `${s.idade} anos` : null].filter(Boolean).join(' · ')), injuryNote(id), dateNote())),
        h('p', {}, 'Este jogador estreou depois da última atualização das projeções. A análise completa entra na próxima.'),
        h('h2', {}, 'Na temporada'), windowTable(s));
      return;
    }
    if (!p) { app.append(h('p', { class: 'error' }, 'Jogador não encontrado neste snapshot. '), h('a', { href: '#/' }, 'Voltar ao ranking')); return; }
    const rows = ranking();
    const r = rows.find((x) => x.id === id);
    const c = state.cfg;
    document.title = `${p.nome} · Orange Ball`;
    app.append(h('a', { class: 'back', href: back.path }, '← Ranking'));
    app.append(h('div', { class: 'player-head' },
      h('div', {}, h('h1', {}, mineIcon(id), p.nome), h('p', { class: 'muted' }, [p.time || 'Sem time', p.idade != null ? `${p.idade} anos` : null,
        p.prospecto ? 'prospecto' : null].filter(Boolean).join(' · ')), injuryNote(id), dateNote(),
        (p.tags || []).length ? h('p', {}, p.tags.map((t) => h('span', { class: 'tag' }, t.replace(/_/g, ' ')))) : null)));

    const kpi = (k, v) => h('div', { class: 'kpi' }, h('div', { class: 'k' }, k), h('div', { class: 'v' }, v));
    const kpis = h('div', { class: 'kpis' }, kpi('Posição', `${r.rank}º`), kpi('Valor dynasty', fmt(r.valor_dynasty, 2)));
    if (c.showCap) kpis.append(kpi('% justo do cap', fmt(r.pct_teto, 1) + '%'));
    app.append(kpis, h('p', { class: 'muted small' }, 'Na sua liga: ', summaryText()));

    // ajuste do analista
    if (p.ajustes && p.ajustes.length) {
      app.append(h('h2', {}, 'Análise do Orange Ball'));
      let before = null;
      if (p.proj_modelo) before = ranking('proj_modelo').find((x) => x.id === id);
      for (const a of p.ajustes) {
        app.append(h('div', { class: 'note' }, h('p', {}, a.nota_publica),
          h('p', { class: 'meta' }, `${TIPO_LABEL[a.tipo] || a.tipo} · confiança ${CONF_LABEL[a.confianca] || a.confianca} · ` +
            `em ${dataBR(a.data)} · vale até ${dataBR(a.expira_em)}`)));
      }
      if (before) {
        app.append(h('p', { class: 'small' }, 'Sem o ajuste, o modelo o colocaria em ', h('b', {}, `${before.rank}º`),
          ` (valor ${fmt(before.valor_dynasty, 2)}${c.showCap ? `, ${fmt(before.pct_teto, 1)}% justo do cap` : ''}). Com o ajuste: `,
          h('b', {}, `${r.rank}º`), ` (valor ${fmt(r.valor_dynasty, 2)}).`));
      }
    }

    // médias reais até aqui, nas mesmas colunas da projeção logo abaixo
    if (state.season) {
      const now = (state.sById[id] || {}).temporada, sc = ['MIN', 'PTS', 'REB', 'AST', 'STL', 'BLK', 'FG3M', 'TOV', 'FG_PCT', 'FT_PCT'];
      app.append(h('h2', {}, 'Média na temporada até aqui'), now
        ? h('div', { class: 'tablewrap' }, h('table', {},
          h('thead', {}, h('tr', {}, sc.map((k) => h('th', { class: 'nosort' }, CAT_LABEL[k] || k)), h('th', { class: 'nosort' }, 'Jogos'))),
          h('tbody', {}, h('tr', {}, sc.map((k) => h('td', {}, statText(now, k))), h('td', {}, now.J)))))
        : h('p', { class: 'muted' }, 'Ainda não jogou nesta temporada.'));
    }

    // projeção
    const t1 = p.proj.t1;
    app.append(h('h2', {}, 'Projeção para o restante da temporada'));
    const pcols = ['MIN', 'PTS', 'REB', 'AST', 'STL', 'BLK', 'FG3M', 'TOV'];
    app.append(h('div', { class: 'tablewrap' }, h('table', {},
      h('thead', {}, h('tr', {}, pcols.map((k) => h('th', { class: 'nosort' }, CAT_LABEL[k] || k)), h('th', { class: 'nosort' }, 'FG%'),
        h('th', { class: 'nosort' }, 'FT%'), h('th', { class: 'nosort' }, '% dos jogos'))),
      h('tbody', {}, h('tr', {}, pcols.map((k) => h('td', {}, fmt(t1[k], ['STL', 'BLK', 'FG3M', 'TOV'].includes(k) ? 2 : 1))),
        h('td', {}, pct(t1.FGA ? t1.FGM / t1.FGA : null)), h('td', {}, pct(t1.FTA ? t1.FTM / t1.FTA : null)), h('td', {}, pct(t1.JOGOS, 0)))))));
    app.append(h('p', { class: 'hint' }, 'O valor dynasty também considera as próximas cinco temporadas e a disponibilidade dos últimos anos.'));

    // onde ajuda: percentil entre os jogadores de elenco da liga
    app.append(h('h2', {}, 'Onde ele ajuda o seu time'));
    const pcs = percentiles();
    const bars = h('div', { class: 'bars' });
    for (const k of c.categories) {
      const pc = pcs[id][k];
      const [label, color] = tier(pc);
      const fill = h('div', { class: 'fill' });
      fill.style.left = '0'; fill.style.width = Math.max(pc * 100, 2) + '%'; fill.style.background = color;
      const top = Math.max(1, Math.round((1 - pc) * 100));
      bars.append(h('div', { class: 'bar pbar', title: `${CAT_NAME[k]}: melhor que ${Math.round(pc * 100)}% dos jogadores de elenco da sua liga` },
        h('span', { title: CAT_NAME[k] }, CAT_LABEL[k]), h('div', { class: 'track' }, fill),
        h('span', { class: 'small tier' }, label, h('span', { class: 'muted' }, pc >= 0.5 ? ` · top ${top}%` : ''))));
    }
    app.append(bars, h('p', { class: 'hint' }, `Comparado aos ${pcs._n} jogadores que estariam nos elencos da sua liga, no restante da temporada. ` +
      'A barra mostra de quantos deles ele é melhor. Em turnovers, quanto menos, melhor. FG% e FT% pesam mais para quem arremessa mais.'));

    // variações em relação à temporada passada
    const sp = seasonPair(p);
    if (sp) {
      const t = trend(p);
      app.append(h('h2', {}, 'Esta temporada × a passada', t ? ' ' : '', t ? trendIcon(t) : ''));
      const vc = ['MIN', 'PTS', 'REB', 'AST', 'STL', 'BLK', 'FG3M', 'TOV', 'FG_PCT', 'FT_PCT'];
      const isPct = (k) => k === 'FG_PCT' || k === 'FT_PCT';
      const show = (k, v) => (isPct(k) ? pct(v) : fmt(v, ['STL', 'BLK', 'FG3M', 'TOV'].includes(k) ? 2 : 1));
      const rowsV = vc.map((k) => {
        const a = sp.prev[k], b = sp.cur[k];
        const d = a == null || b == null ? null : b - a;
        const better = d == null ? null : (k === 'TOV' ? d < 0 : d > 0);
        const item = t ? t.itens.find((x) => x.cat === k) : null;
        const strong = !!item;
        const dTxt = d == null ? '—' : isPct(k) ? `${d > 0 ? '+' : ''}${fmt(d * 100, 1)} p.p.` : `${d > 0 ? '+' : ''}${fmt(d, ['STL', 'BLK', 'FG3M', 'TOV'].includes(k) ? 2 : 1)}`;
        return h('tr', { class: strong ? 'strong' : '' }, h('td', { class: 'l' }, CAT_NAME[k] || 'Minutos'), h('td', {}, show(k, a)), h('td', {}, show(k, b)),
          h('td', { class: d == null || d === 0 ? '' : better ? 'cheap' : 'pricey' }, dTxt,
            item ? ' ' + (item.sentido === 'alta' ? '▲' : '▼').repeat(item.forca) : ''));
      });
      app.append(h('div', { class: 'tablewrap' }, h('table', {},
        h('thead', {}, h('tr', {}, h('th', { class: 'l nosort' }, 'Por jogo'), h('th', { class: 'nosort' }, sp.prev.temporada),
          h('th', { class: 'nosort' }, `${sp.cur.temporada} (${sp.cur.jogos} jogos)`), h('th', { class: 'nosort' }, 'Variação'))),
        h('tbody', {}, rowsV))));
      app.append(h('p', { class: 'hint' }, 'Em destaque, as variações fora do normal: ▲ ou ▼ = maior que a de 95% dos jogadores de nível parecido ' +
        'na mesma altura da temporada, nos anos anteriores; ▲▲ ou ▼▼ = maior que a de 99%. ' +
        'Uma alta pode ser papel novo (tende a continuar) ou fase boa (tende a voltar ao normal).'));
    }

    // histórico
    if (p.historico && p.historico.length) {
      app.append(h('h2', {}, 'Histórico'));
      const hc = ['MIN', 'PTS', 'REB', 'AST', 'STL', 'BLK', 'FG3M', 'TOV'];
      app.append(h('div', { class: 'tablewrap' }, h('table', {},
        h('thead', {}, h('tr', {}, h('th', { class: 'l nosort' }, 'Temporada'), h('th', { class: 'l nosort' }, 'Time'), h('th', { class: 'nosort' }, 'Jogos'),
          hc.map((k) => h('th', { class: 'nosort' }, CAT_LABEL[k] || k)), h('th', { class: 'nosort' }, 'FG%'), h('th', { class: 'nosort' }, 'FT%'))),
        h('tbody', {}, p.historico.slice().reverse().map((s) => h('tr', {}, h('td', { class: 'l' }, s.temporada), h('td', { class: 'l' }, s.times),
          h('td', {}, s.jogos), hc.map((k) => h('td', {}, fmt(s[k], ['STL', 'BLK', 'FG3M', 'TOV'].includes(k) ? 2 : 1))),
          h('td', {}, pct(s.FG_PCT)), h('td', {}, pct(s.FT_PCT))))))));
      app.append(h('p', { class: 'hint' }, `A temporada ${state.data.temporada} vai até ${dataBR(state.data.data_corte)}.`));
    }

    // salário
    if (c.showCap) {
      app.append(h('h2', {}, 'Salário na sua liga'));
      const out = h('span', { class: 'small' });
      const show = () => {
        const s = state.salaries[id];
        if (s == null) { out.textContent = ''; return; }
        const d = r.pct_teto - s;
        out.className = 'small ' + (d >= 0 ? 'cheap' : 'pricey');
        out.textContent = d >= 0 ? `Barato: vale ${fmt(d, 1)} p.p. a mais do que custa.` : `Caro: custa ${fmt(-d, 1)} p.p. a mais do que vale.`;
      };
      const input = h('input', { type: 'number', min: 0, max: 100, step: 0.1, value: state.salaries[id] ?? '', 'aria-label': 'Salário atual em % do cap',
        onchange: (e) => {
          const v = e.target.value === '' ? null : Math.min(Math.max(Number(e.target.value), 0), 100);
          if (v == null || !Number.isFinite(v)) delete state.salaries[id]; else state.salaries[id] = v;
          store.set(SAL_KEY, state.salaries); show();
        } });
      app.append(h('div', { class: 'salary' }, h('label', { class: 'small' }, 'Salário atual (% do cap de um time) ', input), out),
        h('p', { class: 'hint' }, 'Fica salvo só neste navegador.'));
      show();
    }
  }

  const dataBR = (s) => { if (!s) return '—'; const [y, m, d] = String(s).slice(0, 10).split('-'); return `${d}/${m}/${y}`; };
  function summaryText() {
    const c = state.cfg;
    return `${c.teams} times, ${c.roster} no elenco, ${c.starters} titulares, ` +
      (c.categories.length === 9 ? '9 categorias' : c.categories.map((x) => CAT_LABEL[x]).join(', ')) + `, ${STRAT_LABEL[c.strategy]}.`;
  }

  // ---------- como funciona ----------
  function renderHow(app) {
    document.title = 'Como funciona · Orange Ball';
    const d = state.data;
    const S = (t, ...kids) => [h('h2', {}, t), ...kids];
    const P = (...k) => h('p', {}, ...k);
    app.append(h('div', { class: 'prose' },
      h('h1', {}, 'Como funciona'), dateNote(),
      P(`Projeções atualizadas com dados até ${dataBR(d.data_corte)} (temporada ${d.temporada}). O modelo roda uma vez por mês, com revisão humana antes de publicar. ` +
        'As estatísticas da temporada e as lesões são atualizadas todo dia, por volta das 9h (horário de Brasília).'),
      ...S('1. Projeção estatística',
        P('Para cada jogador, o modelo projeta separadamente a produção por 36 minutos em cada categoria, os minutos por jogo e a fração de jogos que ele deve disputar. ' +
          'O ponto de partida combina a temporada atual com as três anteriores, dando mais peso ao que é mais recente, e puxa amostras pequenas para a média da liga.'),
        P('A evolução com a idade vem de curvas aprendidas com o histórico da NBA desde 1983-84, sem a tendência de cada época (como o aumento das bolas de 3), ' +
          'e os minutos levam em conta o papel atual e o quanto o time do jogador vence ou perde por muita diferença.'),
        P('O modelo foi testado projetando temporadas passadas só com o que se sabia na época, e erra de 11% a 19% menos que repetir a última temporada ou a média das três últimas.')),
      ...S('2. Análise humana',
        P('Por cima do modelo, o Orange Ball registra ajustes para o que os números ainda não mostram: trocas, mudanças de papel, lesões e prospectos. ' +
          'Cada ajuste tem data, validade e uma explicação pública, e aparece na página do jogador com o valor antes e depois.')),
      ...S('3. Valor para a sua liga',
        P('O ranking é recalculado no seu navegador com o formato da sua liga:'),
        h('ul', {},
          h('li', {}, 'Cada categoria vira um z-score: quanto o jogador está acima ou abaixo da média dos jogadores que estariam nos elencos da sua liga. ' +
            'FG% e FT% contam pelo impacto, que pesa mais para quem arremessa mais. Valores muito extremos numa categoria só contam parcialmente, para não superestimar especialistas.'),
          h('li', {}, 'No dynasty, os jogos que o jogador deve perder são preenchidos por um reserva. A disponibilidade é a média de vários anos, para uma lesão recente pesar pouco. No ranking da temporada e na projeção, ausências não descontam: vale a média por jogo.'),
          h('li', {}, 'O valor é quanto ele rende acima do último titular da liga (times × titulares). Em ligas profundas, essa linha é mais baixa e jogadores medianos valem mais.'),
          h('li', {}, 'O valor dynasty soma esta temporada e as cinco próximas, com pesos que dependem da estratégia do seu time. Os jovens (até 25 anos) recebem um desconto de incerteza que cresce a cada temporada: no histórico, o modelo exagera o futuro distante deles.')),
        h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Temporada'), Object.keys(V.STRATEGIES).map((k) => h('th', {}, STRAT_LABEL[k])))),
          h('tbody', {}, HORIZONS.map((_, i) => h('tr', {}, h('td', {}, seasonName(i)), Object.values(V.STRATEGIES).map((w) => h('td', {}, pct(w[i], 0)))))))),
      ...S('4. % justo do cap',
        P('O % justo do cap diz quanto do cap (teto salarial) de um time faz sentido gastar no jogador. O cap de todos os times somados é repartido entre os jogadores que estariam nos elencos, na proporção do valor de cada um, com um pequeno prêmio para as estrelas ' +
          '(um jogador que concentra o valor de vários num só lugar do elenco vale mais). Ninguém passa de 50% do cap de um time. ' +
          'Informe o salário de um jogador na página dele para ver se ele está barato ou caro.')),
      ...S('Tendência e pontos fortes',
        P('Os triângulos ao lado do nome mostram quem está rendendo muito acima (verdes, para cima) ou muito abaixo (vermelhos, para baixo) da temporada passada. ' +
          'A régua é a variação típica: uma mudança só conta se for maior que a de 95% dos jogadores de nível parecido, na mesma altura da temporada, nos anos anteriores ' +
          '(e "muito acima do normal" se for maior que a de 99%). Assim, +4 pontos pesa mais para quem faz 8 que para quem faz 33, e a régua é mais larga no começo da temporada, quando a amostra é pequena.'),
        P('Um triângulo: uma melhora significativa. Dois: várias, ou uma muito acima do normal. Três: melhoras fortes em várias categorias. O mesmo vale para as quedas. ' +
          'Contam as 9 categorias (turnovers ao contrário; FG% e FT% só para quem arremessa um volume razoável), com ao menos 200 minutos nesta temporada e 500 na anterior. ' +
          'Clique nos triângulos acima da tabela para ver só os jogadores de cada nível; passe o mouse (ou toque) nos triângulos de um jogador para ver as categorias.'),
        P('Na página do jogador, "Onde ele ajuda o seu time" compara cada categoria com os jogadores que estariam nos elencos da sua liga: ' +
          '"top 10%" quer dizer que ele é melhor que 90% deles naquela categoria.')),
      ...S('As três listas',
        P('Ranking da temporada: o que cada jogador já fez, com as médias reais, na temporada inteira, no último mês, na última semana ou no último jogo. Projeção: o que esperar até o fim desta temporada. ' +
          'Dynasty: esta temporada e as cinco próximas. As três usam a mesma conta de valor e a mesma configuração de liga.')),
      ...S('Força do time e confrontos',
        P('Com login, você monta o seu time e o time titular recebe uma nota de 0 a 100: a chance de vencer uma melhor de 5 rodadas contra o time titular médio da sua liga, com empate valendo meio. ' +
          '50 é um time médio. Vence a rodada quem leva mais categorias.'),
        P('Cada jogador entra com a média real do período que você escolher (temporada, último mês, última semana ou último jogo) e disputa um jogo. O time médio usa o mesmo período. Titular que não jogou no período conta como zero em tudo e aparece em vermelho. A sorte de cada noite vem de três temporadas de jogos reais: ' +
          'tocos e roubos variam muito, pontos e rebotes de um time variam menos. Testamos em 3.000 confrontos montados com jogos passados, e quando a conta dizia 65% o time vencia perto de 65% das vezes. O teste usou médias de 20 jogos ou mais: períodos curtos são menos confiáveis. ' +
          'Lesões de última hora não entram na conta.')),
      ...S('Lesões',
        P('Os rankings, a página do jogador, Meu time e o Confronto mostram quem está fora ou é dúvida, com a data de retorno estimada pela ESPN, atualizada uma vez por dia. Quando o noticiário traz uma previsão melhor, ela vale no lugar, com o link na página do jogador. ' +
          '"16G" quer dizer que ele deve perder cerca de 16 jogos do time a partir de hoje; "16G+", que não há prazo definido e serão pelo menos 16. É só uma informação: não muda a nota, as projeções nem os rankings.')),
      ...S('O que fica salvo',
        P('Sem login, a configuração do ranking e os salários que você informar ficam só neste navegador.'),
        P('Com login (opcional, pela sua conta Google), guardamos no nosso banco de dados o seu nome, e-mail e o endereço da sua foto, recebidos do Google, e as ligas e times que você criar. ' +
          'Só você vê os seus dados: outros visitantes não têm acesso, e o administrador do site só os usa para manter o serviço. Não enviamos e-mails automáticos nem repassamos dados. ' +
          'Você pode apagar a conta e tudo o que salvou na página "Minha conta".'),
        P('Contamos as visitas de forma anônima e sem cookies, com o GoatCounter: quais páginas são abertas, de onde veio o acesso ' +
          'e o tipo de aparelho. Nada que identifique você.'))));
  }

  // ---------- início ----------
  async function start() {
    state.cfg = cleanCfg(store.get(CFG_KEY, {}));
    const v = store.get(VIEW_KEY, {});
    state.view = { mode: v.mode === 'contrib' ? 'contrib' : 'medias', sort: typeof v.sort === 'string' ? v.sort : 'rank',
      dir: v.dir === 1 || v.dir === -1 ? v.dir : null, q: '', period: PERIODS[v.period] ? v.period : 'temporada' };
    const sal = store.get(SAL_KEY, {});
    state.salaries = {};
    for (const [k, x] of Object.entries(sal && typeof sal === 'object' ? sal : {})) if (Number.isFinite(Number(x))) state.salaries[k] = Number(x);
    try {
      const res = await fetch('data/current.json', { cache: 'no-cache' });
      if (!res.ok) throw new Error(res.status);
      state.data = await res.json();
    } catch (e) {
      document.getElementById('app').replaceChildren(h('p', { class: 'error' }, 'Não foi possível carregar as projeções. Tente recarregar a página.'));
      return;
    }
    for (const p of state.data.jogadores) state.byId[p.id] = p;
    try {                                    // sem este arquivo, só a lista da temporada fica fora do ar
      const res = await fetch('data/temporada.json', { cache: 'no-cache' });
      if (!res.ok) throw new Error(res.status);
      state.season = await res.json();
      for (const p of state.season.jogadores) state.sById[p.id] = p;
    } catch (e) { state.season = null; }
    try {                                    // sem este arquivo, o site só deixa de mostrar as lesões
      const res = await fetch('data/lesoes.json', { cache: 'no-cache' });
      const x = res.ok ? await res.json() : null;
      state.injuries = x && x.jogadores && x.agenda ? x : null;
    } catch (e) { state.injuries = null; }
    window.OBLeague.init({ h, fmt, pct, V, state, gc, gcEvent, norm, dataBR, statText, zColor, int, WINDOWS, CAT_LABEL, CAT_NAME, route, leagueChanged, dateNote, injuryTag });
    await window.OBAccount.init();
    window.OBLeague.renderAccountLink();
    if (window.OBAccount.user) {             // espera as ligas por até 3 s; se demorar, abre com a configuração local e troca depois
      let shown = false;
      const got = window.OBLeague.load().then(() => {
        if (shown && state.leagueId) return;
        useDefaultLeague();
        if (shown && !/^#\/?(liga|conta|como|jogador)/.test(location.hash)) route();
      }).catch(() => { /* sem conexão: segue com a configuração deste navegador */ });
      await Promise.race([got, new Promise((r) => setTimeout(r, 3000))]);
      shown = true;
    }
    window.addEventListener('hashchange', route);
    route();
  }
  start();
})();
