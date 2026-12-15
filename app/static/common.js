// Shared helpers for ApplyOver pages
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const scoreCls = s => s >= 75 ? 's-hi' : s >= 55 ? 's-md' : 's-lo';

async function api(url, opt = {}) {
  const r = await fetch(url, {headers: {'Content-Type': 'application/json'}, credentials: 'same-origin', ...opt});
  if (r.status === 401 && !url.includes('/auth/')) { location.href = '/login'; throw new Error('login'); }
  const ct = r.headers.get('content-type') || '';
  const data = ct.includes('json') ? await r.json() : await r.text();
  if (!r.ok) throw new Error((data && data.detail) || 'Something went wrong');
  return data;
}
const post = (url, body) => api(url, {method: 'POST', body: JSON.stringify(body || {})});
const put = (url, body) => api(url, {method: 'PUT', body: JSON.stringify(body || {})});
const patch = (url, body) => api(url, {method: 'PATCH', body: JSON.stringify(body || {})});
const del = url => api(url, {method: 'DELETE'});

function toast(m) {
  let t = $('#toast');
  if (!t) { t = document.createElement('div'); t.id = 'toast'; t.className = 'toast'; document.body.appendChild(t); }
  t.textContent = m; t.style.display = 'block'; clearTimeout(t._h); t._h = setTimeout(() => t.style.display = 'none', 3800);
}
async function guarded(fn) { try { return await fn(); } catch (e) { if (e.message !== 'login') toast(e.message); } }

// Barmageyat promotions
async function renderAd(placement, el, style = 'banner') {
  if (!el) return;
  try {
    const {ad} = await api('/api/ads/' + placement);
    if (!ad) { el.innerHTML = ''; return; }
    el.innerHTML = style === 'banner'
      ? `<div class="banner">${ad.image ? `<img src="${esc(ad.image)}" alt="">` : ''}
          <div style="flex:1"><div class="ad-label">${esc(ad.product || 'Barmageyat')} · Sponsored</div>
          <b>${esc(ad.title)}</b><div class="small muted">${esc(ad.body || '')}</div></div>
          <a class="btn" href="${esc(ad.href)}" target="_blank" rel="noopener">${esc(ad.cta)}</a></div>`
      : `<div class="adcard">${ad.image ? `<img src="${esc(ad.image)}" alt="">` : ''}
          <div class="small muted">${esc(ad.product || 'Barmageyat')} · Sponsored</div><b>${esc(ad.title)}</b>
          <div class="small">${esc(ad.body || '')}</div>
          <div style="margin-top:8px"><a class="btn small" href="${esc(ad.href)}" target="_blank" rel="noopener">${esc(ad.cta)}</a></div></div>`;
  } catch { el.innerHTML = ''; }
}

async function logout() { await post('/api/auth/logout'); location.href = '/'; }
