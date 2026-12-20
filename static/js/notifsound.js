(function () {
  var cfg = window.LINEUP_NOTIF || {};
  var soundUrl = cfg.soundUrl || '';
  var pollUrl = cfg.pollUrl || '';
  var ctx = null, buffer = null, loading = null, busy = false;
  function getCtx() {
    var C = window.AudioContext || window.webkitAudioContext;
    if (!C) return null;
    if (!ctx) { try { ctx = new C(); } catch (e) { return null; } }
    return ctx;
  }
  function preload() {
    if (!soundUrl || buffer) return Promise.resolve(buffer);
    if (loading) return loading;
    var c = getCtx(); if (!c) return Promise.resolve(null);
    loading = fetch(soundUrl, { credentials: 'same-origin' })
      .then(function (r) { if (!r.ok) throw new Error('Son indisponible'); return r.arrayBuffer(); })
      .then(function (ab) { return new Promise(function (resolve, reject) { var p = c.decodeAudioData(ab, resolve, reject); if (p && p.then) p.then(resolve, reject); }); })
      .then(function (buf) { buffer = buf; loading = null; return buf; })
      .catch(function () { loading = null; return null; });
    return loading;
  }
  function unlock() {
    var c = getCtx(); if (!c) return;
    if (c.state === 'suspended') { try { c.resume(); } catch (e) {} }
    preload();
  }
  function play() {
    unlock();
    if (buffer && ctx) {
      try {
        if (ctx.state === 'suspended') { try { ctx.resume(); } catch (e) {} }
        var src = ctx.createBufferSource();
        src.buffer = buffer;
        var gain = ctx.createGain();
        gain.gain.value = 1;
        src.connect(gain); gain.connect(ctx.destination);
        src.start(0);
        return;
      } catch (e) {}
    }
    if (soundUrl) {
      try {
        var audio = new Audio(soundUrl);
        audio.volume = 1;
        var p = audio.play();
        if (p && p.catch) p.catch(function () {});
      } catch (e) {}
    }
  }
  window.LineupPlayNotification = play;
  window.LineupUnlockNotification = unlock;
  document.addEventListener('pointerdown', unlock, { passive: true });
  preload();
  var last = Number(cfg.initialUnread);
  if (isNaN(last) || last < 0) last = 0;
  function poll(silent) {
    if (!pollUrl || document.hidden || busy) return;
    busy = true;
    fetch(pollUrl + '?t=' + Date.now(), {
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { 'X-Requested-With': 'XMLHttpRequest' }
    }).then(function (r) { if (!r.ok) throw new Error('sondage'); return r.json(); })
      .then(function (payload) {
        if (!payload || payload.authenticated === false) return;
        var unread = Number(payload.unread);
        if (isNaN(unread)) return;
        if (!silent && unread > last) play();
        last = unread;
      })
      .catch(function () {})
      .then(function () { busy = false; });
  }
  if (pollUrl) {
    setInterval(function () { poll(false); }, 6000);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) poll(true); });
  }
})();
