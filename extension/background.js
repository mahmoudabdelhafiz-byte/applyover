// ApplyOver extension — background service worker.
// Picks up applications you approved in the dashboard, opens them, fills them, and (for known ATS forms)
// submits them. LinkedIn: fills every step, then waits for YOUR click on "Submit application".

const KNOWN_ATS = ['greenhouse', 'lever', 'ashby', 'workable'];
const sleep = ms => new Promise(r => setTimeout(r, ms));
let busy = false;

async function cfg() {
  const c = await chrome.storage.local.get(['server', 'token', 'auto']);
  return {server: (c.server || '').replace(/\/+$/, ''), token: c.token || '', auto: c.auto !== false};
}
async function api(path, opt = {}) {
  const {server, token} = await cfg();
  if (!server || !token) throw new Error('not connected');
  const r = await fetch(server + path, {...opt, headers: {'X-Ext-Token': token, ...(opt.body && !(opt.body instanceof FormData) ? {'Content-Type': 'application/json'} : {}), ...(opt.headers || {})}});
  if (!r.ok) { let m = r.statusText; try { m = (await r.json()).detail; } catch {} throw new Error(m); }
  return r;
}
const getJSON = async (p, opt) => (await api(p, opt)).json();
const postJSON = (p, body) => getJSON(p, {method: 'POST', body: JSON.stringify(body || {})});

async function getCv() {
  const r = await api('/api/ext/cv');
  const buf = new Uint8Array(await r.arrayBuffer());
  let bin = ''; for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
  return {name: r.headers.get('X-CV-Name') || 'CV.pdf', type: r.headers.get('Content-Type') || 'application/pdf', b64: btoa(bin)};
}

function waitLoaded(tabId, timeout = 45000) {
  return new Promise(resolve => {
    const done = () => { chrome.tabs.onUpdated.removeListener(fn); clearTimeout(t); resolve(); };
    const fn = (id, info) => { if (id === tabId && info.status === 'complete') done(); };
    const t = setTimeout(done, timeout);
    chrome.tabs.onUpdated.addListener(fn);
    chrome.tabs.get(tabId).then(tab => { if (tab.status === 'complete') done(); }).catch(done);
  });
}
async function run(tabId, fnName, arg) {
  await chrome.scripting.executeScript({target: {tabId}, files: ['filler.js']});
  const [res] = await chrome.scripting.executeScript({target: {tabId}, func: (n, a) => window.__AS[n](a), args: [fnName, arg ?? null]});
  return res && res.result;
}
async function screenshot(tab, matchId) {
  try {
    await chrome.tabs.update(tab.id, {active: true});
    const url = await chrome.tabs.captureVisibleTab(tab.windowId, {format: 'png'});
    const blob = await (await fetch(url)).blob();
    const fd = new FormData(); fd.append('match_id', String(matchId)); fd.append('file', blob, 'shot.png');
    await api('/api/ext/screenshot', {method: 'POST', body: fd});
  } catch (e) { /* screenshots are best effort */ }
}
async function report(matchId, status, note) {
  await postJSON('/api/ext/result', {match_id: matchId, status, note: note || null});
}

function formUrl(m) {
  const u = m.apply_url || m.url;
  if (m.apply_type === 'lever' && !/\/apply\/?$/.test(u)) return u.replace(/\/+$/, '') + '/apply';
  if (m.apply_type === 'ashby' && !u.includes('/application')) return u.replace(/\/+$/, '') + '/application';
  return u;
}

async function applyForm(tab, m, ctx, me) {
  let st = await run(tab.id, 'status');
  if (!st.hasForm) { await run(tab.id, 'openApply'); await sleep(2500); await waitLoaded(tab.id); st = await run(tab.id, 'status'); }
  if (st.password && !st.hasForm) return ['needs_you', 'This site needs you to sign in — finish the application in the open tab'];
  const r = await run(tab.id, 'fill', ctx);
  const known = KNOWN_ATS.includes(m.apply_type);
  const blockers = [];
  if (r.unresolved.length) blockers.push('Please answer: ' + r.unresolved.slice(0, 5).join('; '));
  if (r.status.captcha) blockers.push('CAPTCHA');
  if (known && me.auto_submit_known_ats && !blockers.length) {
    await run(tab.id, 'submit'); await sleep(6000); await waitLoaded(tab.id, 15000);
    const after = await run(tab.id, 'status');
    if (after.confirmed || /thank|confirm|success/i.test(after.url)) return ['applied', ''];
    if (after.captcha) blockers.push('CAPTCHA');
    else blockers.push('No confirmation after submit — please check the tab');
  }
  return ['needs_you', blockers.join(' · ') || 'Filled — review and click Submit in the open tab'];
}

async function applyLinkedIn(tab, ctx) {
  for (let i = 0; i < 14; i++) {
    const r = await run(tab.id, 'linkedinStep', ctx);
    if (r.state === 'already') return ['applied', 'Already applied on LinkedIn'];
    if (r.state === 'no_easy_apply') return ['needs_you', 'No Easy Apply — this company applies on its own site'];
    if (r.state === 'review') return ['needs_you', 'Easy Apply filled — review and click "Submit application"'];
    if (r.state === 'error') return ['needs_you', 'LinkedIn asked something I could not answer — please complete it'];
    if (r.state === 'stuck') break;
    await sleep(1800);
  }
  return ['needs_you', 'Easy Apply stopped unexpectedly — please check the tab'];
}

async function applyOne(m, me, cv) {
  const tab = await chrome.tabs.create({url: m.apply_type === 'linkedin' ? m.url : formUrl(m), active: true});
  await waitLoaded(tab.id); await sleep(2500);
  const ctx = {profile: me.profile, letter: m.cover_letter || '', cv, ask: true, match_id: m.id};
  let status, note;
  try {
    if (m.apply_type === 'linkedin') {
      const li = await run(tab.id, 'status');
      if (/login|authwall|signup/.test(li.url)) [status, note] = ['needs_you', 'Sign in to LinkedIn in this browser, then press Retry'];
      else [status, note] = await applyLinkedIn(tab, ctx);
    } else {
      [status, note] = await applyForm(tab, m, ctx, me);
    }
  } catch (e) { [status, note] = ['needs_you', 'Could not fill this page automatically: ' + String(e.message || e).slice(0, 200)]; }
  await screenshot(tab, m.id);
  await report(m.id, status, note);
  if (status === 'needs_you') await watch(tab.id, m.id);
  else if (status === 'applied') chrome.tabs.remove(tab.id).catch(() => {});
  return status;
}

// Tabs waiting for the user to finish: when a confirmation appears, mark the job applied.
async function watch(tabId, matchId) {
  const {watching = {}} = await chrome.storage.session.get('watching');
  watching[tabId] = {matchId, until: Date.now() + 20 * 60 * 1000};
  await chrome.storage.session.set({watching});
}
chrome.tabs.onUpdated.addListener(async (tabId, info) => {
  if (info.status !== 'complete') return;
  const {watching = {}} = await chrome.storage.session.get('watching');
  const w = watching[tabId]; if (!w) return;
  if (Date.now() > w.until) { delete watching[tabId]; return chrome.storage.session.set({watching}); }
  await sleep(1500);
  try {
    const st = await run(tabId, 'status');
    if (st.confirmed) { await report(w.matchId, 'applied', ''); delete watching[tabId]; await chrome.storage.session.set({watching}); }
  } catch {}
});
chrome.tabs.onRemoved.addListener(async tabId => {
  const {watching = {}} = await chrome.storage.session.get('watching');
  if (watching[tabId]) { delete watching[tabId]; await chrome.storage.session.set({watching}); }
});

async function processQueue() {
  if (busy) return {skipped: 'busy'};
  busy = true;
  const out = {applied: 0, needs_you: 0};
  try {
    const me = await getJSON('/api/ext/me');
    let cv = null;
    for (let i = 0; i < 20; i++) {
      const {match, reason} = await postJSON('/api/ext/claim');
      if (!match) { if (reason) out.reason = reason; break; }
      cv = cv || await getCv();
      const s = await applyOne(match, me, cv);
      out[s] = (out[s] || 0) + 1;
      await sleep(4000);
    }
  } catch (e) { out.error = String(e.message || e); }
  finally { busy = false; }
  await chrome.storage.local.set({lastRun: {at: Date.now(), ...out}});
  return out;
}

// "Fill this page" — any application form the user has open.
async function fillCurrent(tabId) {
  const me = await getJSON('/api/ext/me');
  const cv = me.has_cv ? await getCv() : null;
  return run(tabId, 'fill', {profile: me.profile, letter: '', cv, ask: true});
}

// "Save this job" — send the open job page to the dashboard.
async function saveCurrent(tabId) {
  const [{result}] = await chrome.scripting.executeScript({target: {tabId}, func: () => {
    const q = s => (document.querySelector(s) || {}).innerText || '';
    const title = q('h1') || document.title;
    const company = q('.job-details-jobs-unified-top-card__company-name, .topcard__org-name-link, [data-automation-id="job-company"], .company, .employer') ||
                    (document.querySelector('meta[property="og:site_name"]') || {}).content || '';
    const loc = q('.job-details-jobs-unified-top-card__bullet, .topcard__flavor--bullet, [data-automation-id="job-location"], .location') || '';
    const main = document.querySelector('.jobs-description, .show-more-less-html__markup, #job-details, article, main') || document.body;
    return {url: window.location.href, title: title.trim().slice(0, 200), company: company.trim().slice(0, 120),
            location: String(loc).trim().slice(0, 120), description: main.innerText.slice(0, 20000)};
  }});
  return postJSON('/api/ext/save-job', result);
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  (async () => {
    try {
      if (msg.type === 'answer') return reply(await postJSON('/api/ext/answer', {question: msg.question, options: msg.options || [], match_id: msg.match_id || null}));
      if (msg.type === 'run') return reply(await processQueue());
      if (msg.type === 'fill') return reply(await fillCurrent(msg.tabId));
      if (msg.type === 'save') return reply(await saveCurrent(msg.tabId));
      reply({error: 'unknown'});
    } catch (e) { reply({error: String(e.message || e)}); }
  })();
  return true; // async reply
});

chrome.alarms.create('tick', {periodInMinutes: 1});
chrome.alarms.onAlarm.addListener(async a => {
  if (a.name !== 'tick') return;
  const c = await cfg();
  if (c.server && c.token && c.auto) processQueue();
});


// ---------------------------------------------------------------- one-click connect from applyover.com
// Only pages listed in manifest "externally_connectable" (https://applyover.com) can send these messages.
// The server address is taken from the sender's origin, never from the message, so another site can't redirect it.
const TRUSTED = ['https://applyover.com'];
chrome.runtime.onMessageExternal.addListener((msg, sender, reply) => {
  const origin = sender.origin || (sender.url ? new URL(sender.url).origin : '');
  if (!TRUSTED.includes(origin) || !msg || typeof msg !== 'object') { reply({error: 'not allowed'}); return; }
  (async () => {
    const c = await chrome.storage.local.get(['server', 'token']);
    if (msg.type === 'ping') return reply({installed: true, version: chrome.runtime.getManifest().version,
                                           connected: !!(c.token && c.server === origin)});
    if (msg.type === 'connect' && typeof msg.token === 'string' && /^asx_[A-Za-z0-9_-]{10,}$/.test(msg.token)) {
      await chrome.storage.local.set({server: origin, token: msg.token, auto: true});
      return reply({ok: true});
    }
    if (msg.type === 'disconnect') { await chrome.storage.local.remove(['token']); return reply({ok: true}); }
    reply({error: 'unknown message'});
  })();
  return true; // keep the channel open for the async reply
});

// After installing from the store, open the dashboard so the user can click "Connect"
chrome.runtime.onInstalled.addListener(d => {
  if (d.reason === 'install') chrome.tabs.create({url: 'https://applyover.com/app?ext=installed#settings'});
});
