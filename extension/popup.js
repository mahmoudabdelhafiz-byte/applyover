const root = document.getElementById('root');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const send = msg => chrome.runtime.sendMessage(msg);
const say = (t, err) => { const m = document.getElementById('msg'); if (m) { m.className = 'msg' + (err ? ' err' : ''); m.textContent = t; } };

async function store() { return chrome.storage.local.get(['server', 'token', 'auto', 'lastRun']); }

async function me(s) {
  const r = await fetch(s.server.replace(/\/+$/, '') + '/api/ext/me', {headers: {'X-Ext-Token': s.token}});
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || 'Could not connect');
  return r.json();
}

function connectView(s, error) {
  document.getElementById('who').textContent = '';
  root.innerHTML = `<p>Connect the extension to your ApplyOver account.</p>
    <button id="site">Open ApplyOver and connect</button>
    <p class="muted">Sign in, then click <b>Connect extension</b>. That's it.</p>
    <details><summary class="muted" style="cursor:pointer">Use a connection code instead</summary>
    <label class="muted">ApplyOver address</label><input id="server" placeholder="https://applyover.com" value="${esc(s.server || 'https://applyover.com')}">
    <label class="muted">Connection code</label><input id="token" placeholder="asx_…">
    <button id="go" class="g">Connect with code</button></details><div id="msg"></div>`;
  if (error) say(error, true);
  document.getElementById('site').onclick = () => chrome.tabs.create({url: 'https://applyover.com/app#settings'});
  document.getElementById('go').onclick = async () => {
    const server = document.getElementById('server').value.trim().replace(/\/+$/, ''), token = document.getElementById('token').value.trim();
    try {
      await me({server, token});
      await chrome.storage.local.set({server, token, auto: true});
      render();
    } catch (e) { say(e.message || 'Could not connect', true); }
  };
}

async function render() {
  const s = await store();
  if (!s.server || !s.token) return connectView(s);
  let info;
  try { info = await me(s); } catch (e) { return connectView(s, e.message); }
  document.getElementById('who').textContent = info.email;
  const last = s.lastRun ? `Last run ${new Date(s.lastRun.at).toLocaleTimeString()}: ${s.lastRun.applied || 0} applied, ${s.lastRun.needs_you || 0} need you${s.lastRun.reason ? ' · ' + s.lastRun.reason : ''}` : '';
  root.innerHTML = `
    <div class="stat"><span>Approved, waiting</span><b>${info.queue}</b></div>
    <div class="stat"><span>Applied today</span><b>${info.applied_today} / ${info.daily_limit}</b></div>
    ${info.has_cv ? '' : '<p class="err" style="font-size:13px">Upload your CV in the dashboard first.</p>'}
    <label class="sw"><input type="checkbox" id="auto" ${s.auto !== false ? 'checked' : ''}> Apply to approved jobs automatically</label>
    <button id="run">🚀 Apply to approved jobs now</button>
    <div class="row"><button class="g" id="fill">✍️ Fill this page</button><button class="g" id="save">⭐ Save this job</button></div>
    <button class="g" id="dash">Open dashboard</button>
    <div id="msg"></div><p class="muted">${esc(last)}</p><div id="ad"></div>
    <p class="muted" style="text-align:right"><a href="#" id="disc">Disconnect</a></p>`;
  document.getElementById('auto').onchange = e => chrome.storage.local.set({auto: e.target.checked});
  document.getElementById('run').onclick = async () => { say('Applying… keep this browser open.'); const r = await send({type: 'run'});
    say(r.error ? r.error : `Done: ${r.applied || 0} applied, ${r.needs_you || 0} need you${r.reason ? ' · ' + r.reason : ''}`, !!r.error); };
  const tab = async () => (await chrome.tabs.query({active: true, currentWindow: true}))[0];
  document.getElementById('fill').onclick = async () => { say('Filling…'); const r = await send({type: 'fill', tabId: (await tab()).id});
    say(r.error ? r.error : `Filled ${r.filled} fields${r.unresolved.length ? ' · please answer: ' + r.unresolved.slice(0, 3).join('; ') : ''}`, !!r.error); };
  document.getElementById('save').onclick = async () => { say('Saving…'); const r = await send({type: 'save', tabId: (await tab()).id});
    say(r.error ? r.error : 'Saved — a tailored cover letter is ready in your dashboard', !!r.error); };
  document.getElementById('dash').onclick = () => chrome.tabs.create({url: info.dashboard});
  document.getElementById('disc').onclick = async e => { e.preventDefault(); await chrome.storage.local.remove(['token']); render(); };
  try {
    const r = await fetch(s.server + '/api/ext/ad', {headers: {'X-Ext-Token': s.token}});
    const {ad} = await r.json();
    if (ad) document.getElementById('ad').innerHTML = `<div class="ad"><div class="muted">${esc(ad.product || 'Barmageyat')} · Sponsored</div>
      <b>${esc(ad.title)}</b><div>${esc(ad.body || '')}</div><a href="${esc(s.server + ad.href)}" target="_blank">${esc(ad.cta)} →</a></div>`;
  } catch {}
}
render();

// refresh when the website connects us while the popup is open
chrome.storage.onChanged.addListener((ch, area) => { if (area === 'local' && ch.token) render(); });
