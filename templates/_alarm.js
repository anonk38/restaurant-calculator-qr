/* Loud alarm for the Floor and Kitchen screens: a siren that rings for several seconds and repeats until someone taps "Stop".
   Browsers only allow sound after the person has tapped the page once, so a slim bar asks for that tap. */
(function (w) {
  'use strict';
  var AC = w.AudioContext || w.webkitAudioContext, ctx = null, enabled = true, ringing = false, nodes = null, endTimer = null, bar, gate, onStop = null;
  try { enabled = localStorage.getItem('al_on') !== '0'; } catch (e) {}
  var BELL = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>';

  function unlock() {
    try { ctx = ctx || new AC(); if (ctx.state === 'suspended') ctx.resume(); } catch (e) {}
    refresh();
  }
  function running() { return !!ctx && ctx.state === 'running'; }
  function refresh() { if (gate) gate.style.display = enabled && !running() ? 'flex' : 'none'; }

  function siren(sec) {
    var t = ctx.currentTime, a = ctx.createOscillator(), b = ctx.createOscillator(), g = ctx.createGain(), i;
    a.type = 'square'; b.type = 'sawtooth'; a.connect(g); b.connect(g); g.connect(ctx.destination);
    g.gain.setValueAtTime(0.0001, t); g.gain.linearRampToValueAtTime(0.8, t + 0.04);
    for (i = 0; i * 0.35 < sec; i++) { var f = i % 2 ? 720 : 1000; a.frequency.setValueAtTime(f, t + i * 0.35); b.frequency.setValueAtTime(f * 1.012, t + i * 0.35); }
    g.gain.setValueAtTime(0.8, t + sec - 0.06); g.gain.linearRampToValueAtTime(0.0001, t + sec);
    a.start(t); b.start(t); a.stop(t + sec + 0.05); b.stop(t + sec + 0.05);
    return { a: a, b: b, g: g };
  }

  function ring(label, sec) {
    if (!enabled) return;
    sec = sec || 10; unlock();
    if (ringing) { return; }
    if (running()) { try { nodes = siren(sec); } catch (e) { nodes = null; } }
    ringing = true;
    if (bar) { bar.querySelector('.al-t').textContent = label || 'New alert'; bar.style.display = 'flex'; }
    if (navigator.vibrate) { var p = [], k; for (k = 0; k < sec; k++) p.push(450, 250); navigator.vibrate(p); }
    clearTimeout(endTimer); endTimer = setTimeout(function () { quiet(); }, sec * 1000 + 100);
  }
  function quiet() {
    ringing = false; clearTimeout(endTimer);
    if (nodes) { try { nodes.g.gain.cancelScheduledValues(ctx.currentTime); nodes.g.gain.setValueAtTime(0.0001, ctx.currentTime); nodes.a.stop(); nodes.b.stop(); } catch (e) {} nodes = null; }
    if (navigator.vibrate) navigator.vibrate(0);
    if (bar) bar.style.display = 'none';
  }
  function stop() { var was = ringing; quiet(); if (was && onStop) onStop(); }

  function init(o) {
    onStop = (o && o.onStop) || null;
    var st = document.createElement('style');
    st.textContent = '.al-bar,.al-gate{position:fixed;left:0;right:0;z-index:200;display:none;align-items:center;gap:12px;justify-content:center;padding:10px 14px;padding-top:calc(10px + env(safe-area-inset-top,0px));font:inherit;font-weight:700}' +
      '.al-bar{top:0;background:#b91c1c;color:#fff;animation:alp .6s steps(2,start) infinite}@keyframes alp{50%{background:#7f1d1d}}' +
      '.al-bar button{min-height:46px;padding:0 1.2rem;border-radius:10px;border:2px solid #fff;background:#fff;color:#b91c1c;font:inherit;font-weight:800;cursor:pointer}' +
      '.al-gate{bottom:0;background:#fbbf24;color:#1a0e06;padding-bottom:calc(10px + env(safe-area-inset-bottom,0px))}.al-gate button{min-height:44px;padding:0 1rem;border-radius:10px;border:0;background:#1a0e06;color:#fff;font:inherit;font-weight:700;cursor:pointer}' +
      '@media (prefers-reduced-motion:reduce){.al-bar{animation:none}}';
    document.head.appendChild(st);
    bar = document.createElement('div'); bar.className = 'al-bar'; bar.setAttribute('role', 'alert');
    bar.innerHTML = BELL + '<span class="al-t"></span><button type="button">Stop alarm</button>';
    bar.querySelector('button').onclick = stop;
    gate = document.createElement('div'); gate.className = 'al-gate';
    gate.innerHTML = BELL + '<span>Tap to turn on the alarm sound &middot; শব্দ চালু করতে ট্যাপ করুন</span><button type="button">Turn on</button>';
    gate.querySelector('button').onclick = function () { unlock(); };
    document.body.appendChild(bar); document.body.appendChild(gate);
    ['pointerdown', 'keydown', 'touchstart'].forEach(function (ev) { document.addEventListener(ev, unlock, { passive: true }); });
    setInterval(refresh, 1500); refresh();
  }
  function toggle() { enabled = !enabled; try { localStorage.setItem('al_on', enabled ? '1' : '0'); } catch (e) {} if (!enabled) quiet(); else { unlock(); } refresh(); return enabled; }
  w.Alarm = { ready: function () { return enabled && running(); }, init: init, ring: ring, stop: stop, toggle: toggle, enabled: function () { return enabled; }, ringing: function () { return ringing; }, unlock: unlock };
})(window);
