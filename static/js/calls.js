(function () {
  var cfg = window.LINEUP_CALLS;
  if (!cfg || !window.RTCPeerConnection) return;
  var overlay = document.getElementById('call-overlay');
  var titleEl = document.getElementById('call-title');
  var statusEl = document.getElementById('call-status');
  var acceptBtn = document.getElementById('call-accept');
  var declineBtn = document.getElementById('call-decline');
  var hangupBtn = document.getElementById('call-hangup');
  var remoteVideo = document.getElementById('call-remote');
  var localVideo = document.getElementById('call-local');
  var remoteWrap = document.getElementById('call-remote-wrap');
  var btnAudio = document.getElementById('btn-call-audio');
  var btnVideo = document.getElementById('btn-call-video');
  var muteBtn = document.getElementById('call-mute');
  var speakerBtn = document.getElementById('call-speaker');
  var videoToggleBtn = document.getElementById('call-video-toggle');
  var flipBtn = document.getElementById('call-flip');
  var addBtn = document.getElementById('call-add');
  var noteEl = document.getElementById('call-note');
  if (!overlay) return;
  var pc = null, localStream = null, call = null, isCaller = false, kind = 'audio';
  var callStart = null, muted = false;
  var speakerOn = false, cameraOn = true, facingMode = 'user', noteTimer = null;
  var processed = 0, pendingRemote = [], localPending = [], tick = 0, busy = false, incoming = null, ringTimer = null;
  var ICE = { iceServers: [
    { urls: 'stun:stun.l.google.com:19302' },
    { urls: 'stun:stun1.l.google.com:19302' },
    { urls: 'stun:stun.cloudflare.com:3478' },
    { urls: 'stun:freestun.net:3478' },
    { urls: ['turn:freestun.net:3478', 'turn:freestun.net:3478?transport=tcp'], username: 'free', credential: 'free' }
  ], bundlePolicy: 'max-bundle' };
  function csrf() { var el = document.querySelector('[name=csrfmiddlewaretoken]'); return el ? el.value : ''; }
  function post(url, data) {
    return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf(), 'X-Requested-With': 'XMLHttpRequest' }, body: JSON.stringify(data || {}) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok || j.ok === false) throw new Error(j.error || 'Erreur serveur'); return j; }); });
  }
  function get(url) { return fetch(url, { headers: { 'Accept': 'application/json' } }).then(function (r) { if (!r.ok) throw new Error('Erreur réseau'); return r.json(); }); }
  function urlFor(tpl, id) { return tpl.replace('/0/', '/' + id + '/'); }
  // Chrome exige des fins de ligne \r\n et un \r\n final, sinon erreur "Invalid SDP line".
  function normSdp(raw) {
    var v = (raw || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n');
    if (!v) return '';
    v = v.replace(/\n/g, '\r\n');
    if (v.slice(-2) !== '\r\n') v += '\r\n';
    return v;
  }
  function showOverlay() { overlay.classList.remove('hidden'); }
  function hideOverlay() { overlay.classList.add('hidden'); }
  function setStatus(s) { statusEl.textContent = s; }
  function setScreen(s) { overlay.classList.remove('ringing', 'incall'); if (s) overlay.classList.add(s); }
  function updateButtons(mode) {
    acceptBtn.classList.toggle('hidden', mode !== 'incoming');
    declineBtn.classList.toggle('hidden', mode !== 'incoming');
    hangupBtn.classList.toggle('hidden', !(mode === 'outgoing' || mode === 'incall'));
    [speakerBtn, videoToggleBtn, muteBtn, addBtn].forEach(function (b) {
      if (b) b.classList.toggle('hidden', mode !== 'incall');
    });
    if (flipBtn) flipBtn.classList.toggle('hidden', !(mode === 'incall' && kind === 'video'));
    if (videoToggleBtn) {
      var vl = videoToggleBtn.querySelector('.call-ctl-label');
      if (vl) vl.textContent = kind === 'video' ? (cameraOn ? 'Caméra' : 'Caméra coupée') : 'Vidéo';
      videoToggleBtn.classList.toggle('on', kind === 'video' && cameraOn);
      videoToggleBtn.setAttribute('aria-label', kind === 'video' ? (cameraOn ? 'Couper la caméra' : 'Rallumer la caméra') : 'Passer en appel vidéo');
    }
  }
  function showNote(text) {
    if (!noteEl) return;
    noteEl.textContent = text;
    noteEl.hidden = false;
    if (noteTimer) clearTimeout(noteTimer);
    noteTimer = setTimeout(function () { noteEl.hidden = true; noteTimer = null; }, 2800);
  }
  function resetCallExtras() {
    speakerOn = false; cameraOn = true; facingMode = 'user';
    if (speakerBtn) {
      speakerBtn.classList.remove('on');
      speakerBtn.setAttribute('aria-pressed', 'false');
      var sl = speakerBtn.querySelector('.call-ctl-label'); if (sl) sl.textContent = 'Haut-parleur';
    }
    if (videoToggleBtn) videoToggleBtn.classList.remove('on');
    if (flipBtn) flipBtn.classList.remove('on');
    if (localVideo) localVideo.classList.remove('cam-off');
    if (noteEl) noteEl.hidden = true;
    if (noteTimer) { clearTimeout(noteTimer); noteTimer = null; }
  }
  function resetMute() {
    muted = false;
    if (muteBtn) {
      muteBtn.classList.remove('muted');
      muteBtn.setAttribute('aria-pressed', 'false');
      var lab = muteBtn.querySelector('.call-ctl-label');
      if (lab) lab.textContent = 'Couper';
      muteBtn.setAttribute('aria-label', 'Couper le micro');
    }
  }
  function fmtTime(sec) {
    var m = Math.floor(sec / 60), s = sec % 60;
    if (m >= 60) { var h = Math.floor(m / 60); m = m % 60; return h + ':' + (m < 10 ? '0' : '') + m + ':' + (s < 10 ? '0' : '') + s; }
    return (m < 10 ? '0' : '') + m + ':' + (s < 10 ? '0' : '') + s;
  }
  function vibrate() { if (navigator.vibrate) { try { navigator.vibrate([650, 380, 650, 380]); } catch (e) {} } }
  var ringCtx = null, ringBuffer = null, ringLoading = null, ringSources = [], ringKind = null, ringRun = 0, ringTimer = null, fallbackTimer = null, outToneTimer = null;
  var ringAudio = null, ringUsingAudio = false, graceTimer = null, failTimer = null;
  function clearConnWatch() { if (graceTimer) { clearTimeout(graceTimer); graceTimer = null; } if (failTimer) { clearTimeout(failTimer); failTimer = null; } }
  function getRingAudio() {
    if (ringAudio) return ringAudio;
    if (!cfg.ringtoneUrl || typeof Audio === 'undefined') return null;
    try {
      ringAudio = new Audio(cfg.ringtoneUrl);
      ringAudio.loop = true; ringAudio.preload = 'auto'; ringAudio.volume = 1;
      ringAudio.setAttribute('playsinline', '');
    } catch (e) { ringAudio = null; }
    return ringAudio;
  }
  function primeAudio() {
    var ctx = getRingCtx();
    if (ctx) {
      try {
        if (ctx.state === 'suspended') ctx.resume();
        var b = ctx.createBuffer(1, 1, 22050); var src = ctx.createBufferSource(); src.buffer = b; src.connect(ctx.destination); src.start(0);
      } catch (e) {}
    }
    preloadRingtone();
    getRingAudio();
  }
  function startAudioElementRing(run) {
    var a = getRingAudio();
    if (!a || ringKind !== 'incoming') return;
    try { a.pause(); a.currentTime = 0; a.volume = 1; } catch (e) {}
    var begin = function () {
      if (run !== ringRun || ringKind !== 'incoming') { try { a.pause(); } catch (e) {} return; }
      ringUsingAudio = true; stopFallback(); stopRingSources();
    };
    try {
      var p = a.play();
      if (p && typeof p.then === 'function') { p.then(begin).catch(function () {}); } else { begin(); }
    } catch (e) {}
  }
  function keepRingAlive() {
    var ctx = getRingCtx();
    if (ctx && ctx.state === 'suspended') { try { ctx.resume(); } catch (e) {} }
    var a = ringAudio;
    if (a && ringKind === 'incoming' && !ringUsingAudio) {
      var run = ringRun;
      try {
        var p = a.play();
        if (p && typeof p.then === 'function') { p.then(function () { if (run === ringRun && ringKind === 'incoming') { ringUsingAudio = true; stopFallback(); stopRingSources(); } }).catch(function () {}); }
      } catch (e) {}
    }
  }
  function getRingCtx() {
    var C = window.AudioContext || window.webkitAudioContext;
    if (!C) return null;
    if (!ringCtx) { try { ringCtx = new C(); } catch (e) { return null; } }
    return ringCtx;
  }
  function preloadRingtone() {
    if (ringBuffer) return Promise.resolve(ringBuffer);
    if (ringLoading) return ringLoading;
    if (!cfg.ringtoneUrl) return Promise.resolve(null);
    var ctx = getRingCtx(); if (!ctx) return Promise.resolve(null);
    ringLoading = fetch(cfg.ringtoneUrl).then(function (r) { if (!r.ok) throw new Error('Sonnerie indisponible'); return r.arrayBuffer(); })
      .then(function (ab) { return new Promise(function (resolve, reject) { var p = ctx.decodeAudioData(ab, resolve, reject); if (p && p.then) p.then(resolve, reject); }); })
      .then(function (buf) { ringBuffer = buf; ringLoading = null; return buf; })
      .catch(function () { ringLoading = null; return null; });
    return ringLoading;
  }
  function unlockRingAudio() {
    var ctx = getRingCtx(); if (!ctx) return;
    if (ctx.state === 'suspended') { try { ctx.resume(); } catch (e) {} }
    preloadRingtone();
  }
  function stopRingSources() {
    ringSources.forEach(function (item) { try { item.stop(); } catch (e) {} try { item.disconnect(); } catch (e) {} });
    ringSources = [];
  }
  function stopFallback() { if (fallbackTimer) { clearInterval(fallbackTimer); fallbackTimer = null; } }
  function fallbackBeep(high) {
    var ctx = getRingCtx(); if (!ctx) return;
    try {
      if (ctx.state === 'suspended') ctx.resume();
      var now = ctx.currentTime, dur = high ? 0.34 : 0.24;
      var freqs = high ? [880, 1108] : [440, 480];
      freqs.forEach(function (f, idx) {
        var o = ctx.createOscillator(), g = ctx.createGain();
        o.type = idx ? 'triangle' : 'sine'; o.frequency.value = f;
        var st = now + idx * dur, vol = high ? 0.055 : 0.045;
        g.gain.setValueAtTime(0.0001, st);
        g.gain.exponentialRampToValueAtTime(vol, st + 0.02);
        g.gain.exponentialRampToValueAtTime(0.0001, st + dur);
        o.connect(g); g.connect(ctx.destination); o.start(st); o.stop(st + dur + 0.02);
      });
    } catch (e) {}
  }
  function startFallbackPattern(kindNow) {
    stopFallback();
    var high = kindNow === 'incoming';
    fallbackBeep(high);
    fallbackTimer = setInterval(function () { if (ringKind === kindNow) fallbackBeep(high); }, high ? 2200 : 3000);
  }
  function playOutgoingPulse(startAt, dur, vol) {
    var ctx = getRingCtx(); if (!ctx) return;
    try {
      var g = ctx.createGain();
      g.gain.setValueAtTime(0.0001, startAt);
      g.gain.exponentialRampToValueAtTime(vol, startAt + 0.03);
      g.gain.setValueAtTime(vol, startAt + Math.max(0.05, dur - 0.10));
      g.gain.exponentialRampToValueAtTime(0.0001, startAt + dur);
      g.connect(ctx.destination);
      [440, 480].forEach(function (f) {
        var o = ctx.createOscillator(); o.type = 'sine'; o.frequency.value = f;
        o.connect(g); o.start(startAt); o.stop(startAt + dur + 0.03); ringSources.push(o);
      });
    } catch (e) {}
  }
  function startOutgoingTone() {
    stopRing();
    ringKind = 'outgoing';
    var run = ringRun;
    var cycle = function () {
      if (run !== ringRun || ringKind !== 'outgoing') return;
      var ctx = getRingCtx(); if (!ctx) return;
      if (ctx.state === 'suspended') { try { ctx.resume(); } catch (e) {} }
      var t = ctx.currentTime + 0.03;
      playOutgoingPulse(t, 0.46, 0.16);
      playOutgoingPulse(t + 0.66, 0.46, 0.16);
    };
    var ctx = getRingCtx();
    if (ctx && ctx.state === 'suspended') { try { ctx.resume(); } catch (e) {} }
    cycle();
    outToneTimer = setInterval(cycle, 3400);
  }
  function startRingLoop(kindNow) {
    if (kindNow === 'outgoing') { startOutgoingTone(); return; }
    stopRing();
    ringKind = kindNow;
    ringUsingAudio = false;
    var run = ringRun;
    var volume = kindNow === 'incoming' ? 0.85 : 0.65;
    var ctx = getRingCtx();
    if (ctx && ctx.state === 'suspended') { try { ctx.resume(); } catch (e) {} }
    function play(buf) {
      if (run !== ringRun || !ringKind || !buf || !ringCtx || ringUsingAudio) return;
      try {
        if (ringCtx.state === 'suspended') { try { ringCtx.resume(); } catch (e) {} }
        var src = ringCtx.createBufferSource(); src.buffer = buf; src.loop = true;
        var gain = ringCtx.createGain(); gain.gain.value = volume;
        src.connect(gain); gain.connect(ringCtx.destination); src.start(0);
        ringSources.push(src);
      } catch (e) { startFallbackPattern(kindNow); }
    }
    if (kindNow === 'incoming') startAudioElementRing(run);
    if (ringBuffer) play(ringBuffer);
    else {
      fallbackTimer = setTimeout(function () { if (run === ringRun && ringKind === kindNow && !ringBuffer && !ringUsingAudio) startFallbackPattern(kindNow); }, 400);
      preloadRingtone().then(function (buf) {
        if (run !== ringRun || !ringKind || ringKind !== kindNow) return;
        stopFallback();
        if (buf) play(buf); else if (!ringUsingAudio) startFallbackPattern(kindNow);
      });
    }
    if (kindNow === 'incoming') {
      vibrate();
      ringTimer = setInterval(function () { if (ringKind === 'incoming') { vibrate(); keepRingAlive(); } }, 3200);
    }
  }
  function startRing() { startRingLoop('incoming'); }
  function startOutgoingRing() { startOutgoingTone(); }
  function stopRing() {
    ringRun++;
    ringKind = null;
    ringUsingAudio = false;
    if (ringAudio) { try { ringAudio.pause(); ringAudio.currentTime = 0; } catch (e) {} }
    if (ringTimer) { clearInterval(ringTimer); ringTimer = null; }
    if (outToneTimer) { clearInterval(outToneTimer); outToneTimer = null; }
    stopFallback();
    stopRingSources();
    if (navigator.vibrate) { try { navigator.vibrate(0); } catch (e) {} }
  }
  function resetMedia() {
    clearConnWatch();
    if (localStream) { localStream.getTracks().forEach(function (t) { t.stop(); }); localStream = null; }
    if (pc) { try { pc.ontrack = null; pc.onicecandidate = null; pc.close(); } catch (e) {} pc = null; }
    if (remoteVideo) remoteVideo.srcObject = null;
    if (localVideo) { localVideo.srcObject = null; localVideo.classList.add('hidden'); }
    if (remoteWrap) remoteWrap.classList.remove('video-on');
    callStart = null; resetMute(); resetCallExtras();
    processed = 0; pendingRemote = []; localPending = [];
  }
  function finish() { stopRing(); resetMedia(); overlay.classList.remove('video-call'); call = null; isCaller = false; incoming = null; busy = false; setScreen(''); hideOverlay(); updateButtons('none'); }
  function getMedia(k) {
    var constraints = { audio: true, video: k === 'video' ? { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } } : false };
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return Promise.reject(new Error('Ce navigateur ne permet pas les appels.'));
    return navigator.mediaDevices.getUserMedia(constraints);
  }
  function createPeer() {
    pc = new RTCPeerConnection(ICE);
    localStream.getTracks().forEach(function (track) { pc.addTrack(track, localStream); });
    if (kind === 'video' && localVideo) { localVideo.srcObject = localStream; localVideo.muted = true; localVideo.classList.remove('hidden'); overlay.classList.add('video-call'); }
    pc.ontrack = function (e) {
      if (remoteVideo) {
        remoteVideo.srcObject = (e.streams && e.streams[0]) ? e.streams[0] : new MediaStream([e.track]);
        try { remoteVideo.play(); } catch (err) {}
      }
      if (remoteWrap && kind === 'video') remoteWrap.classList.add('video-on');
    };
    pc.onicecandidate = function (e) {
      if (!e.candidate) return;
      var cand = e.candidate.toJSON ? e.candidate.toJSON() : e.candidate;
      if (call && call.id) post(urlFor(cfg.iceUrl, call.id), { candidate: cand }).catch(function () {});
      else localPending.push(cand);
    };
    pc.onconnectionstatechange = function () {
      if (!pc || !call) return;
      var st = pc.connectionState;
      if (st === 'connected') { clearConnWatch(); stopRing(); callStart = callStart || Date.now(); setStatus(fmtTime(0)); setScreen('incall'); updateButtons('incall'); }
      else if (st === 'disconnected') {
        setStatus('Réseau instable — reprise…');
        if (!graceTimer) graceTimer = setTimeout(function () { graceTimer = null; if (pc && call) { setStatus('Connexion perdue'); setTimeout(function () { if (call) finish(); }, 600); } }, 10000);
      } else if (st === 'failed') {
        setStatus('Connexion impossible : réseau trop restrictif');
        if (failTimer) clearTimeout(failTimer);
        failTimer = setTimeout(function () { if (call) finish(); }, 5000);
      }
    };
  }
  function flushRemoteIce() { if (!pc || !pc.remoteDescription) return; pendingRemote.forEach(function (c) { try { pc.addIceCandidate(c).catch(function () {}); } catch (e) {} }); pendingRemote = []; }
  function addRemoteCandidates(list) {
    if (!list || !list.length) return;
    for (var i = processed; i < list.length; i++) {
      var c = list[i];
      if (!pc || !pc.remoteDescription) pendingRemote.push(c);
      else { try { pc.addIceCandidate(c).catch(function () {}); } catch (e) {} }
    }
    if (list.length > processed) processed = list.length;
  }
  function startCall(k) {
    if (call || busy) return; busy = true; kind = k; isCaller = true; stopRing(); unlockRingAudio();
    showOverlay(); setScreen('ringing'); titleEl.textContent = cfg.peerName;
    setStatus(k === 'video' ? 'Appel vidéo en cours…' : 'Appel audio en cours…'); updateButtons('outgoing');
    getMedia(k).then(function (stream) { localStream = stream; call = { id: null }; createPeer(); return pc.createOffer(); })
      .then(function (offer) { return pc.setLocalDescription(offer).then(function () { return pc.localDescription.sdp; }); })
      .then(function (sdp) { return post(cfg.startUrl, { kind: k, offer: sdp }); })
      .then(function (data) { call.id = data.call_id; localPending.splice(0).forEach(function (cand) { post(urlFor(cfg.iceUrl, call.id), { candidate: cand }).catch(function () {}); }); setStatus('Sonnerie…'); startOutgoingRing(); busy = false; })
      .catch(function (err) { busy = false; setStatus(err && err.message ? err.message : 'Appel impossible.'); setTimeout(finish, 2000); });
  }
  function onIncoming(c) {
    incoming = c; kind = c.kind; isCaller = false; showOverlay(); setScreen('ringing');
    titleEl.textContent = c.caller_name || cfg.peerName; setStatus(c.kind === 'video' ? 'Appel vidéo entrant…' : 'Appel audio entrant…');
    updateButtons('incoming'); startRing();
  }
  function acceptCall() {
    if (!incoming || busy) return; busy = true; var inc = incoming; stopRing(); kind = inc.kind; isCaller = false; call = { id: inc.id };
    updateButtons('none'); setStatus('Connexion…');
    get('/appels/' + inc.id + '/etat/').then(function (state) {
      if (state.status !== 'ringing') throw new Error('Appel terminé.');
      return getMedia(kind).then(function (stream) { localStream = stream; createPeer(); return pc.setRemoteDescription({ type: 'offer', sdp: normSdp(state.offer) }); })
        .then(function () { addRemoteCandidates(state.candidates || []); return pc.createAnswer(); })
        .then(function (answer) { return pc.setLocalDescription(answer).then(function () { return pc.localDescription.sdp; }); })
        .then(function (sdp) { return post(urlFor(cfg.responseUrl, inc.id), { action: 'accept', answer: sdp }); });
    }).then(function () { callStart = callStart || Date.now(); setStatus(fmtTime(0)); setScreen('incall'); updateButtons('incall'); busy = false; })
      .catch(function (err) { busy = false; setStatus(err && err.message ? err.message : 'Impossible de répondre.'); try { post(urlFor(cfg.responseUrl, inc.id), { action: 'decline' }).catch(function () {}); } catch (e) {} setTimeout(finish, 1500); });
  }
  function declineCall() { if (!incoming) return; var id = incoming.id; stopRing(); post(urlFor(cfg.responseUrl, id), { action: 'decline' }).catch(function () {}).then(function () { finish(); }); }
  function hangup() { if (!call) { finish(); return; } var id = call.id; stopRing(); resetMedia(); if (id) post(urlFor(cfg.endUrl, id), {}).catch(function () {}); finish(); }
  function pollState() {
    if (!call || !call.id || !pc || pc.__polling) return; pc.__polling = true;
    get('/appels/' + call.id + '/etat/').then(function (state) {
      if (!call) return;
      if (state.status === 'declined') { stopRing(); callStart = null; setStatus('Appel refusé'); setTimeout(finish, 1300); return; }
      if (state.status === 'ended') { stopRing(); callStart = null; setStatus('Appel terminé'); setTimeout(finish, 900); return; }
      if (state.status === 'missed') { stopRing(); callStart = null; setStatus('Appel sans réponse'); setTimeout(finish, 1300); return; }
      if (isCaller && state.status === 'accepted') {
        stopRing();
        if (!pc.currentRemoteDescription && state.answer) {
          pc.setRemoteDescription({ type: 'answer', sdp: normSdp(state.answer) }).then(function () { flushRemoteIce(); addRemoteCandidates(state.candidates || []); callStart = callStart || Date.now(); setStatus(fmtTime(0)); setScreen('incall'); updateButtons('incall'); }).catch(function () {});
        } else { addRemoteCandidates(state.candidates || []); }
      } else if (!isCaller) { addRemoteCandidates(state.candidates || []); }
    }).catch(function () {}).then(function () { if (pc) pc.__polling = false; });
  }
  function ticker() {
    tick++;
    if (call && callStart && overlay.classList.contains('incall')) {
      setStatus(fmtTime(Math.max(0, Math.floor((Date.now() - callStart) / 1000))));
    }
    if (call && call.id) { pollState(); return; }
    if (call && !call.id) return;
    if (incoming || busy) return;
    if (tick % 2 !== 0) return;
    get(cfg.incomingUrl).then(function (data) { if (data && data.call && !call && !incoming) onIncoming(data.call); }).catch(function () {});
  }
  ['pointerdown', 'touchstart', 'click', 'keydown'].forEach(function (ev) { document.addEventListener(ev, primeAudio, { passive: true }); });
  document.addEventListener('visibilitychange', function () { if (!document.hidden) { primeAudio(); if (ringKind === 'incoming') keepRingAlive(); } });
  primeAudio();
  setInterval(ticker, 1000);
  if (btnAudio) btnAudio.addEventListener('click', function () { startCall('audio'); });
  if (btnVideo) btnVideo.addEventListener('click', function () { startCall('video'); });
  acceptBtn.addEventListener('click', acceptCall);
  declineBtn.addEventListener('click', declineCall);
  hangupBtn.addEventListener('click', hangup);
  if (speakerBtn) speakerBtn.addEventListener('click', function () {
    if (!localStream) return;
    speakerOn = !speakerOn;
    speakerBtn.classList.toggle('on', speakerOn);
    speakerBtn.setAttribute('aria-pressed', speakerOn ? 'true' : 'false');
    if (remoteVideo && typeof remoteVideo.setSinkId === 'function') {
      try { remoteVideo.setSinkId(speakerOn ? 'default' : 'communications').catch(function () {}); } catch (e) {}
    }
    showNote(speakerOn ? 'Haut-parleur activé' : 'Haut-parleur désactivé');
  });
  if (videoToggleBtn) videoToggleBtn.addEventListener('click', function () {
    if (!call || !localStream) return;
    if (kind === 'video') {
      cameraOn = !cameraOn;
      localStream.getVideoTracks().forEach(function (t) { t.enabled = cameraOn; });
      if (localVideo) localVideo.classList.toggle('cam-off', !cameraOn);
      updateButtons('incall');
      showNote(cameraOn ? 'Caméra rallumée' : 'Caméra coupée');
      return;
    }
    showNote('Passage en appel vidéo…');
    hangup();
    setTimeout(function () { startCall('video'); }, 350);
  });
  if (flipBtn) flipBtn.addEventListener('click', function () {
    if (!call || !pc || !localStream || kind !== 'video') return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;
    facingMode = facingMode === 'user' ? 'environment' : 'user';
    navigator.mediaDevices.getUserMedia({ video: { facingMode: facingMode, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false })
      .then(function (ns) {
        var track = ns.getVideoTracks()[0];
        if (!track || !pc) return;
        var sender = null;
        pc.getSenders().forEach(function (s) { if (s.track && s.track.kind === 'video') sender = s; });
        if (!sender) { track.stop(); return; }
        return sender.replaceTrack(track).then(function () {
          var old = localStream.getVideoTracks()[0];
          if (old) { localStream.removeTrack(old); old.stop(); }
          localStream.addTrack(track);
          if (localVideo) { localVideo.srcObject = localStream; localVideo.muted = true; try { localVideo.play(); } catch (e) {} }
          showNote(facingMode === 'user' ? 'Caméra avant' : 'Caméra arrière');
        });
      }).catch(function () { showNote('Impossible de retourner la caméra.'); });
  });
  if (addBtn) addBtn.addEventListener('click', function () {
    showNote("L'ajout d'un participant arrive bientôt : les appels sont encore à deux.");
  });
  if (muteBtn) muteBtn.addEventListener('click', function () {
    if (!localStream) return;
    muted = !muted;
    localStream.getAudioTracks().forEach(function (t) { t.enabled = !muted; });
    muteBtn.classList.toggle('muted', muted);
    muteBtn.setAttribute('aria-pressed', muted ? 'true' : 'false');
    muteBtn.setAttribute('aria-label', muted ? 'Réactiver le micro' : 'Couper le micro');
    var lab = muteBtn.querySelector('.call-ctl-label');
    if (lab) lab.textContent = muted ? 'Micro coupé' : 'Couper';
  });
  window.addEventListener('beforeunload', function () { if (call && call.id) { try { navigator.sendBeacon(urlFor(cfg.endUrl, call.id)); } catch (e) {} } });
})();
