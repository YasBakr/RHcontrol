/* ============================================================
   SmartPonto — api.js  (JS compartilhado)
   ============================================================ */
const SP = (() => {

  const API = 'http://127.0.0.1:8080/api';

  /* ── Helpers HTTP ───────────────────────────────────────── */
  async function api(method, path, body = null, isFormData = false) {
    const token = localStorage.getItem('sp_token');
    const headers = {};
    if (token) headers['Authorization'] = 'Bearer ' + token;
    if (!isFormData && body) headers['Content-Type'] = 'application/json';

    const opts = { method, headers };
    if (body) opts.body = isFormData ? body : JSON.stringify(body);

    const res = await fetch(API + path, opts);
    if (res.status === 401) { logout(); return; }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.msg || data.error || 'Erro desconhecido');
    return data;
  }

  async function upload(path, formData, method = 'POST') {
    return api(method, path, formData, true);
  }

  /* ── Toast ──────────────────────────────────────────────── */
  function toast(msg, tipo = 'ok', dur = 3500) {
    const wrap = document.getElementById('sp-toasts');
    if (!wrap) return;
    const icon = { ok: 'check_circle', err: 'error', warn: 'warning' }[tipo] || 'info';
    const el = document.createElement('div');
    el.className = `sp-toast sp-toast--${tipo}`;
    el.innerHTML = `<span class="material-symbols-rounded">${icon}</span> ${msg}`;
    wrap.appendChild(el);
    setTimeout(() => el.remove(), dur);
  }

  /* ── Relógio ────────────────────────────────────────────── */
  function iniciarRelogio(elTime, elDate) {
    function tick() {
      const now = new Date();
      if (elTime) elTime.textContent = now.toLocaleTimeString('pt-BR');
      if (elDate) elDate.textContent = now.toLocaleDateString('pt-BR', {
        weekday: 'long', day: '2-digit', month: 'long', year: 'numeric'
      });
    }
    tick();
    setInterval(tick, 1000);
  }

  /* ── Guard (checa token e redireciona) ──────────────────── */
  function guard(redirectTo = '/login-rh') {
    const token = localStorage.getItem('sp_token');
    if (!token) { window.location.href = redirectTo; return false; }
    return true;
  }

  function guardRH() {
    const token = localStorage.getItem('sp_token');
    const user  = localStorage.getItem('sp_rh_user');
    if (!token || !user) { window.location.href = '/login-rh'; return false; }
    return true;
  }

  function guardFunc() {
    const token = localStorage.getItem('sp_token_func');
    if (!token) { window.location.href = '/login-funcionario'; return false; }
    return true;
  }

  /* ── Logout RH ──────────────────────────────────────────── */
  function logout() {
    localStorage.removeItem('sp_token');
    localStorage.removeItem('sp_rh_user');
    window.location.href = '/login-rh';
  }

  /* ── Logout Funcionário ─────────────────────────────────── */
  function logoutFunc() {
    localStorage.removeItem('sp_token_func');
    localStorage.removeItem('sp_func_user');
    window.location.href = '/login-funcionario';
  }

  /* ── Badge notificações ─────────────────────────────────── */
  async function atualizarNotifBadge(elBadge, isFunc = false) {
    try {
      const path = isFunc ? '/minhas-notificacoes' : '/rh/notificacoes';
      const data = await api('GET', path);
      const nao_lidas = (data.notificacoes || []).filter(n => !n.lida).length;
      if (elBadge) {
        elBadge.textContent = nao_lidas || '';
        elBadge.style.display = nao_lidas ? 'flex' : 'none';
      }
    } catch (_) {}
  }

  /* ── Exportar tabela como CSV ───────────────────────────── */
  function exportarCSV(tabelaId, nomeArq = 'exportacao.csv') {
    const tbl = document.getElementById(tabelaId);
    if (!tbl) return;
    const rows = [...tbl.querySelectorAll('tr')].map(r =>
      [...r.querySelectorAll('th,td')]
        .map(c => '"' + c.innerText.replace(/"/g, '""') + '"')
        .join(',')
    );
    const blob = new Blob(['\uFEFF' + rows.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = nomeArq; a.click();
    URL.revokeObjectURL(url);
  }

  /* ── Pill de status ─────────────────────────────────────── */
  function spPilula(status) {
    const map = {
      'pendente':  ['warn',    'schedule',      'Pendente'],
      'aprovada':  ['ok',      'check_circle',  'Aprovada'],
      'reprovada': ['err',     'cancel',        'Reprovada'],
      'presente':  ['ok',      'how_to_reg',    'Presente'],
      'ausente':   ['err',     'person_off',    'Ausente'],
      'justificado': ['info',  'description',   'Justificado'],
      'falta':     ['err',     'close',         'Falta'],
      'extra':     ['warn',    'more_time',     'H. Extra'],
    };
    const [cls, icon, label] = map[status] || ['neutral', 'help', status];
    return `<span class="sp-pill sp-pill--${cls}">
              <span class="material-symbols-rounded" style="font-size:13px">${icon}</span>
              ${label}
            </span>`;
  }

  /* ── Formatar moeda ─────────────────────────────────────── */
  function brl(valor) {
    return Number(valor || 0).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
  }

  /* ── Formatar data ──────────────────────────────────────── */
  function dataBR(str) {
    if (!str) return '—';
    const [y, m, d] = str.split('-');
    return `${d}/${m}/${y}`;
  }

  /* ── Inicializar sidebar (navegação por seções) ─────────── */
  function initSidebar() {
    document.querySelectorAll('.sp-nav-item[data-section]').forEach(item => {
      item.addEventListener('click', () => {
        const sec = item.dataset.section;
        // nav active
        document.querySelectorAll('.sp-nav-item').forEach(i => i.classList.remove('active'));
        item.classList.add('active');
        // sections
        document.querySelectorAll('.sp-section').forEach(s => s.classList.remove('active'));
        const el = document.getElementById('sec-' + sec);
        if (el) el.classList.add('active');
        // topbar title
        const tt = document.querySelector('.sp-topbar__title');
        if (tt) tt.textContent = item.querySelector('.sp-nav-label')?.textContent || '';
        // mobile: fechar sidebar
        closeSidebar();
      });
    });
  }

  /* ── Mobile sidebar toggle ──────────────────────────────── */
  function initHamburger() {
    const btn = document.getElementById('sp-hamburger');
    const sb  = document.querySelector('.sp-sidebar');
    const ov  = document.getElementById('sp-overlay');
    if (!btn) return;
    btn.addEventListener('click', () => {
      sb?.classList.toggle('open');
      ov?.classList.toggle('open');
    });
    ov?.addEventListener('click', closeSidebar);
  }

  function closeSidebar() {
    document.querySelector('.sp-sidebar')?.classList.remove('open');
    document.getElementById('sp-overlay')?.classList.remove('open');
  }

  /* ── Inicializar tabs ───────────────────────────────────── */
  function initTabs(container) {
    const tabs   = container.querySelectorAll('.sp-tab');
    const panels = container.querySelectorAll('.sp-tab-panel');
    tabs.forEach((tab, i) => {
      tab.addEventListener('click', () => {
        tabs.forEach(t => t.classList.remove('active'));
        panels.forEach(p => p.classList.remove('active'));
        tab.classList.add('active');
        if (panels[i]) panels[i].classList.add('active');
      });
    });
  }

  /* ── Modal helpers ──────────────────────────────────────── */
  function openModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.add('open');
  }
  function closeModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.remove('open');
  }
  function initModals() {
    // fechar ao clicar no botão [data-close-modal]
    document.querySelectorAll('[data-close-modal]').forEach(btn => {
      btn.addEventListener('click', () => {
        btn.closest('.sp-modal-backdrop')?.classList.remove('open');
      });
    });
    // fechar ao clicar fora do modal
    document.querySelectorAll('.sp-modal-backdrop').forEach(bd => {
      bd.addEventListener('click', e => {
        if (e.target === bd) bd.classList.remove('open');
      });
    });
  }

  /* ── Ponto do Funcionário (portal web) ──────────────────── */
  async function registrarPonto(tipo) {
    try {
      const data = await api('POST', '/ponto/registrar', { tipo });
      toast(`${data.tipo_label} registrada às ${data.hora}`, 'ok');
      return data;
    } catch (e) {
      toast(e.message, 'err');
      throw e;
    }
  }

  /* ── Atualizar ponto de hoje (portal func) ──────────────── */
  async function atualizarPontoHoje(tbodyId) {
    const tbody = document.getElementById(tbodyId);
    if (!tbody) return;
    try {
      const data = await api('GET', '/ponto/hoje');
      const tipos = {
        entrada: 'Entrada', saida_almoco: 'Saída Almoço',
        retorno_almoco: 'Retorno', saida: 'Saída'
      };
      if (!data.registros?.length) {
        tbody.innerHTML = `<tr><td colspan="3" style="text-align:center;color:#aaa">Nenhum registro hoje</td></tr>`;
        return;
      }
      tbody.innerHTML = data.registros.map(r => `
        <tr>
          <td>${tipos[r.tipo] || r.tipo}</td>
          <td>${r.hora}</td>
          <td>${spPilula(r.origem === 'totem' ? 'presente' : 'extra')}</td>
        </tr>`).join('');
    } catch (_) {}
  }

  return {
    api, upload, toast, iniciarRelogio, guard, guardRH, guardFunc,
    logout, logoutFunc, atualizarNotifBadge,
    exportarCSV, spPilula, brl, dataBR,
    initSidebar, initHamburger, initTabs,
    openModal, closeModal, initModals,
    registrarPonto, atualizarPontoHoje
  };
})();
