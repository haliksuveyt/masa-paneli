'use strict';
// Masa Paneli — tasarım: Codex masa-paneli.html; veri: /api/state + /api/stream (SSE).
const $ = id => document.getElementById(id);
const N = 120;                                       // grafik: son 120 sn
const hist = {cpu: [], mem: [], gpu: [], rx: [], tx: []};
const S = {es: null, last: 0, snap: null, page: +(localStorage.page || 0), sort: localStorage.sort || 'cpu',
           night: localStorage.night || 'auto', media: null, mediaAt: 0, volHold: 0, seekHold: 0, ncpu: 0};

// ---------------------------------------------------------------- ikonlar (tasarımdaki set)
const paths = {
  monitor: 'M3 4h18v13H3z M8 21h8 M12 17v4', clock: 'M12 2a10 10 0 1 0 .01 0 M12 6v6l4 2', uptime: 'M4 10a8 8 0 1 1 1 7 M3 4v6h6 M12 7v5l3 2',
  battery: 'M2 7h17v10H2z M22 10v4 M10 8l-3 5h4l-1 3 5-6h-5', wave: 'M2 13h4l3-8 5 14 3-9 2 3h3', pulse: 'M2 15h3l3-7 4 10 3-6h7',
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  spotify: 'M12 2a10 10 0 1 0 .01 0 M5.8 9c4.2-1.7 8-1.4 12.4.8 M6.9 12.5c3.2-1.3 6.9-1.1 10.1.7 M8 15.5c2.5-.9 5.1-.7 7.7.6',
  prev: 'M5 5v14 M18 5 8 12l10 7z', next: 'M19 5v14 M6 5l10 7-10 7z', pause: 'M8 6v12 M16 6v12', play: 'M7 4v16l12-8z',
  volume: 'M3 9h4l5-4v14l-5-4H3z M15 9c2 1.8 2 4.2 0 6 M18 6c4 3.5 4 8.5 0 12', mute: 'M3 9h4l5-4v14l-5-4H3z M16 9l5 6 M21 9l-5 6',
  cpu: 'M5 5h14v14H5z M9 9h6v6H9z M8 2v3 M12 2v3 M16 2v3 M8 19v3 M12 19v3 M16 19v3 M2 8h3 M2 12h3 M2 16h3 M19 8h3 M19 12h3 M19 16h3',
  ram: 'M2 6h20v11H2z M5 9h3v5H5z M11 9h3v5h-3z M17 9h2v5h-2z M5 17v3 M9 17v3 M13 17v3 M17 17v3',
  gpu: 'M2 5v14 M2 7h19v10H2 M14 9.5a2.5 2.5 0 1 0 .01 0 M5 10h3 M5 13h3 M6 17v2h8v-2', net: 'M7 3v15 M3 14l4 4 4-4 M17 21V6 M13 10l4-4 4 4',
  layers: 'M2 8l10-5 10 5-10 5z M3 12l9 5 9-5 M3 16l9 5 9-5', terminal: 'M2 4h20v16H2z M6 9l3 3-3 3 M12 15h5',
  disk: 'M5 5h14l3 10v4H2v-4z M2 14h20 M16 17h2', launch: 'M14 3h7v7 M21 3l-10 10 M10 5H4v15h15v-6',
  tune: 'M3 6h7 M14 6h7 M10 3v6 M3 17h11 M18 17h3 M15 14v6', folder: 'M2 5h7l2 3h11l-2 11H2z', chart: 'M3 3v17h18 M7 16v-5 M12 16V7 M17 16v-8',
  game: 'M6 8h12a4 4 0 0 1 4 4v3a3 3 0 0 1-5.4 1.8L15 15H9l-1.6 1.8A3 3 0 0 1 2 15v-3a4 4 0 0 1 4-4z M7 10.5v4 M5 12.5h4 M15.5 11.5h.1 M18 13.5h.1',
  code: 'M8 6l-6 6 6 6 M16 6l6 6-6 6 M14 3l-4 18', globe: 'M12 2a10 10 0 1 0 .01 0 M2 12h20 M12 2c-6 5-6 15 0 20 6-5 6-15 0-20',
  lock: 'M4 10h16v11H4z M7 10V7a5 5 0 0 1 10 0v3 M12 14v3', moon: 'M19.7 15.7A9 9 0 0 1 8.4 4.3 9 9 0 1 0 19.7 15.7z',
  full: 'M3 9V3h6 M15 3h6v6 M21 15v6h-6 M9 21H3v-6',
  offline: 'M3 3l18 18 M2 8c1.4-1.1 2.6-1.8 4-2.3 M9 5c5-1 9 .5 13 3 M5 12c2-1.6 4.5-2.5 7-2.5 M8 16c2.5-1.7 5.5-1.7 8 0 M12 20h.1',
  calc: 'M5 2h14v20H5z M8 6h8v4H8z M8 14h.1 M12 14h.1 M16 14h.1 M8 18h.1 M12 18h.1 M16 18h.1'
};
$('iconDefs').innerHTML = Object.entries(paths).map(([k, d]) => '<symbol id="i-' + k + '" viewBox="0 0 24 24"><path d="' + d + '" ' +
  (['next', 'prev', 'play'].includes(k) ? 'fill="currentColor"' : '') + ' ' + (k === 'pause' ? 'stroke-width="4"' : '') + '/></symbol>').join('');
const icon = (k, style = '') => '<svg class="ic" aria-hidden="true" style="' + style + '"><use href="#i-' + (paths[k] ? k : 'launch') + '"/></svg>';
document.querySelectorAll('[data-icon]').forEach(el => el.outerHTML = icon(el.dataset.icon, el.classList.contains('power') ? 'color:var(--mint)' : ''));

// ---------------------------------------------------------------- yardımcılar
const two = n => String(n).padStart(2, '0');
const stamp = s => { s = Math.max(0, Math.floor(s)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return h ? h + ':' + two(m) + ':' + two(s % 60) : m + ':' + two(s % 60); };
const dur = s => { const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); return d ? d + ' g ' + h + ' sa' : h + ' sa ' + m + ' dk'; };
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const push = (a, v) => { a.push(v ?? 0); if (a.length > N) a.shift(); };
const setText = (el, v) => { el = typeof el === 'string' ? $(el) : el; v = String(v); if (el.textContent !== v) el.textContent = v; };
function rate(kbs) { return kbs >= 1024 ? [(kbs / 1024).toFixed(1), 'MB/s'] : [kbs >= 10 ? String(Math.round(kbs)) : kbs.toFixed(1), 'KB/s']; }
function hue(s) { let h = 0; for (const c of s || '') h = (h * 31 + c.charCodeAt(0)) % 360; return h; }
function appName(aumid) { const a = (aumid || '').split('!').pop().replace(/\.exe$/i, ''); return ({MSEdge: 'Edge', chrome: 'Chrome', firefox: 'Firefox'})[a] || a || 'Medya'; }
let toastT;
function toast(msg) { clearTimeout(toastT); $('toast').textContent = msg; $('toast').hidden = false; toastT = setTimeout(() => $('toast').hidden = true, 2200); }
async function post(path, body) {
  if (navigator.vibrate) navigator.vibrate(12);
  const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Panel': '1'}, body: JSON.stringify(body)}).catch(() => null);
  return !!(r && r.ok);
}
function flash(btn, ok) { if (!btn) return; const c = ok ? 'ok' : 'err'; btn.classList.add(c); setTimeout(() => btn.classList.remove(c), 450); }

// ---------------------------------------------------------------- sayfalar
function go(n) {
  S.page = n; localStorage.page = n;
  ['live', 'system'].forEach((id, i) => $(id).hidden = i !== n);
  document.querySelectorAll('[data-page]').forEach(el => el.setAttribute(el.classList.contains('dot') ? 'aria-current' : 'aria-selected', String(+el.dataset.page === n)));
  if (n === 0) drawMetrics();
}
document.querySelectorAll('[data-page]').forEach(b => b.onclick = () => go(+b.dataset.page));
let start = null;
const main = document.querySelector('main');
main.addEventListener('touchstart', e => { start = e.touches.length === 1 && !e.target.closest('input,button') ? [e.touches[0].clientX, e.touches[0].clientY] : null; }, {passive: true});
main.addEventListener('touchend', e => { if (!start) return; const dx = e.changedTouches[0].clientX - start[0], dy = e.changedTouches[0].clientY - start[1]; if (Math.abs(dx) > 48 && Math.abs(dx) > 1.4 * Math.abs(dy)) go(dx < 0 ? 1 : 0); start = null; }, {passive: true});
main.addEventListener('touchcancel', () => start = null);
document.addEventListener('keydown', e => { if (e.target.matches('input')) return; if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') go(e.key === 'ArrowRight' ? 1 : 0); });

// ---------------------------------------------------------------- saat + bağlantı durumu
const dateFmt = new Intl.DateTimeFormat('tr-TR', {day: 'numeric', month: 'long'}), dayFmt = new Intl.DateTimeFormat('tr-TR', {weekday: 'long'});
function tick() {
  const d = new Date();
  setText('hm', two(d.getHours()) + ':' + two(d.getMinutes())); setText('sec', two(d.getSeconds()));
  $('sec').style.setProperty('--sweep', d.getSeconds() * 6 + 'deg');
  setText('date', dateFmt.format(d) + ' ' + dayFmt.format(d));
  const live = S.last && Date.now() - S.last < 5000, lost = !!S.last && !live;
  $('notice').hidden = !lost; $('app').classList.toggle('offline', lost);
  $('led').classList.toggle('off', !live); $('connDot').className = 'sampleDot ' + (live ? 'ok' : 'bad');
  setText('connText', live ? 'canlı' : S.last ? 'bağlantı yok' : 'bağlanıyor');
  if (S.last) setText('lastSeen', new Date(S.last).toLocaleTimeString('tr-TR', {hour: '2-digit', minute: '2-digit'}));
  applyNight();
}

// ---------------------------------------------------------------- metrikler
const metrics = [
  {id: 'cpu', name: 'CPU', color: 'var(--mint)', warn: 75, crit: 90},
  {id: 'ram', name: 'RAM', color: 'var(--ram)', warn: 85, crit: 93},
  {id: 'gpu', name: 'GPU', color: 'var(--gpu)', warn: 85, crit: 95},
  {id: 'net', name: 'AĞ', color: 'var(--down)'}
];
$('metrics').innerHTML = metrics.map(m => '<article id="card-' + m.id + '" class="metric card ' + m.id + '" style="--accent:' + m.color + '"><div class="metricHead">' + icon(m.id) + m.name +
  '<span class="timeRange">2 dk</span></div><div class="value">-</div><div class="detail">&nbsp;</div><svg class="graph" viewBox="0 0 180 40" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="grad-' + m.id +
  '" x2="0" y2="1"><stop stop-color="' + m.color + '" stop-opacity=".19"/><stop offset="1" stop-color="' + m.color + '" stop-opacity=".02"/></linearGradient></defs><path data-fill fill="url(#grad-' + m.id +
  ')"/><path d="M0 38.5H180" stroke="#263133" vector-effect="non-scaling-stroke"/><path class="trace" stroke="' + m.color + '"/>' + (m.id === 'net' ? '<path class="trace tx" stroke="var(--up)"/>' : '') + '</svg></article>').join('');

function path(data, lo, hi) {
  if (data.length < 2) return '';
  const step = 180 / (N - 1), x0 = 180 - (data.length - 1) * step;
  return data.map((v, i) => (i ? 'L' : 'M') + (x0 + i * step).toFixed(1) + ',' + (38 - Math.max(0, Math.min(1, (v - lo) / (hi - lo))) * 36).toFixed(2)).join(' ');
}
function range(id, data) {
  if (!data.length) return [0, 100];
  const mx = Math.max(...data), mn = Math.min(...data);
  if (id === 'ram') { const pad = Math.max(3, (mx - mn) * .3); return [Math.max(0, mn - pad), Math.min(100, mx + pad)]; }
  return [0, Math.min(100, Math.max(20, mx * 1.25))];
}
function drawMetrics() {
  const s = S.snap; if (!s || S.page !== 0) return;
  const g = s.gpu || {}, top = (s.procs && s.procs.by_cpu || [])[0];
  const vals = {cpu: s.cpu ?? 0, ram: s.mem.pct, gpu: g.load ?? 0};
  metrics.forEach(m => {
    const card = $('card-' + m.id), net = m.id === 'net';
    let html, detail, warn = false, crit = false;
    if (net) {
      const io = rate(s.net.rx_kbs), up = rate(s.net.tx_kbs);
      html = '<span class="direction">↓</span>' + io[0] + ' <span class="unit">' + io[1] + '</span>';
      detail = '↑ ' + up.join(' ');
    } else {
      const v = vals[m.id], temp = Math.round(g.temp ?? 0);
      html = Math.round(v) + '<span class="unit">%</span>' + (m.id === 'gpu' && g.ok ? '<span class="aux">' + temp + ' °C</span>' : '');
      detail = m.id === 'cpu' ? (S.ncpu ? S.ncpu + ' iş parçacığı' : '') + (top && top.cpu >= .5 ? ' · ' + top.name + ' ' + top.cpu.toFixed(1) + '%' : '')
             : m.id === 'ram' ? s.mem.used_gb + ' / ' + s.mem.total_gb + ' GB'
             : g.ok ? [(g.mem_used / 1024).toFixed(1) + ' GB VRAM', g.power != null ? Math.round(g.power) + ' W' : '', g.clock ? Math.round(g.clock) + ' MHz' : ''].filter(Boolean).join(' · ') : 'nvidia-smi yanıt vermiyor';
      const heat = m.id === 'gpu' ? temp : 0;
      crit = v >= m.crit || heat >= 87; warn = !crit && (v >= m.warn || heat >= 80);
    }
    const val = card.querySelector('.value'); if (val.innerHTML !== html) val.innerHTML = html;
    setText(card.querySelector('.detail'), detail || ' ');
    card.classList.toggle('warn', warn); card.classList.toggle('crit', crit);
    let lo, hi, d;
    if (net) { lo = 0; hi = Math.max(50, ...hist.rx, ...hist.tx) * 1.15; d = path(hist.rx, lo, hi); card.querySelector('.tx').setAttribute('d', path(hist.tx, lo, hi)); }
    else { const data = hist[m.id === 'ram' ? 'mem' : m.id]; [lo, hi] = range(m.id, data); d = path(data, lo, hi); }
    const level = net ? 100 * s.net.rx_kbs / hi : vals[m.id];
    card.style.setProperty('--level', Math.min(100, Math.max(0, level)) + '%');
    card.querySelector('.trace').setAttribute('d', d);
    card.querySelector('[data-fill]').setAttribute('d', d ? d + 'L180,40L' + (180 - ((net ? hist.rx : hist[m.id === 'ram' ? 'mem' : m.id]).length - 1) * 180 / (N - 1)).toFixed(1) + ',40Z' : '');
    card.querySelector('.trace').style.stroke = crit ? 'var(--red)' : warn ? 'var(--yellow)' : m.color;
  });
}

// ---------------------------------------------------------------- medya
function slider(el) { el.style.setProperty('--amount', (100 * (+el.value) / Math.max(1, +el.max)) + '%'); }
function renderMedia(m) {
  if (m && m.vol != null && Date.now() > S.volHold) {
    const v = $('volume'); v.value = m.vol; slider(v); setText('vol', m.muted ? '0' : m.vol);
  }
  const muted = !!(m && m.muted);
  $('volBox').classList.toggle('muted', muted);
  $('mute').innerHTML = icon(muted ? 'mute' : 'volume'); $('mute').setAttribute('aria-label', muted ? 'Sesi aç' : 'Sustur');
  const box = $('media');
  if (!m || !m.ok) {
    S.media = null; box.classList.add('mediaIdle');
    setText('playState', 'MEDYA'); setText('track', 'Çalan yok'); setText('artist', ' ');
    $('appIcon').innerHTML = icon('wave'); $('play').innerHTML = icon('play'); setCover(null, ''); return;
  }
  S.media = m; S.mediaAt = performance.now();
  const playing = m.status === 'Playing', app = appName(m.app);
  box.classList.toggle('mediaIdle', !(m.end > 0));
  $('appIcon').innerHTML = icon(/spotify/i.test(m.app) ? 'spotify' : 'wave');
  setText('playState', (app + ' · ' + (playing ? 'çalıyor' : m.status === 'Paused' ? 'duraklatıldı' : 'durdu')).toUpperCase());
  setText('track', m.title || ''); setText('artist', [m.artist, m.album].filter(Boolean).join(' · ') || ' ');
  $('play').innerHTML = icon(playing ? 'pause' : 'play'); $('play').setAttribute('aria-label', playing ? 'Duraklat' : 'Oynat');
  setCover(m.art, m.title || app);
  seekUI();
}
function setCover(etag, seed) {
  const key = etag || 'ph:' + seed; if (setCover.key === key) return; setCover.key = key;
  const c = $('cover');
  if (etag) { c.style.background = ''; c.innerHTML = '<img alt="" src="/api/art?e=' + esc(etag) + '">'; return; }
  const h = hue(seed);
  c.textContent = seed ? seed.trim().charAt(0).toLocaleUpperCase('tr-TR') : '♪';
  c.style.background = seed ? 'linear-gradient(140deg,hsl(' + h + ' 45% 34%),hsl(' + (h + 50) % 360 + ' 50% 18%))' : '';
}
function seekUI() {
  const m = S.media, el = $('seek');
  if (!m || !(m.end > 0) || Date.now() < S.seekHold) return;
  let pos = m.pos + (m.status === 'Playing' ? (performance.now() - S.mediaAt) / 1000 : 0);
  pos = Math.min(pos, m.end);
  el.max = Math.round(m.end); el.value = Math.round(pos); el.disabled = !m.can_seek; slider(el);
  setText('elapsed', stamp(pos)); setText('duration', stamp(m.end));
}
$('seek').oninput = e => { S.seekHold = Date.now() + 1500; slider(e.target); setText('elapsed', stamp(+e.target.value)); };
$('seek').onchange = e => {
  const m = S.media; if (!m) return;
  m.pos = +e.target.value; S.mediaAt = performance.now(); S.seekHold = Date.now() + 1200;
  post('/api/media', {action: 'seek', pos: m.pos});
};
$('play').onclick = () => {
  if (S.media) { S.media.status = S.media.status === 'Playing' ? 'Paused' : 'Playing'; $('play').innerHTML = icon(S.media.status === 'Playing' ? 'pause' : 'play'); }
  post('/api/media', {action: 'toggle'});
};
$('prev').onclick = () => post('/api/media', {action: 'prev'});
$('next').onclick = () => post('/api/media', {action: 'next'});
$('mute').onclick = () => post('/api/media', {action: 'mute'});
let volT;
$('volume').oninput = e => {
  const v = +e.target.value; S.volHold = Date.now() + 1500; slider(e.target); setText('vol', v);
  clearTimeout(volT); volT = setTimeout(() => post('/api/media', {action: 'vol', level: v}), 90);
};

// ---------------------------------------------------------------- sistem sayfası
function renderProcs(p) {
  if (!p) return;
  const byRam = S.sort === 'ram', rows = (byRam ? p.by_mem : p.by_cpu) || [];
  $('procList').classList.toggle('ramSort', byRam);
  $('cpuSort').setAttribute('aria-pressed', String(!byRam)); $('ramSort').setAttribute('aria-pressed', String(byRam));
  const max = Math.max(byRam ? 1 : 2, ...rows.map(r => byRam ? r.mem_mb : r.cpu));
  const html = rows.map(r => {
    const v = byRam ? r.mem_mb : r.cpu;
    const txt = byRam ? (r.mem_mb >= 1024 ? (r.mem_mb / 1024).toFixed(1) + ' GB' : r.mem_mb + ' MB') : r.cpu.toFixed(1) + '%';
    return '<div class="proc"><span class="procName">' + esc(r.name) + '<small class="qty">×' + r.n + '</small></span><span class="bar"><i style="width:' + Math.max(2, 100 * v / max).toFixed(1) + '%"></i></span><span class="procVal">' + txt + '</span></div>';
  }).join('');
  if ($('procList').innerHTML !== html) $('procList').innerHTML = html;
}
$('cpuSort').onclick = () => { S.sort = localStorage.sort = 'cpu'; renderProcs(S.snap && S.snap.procs); };
$('ramSort').onclick = () => { S.sort = localStorage.sort = 'ram'; renderProcs(S.snap && S.snap.procs); };

function renderClaude(cc) {
  if (!cc) return;
  setText('ccSummary', (cc.active ?? 0) + ' aktif · ' + (cc.cli_processes ?? 0) + ' CLI');
  const rows = (cc.recent || []).slice(0, 3);
  const html = rows.length ? rows.map(r => {
    const [cls, label] = r.age_s < 20 ? ['active', 'çalışıyor'] : r.age_s < 120 ? ['recent', 'az önce']
      : ['', (r.age_s < 3600 ? Math.round(r.age_s / 60) + ' dk' : Math.round(r.age_s / 3600) + ' sa') + ' önce'];
    return '<div class="session"><span class="project">' + esc(r.project.split('/').pop()) + '<small class="code">' + esc(r.id.slice(0, 4)) + '</small></span><span class="status ' + cls + '">' + label + '</span></div>';
  }).join('') : '<div class="empty">Son 12 saatte oturum yok</div>';
  if ($('sessions').innerHTML !== html) $('sessions').innerHTML = html;
}

function renderDisks(ds) {
  if (!ds || !ds.length) return;
  const html = ds.slice(0, 3).map(d => '<div class="disk"><div class="diskLine"><b>' + esc(d.name) + '</b><span>' + (d.total_gb - d.used_gb) + ' GB boş · ' + d.total_gb + ' GB</span></div><div class="bar"><i style="width:' + d.pct + '%' + (d.pct > 90 ? ';background:var(--red)' : '') + '"></i></div></div>').join('');
  if ($('disks').innerHTML !== html) $('disks').innerHTML = html;
}

function renderShortcuts(list) {
  $('apps').innerHTML = list.map(s => '<button class="sysButton" data-id="' + esc(s.id) + '">' + icon(s.icon || 'launch', 'color:' + (s.color || 'var(--mint)')) + esc(s.label) + '</button>').join('');
  $('apps').onclick = async e => {
    const b = e.target.closest('button'); if (!b) return;
    const ok = await post('/api/shortcut', {id: b.dataset.id}); flash(b, ok);
    toast(b.textContent.trim() + (ok ? ' açılıyor' : ' açılamadı'));
  };
}

$('actions').innerHTML = [['lock', 'Kilitle', 'lock'], ['monitor', 'Ekranı kapat', 'screen_off'], ['moon', 'Gece modu', ''], ['full', 'Tam ekran', '']].map(([k, label, sys]) =>
  '<button class="sysButton" id="act-' + k + '" ' + (sys ? 'data-hold="' + sys + '" aria-label="' + label + ' için basılı tut"' : 'aria-pressed="false"') + '>' + icon(k) + label +
  (k === 'moon' ? '<span class="nightSub" id="nightSub"></span>' : '') + (sys ? '<span class="holdFill"></span>' : '') + '</button>').join('');
document.querySelectorAll('[data-hold]').forEach(b => {
  let timer = null, done = false;
  const stop = () => { clearTimeout(timer); timer = null; b.classList.remove('holding'); };
  const begin = () => {
    if (timer !== null) return; done = false; b.classList.add('holding');
    timer = setTimeout(async () => { done = true; stop(); const ok = await post('/api/sys', {action: b.dataset.hold}); flash(b, ok); toast(ok ? (b.dataset.hold === 'lock' ? 'Bilgisayar kilitlendi' : 'Ekran kapatıldı') : 'Komut gönderilemedi'); }, 950);
  };
  b.onpointerdown = e => { if (e.button !== 0) return; b.setPointerCapture(e.pointerId); begin(); };
  b.onpointermove = e => { if (timer === null) return; const r = b.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) stop(); };
  b.onpointercancel = b.onlostpointercapture = b.onblur = stop; b.onpointerup = stop; b.oncontextmenu = e => e.preventDefault();
  b.onclick = () => { if (!done) toast('Çalıştırmak için basılı tut'); };
});

// gece modu: oto (23–07) → açık → kapalı
function applyNight() {
  const h = new Date().getHours(), on = S.night === 'on' || (S.night === 'auto' && (h >= 23 || h < 7));
  $('app').classList.toggle('night', on);
  $('act-moon').setAttribute('aria-pressed', String(on));
  setText('nightSub', {auto: 'oto', on: 'açık', off: 'kapalı'}[S.night]);
}
$('act-moon').onclick = () => { S.night = localStorage.night = {auto: 'on', on: 'off', off: 'auto'}[S.night]; applyNight(); toast('Gece modu: ' + {auto: 'otomatik (23:00–07:00)', on: 'açık', off: 'kapalı'}[S.night]); };
$('act-full').onclick = async () => { try { if (!document.fullscreenElement) await document.documentElement.requestFullscreen({navigationUI: 'hide'}); else await document.exitFullscreen(); } catch { toast('Tam ekran bu pencerede kullanılamıyor'); } };
document.addEventListener('fullscreenchange', () => $('act-full').setAttribute('aria-pressed', String(!!document.fullscreenElement)));

// ---------------------------------------------------------------- veri akışı
function render(s) {
  S.last = Date.now(); S.snap = s;
  setText('hostName', (s.host || 'PC').toUpperCase());
  setText('hostPort', (s.host || 'PC').toUpperCase() + ':' + (location.port || 80));
  setText('uptime', dur(s.uptime_s));
  const b = s.battery; $('batBox').hidden = !b;
  if (b) setText('bat', '%' + b.pct + ' · ' + (b.ac ? (b.charging ? 'Şarj oluyor' : 'Fişte') : b.mins ? dur(b.mins * 60) : 'Pilde'));
  if (s.cpu != null) { push(hist.cpu, s.cpu); push(hist.mem, s.mem.pct); push(hist.gpu, (s.gpu || {}).load || 0); push(hist.rx, s.net.rx_kbs); push(hist.tx, s.net.tx_kbs); }
  drawMetrics(); renderMedia(s.media);
  if (S.page === 1) { renderProcs(s.procs); renderClaude(s.claude); renderDisks(s.disks); }
}

function connect() {
  if (S.es) S.es.close();
  const es = S.es = new EventSource('/api/stream');
  es.onmessage = e => { try { render(JSON.parse(e.data)); } catch (_) {} };
  es.onerror = async () => {
    if (es.readyState !== 2) return;            // tarayıcı kendisi yeniden deniyor
    const r = await fetch('/api/state').catch(() => null);
    if (r && r.status === 401) { showPair(); return; }
    setTimeout(connect, 3000);
  };
}

async function init() {
  const r = await fetch('/api/state').catch(() => null);
  if (r && r.status === 401) { showPair(); return; }
  if (!r || !r.ok) { setTimeout(init, 3000); return; }
  $('auth').hidden = true; $('app').inert = false;
  const st = await r.json();
  S.ncpu = st.ncpu || 0;
  if (st.hist) for (const k in hist) hist[k] = (st.hist[k] || []).slice(-N);
  renderShortcuts(st.shortcuts || []);
  if (st.snapshot && st.snapshot.mem) { render(st.snapshot); renderProcs(st.snapshot.procs); renderClaude(st.snapshot.claude); renderDisks(st.snapshot.disks); }
  connect();
}
// sistem sayfasına geçince hemen doldur
['sysTab'].forEach(id => $(id).addEventListener('click', () => { const s = S.snap; if (s) { renderProcs(s.procs); renderClaude(s.claude); renderDisks(s.disks); } }));
document.querySelector('.dot[data-page="1"]').addEventListener('click', () => $('sysTab').click());

// ---------------------------------------------------------------- eşleme (ilk giriş)
function showPair() {
  if (!$('auth').hidden) return;
  $('auth').hidden = false; $('app').inert = true; $('pairCode').focus();
}
$('pairCode').oninput = e => { e.target.value = e.target.value.replace(/\D/g, '').slice(0, 6); setText('pairMsg', ''); if (e.target.value.length === 6) $('pairForm').requestSubmit(); };
$('pairForm').onsubmit = async e => {
  e.preventDefault();
  const code = $('pairCode').value;
  if (code.length !== 6) { setText('pairMsg', '6 hane gir'); return; }
  setText('pairMsg', 'Kontrol ediliyor…');
  const r = await fetch('/api/pair', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Panel': '1'}, body: JSON.stringify({code})}).catch(() => null);
  if (r && r.ok) { location.replace('/'); return; }
  $('auth').classList.remove('bad'); void $('auth').offsetWidth; $('auth').classList.add('bad');
  setText('pairMsg', r ? 'Kod eşleşmedi ya da süresi doldu — PC\'de yeni kod al' : 'PC\'ye ulaşılamıyor');
  $('pairCode').select();
};

// ---------------------------------------------------------------- AMOLED koruması + ekranı açık tut
setInterval(() => { const r = () => Math.round(Math.random() * 6 - 3); $('app').style.transform = 'translate(' + r() + 'px,' + r() + 'px)'; }, 90000);
// HTTPS/localhost'ta Wake Lock; düz HTTP'de görünmez video akışı (en iyi çaba). Kesin çözüm: Android "Uyanık kal".
let wakeVideo = null;
async function keepAwake() {
  if (document.visibilityState !== 'visible') return;
  try { if ('wakeLock' in navigator) { await navigator.wakeLock.request('screen'); return; } } catch (_) {}
  if (wakeVideo || !HTMLCanvasElement.prototype.captureStream) return;
  const c = document.createElement('canvas'); c.width = c.height = 2; const ctx = c.getContext('2d');
  setInterval(() => { ctx.fillStyle = 'rgb(0,0,' + (Math.random() * 3 | 0) + ')'; ctx.fillRect(0, 0, 2, 2); }, 1000);
  wakeVideo = Object.assign(document.createElement('video'), {muted: true, playsInline: true, srcObject: c.captureStream(1)});
  wakeVideo.style.cssText = 'position:fixed;width:2px;height:2px;opacity:.01;pointer-events:none;left:0;top:0';
  document.body.append(wakeVideo);
  wakeVideo.play().catch(() => { wakeVideo.remove(); wakeVideo = null; });
}
addEventListener('pointerdown', keepAwake, {once: true});
document.addEventListener('visibilitychange', () => { if (document.visibilityState !== 'visible') return; keepAwake(); if (!S.es || S.es.readyState === 2) connect(); });
keepAwake();
if ('serviceWorker' in navigator && isSecureContext) navigator.serviceWorker.register('/sw.js').catch(() => {});

// ---------------------------------------------------------------- başlat
go(S.page === 1 ? 1 : 0);
setInterval(tick, 1000); setInterval(seekUI, 500);
tick(); renderMedia(null); init();
