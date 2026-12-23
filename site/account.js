/* Conta e gravação das ligas. Define OBAccount, com a mesma interface em três modos:
 *   supabase: login com Google e dados no banco (precisa de config.js preenchido);
 *   teste:    só em localhost sem config.js, com tudo no navegador, para desenvolver e revisar as telas;
 *   off:      site publicado sem config.js. O login aparece como "em breve".
 * Cliente mínimo, sem biblioteca: o site só precisa de login, listar, criar, alterar e apagar. */
(function () {
  'use strict';
  const C = window.OB_CONFIG || {};
  const isLocal = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
  const mode = C.supabaseUrl && C.supabaseKey ? 'supabase' : isLocal ? 'teste' : 'off';
  const SES = 'ob.sessao.v1', PKCE = 'ob.pkce.v1', TESTE = 'ob.teste.v1';
  let session = null, refreshing = null;
  const read = (k) => { try { return JSON.parse(localStorage.getItem(k)); } catch (e) { return null; } };
  const write = (k, v) => { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, JSON.stringify(v)); };

  // ---------- login (OAuth com PKCE: o token nunca passa pelo endereço da página) ----------
  const b64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  async function login() {
    if (mode === 'teste') { write(TESTE, Object.assign({ ligas: [] }, read(TESTE), { on: true })); location.hash = '#/liga'; location.reload(); return; }
    if (mode !== 'supabase') return;
    const verifier = b64(crypto.getRandomValues(new Uint8Array(48)));
    const challenge = b64(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier)));
    write(PKCE, verifier);
    const q = new URLSearchParams({ provider: 'google', redirect_to: location.origin + location.pathname, code_challenge: challenge, code_challenge_method: 's256' });
    location.assign(`${C.supabaseUrl}/auth/v1/authorize?${q}`);
  }
  function saveSession(d) {
    session = { access: d.access_token, refresh: d.refresh_token, until: Date.now() + (d.expires_in - 60) * 1000,
      user: { id: d.user.id, email: d.user.email || '', nome: (d.user.user_metadata || {}).name || '' } };
    write(SES, session);
  }
  async function token(grant, body) {
    const r = await fetch(`${C.supabaseUrl}/auth/v1/token?grant_type=${grant}`, { method: 'POST',
      headers: { apikey: C.supabaseKey, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    if (!r.ok) { const e = new Error('login ' + r.status); e.status = r.status; throw e; }
    saveSession(await r.json());
  }
  async function access() {
    if (!session) throw new Error('Sua sessão terminou. Entre de novo.');
    if (Date.now() < session.until) return session.access;
    // outra aba pode já ter renovado: o código de renovação só vale uma vez
    const other = read(SES);
    if (other && other.until > Date.now()) { session = other; return session.access; }
    refreshing = refreshing || token('refresh_token', { refresh_token: session.refresh }).finally(() => { refreshing = null; });
    try { await refreshing; } catch (e) {
      if (e.status >= 400 && e.status < 500 && e.status !== 429) { session = null; write(SES, null); throw new Error('Sua sessão terminou. Entre de novo.'); }
      throw new Error('Sem conexão com o servidor. Tente de novo.');
    }
    return session.access;
  }
  async function api(path, opts) {
    const o = opts || {};
    const headers = { apikey: C.supabaseKey, Authorization: 'Bearer ' + await access(), 'Content-Type': 'application/json' };
    if (o.returning) headers.Prefer = 'return=representation';
    let r;
    try { r = await fetch(C.supabaseUrl + path, { method: o.method || 'GET', headers, body: o.body ? JSON.stringify(o.body) : undefined }); }
    catch (e) { throw new Error('Sem conexão com o servidor. Tente de novo.'); }
    if (!r.ok) throw new Error(`O servidor recusou a operação (${r.status}). Tente de novo.`);
    const t = await r.text();
    return t ? JSON.parse(t) : null;
  }
  async function logout() {
    if (mode === 'teste') { write(TESTE, Object.assign({}, read(TESTE), { on: false })); }
    else if (session) { try { await api('/auth/v1/logout?scope=local', { method: 'POST' }); } catch (e) { /* sai deste navegador mesmo sem rede */ } }
    session = null; write(SES, null);
  }

  // ---------- ligas ----------
  const REST = '/rest/v1/ligas';
  const COLS = '*';      // sem lista fixa: uma coluna nova ainda não criada no banco não derruba o site
  const local = (fn) => { const d = read(TESTE) || { on: true, ligas: [] }; const out = fn(d); write(TESTE, d); return out; };
  const leagues = {
    async list() {
      if (mode === 'teste') return (read(TESTE) || {}).ligas || [];
      return api(`${REST}?select=${COLS}&order=criada_em`);
    },
    async create(l) {
      if (mode === 'teste') return local((d) => { const x = Object.assign({ id: crypto.randomUUID(), elenco: [], titulares: [], adversario: [], monitorados: [], adversarios: [] }, l); d.ligas.push(x); return x; });
      return (await api(`${REST}?select=${COLS}`, { method: 'POST', body: l, returning: true }))[0];
    },
    async update(id, patch) {
      if (mode === 'teste') { local((d) => Object.assign(d.ligas.find((x) => x.id === id), patch)); return; }
      const r = await api(`${REST}?id=eq.${encodeURIComponent(id)}&select=id`, { method: 'PATCH', body: patch, returning: true });
      if (!r || !r.length) throw new Error('Esta liga não existe mais. Recarregue a página.');
    },
    async remove(id) {
      if (mode === 'teste') { local((d) => { d.ligas = d.ligas.filter((x) => x.id !== id); }); return; }
      await api(`${REST}?id=eq.${encodeURIComponent(id)}`, { method: 'DELETE' });
    },
  };
  async function removeAccount() {
    if (mode === 'teste') { write(TESTE, null); return; }
    await api('/rest/v1/rpc/apagar_minha_conta', { method: 'POST', body: {} });
    session = null; write(SES, null);
  }

  async function init() {
    if (mode === 'teste') { if ((read(TESTE) || {}).on) session = { user: { id: 'teste', email: '', nome: 'Modo de teste' } }; return; }
    if (mode !== 'supabase') return;
    session = read(SES);
    const q = new URLSearchParams(location.search);
    if (q.has('code') || q.has('error')) {            // volta do Google
      const verifier = read(PKCE), code = q.get('code');
      write(PKCE, null);
      history.replaceState(null, '', location.pathname + '#/liga');
      try { if (!code || !verifier) throw new Error(); await token('pkce', { auth_code: code, code_verifier: verifier }); }
      catch (e) { A.error = 'O login não foi concluído. Tente de novo.'; }
    }
  }
  const A = { mode, error: null, init, login, logout, removeAccount, leagues, get user() { return session ? session.user : null; } };
  window.OBAccount = A;
})();
