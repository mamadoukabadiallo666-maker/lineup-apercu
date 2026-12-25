(function () {
  var box = document.getElementById('luGroupRing');
  var cfg = window.LINEUP_GROUP_RING;
  if (!box || !cfg) return;
  var titleEl = document.getElementById('luGcRingTitle');
  var subEl = document.getElementById('luGcRingSub');
  var joinBtn = document.getElementById('luGcJoin');
  var declineBtn = document.getElementById('luGcDecline');
  var current = null;
  var audio = null;
  var busy = false;
  function stopAudio() {
    if (audio) { try { audio.pause(); audio.currentTime = 0; } catch (e) {} }
    try { if (navigator.vibrate) navigator.vibrate(0); } catch (e) {}
  }
  function hide() {
    box.hidden = true;
    stopAudio();
  }
  function show(call) {
    if (current && current.room === call.room) return;
    current = call;
    titleEl.textContent = call.kind === 'video' ? 'Appel vidéo de groupe' : 'Appel audio de groupe';
    subEl.textContent = call.caller_name + ' · ' + call.group;
    box.hidden = false;
    try {
      if (!audio) { audio = new Audio(cfg.ringUrl); audio.loop = true; }
      audio.play().catch(function () {});
    } catch (e) {}
    try { if (navigator.vibrate) navigator.vibrate([400, 300, 400, 300, 800]); } catch (e) {}
  }
  function poll() {
    if (document.hidden) return;
    var priv = document.getElementById('call-overlay');
    if (priv && !priv.classList.contains('hidden')) return;
    fetch(cfg.pollUrl, { headers: { 'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest' }, cache: 'no-store', credentials: 'same-origin' })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data && data.call) { show(data.call); }
        else if (current) { current = null; hide(); }
      })
      .catch(function () {});
  }
  joinBtn.addEventListener('click', function () {
    if (!current) return;
    stopAudio();
    window.location.href = current.url;
  });
  declineBtn.addEventListener('click', function () {
    if (!current || busy) return;
    busy = true;
    var room = current.room;
    fetch(cfg.declineUrl.replace('/ROOM/', '/' + encodeURIComponent(room) + '/'), {
      method: 'POST', credentials: 'same-origin',
      headers: { 'X-CSRFToken': cfg.csrf, 'X-Requested-With': 'XMLHttpRequest' }
    }).catch(function () {}).then(function () {
      busy = false;
      current = null;
      hide();
    });
  });
  setInterval(poll, 2500);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) poll(); });
  poll();
})();
