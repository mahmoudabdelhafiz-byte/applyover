// ApplyOver home-page demo: CV → matches → letter → applied. Loops; pauses off-screen; respects reduced motion.
(() => {
  const stage = document.querySelector('.stage');
  if (!stage) return;
  const steps = [...stage.querySelectorAll('.steps li')];
  const typed = stage.querySelector('.typed');
  const letter = typed ? typed.dataset.text : '';
  const btn = stage.querySelector('.ctl');
  const DUR = [3200, 3200, 4200, 4200];
  let step = 1, timer = null, typer = null, playing = true, visible = true;

  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  function show(n) {
    step = n;
    stage.dataset.step = String(n);
    steps.forEach((li, i) => li.classList.toggle('on', i === n - 1));
    clearInterval(typer);
    if (n === 3 && typed) {
      let i = 0;
      typed.textContent = '';
      typer = setInterval(() => {
        i += 2;
        typed.textContent = letter.slice(0, i);
        if (i >= letter.length) clearInterval(typer);
      }, 28);
    }
  }
  function next() {
    clearTimeout(timer);
    if (!playing || !visible) return;
    timer = setTimeout(() => { show(step % 4 + 1); next(); }, DUR[step - 1]);
  }
  function setPlaying(p) {
    playing = p;
    if (btn) {
      btn.setAttribute('aria-pressed', String(!p));
      btn.setAttribute('aria-label', p ? btn.dataset.pause : btn.dataset.play);
    }
    if (p) next(); else clearTimeout(timer);
  }

  if (reduce) {               // no motion: show the final, most meaningful frame with everything filled in
    stage.classList.add('rm');
    show(4);
    if (typed) typed.textContent = letter;
    if (btn) btn.hidden = true;
    return;
  }
  show(1);
  next();
  if (btn) btn.addEventListener('click', () => setPlaying(!playing));
  steps.forEach((li, i) => li.addEventListener('click', () => { show(i + 1); setPlaying(false); }));
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible && playing) next(); else clearTimeout(timer); })
    .observe(stage);
  document.addEventListener('visibilitychange', () => { visible = !document.hidden; if (visible && playing) next(); });
})();
