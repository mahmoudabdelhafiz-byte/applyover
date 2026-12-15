// ApplyOver form filler — injected into application pages by the extension.
// Exposes window.__AS = {fill, submit, status, linkedinStep}.
(() => {
  if (window.__AS) return;

  const clean = t => (t || '').replace(/\s+/g, ' ').trim().slice(0, 300);
  const visible = el => {
    if (el.type === 'file') return true;
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  function labelOf(el) {
    if (el.id) { const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`); if (l && clean(l.innerText)) return clean(l.innerText); }
    const wrap = el.closest('label'); if (wrap && clean(wrap.innerText)) return clean(wrap.innerText);
    if (el.getAttribute('aria-label')) return clean(el.getAttribute('aria-label'));
    const lb = el.getAttribute('aria-labelledby');
    if (lb) { const t = lb.split(' ').map(i => (document.getElementById(i) || {}).innerText || '').join(' '); if (clean(t)) return clean(t); }
    const fs = el.closest('fieldset'); if (fs && fs.querySelector('legend')) return clean(fs.querySelector('legend').innerText);
    let p = el.parentElement;
    for (let i = 0; i < 4 && p; i++, p = p.parentElement) {
      const l = p.querySelector('label, .label, .application-label, legend');
      if (l && clean(l.innerText)) return clean(l.innerText);
    }
    return clean(el.placeholder || el.name || el.id);
  }
  function groupLabel(el) {
    const g = el.closest('fieldset, [role=radiogroup], [role=group]');
    if (g) { const l = g.querySelector('legend, .label, label'); if (l) return clean(l.innerText); }
    return labelOf(el);
  }
  const isRequired = (el, label) => el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(label || '');

  const first = p => (p.full_name || '').split(' ')[0] || '';
  const last = p => (p.full_name || '').split(' ').slice(1).join(' ');
  const RULES = [
    [/first\s*name|given name|forename/i, p => first(p)],
    [/last\s*name|surname|family name/i, p => last(p)],
    [/^(full\s*)?name\b|your name|legal name/i, p => p.full_name],
    [/e-?mail/i, p => p.email],
    [/phone|mobile|telephone|whatsapp/i, p => p.phone],
    [/linkedin/i, p => p.linkedin_url],
    [/github/i, p => p.github_url],
    [/website|portfolio|personal (site|url)/i, p => p.website || p.linkedin_url],
    [/current (company|employer)|^company$|organi[sz]ation/i, p => p.current_company],
    [/current (job )?title|current (role|position)/i, p => (p.titles || [])[0]],
    [/years of (professional )?experience|total experience|how many years/i, p => p.years_experience],
    [/(salary|compensation|pay).*(expect|desired|requirement)|expected (salary|ctc)/i, p => p.expected_salary],
    [/current (salary|ctc)/i, p => p.current_salary],
    [/notice period|when can you start|start date|availability/i, p => p.notice_period || p.availability],
    [/nationality|citizenship/i, p => p.nationality],
    [/(city|location|address|where are you based|country of residence)/i, p => p.location],
    [/sponsor|visa/i, p => p.needs_sponsorship],
    [/relocat/i, p => p.willing_to_relocate],
    [/cover letter|why .*(interested|join|this role)|additional information|message to/i, (p, ctx) => ctx.letter],
    [/how did you hear|referr/i, () => 'Job board'],
  ];
  const CONSENT = /agree|consent|privacy|terms|acknowledge|certify|confirm that/i;

  function ruleValue(label, ctx) {
    const l = (label || '').replace(/\*/g, '').trim();
    for (const [re, get] of RULES) if (re.test(l)) { const v = get(ctx.profile || {}, ctx); return v == null || v === '' ? null : String(v); }
    return null;
  }
  async function ask(question, options, ctx) {
    if (!ctx.ask) return null;
    try { const r = await chrome.runtime.sendMessage({type: 'answer', question, options, match_id: ctx.match_id}); return r && r.answer; }
    catch { return null; }
  }
  function bestOption(ans, options) {
    if (!ans || !options.length) return null;
    const a = String(ans).toLowerCase().trim();
    return options.find(o => o.toLowerCase() === a) || options.find(o => a.includes(o.toLowerCase()) || o.toLowerCase().includes(a))
      || (/^(yes|no)\b/.test(a) ? options.find(o => o.toLowerCase().startsWith(a.slice(0, a.startsWith('no') ? 2 : 3))) : null) || null;
  }
  function setValue(el, v) {
    const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, v); // works with React-controlled inputs
    ['input', 'change', 'blur'].forEach(t => el.dispatchEvent(new Event(t, {bubbles: true})));
  }
  function setSelect(el, text) {
    const opt = [...el.options].find(o => clean(o.text) === text); if (!opt) return false;
    el.value = opt.value; el.dispatchEvent(new Event('change', {bubbles: true})); return true;
  }
  function setFile(el, file) {
    const dt = new DataTransfer(); dt.items.add(file); el.files = dt.files;
    ['input', 'change'].forEach(t => el.dispatchEvent(new Event(t, {bubbles: true})));
  }
  function b64File(f) {
    if (!f) return null;
    const bin = atob(f.b64), u8 = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    return new File([u8], f.name, {type: f.type || 'application/octet-stream'});
  }

  async function fill(ctx) {
    const fields = [...document.querySelectorAll('input, textarea, select')].filter(el => {
      const t = (el.type || el.tagName).toLowerCase();
      return !['hidden', 'submit', 'button', 'image', 'reset', 'search'].includes(t) && !el.disabled && visible(el);
    });
    const cv = b64File(ctx.cv), letterFile = ctx.letter ? new File([ctx.letter], 'Cover letter.txt', {type: 'text/plain'}) : null;
    let filled = 0, resumeDone = false;
    const unresolved = [], groupsDone = new Set();
    for (const el of fields) {
      const type = (el.type || el.tagName).toLowerCase(), label = labelOf(el), req = isRequired(el, label);
      try {
        if (type === 'file') {
          if (/cover/i.test(label) && letterFile) { setFile(el, letterFile); filled++; }
          else if (!resumeDone && cv) { setFile(el, cv); filled++; resumeDone = true; }
          continue;
        }
        if (type === 'checkbox' || type === 'radio') {
          const group = groupLabel(el);
          if (type === 'checkbox' && CONSENT.test(labelOf(el))) { if (!el.checked) { el.click(); filled++; } continue; }
          if (groupsDone.has(group)) continue;
          groupsDone.add(group);
          const peers = fields.filter(x => x.type === type && groupLabel(x) === group);
          const opts = peers.map(labelOf);
          let ans = ruleValue(group, ctx) || await ask(group, opts, ctx);
          const pick = bestOption(ans, opts);
          if (pick) { const t = peers[opts.indexOf(pick)]; if (!t.checked) t.click(); filled++; }
          else if (req || peers.some(x => x.required)) unresolved.push(group);
          continue;
        }
        if (el.value && el.tagName !== 'SELECT') continue;
        let ans = ruleValue(label, ctx);
        if (!ans && label.length > 3 && (req || el.tagName === 'SELECT' || el.tagName === 'TEXTAREA'))
          ans = await ask(label, el.tagName === 'SELECT' ? [...el.options].map(o => clean(o.text)).filter(Boolean) : [], ctx);
        if (el.tagName === 'SELECT') {
          const pick = bestOption(ans, [...el.options].map(o => clean(o.text)).filter(Boolean));
          if (pick && setSelect(el, pick)) filled++; else if (req) unresolved.push(label);
          continue;
        }
        if (ans) {
          if (type === 'number') ans = (String(ans).match(/\d+(\.\d+)?/) || [''])[0];
          if (ans) { setValue(el, ans); filled++; continue; }
        }
        if (req) unresolved.push(label);
      } catch (e) { if (req) unresolved.push(label); }
    }
    return {filled, unresolved: [...new Set(unresolved)], status: status()};
  }

  const CONFIRM = /thank you for (applying|your application)|application (has been |was )?(received|submitted|sent)|we('ve| have) received your application|successfully (applied|submitted)|your application was sent/i;
  function status() {
    const captcha = [...document.querySelectorAll("iframe[src*='hcaptcha'],iframe[src*='recaptcha'],iframe[src*='turnstile'],iframe[title*='captcha' i]")].some(visible);
    const text = (document.body && document.body.innerText || '').slice(0, 30000);
    return {captcha, confirmed: CONFIRM.test(text), password: !!document.querySelector('input[type=password]'),
            hasForm: !!document.querySelector('input[type=file], input[type=email]'), url: location.href};
  }
  function clickByText(re) {
    const els = [...document.querySelectorAll('button, a, input[type=submit], [role=button]')].filter(visible);
    const el = els.find(e => re.test(clean(e.innerText || e.value || e.getAttribute('aria-label'))));
    if (el) { el.click(); return true; }
    return false;
  }
  function openApply() { return clickByText(/^\s*(apply|apply now|apply for this (job|position|role)|i'?m interested)\s*$/i); }
  function submit() {
    if (clickByText(/^(submit( application)?|send application|apply)$/i)) return true;
    const b = document.querySelector('button[type=submit], input[type=submit]'); if (b) { b.click(); return true; }
    return false;
  }

  // LinkedIn Easy Apply: one step at a time; never clicks the final "Submit application".
  async function linkedinStep(ctx) {
    const modal = document.querySelector('.jobs-easy-apply-modal, [data-test-modal], .artdeco-modal');
    if (!modal) {
      const btn = document.querySelector('button.jobs-apply-button, button[aria-label*="Easy Apply"]');
      if (!btn) return {state: /applied/i.test(document.body.innerText.slice(0, 5000)) ? 'already' : 'no_easy_apply'};
      btn.click(); return {state: 'opened'};
    }
    const r = await fill(ctx);
    if (document.querySelector('button[aria-label*="Submit application"]')) {
      const follow = document.querySelector('input[id*="follow-company"]'); if (follow && follow.checked) follow.click();
      return {state: 'review', ...r};
    }
    if (document.querySelector('.artdeco-inline-feedback--error')) return {state: 'error', ...r};
    const next = document.querySelector('button[aria-label*="Continue to next step"], button[aria-label*="Review your application"]');
    if (next) { next.click(); return {state: 'next', ...r}; }
    return {state: 'stuck', ...r};
  }

  window.__AS = {fill, submit, status, openApply, linkedinStep};
})();
