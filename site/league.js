/* Área com login: minhas ligas, meu time e confronto. Define OBLeague.
 * Os dados do usuário vêm de OBAccount; o cálculo de força, de OBMatchup. Nunca injetamos HTML. */
(function () {
  'use strict';
  const A = window.OBAccount, M = window.OBMatchup;
  let K = null, h = null, leagues = null, owner = null;
  const refs = {}, drafts = {}, colors = {}, picked = {}, MAX_WATCH = 30, MAX_OPP = 40;
  const init = (kit) => { K = kit; h = kit.h; };

  // ---------- dados ----------
  const dateNote = () => (K.dateNote ? K.dateNote() : '');   // tolera um app.js antigo no cache do navegador
  function clean(l) {               // o que vem do banco é validado: valor estranho nunca quebra a tela
    const c = l.config && typeof l.config === 'object' ? l.config : {}, D = K.V.DEFAULTS;
    const cats = Array.isArray(c.categories) ? K.V.ALL_CATS.filter((x) => c.categories.includes(x)) : [];
    const roster = K.int(c.roster, 1, 30, D.roster);
    const config = { categories: cats.length ? cats : D.categories.slice(), teams: K.int(c.teams, 2, 40, D.teams), roster,
      starters: Math.min(K.int(c.starters, 1, 20, D.starters), roster) };
    const ids = (x, n) => [...new Set((Array.isArray(x) ? x : []).filter((i) => typeof i === 'string' && /^\d{1,12}$/.test(i)))].slice(0, n);
    const elenco = ids(l.elenco, 30);
    // adversários salvos desta liga; null = o banco ainda não tem a coluna, e a tela não oferece salvar
    const adversarios = Array.isArray(l.adversarios) ? l.adversarios.filter((x) => x && typeof x.id === 'string' && x.nome)
      .map((x) => ({ id: x.id, nome: String(x.nome).slice(0, 40), jogadores: ids(x.jogadores, 20) })).slice(0, MAX_OPP) : null;
    const monitorados = ids(l.monitorados, MAX_WATCH).filter((i) => !elenco.includes(i));
    return { id: l.id, nome: String(l.nome || 'Minha liga'), config, elenco,
      titulares: ids(l.titulares, config.starters).filter((i) => elenco.includes(i) || monitorados.includes(i)), adversario: ids(l.adversario, config.starters), adversarios,
      monitorados, padrao_em: Date.parse(l.padrao_em) || 0 };
  }
  async function load() {
    if (leagues && owner === A.user.id) return;
    const list = (await A.leagues.list()).map(clean);
    leagues = list; owner = A.user.id;
  }
  // liga padrão dos rankings: a marcada por último; sem nenhuma marcada, a primeira criada
  const defaultLeague = () => (leagues || []).reduce((best, l) => (!best || l.padrao_em > best.padrao_em ? l : best), null);
  async function setDefault(l) {
    const now = new Date();
    await A.leagues.update(l.id, { padrao_em: now.toISOString() });
    l.padrao_em = now.getTime();
  }
  const saved = () => (A.user && leagues && owner === A.user.id ? leagues : []);
  const info = (id) => K.state.sById[id] || K.state.byId[id] || { nome: 'Jogador fora da base', time: '' };
  // período das estatísticas, comum às abas Meu time e Confronto: vale para tabelas, nota, gráficos e chances
  let period = 'temporada';
  const PERIOD_TEXT = { temporada: 'da temporada', mes: 'do último mês', semana: 'da última semana', jogo: 'do último jogo' };
  const played = (id) => !K.state.season || !!(K.state.sById[id] || {})[period];
  const SUMS = ['MIN', 'PTS', 'REB', 'AST', 'STL', 'BLK', 'FG3M', 'TOV', 'FGM', 'FGA', 'FTM', 'FTA'];
  const ZERO = Object.fromEntries(SUMS.map((k) => [k, 0]));
  // média do período; sem ela, a da temporada ou a projeção. Só a régua (titular médio) usa esse preenchimento
  function filled(id) {
    const s = K.state.sById[id] || {}, p = K.state.byId[id];
    return s[period] || s.temporada || (p ? p.proj.t1 : null);
  }
  // linha de cada titular nas contas: quem não jogou no período conta como zero em tudo (null = jogador sem dado nenhum)
  const line = (id) => (played(id) || !filled(id) ? filled(id) : ZERO);
  function periodSeg(onchange) {
    const seg = h('div', { class: 'seg', role: 'group', 'aria-label': 'Período das estatísticas' });
    const paint = () => seg.replaceChildren(...K.WINDOWS.map(([k, label]) => h('button', { type: 'button', class: period === k ? 'on' : '', 'aria-pressed': String(period === k),
      onclick: () => { period = k; paint(); onchange(); } }, label)));
    paint();
    return seg;
  }
  const seasonOf = (id) => K.state.sById[id] || {};
  // cor das tabelas: contribuição do jogador comparada com os de elenco da liga no mesmo período
  function contrib(cfg) {
    const key = period + JSON.stringify(cfg);
    if (!colors[key]) {
      const rows = ((K.state.season || {}).jogadores || []).filter((p) => p[period]).map((p) => Object.assign({ id: p.id }, p[period], { JOGOS_DYN: 1 }));
      colors[key] = Object.fromEntries((rows.length ? K.V.rankSeason(rows, cfg) : []).map((r) => [r.id, r.contrib]));
    }
    return colors[key];
  }
  // soma do time no período (dividida por "by"); quem não jogou soma zero
  const sumOf = (ids, by) => Object.fromEntries(SUMS.map((k) => [k, ids.reduce((t, id) => t + (seasonOf(id)[period] || ZERO)[k], 0) / by]));
  // aviso de quem não jogou no período e entrou na conta com zero
  function fillNote(ids) {
    const out = [...new Set(ids)].filter((i) => !played(i));
    return out.length ? h('p', { class: 'small pricey' }, `${out.map((i) => info(i).nome).join(', ')}: sem jogos no período, ${out.length > 1 ? 'contam' : 'conta'} como zero.`) : null;
  }
  // as contas supõem que o jogador joga: quem perdeu os últimos 3 jogos do time (ou mais) ganha um aviso
  function absent(id) {
    const p = K.state.sById[id], hurt = K.injuryTag && K.injuryTag(id);      // com lesão conhecida, ela explica a ausência
    if (hurt) return hurt;
    if (!K.state.season) return null;
    const t = !p ? 'não jogou nesta temporada' : p.fora >= 3 ? `não joga desde ${K.dataBR(p.ultimo.data).slice(0, 5)}` : null;
    return t && h('span', { class: 'absent' }, t);
  }
  const lines = (ids) => ids.map(line).filter(Boolean);
  // titular médio da liga: média, no período, dos melhores jogadores (times × titulares) nas categorias dela.
  // Quem são eles vem sempre da projeção: escolher os melhores de uma semana ou de um jogo só inflaria a régua
  function reference(cfg) {
    const key = period + JSON.stringify(cfg);
    if (!refs[key]) {
      const rows = K.V.rankSeason(K.state.data.jogadores.map((p) => Object.assign({ id: p.id }, p.proj.t1, { JOGOS_DYN: 1 })), cfg)
        .sort((a, b) => b.raw - a.raw).slice(0, cfg.teams * cfg.starters);
      const avg = {};
      for (const s of ['PTS', 'REB', 'AST', 'STL', 'BLK', 'FG3M', 'TOV', 'FGM', 'FGA', 'FTM', 'FTA'])
        avg[s] = rows.reduce((t, r) => t + (filled(r.id)[s] || 0), 0) / rows.length;
      refs[key] = new Array(cfg.starters).fill(avg);
    }
    return refs[key];
  }

  // ---------- peças de interface ----------
  const btn = (label, onclick, cls) => h('button', { type: 'button', class: 'btn ' + (cls || ''), onclick }, label);
  const playerLink = (id) => h('a', { href: '#/jogador/' + encodeURIComponent(id) }, info(id).nome);
  const catsText = (c) => (c.categories.length === 9 ? '9 categorias' : c.categories.map((x) => K.CAT_LABEL[x]).join(', '));
  const message = () => h('p', { class: 'msg small', role: 'status' });
  function say(el, text, bad) { el.textContent = text; el.classList.toggle('error', !!bad); }
  // grava e só então muda o que está na tela; em caso de falha, avisa e mantém como estava
  async function save(l, patch, msg, ok) {
    say(msg, 'Salvando…');
    try { await A.leagues.update(l.id, patch); Object.assign(l, patch); say(msg, ok || 'Salvo.'); return true; }
    catch (e) { say(msg, e.message, true); return false; }
  }
  // busca de jogador: digita, escolhe na lista (mouse, toque ou Enter no primeiro)
  function picker(label, exclude, onpick) {
    const all = [...new Map([...K.state.data.jogadores, ...((K.state.season || {}).jogadores || [])].map((p) => [p.id, p])).values()];
    const list = h('div', { class: 'picks' });
    const find = () => {
      const q = K.norm(input.value.trim());
      const ex = new Set(exclude());
      return q.length < 2 ? [] : all.filter((p) => !ex.has(p.id) && K.norm(p.nome + ' ' + p.time).includes(q)).slice(0, 8);
    };
    const pick = (id) => { input.value = ''; list.replaceChildren(); onpick(id); };
    const input = h('input', { type: 'search', placeholder: label, 'aria-label': label, autocomplete: 'off',
      oninput: () => { const f = find(); list.replaceChildren(...f.map((p) => btn(`${p.nome} · ${p.time || 'sem time'}`, () => pick(p.id), 'pick')),
        ...(!f.length && input.value.trim().length > 1 ? [h('p', { class: 'muted small' }, 'Nenhum jogador encontrado.')] : [])); },
      onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); const f = find(); if (f.length) pick(f[0].id); } } });
    return h('div', { class: 'picker' }, input, list);
  }

  // ---------- convite e conta ----------
  const FEATURES = ['Cadastre o seu time, monitore alvos de troca e veja as médias da temporada, do último mês, da última semana e do último jogo.',
    'Arraste jogadores para o time titular, inclusive alvos de troca, e veja a nota de força de 0 a 100, com os pontos fortes e fracos.',
    'Simule um confronto e veja a chance de vencer em cada categoria.'];
  const loginBtn = () => (A.mode === 'off' ? h('span', { class: 'soon' }, 'Login em breve')
    : btn(A.mode === 'teste' ? 'Entrar (modo de teste)' : 'Entrar com Google', () => { K.gcEvent('entrar', 'Clicou em entrar'); A.login(); }, 'primary'));
  function invite() {               // uma linha nas listas públicas, só para quem não entrou
    if (A.user) return null;
    return h('p', { class: 'invite small' }, h('span', {}, h('b', {}, 'Tem um time? '), A.mode === 'off'
      ? 'Em breve: crie a sua liga, meça a força dos seus titulares e simule confrontos. '
      : 'Entre para criar a sua liga, medir a força dos seus titulares e simular confrontos. '), h('a', { href: '#/liga' }, 'Saiba mais'));
  }
  function renderAccountLink() {
    const el = document.getElementById('account');
    el.replaceChildren(A.user ? h('a', { href: '#/conta', class: 'btn small' }, 'Minha conta')
      : A.mode === 'off' ? '' : btn('Entrar', () => A.login(), 'primary small'));
  }
  function renderTeaser(app) {
    app.append(h('div', { class: 'prose' }, h('h1', {}, 'Crie a sua liga'), dateNote(), A.error ? h('p', { class: 'error' }, A.error) : null,
      h('p', {}, 'Com o seu time cadastrado, o Orange Ball mostra o quanto ele é forte na sua liga:'),
      h('ul', {}, FEATURES.map((f) => h('li', {}, f))),
      h('p', {}, loginBtn()),
      h('p', { class: 'hint' }, 'O login serve só para guardar o seu time e abrir em qualquer aparelho. Não enviamos e-mails automáticos. ',
        h('a', { href: 'privacidade.html' }, 'Política de privacidade'))));
  }
  function renderAccount(app) {
    document.title = 'Minha conta · Orange Ball';
    const msg = message();
    app.append(h('div', { class: 'prose' }, h('h1', {}, 'Minha conta'), dateNote(),
      h('p', {}, [A.user.nome, A.user.email].filter(Boolean).join(' · ')),
      h('p', {}, btn('Sair', async () => { await A.logout(); location.hash = '#/'; location.reload(); })),
      h('h2', {}, 'Apagar a conta'),
      h('p', {}, 'Apaga o seu acesso e todas as ligas e times salvos. Não dá para desfazer.'),
      btn('Apagar minha conta', async () => {
        if (!window.confirm('Apagar a sua conta e todas as suas ligas? Não dá para desfazer.')) return;
        try { await A.removeAccount(); location.hash = '#/'; location.reload(); } catch (e) { say(msg, e.message, true); }
      }, 'danger'), msg));
  }

  // ---------- criar ou editar liga ----------
  function form(l, done, cancel) {
    const c = l ? l.config : { categories: K.V.ALL_CATS.slice(), teams: 24, roster: 15, starters: 6 };
    const sel = new Set(c.categories), msg = message();
    const name = h('input', { type: 'text', maxlength: 60, required: true, value: l ? l.nome : '', placeholder: 'Ex.: Liga dos amigos' });
    const num = (v, lo, hi) => h('input', { type: 'number', min: lo, max: hi, value: v, required: true, inputmode: 'numeric' });
    const roster = num(c.roster, 1, 30), starters = num(c.starters, 1, 20), teams = num(c.teams, 2, 40);
    const chips = K.V.ALL_CATS.map((k) => {
      const chip = h('label', { class: 'chip' + (sel.has(k) ? ' on' : ''), title: K.CAT_NAME[k] }, h('input', { type: 'checkbox', checked: sel.has(k),
        onchange: (e) => { if (e.target.checked) sel.add(k); else sel.delete(k); chip.classList.toggle('on', e.target.checked); } }), K.CAT_LABEL[k]);
      return chip;
    });
    const submit = async (e) => {
      e.preventDefault();
      if (!name.value.trim()) return say(msg, 'Dê um nome para a liga.', true);
      if (!sel.size) return say(msg, 'Escolha ao menos uma estatística.', true);
      if (Number(starters.value) > Number(roster.value)) return say(msg, 'Os titulares não podem ser mais que o elenco.', true);
      if (l && l.elenco.length > Number(roster.value)) return say(msg, `O seu time já tem ${l.elenco.length} jogadores. Remova alguns antes de diminuir o elenco.`, true);
      const x = clean({ nome: name.value.trim(), config: { categories: [...sel], teams: teams.value, roster: roster.value, starters: starters.value } });
      const body = { nome: x.nome, config: x.config };
      const n = x.config.starters;
      if (l) Object.assign(body, { titulares: l.titulares.slice(0, n), adversario: l.adversario.slice(0, n) });
      e.submitter && (e.submitter.disabled = true);
      say(msg, 'Salvando…');
      try {
        if (l) { await A.leagues.update(l.id, body); Object.assign(l, body); delete drafts[l.id]; K.leagueChanged(l.id); done(l); }
        else { const nl = clean(await A.leagues.create(body)); leagues.push(nl); K.leagueChanged(nl.id, leagues.length === 1); K.gcEvent('criou-liga', 'Criou uma liga'); done(nl); }
      } catch (err) { say(msg, err.message, true); e.submitter && (e.submitter.disabled = false); }
    };
    return h('form', { class: 'panel leagueform', onsubmit: submit },
      h('label', { class: 'field' }, h('span', { class: 'lbl' }, 'Nome da liga'), name),
      h('div', { class: 'field' }, h('span', { class: 'lbl' }, 'Estatísticas que contam'), h('div', { class: 'cats' }, chips)),
      h('div', { class: 'field' }, h('span', { class: 'lbl' }, 'Formato'), h('div', { class: 'row3' },
        h('label', {}, 'Jogadores por elenco', roster), h('label', {}, 'Titulares', starters), h('label', {}, 'Times na liga', teams)),
        h('p', { class: 'hint' }, 'O número de times define o nível de um time médio, que é a régua da nota.')),
      h('div', { class: 'formactions' }, h('button', { type: 'submit', class: 'btn primary' }, l ? 'Salvar' : 'Criar liga'), cancel ? btn('Cancelar', cancel) : null), msg);
  }

  function renderList(app) {
    document.title = 'Minhas ligas · Orange Ball';
    const host = h('div', {}), msg = message();
    const open = (l) => { location.hash = `#/liga/${l.id}/time`; };
    const create = () => host.replaceChildren(h('h2', {}, 'Nova liga'), form(null, open, leagues.length ? show : null));
    const show = () => host.replaceChildren(h('div', { class: 'cards' }, leagues.map((l) => h('div', { class: 'card' }, h('a', { href: `#/liga/${l.id}/time` }, h('b', {}, l.nome)),
      h('span', { class: 'muted small' }, `${l.elenco.length} de ${l.config.roster} jogadores · ${l.config.starters} titulares · ${catsText(l.config)}`),
      l === defaultLeague() ? h('span', { class: 'small isdefault' }, '★ Padrão dos rankings')
        : h('span', {}, btn('Usar como padrão dos rankings', async () => { try { await setDefault(l); K.leagueChanged(l.id, true); say(msg, `${l.nome} agora é a liga padrão dos rankings.`); show(); } catch (e) { say(msg, e.message, true); } }, 'small'))))),
      h('p', {}, btn('Nova liga', create, 'primary')));
    app.append(h('h1', {}, 'Minhas ligas'), dateNote(), msg, host);
    if (leagues.length) show(); else create();
  }

  // ---------- escalação em teste ----------
  // Titulares em teste (rascunho): pode incluir monitorados. Só vira o time salvo no botão "Salvar".
  function draftOf(l) {
    const ok = new Set([...l.elenco, ...l.monitorados]);
    drafts[l.id] = (drafts[l.id] || l.titulares).filter((i) => ok.has(i)).slice(0, l.config.starters);
    return drafts[l.id];
  }
  function zonesOf(l) {
    const d = draftOf(l);
    return { titulares: d, time: l.elenco.filter((i) => !d.includes(i)), monitorados: l.monitorados.filter((i) => !d.includes(i)) };
  }
  // titular que ainda não é do time, só monitorado
  const guestTag = (l, id) => (l.elenco.includes(id) ? null : h('span', { class: 'tag' }, 'monitorado'));
  // grava elenco e monitorados mantendo tudo coerente: ninguém nas duas listas, e titular salvo é sempre do time ou monitorado
  function saveTeam(l, elenco, monitorados, msg, ok) {
    return save(l, { elenco, monitorados: monitorados.filter((i) => !elenco.includes(i)), titulares: l.titulares.filter((i) => elenco.includes(i) || monitorados.includes(i)) }, msg, ok);
  }
  // leva o jogador para uma área. over = jogador em cima do qual ele foi solto
  async function move(l, id, zone, over, msg, draw) {
    const d = draftOf(l), n = l.config.starters, mine = l.elenco.includes(id), name = info(id).nome;
    if (zone === 'titulares') {
      if (d.includes(id)) return;
      if (!line(id)) { say(msg, `${name} não tem dados nesta temporada.`, true); return; }
      if (d.length < n) drafts[l.id] = [...d, id];
      else if (over && d.includes(over)) drafts[l.id] = d.map((i) => (i === over ? id : i));
      else { say(msg, 'Os titulares estão completos. Desmarque um deles antes ou arraste e solte em cima do jogador que sai.', true); return; }
      say(msg, '');
    } else if (zone === 'time' && !mine) {
      if (l.elenco.length >= l.config.roster) { say(msg, `Elenco completo. Remova alguém antes de trazer ${name}.`, true); return; }
      if (!await saveTeam(l, [...l.elenco, id], l.monitorados, msg, `${name} agora é do seu time.`)) return;
    } else if (zone === 'monitorados' && mine) {
      say(msg, `${name} é do seu time. Para tirá-lo, use "Remover".`, true); return;
    } else { if (!d.includes(id)) return; drafts[l.id] = d.filter((i) => i !== id); say(msg, ''); }
    draw();
  }

  /* Arrastar e soltar com eventos de ponteiro: funciona no mouse (a linha toda) e no toque (pela alça ⠿, para não
   * atrapalhar a rolagem). Linhas têm data-id e áreas têm data-zone. A caixa ao lado do nome faz o mesmo sem arrastar. */
  function dragging(host, onDrop) {
    let d = null;
    host.addEventListener('dragstart', (e) => e.preventDefault());
    const target = (e) => {
      const el = document.elementFromPoint(e.clientX, e.clientY);
      const zone = el && el.closest('[data-zone]'), row = el && el.closest('[data-id]');
      return { zone: zone && host.contains(zone) ? zone : null, row: row && host.contains(row) ? row : null };
    };
    const unmark = () => host.querySelectorAll('.over, .overrow').forEach((x) => x.classList.remove('over', 'overrow'));
    function tick() {                // perto da borda da tela, a página rola sozinha
      if (!d || !d.ghost) return;
      const y = d.y, s = y < 110 ? -12 : y > window.innerHeight - 80 ? 12 : 0;
      if (s) window.scrollBy(0, s);
      requestAnimationFrame(tick);
    }
    function onMove(e) {
      if (e.pointerId !== d.pid) return;
      d.y = e.clientY;
      if (!d.ghost) {
        if (Math.hypot(e.clientX - d.x0, e.clientY - d.y0) < 6) return;
        d.ghost = h('div', { class: 'ghost' }, info(d.id).nome);
        document.body.append(d.ghost); document.body.classList.add('dragging'); d.el.classList.add('lifted');
        requestAnimationFrame(tick);
      }
      e.preventDefault();
      d.ghost.style.left = e.clientX + 12 + 'px'; d.ghost.style.top = e.clientY + 10 + 'px';
      unmark();
      const t = target(e);
      if (t.zone) { t.zone.classList.add('over'); if (t.zone.dataset.zone === 'titulares' && t.row && t.row !== d.el) t.row.classList.add('overrow'); }
    }
    function end(e, drop) {
      if (!d || (e.pointerId != null && e.pointerId !== d.pid)) return;
      for (const [k, f] of handlers) window.removeEventListener(k, f);
      const was = d; d = null; unmark();
      if (!was.ghost) return;
      was.ghost.remove(); was.el.classList.remove('lifted'); document.body.classList.remove('dragging');
      const block = (c) => { c.preventDefault(); c.stopPropagation(); };     // soltar em cima do nome não abre a página do jogador
      window.addEventListener('click', block, true); setTimeout(() => window.removeEventListener('click', block, true), 0);
      if (drop) { const t = target(e); if (t.zone) onDrop(was.id, t.zone.dataset.zone, t.row ? t.row.dataset.id : null); }
    }
    const handlers = [['pointermove', onMove], ['pointerup', (e) => end(e, true)], ['pointercancel', (e) => end(e, false)],
      ['keydown', (e) => { if (e.key === 'Escape') end(e, false); }]];
    host.addEventListener('pointerdown', (e) => {
      const el = e.target.closest('[data-id]');
      if (d || e.button || !el || e.target.closest('button, input') || (e.pointerType !== 'mouse' && !e.target.closest('.grip'))) return;
      d = { id: el.dataset.id, el, x0: e.clientX, y0: e.clientY, y: e.clientY, pid: e.pointerId };
      for (const [k, f] of handlers) window.addEventListener(k, f);
    });
  }
  const grip = () => h('span', { class: 'grip', title: 'Arraste para mudar de área', 'aria-hidden': 'true' }, '⠿');

  // ---------- força do time (topo de Meu time) ----------
  const LEVELS = [[90, 'Dominante'], [75, 'Muito forte'], [60, 'Acima da média'], [40, 'Na média'], [25, 'Abaixo da média'], [10, 'Fraco'], [-1, 'Muito fraco']];
  const level = (s) => LEVELS.find(([lo]) => s >= lo)[1];
  const WEAK = .43, STRONG = .57;
  const strength = (p) => (p >= .68 ? ['Muito forte', 'good'] : p >= STRONG ? ['Forte', 'good'] : p > WEAK ? ['Na média', 'avg'] : p > .32 ? ['Fraco', 'bad'] : ['Muito fraco', 'bad']);
  const teamText = (c, v) => (c === 'FG_PCT' || c === 'FT_PCT' ? K.pct(v) : K.fmt(v, 1));
  const half = (r) => r.win + r.tie / 2;
  const at = (el, x) => { el.style.left = x * 100 + '%'; return el; };
  function strengthPanel(l, msg, draw) {
    const n = l.config.starters, cats = l.config.categories, d = draftOf(l);
    const scoreOf = (ids) => (lines(ids).length === n && ids.length === n ? M.score(lines(ids), reference(l.config), cats) : null);
    const s = scoreOf(d), saved = scoreOf(l.titulares), guests = d.filter((i) => !l.elenco.includes(i));
    const changed = d.length !== l.titulares.length || d.some((i) => !l.titulares.includes(i));
    const box = h('div', { class: 'panel result' }), left = h('div', {});
    box.append(left);
    if (!s) left.append(h('p', {}, h('b', {}, `${d.length} de ${n} titulares`)), h('p', { class: 'muted' }, `Marque mais ${n - d.length} como titular para ver a força do time.`));
    else {
      const v = Math.round(s.score);
      left.append(h('div', { class: 'score' }, h('span', { class: 'num' }, String(v)), h('span', {}, h('b', {}, level(v)), h('span', { class: 'muted small' }, 'de 100 · 50 = titular médio da sua liga'))),
        h('p', { class: 'muted small' }, `Chance de vencer uma melhor de 5 contra o time médio, com os números ${PERIOD_TEXT[period]}. Em uma rodada: vence ${K.pct(s.result.win, 0)}, empata ${K.pct(s.result.tie, 0)}.`));
      if (changed && saved) { const x = v - Math.round(saved.score); left.append(h('p', { class: 'small ' + (x >= 0 ? 'cheap' : 'pricey') }, `${x > 0 ? '+' : ''}${x} em relação ao time titular salvo (${Math.round(saved.score)}).`)); }
      const order = cats.map((c) => [c, s.result.cats[c]]).sort((a, b) => half(b[1]) - half(a[1]));
      const names = (f) => order.filter(([, r]) => f(half(r))).map(([c]) => K.CAT_NAME[c].toLowerCase());
      left.append(h('p', { class: 'small' }, h('b', {}, 'Forte em: '), names((p) => p >= STRONG).join(', ') || 'nenhuma categoria acima da média', '. ',
        h('b', {}, 'Fraco em: '), names((p) => p <= WEAK).reverse().join(', ') || 'nenhuma categoria', '.'));
      box.append(h('div', { class: 'bars' }, order.map(([c, r]) => {
        const p = half(r), [t, cl] = strength(p), fill = h('div', { class: 'fill ' + cl });
        fill.style.width = Math.max(p * 100, 2) + '%';
        return h('div', { class: 'bar pbar', title: `${K.CAT_NAME[c]}. Seu time: ${teamText(c, r.a)}. Titular médio: ${teamText(c, r.b)}. Chance de vencer: ${K.pct(p, 0)}.` },
          h('span', {}, K.CAT_LABEL[c]), h('div', { class: 'track' }, fill, at(h('div', { class: 'mark' }), WEAK), at(h('div', { class: 'mark' }), STRONG)),
          h('span', { class: 'small tier ' + cl }, t));
      }), h('div', { class: 'bar pbar scale', 'aria-hidden': 'true' }, h('span', {}), h('div', { class: 'zones' }, at(h('span', {}, 'fraco'), WEAK / 2), at(h('span', {}, 'média'), .5), at(h('span', {}, 'forte'), (1 + STRONG) / 2)), h('span', {}))));
    }
    if (s) left.append(fillNote(d) || '');
    if (guests.length) left.append(h('p', { class: 'small sim' }, h('b', {}, 'Monitorados entre os titulares: '), `${guests.map((i) => info(i).nome).join(', ')}.`));
    const saveBtn = btn('Salvar como time titular', async () => { const ids = d.slice(); if (await save(l, { titulares: ids }, msg, 'Time titular salvo.')) draw(); }, 'primary');
    saveBtn.disabled = !changed || d.length !== n;
    if (changed) left.append(h('div', { class: 'formactions' }, saveBtn, l.titulares.length ? btn('Voltar ao salvo', () => { delete drafts[l.id]; say(msg, ''); draw(); }) : null));
    return box;
  }

  // ---------- 1. meu time ----------
  function renderRoster(app, l) {
    const cats = l.config.categories, msg = message(), host = h('div', {});
    let swapping = null, sumBy = 'total';
    const cut = K.state.season ? K.dataBR(K.state.season.data_corte) : '—';
    const seg = periodSeg(() => draw());
    const put = async (elenco, watch, ok) => { if (await saveTeam(l, elenco, watch, msg, ok)) { swapping = null; draw(); } };
    function actions(id) {
      const mine = l.elenco.includes(id);
      return h('td', { class: 'acts' }, mine
        ? [btn('Trocar', () => { swapping = id; draw(); host.querySelector('.swap input').focus(); }, 'small'),
          btn('Remover', () => put(l.elenco.filter((i) => i !== id), l.monitorados, `${info(id).nome} saiu do time.`), 'small')]
        : [btn('Levar para o time', () => move(l, id, 'time', null, msg, draw), 'small'),
          btn('Remover', () => put(l.elenco, l.monitorados.filter((i) => i !== id), `${info(id).nome} saiu dos monitorados.`), 'small')]);
    }
    // caixa ao lado do nome: marcada = titular. Faz o mesmo que arrastar entre as áreas
    function starterBox(id, zone) {
      const on = zone === 'titulares', label = `${on ? 'Tirar dos titulares' : 'Colocar nos titulares'}: ${info(id).nome}`;
      return h('input', { type: 'checkbox', class: 'starter', checked: on, title: on ? 'Tirar dos titulares' : 'Colocar nos titulares', 'aria-label': label,
        onchange: async (e) => {
          await move(l, id, on ? (l.elenco.includes(id) ? 'time' : 'monitorados') : 'titulares', null, msg, draw);
          if (e.target.isConnected) e.target.checked = on;            // recusado (titulares completos): volta como estava
          else { const x = host.querySelector(`[data-id="${CSS.escape(id)}"] .starter`); if (x) x.focus({ preventScroll: true }); }
        } });
    }
    const sumToggle = () => h('div', { class: 'seg', role: 'group', 'aria-label': 'Última linha da tabela de titulares' },
      [['total', 'Total'], ['media', 'Média']].map(([k, t]) => h('button', { type: 'button', class: sumBy === k ? 'on' : '', 'aria-pressed': String(sumBy === k), onclick: () => { sumBy = k; draw(); } }, t)));
    function table(ids, zone, label) {
      const z = contrib(l.config), th = (t, cl) => h('th', { class: 'nosort ' + (cl || ''), scope: 'col' }, t);
      const rows = ids.map((id) => {
        const p = seasonOf(id), s = p[period], out = zone === 'titulares' && !played(id), v = out ? ZERO : s;
        return h('tr', { 'data-id': id, class: out ? 'out' : '' }, h('td', { class: 'l name sticky2' }, grip(), starterBox(id, zone), playerLink(id), zone === 'titulares' ? guestTag(l, id) : null, absent(id) || (out ? h('span', { class: 'absent' }, 'sem jogos no período') : null)),
          h('td', { class: 'l' }, info(id).time || '—'),
          period === 'jogo' ? h('td', { class: 'l small nowrap' }, s ? `${K.dataBR(p.ultimo.data).slice(0, 5)} ${p.ultimo.partida.slice(4)}` : '—') : h('td', {}, s ? s.J : 0),
          h('td', {}, K.statText(v, 'MIN')),
          cats.map((c) => { const t = h('span', { class: 'z' }, K.statText(v, c)); if (s && z[id]) t.style.background = K.zColor(z[id][c]); return h('td', {}, t); }), actions(id));
      });
      if (zone === 'titulares') {
        const avg = sumOf(ids, sumBy === 'total' ? 1 : ids.length);    // quem não jogou soma zero e conta na divisão
        rows.push(h('tr', { class: 'strong' }, h('td', { class: 'l sticky2' }, sumBy === 'total' ? 'Total' : 'Média'), h('td', {}), h('td', {}), h('td', {}, K.statText(avg, 'MIN')), cats.map((c) => h('td', {}, K.statText(avg, c))), h('td', {})));
      }
      return h('div', { class: 'tablewrap roster' }, h('table', { 'aria-label': label },
        h('thead', {}, h('tr', {}, th('Jogador', 'l sticky2'), th('Time', 'l'), period === 'jogo' ? th('Partida', 'l gamecol') : th('J'), th('MIN'), cats.map((c) => th(K.CAT_LABEL[c])), th('', 'actscol'))),
        h('tbody', {}, rows)));
    }
    function area(zone, title, count, ids, empty, tool) {
      return h('section', { class: 'zone', 'data-zone': zone }, h('div', { class: 'zonehead' }, h('h2', {}, title, h('span', { class: 'muted small' }, ' ' + count)), tool),
        ids.length ? table(ids, zone, title) : h('p', { class: 'drophint' }, empty));
    }
    function draw() {
      const q = zonesOf(l), n = l.config.starters, full = l.elenco.length >= l.config.roster;
      host.replaceChildren(
        swapping ? h('div', { class: 'note swap' }, h('p', {}, 'Quem entra no lugar de ', h('b', {}, info(swapping).nome), '?'),
          picker('Buscar o jogador que chega', () => l.elenco, (id) => put(l.elenco.map((i) => (i === swapping ? id : i)), l.monitorados, `${info(id).nome} entrou no time.`)),
          btn('Cancelar', () => { swapping = null; draw(); })) : '',
        h('div', { class: 'tools period' }, seg, h('span', { class: 'muted small' }, 'O período muda a nota, os gráficos e as tabelas.')),
        strengthPanel(l, msg, draw),
        h('p', { class: 'muted small' }, 'Marque a caixa ao lado do nome ou arraste entre as áreas para testar titulares.'),
        area('titulares', 'Titulares', `${q.titulares.length} de ${n}`, q.titulares, 'Marque a caixa ao lado do nome de um jogador ou arraste-o para cá.', q.titulares.length ? sumToggle() : null),
        area('time', 'Meu time', `${l.elenco.length} de ${l.config.roster} no elenco`, q.time,
          l.elenco.length ? 'Todo o elenco está nos titulares.' : 'Busque os jogadores pelo nome para montar o seu time.',
          full ? h('span', { class: 'muted small' }, 'Elenco completo.') : picker('Adicionar jogador ao time', () => l.elenco, (id) => put([...l.elenco, id], l.monitorados, `${info(id).nome} entrou no time.`))),
        area('monitorados', 'Monitorados', l.monitorados.length ? String(l.monitorados.length) : '', q.monitorados,
          l.monitorados.length ? 'Todos os monitorados estão nos titulares.' : 'Acompanhe aqui possíveis alvos de troca e teste cada um nos titulares.',
          l.monitorados.length >= MAX_WATCH ? h('span', { class: 'muted small' }, `Limite de ${MAX_WATCH} jogadores.`)
            : picker('Monitorar jogador', () => [...l.elenco, ...l.monitorados], (id) => put(l.elenco, [...l.monitorados, id], `${info(id).nome} está sendo monitorado.`))),
        h('p', { class: 'hint' }, `Médias reais por jogo, com jogos até ${cut}. Último mês = 30 dias; última semana = 7 dias. `,
          'Verde e vermelho comparam com os jogadores de elenco da sua liga no mesmo período. A nota compara com a média dos titulares da liga no mesmo período. Titular em vermelho não jogou no período e conta como zero. Períodos curtos oscilam muito.'));
    }
    draw();
    dragging(host, (id, zone, over) => move(l, id, zone, over, msg, draw));
    msg.classList.add('flag');
    app.append(msg, host);
  }

  // ---------- 2. confronto ----------
  // jogadores de um time com as médias do período e o total na última linha
  function lineupGrid(l, ids, title, own) {
    const cats = l.config.categories, z = contrib(l.config), th = (t, cl) => h('th', { class: 'nosort ' + (cl || ''), scope: 'col' }, t), all = sumOf(ids, 1);
    return h('section', {}, h('h2', {}, title), h('div', { class: 'tablewrap roster' }, h('table', { 'aria-label': title },
      h('thead', {}, h('tr', {}, th('Jogador', 'l sticky2'), th('Time', 'l'), period === 'jogo' ? th('Partida', 'l gamecol') : th('J'), th('MIN'), cats.map((c) => th(K.CAT_LABEL[c])))),
      h('tbody', {}, ids.map((id) => {
        const p = seasonOf(id), s = p[period], v = s || ZERO;
        return h('tr', { class: played(id) ? '' : 'out' }, h('td', { class: 'l name sticky2' }, playerLink(id), own ? guestTag(l, id) : null, absent(id) || (played(id) ? null : h('span', { class: 'absent' }, 'sem jogos no período'))),
          h('td', { class: 'l' }, info(id).time || '—'),
          period === 'jogo' ? h('td', { class: 'l small nowrap' }, s ? `${K.dataBR(p.ultimo.data).slice(0, 5)} ${p.ultimo.partida.slice(4)}` : '—') : h('td', {}, s ? s.J : 0),
          h('td', {}, K.statText(v, 'MIN')),
          cats.map((c) => { const t = h('span', { class: 'z' }, K.statText(v, c)); if (s && z[id]) t.style.background = K.zColor(z[id][c]); return h('td', {}, t); }));
      }), h('tr', { class: 'strong' }, h('td', { class: 'l sticky2' }, 'Total'), h('td', {}), h('td', {}), h('td', {}, K.statText(all, 'MIN')), cats.map((c) => h('td', {}, K.statText(all, c))))))));
  }
  const sameTeam = (a, b) => a.length === b.length && a.every((x) => b.includes(x));
  const newId = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(36).slice(2, 8));
  function renderMatch(app, l) {
    const n = l.config.starters, cats = l.config.categories, msg = message(), host = h('div', {});
    if (l.titulares.length !== n || lines(l.titulares).length !== n) {
      app.append(h('p', {}, `Salve um time titular com ${n} jogadores para simular um confronto.`), h('a', { class: 'btn primary', href: `#/liga/${l.id}/time` }, 'Ir para Meu time'));
      return;
    }
    const seg = periodSeg(() => draw());
    const put = async (adversario) => { if (await save(l, { adversario }, msg, '')) draw(); };
    // ----- adversários salvos, sempre dentro desta liga -----
    let typed = null;                       // nome digitado e ainda não salvo
    const current = () => { const s = l.adversarios || []; return s.find((x) => x.id === picked[l.id]) || (picked[l.id] === '' ? null : s.find((x) => sameTeam(x.jogadores, l.adversario))) || null; };
    function choose(id) {
      const s = l.adversarios.find((x) => x.id === id);
      picked[l.id] = s ? s.id : ''; typed = null;
      return put(s ? s.jogadores.slice(0, n) : []);
    }
    function savedBar() {
      if (!l.adversarios) return null;
      const cur = current(), sets = l.adversarios.slice().sort((a, b) => a.nome.localeCompare(b.nome, 'pt'));
      return h('label', { class: 'oppbar small' }, 'Adversário ', h('select', { onchange: (e) => choose(e.target.value) },
        h('option', { value: '', selected: !cur }, sets.length ? 'Novo adversário' : 'Novo adversário (nenhum salvo)'), sets.map((x) => h('option', { value: x.id, selected: x === cur }, x.nome))));
    }
    function saveBar() {
      if (!l.adversarios || !l.adversario.length) return null;
      const cur = current(), name = h('input', { type: 'text', maxlength: 40, placeholder: 'Nome do adversário', 'aria-label': 'Nome do adversário', value: typed != null ? typed : cur ? cur.nome : '', autocomplete: 'off' });
      const go = btn(cur ? 'Salvar alterações' : 'Salvar adversário', async () => {
        const nome = name.value.trim();
        if (!nome) { say(msg, 'Dê um nome ao adversário para salvar.', true); name.focus(); return; }
        if (l.adversarios.some((x) => x !== cur && K.norm(x.nome) === K.norm(nome))) { say(msg, `Já existe um adversário chamado "${nome}" nesta liga.`, true); return; }
        if (!cur && l.adversarios.length >= MAX_OPP) { say(msg, `Limite de ${MAX_OPP} adversários por liga. Exclua um para salvar outro.`, true); return; }
        const it = { id: cur ? cur.id : newId(), nome, jogadores: l.adversario.slice() };
        if (await save(l, { adversarios: cur ? l.adversarios.map((x) => (x === cur ? it : x)) : [...l.adversarios, it] }, msg, `${nome} foi salvo nesta liga.`)) { picked[l.id] = it.id; typed = null; draw(); }
      }, 'primary small');
      const check = () => { go.disabled = !!cur && name.value.trim() === cur.nome && sameTeam(cur.jogadores, l.adversario); };
      name.addEventListener('input', () => { typed = name.value; check(); });
      name.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !go.disabled) go.click(); });
      check();
      return h('div', { class: 'oppbar' }, name, go, cur ? btn('Excluir', async () => {
        if (!window.confirm(`Excluir o adversário "${cur.nome}" desta liga?`)) return;
        if (await save(l, { adversarios: l.adversarios.filter((x) => x !== cur), adversario: [] }, msg, `${cur.nome} foi excluído.`)) { picked[l.id] = ''; typed = null; draw(); }
      }, 'danger small') : null);
    }
    function draw() {
      const opp = l.adversario, ready = opp.length === n && lines(opp).length === n;
      const mine = h('div', { class: 'panel' }, h('h3', {}, 'Seu time titular'), h('ul', { class: 'names' }, l.titulares.map((i) => h('li', { class: played(i) ? '' : 'out' }, playerLink(i), guestTag(l, i), absent(i)))),
        h('a', { class: 'small', href: `#/liga/${l.id}/time` }, 'Mudar titulares'));
      const theirs = h('div', { class: 'panel' }, h('h3', {}, `${(current() || {}).nome || 'Adversário'} (${opp.length} de ${n})`), savedBar(),
        h('ul', { class: 'names' }, opp.map((i) => h('li', { class: played(i) ? '' : 'out' }, playerLink(i), absent(i), ' ', h('button', { type: 'button', class: 'x', 'aria-label': `Tirar ${info(i).nome}`, onclick: () => put(opp.filter((j) => j !== i)) }, '×')))),
        opp.length < n ? picker('Adicionar titular do adversário', () => [...l.titulares, ...opp, ...K.state.data.jogadores.filter((p) => !line(p.id)).map((p) => p.id)], (id) => put([...opp, id])) : current() ? null : btn('Limpar', () => put([]), 'small'), saveBar());
      host.replaceChildren(h('div', { class: 'tools period' }, seg, h('span', { class: 'muted small' }, 'As chances usam as médias do período.')), h('div', { class: 'two' }, mine, theirs), msg);
      if (!ready) { host.append(h('p', { class: 'muted' }, `Monte o adversário com ${n} jogadores para ver as chances.`)); return; }
      const r = M.compare(lines(l.titulares), lines(opp), cats, 10000);
      const P = (x) => (x > .99 ? '>99%' : x < .01 ? '<1%' : K.pct(x, 0));
      const split = (x) => {
        const parts = [['good', x.win], ['tie', x.tie], ['bad', x.loss]].map(([cl, v]) => { const e = h('span', { class: cl }); e.style.width = v * 100 + '%'; return e; });
        return h('div', { class: 'split', 'aria-hidden': 'true' }, parts);
      };
      const exp = cats.reduce((t, c) => t + r.cats[c].win, 0), expB = cats.reduce((t, c) => t + r.cats[c].loss, 0);
      host.append(h('div', { class: 'panel verdict' }, h('div', { class: 'score' }, h('span', { class: 'num' }, P(r.win)), h('span', {}, h('b', {}, 'de chance de vencer a rodada'),
        h('span', { class: 'muted small' }, `Empate ${P(r.tie)} · derrota ${P(r.loss)} · placar médio ${K.fmt(exp)} × ${K.fmt(expB)} categorias`))), split(r), fillNote([...l.titulares, ...opp])),
        h('div', { class: 'tablewrap' }, h('table', { class: 'match' }, h('thead', {}, h('tr', {}, ['Categoria', 'Você', 'Adversário', 'Chance de vencer', 'Empate', ''].map((t, i) => h('th', { class: 'nosort' + (i ? '' : ' l') }, t)))),
          h('tbody', {}, cats.map((c) => { const x = r.cats[c]; return h('tr', {}, h('td', { class: 'l' }, K.CAT_NAME[c]), h('td', {}, teamText(c, x.a)), h('td', {}, teamText(c, x.b)),
            h('td', {}, h('b', {}, P(x.win))), h('td', { class: 'muted' }, P(x.tie)), h('td', { class: 'splitcell' }, split(x))); })))),
        h('p', { class: 'hint' }, `Totais esperados dos titulares em uma rodada (um jogo por jogador), pelos números ${PERIOD_TEXT[period]}. Em turnovers, vence quem comete menos. `,
          'Quem não jogou no período conta como zero.'),
        lineupGrid(l, l.titulares, 'Seu time titular', true), lineupGrid(l, opp, (current() || {}).nome || 'Adversário'),
        h('p', { class: 'hint' }, `Por jogador, os números ${PERIOD_TEXT[period]}; na última linha, a soma do time. Verde e vermelho comparam com os jogadores de elenco da sua liga no mesmo período.`));
    }
    draw(); app.append(host);
  }

  // ---------- rotas: #/liga, #/liga/<id>/(time|confronto|ajustes), #/conta ----------
  const PAGES = { time: ['Meu time', renderRoster], confronto: ['Confronto', renderMatch],
    ajustes: ['Ajustes', (app, l) => {
      const msg = message();
      app.append(form(l, () => K.route(), null), h('p', {}, btn('Apagar esta liga', async () => {
        if (!window.confirm(`Apagar a liga "${l.nome}" e o time dela? Não dá para desfazer.`)) return;
        try { await A.leagues.remove(l.id); leagues = leagues.filter((x) => x !== l); K.leagueChanged(l.id); location.hash = '#/liga'; } catch (e) { say(msg, e.message, true); }
      }, 'danger')), msg);
    }] };
  let turn = 0;
  async function render(app, hash) {
    const me = ++turn;
    const [root, id, page] = hash.split('/');
    K.gc({ path: root === 'conta' ? '/conta' : !A.user ? '/liga-convite' : '/liga' + (PAGES[page] ? '/' + page : ''), title: 'Área da liga' });
    document.title = 'Minhas ligas · Orange Ball';
    if (!A.user) { renderTeaser(app); return; }
    if (root === 'conta') { renderAccount(app); return; }
    const wait = h('p', { class: 'loading' }, 'Carregando suas ligas…');
    app.append(wait);
    try { await load(); } catch (e) {
      if (me !== turn) return;
      if (!A.user) { A.error = e.message; renderAccountLink(); app.replaceChildren(); renderTeaser(app); return; }
      wait.className = 'error'; wait.textContent = e.message; return;
    }
    if (me !== turn) return;         // a pessoa já foi para outra tela
    wait.remove();
    if (!id) { renderList(app); return; }
    const l = leagues.find((x) => x.id === id);
    if (!l) { app.append(h('p', { class: 'error' }, 'Liga não encontrada. '), h('a', { href: '#/liga' }, 'Minhas ligas')); return; }
    const p = PAGES[page] ? page : 'time';
    document.title = `${PAGES[p][0]} · ${l.nome} · Orange Ball`;
    app.append(h('a', { class: 'back', href: '#/liga' }, '← Minhas ligas'), h('h1', {}, l.nome), dateNote(),
      h('p', { class: 'muted small' }, `${l.config.starters} titulares · ${l.config.roster} no elenco · ${l.config.teams} times · ${catsText(l.config)}`),
      h('nav', { class: 'tabs', 'aria-label': 'Páginas da liga' }, Object.entries(PAGES).map(([k, [t]]) => h('a', { href: `#/liga/${l.id}/${k}`, class: k === p ? 'on' : '', 'aria-current': k === p ? 'page' : null }, t))));
    PAGES[p][1](app, l);
  }
  window.OBLeague = { init, load, saved, defaultLeague, setDefault, render, invite, renderAccountLink, _reference: reference };
})();
