(function () {
  var cfgEl = document.getElementById('gcConfig');
  if (!cfgEl || !window.RTCPeerConnection) return;
  var cfg = JSON.parse(cfgEl.textContent);
  var stage = document.getElementById('gc-stage');
  var statusEl = document.getElementById('gc-status');
  var waitEl = document.getElementById('gc-wait');
  var localVideo = document.getElementById('gc-local');
  var localTile = document.getElementById('gc-local-tile');
  var micBtn = document.getElementById('gc-mic');
  var camBtn = document.getElementById('gc-cam');
  var leaveBtn = document.getElementById('gc-leave');
  var endBtn = document.getElementById('gc-end');
  var backBtn = document.getElementById('gc-back');
  var kind = cfg.kind === 'video' ? 'video' : 'audio';
  var ICE = { iceServers: [
    { urls: 'stun:stun.l.google.com:19302' },
    { urls: 'stun:stun1.l.google.com:19302' },
    { urls: 'stun:stun.cloudflare.com:3478' },
    { urls: 'stun:freestun.net:3478' },
    { urls: ['turn:freestun.net:3478', 'turn:freestun.net:3478?transport=tcp'], username: 'free', credential: 'free' }
  ], bundlePolicy: 'max-bundle' };
  var localStream = null;
  var peers = {};
  var lastMembers = [];
  var selfMemberId = null;
  var signalsSince = 0;
  var queue = [];
  var draining = false;
  var polling = false;
  var timer = null;
  var micOn = true;
  var camOn = kind === 'video';
  var ended = false;
  var leaving = false;
  if (kind === 'audio') stage.classList.add('audio');
  if (kind === 'audio' && camBtn) camBtn.style.display = 'none';

  function setStatus(text) { if (statusEl) statusEl.textContent = text; }
  function postHeaders() {
    return { 'Content-Type': 'application/json', 'X-CSRFToken': cfg.csrf, 'X-Requested-With': 'XMLHttpRequest' };
  }
  function sendSignal(userId, signalKind, payload) {
    return fetch(cfg.signalUrl, {
      method: 'POST', headers: postHeaders(), keepalive: true,
      body: JSON.stringify({ recipient: userId, kind: signalKind, payload: payload })
    }).catch(function () {});
  }
  function normSdp(raw) {
    var CR = String.fromCharCode(13), LF = String.fromCharCode(10);
    var v = (raw || '').split(CR + LF).join(LF).split(CR).join(LF);
    if (!v) return '';
    v = v.split(LF).join(CR + LF);
    if (v.slice(-2) !== CR + LF) v += CR + LF;
    return v;
  }
  function updateCount(n) {
    if (waitEl) waitEl.hidden = n > 1;
    if (n > 1) setStatus((kind === 'video' ? 'Appel vidéo' : 'Appel audio') + ' · ' + n + ' participants');
  }
  function initialsOf(name) {
    var parts = String(name || '').trim().split(/\s+/);
    if (!parts.length || !parts[0]) return '?';
    var a = parts[0].charAt(0);
    var b = parts.length > 1 ? parts[parts.length - 1].charAt(0) : parts[0].charAt(1);
    return (a + (b || '')).toUpperCase();
  }
  function tileVideo(tile) { return tile ? tile.querySelector('video') : null; }
  function dropPeer(userId) {
    var p = peers[userId];
    if (!p) return;
    try { p.pc.onicecandidate = null; p.pc.ontrack = null; p.pc.onconnectionstatechange = null; p.pc.close(); } catch (e) {}
    if (p.tile && p.tile.parentNode) p.tile.parentNode.removeChild(p.tile);
    delete peers[userId];
  }
  function createPeer(member) {
    if (peers[member.user_id]) dropPeer(member.user_id);
    var tile = document.createElement('div');
    tile.className = 'gc-tile' + (kind === 'audio' ? ' audio' : '') + (member.cam && kind === 'video' ? '' : ' cam-off');
    tile.setAttribute('data-user', String(member.user_id));
    tile.innerHTML = '<video autoplay playsinline></video><div class="gc-avatar"></div><span class="gc-name"></span>';
    tile.querySelector('.gc-avatar').textContent = member.initials || initialsOf(member.name);
    tile.querySelector('.gc-name').textContent = member.name + (member.mic === false ? ' · muet' : '');
    stage.appendChild(tile);
    var pc = new RTCPeerConnection(ICE);
    var p = { pc: pc, memberId: member.id, member: member, tile: tile, pending: [], makingOffer: false, started: false };
    peers[member.user_id] = p;
    localStream.getTracks().forEach(function (track) { try { pc.addTrack(track, localStream); } catch (e) {} });
    pc.onicecandidate = function (e) {
      if (!e.candidate) return;
      var cand = e.candidate.toJSON ? e.candidate.toJSON() : e.candidate;
      sendSignal(member.user_id, 'ice', cand);
    };
    pc.ontrack = function (e) {
      var v = tileVideo(tile);
      if (!v) return;
      var stream = (e.streams && e.streams[0]) ? e.streams[0] : new MediaStream([e.track]);
      v.srcObject = stream;
      try { v.play().catch(function () {}); } catch (err) {}
      if (e.track && e.track.kind === 'video' && kind === 'video') tile.classList.add('video-on');
    };
    pc.onconnectionstatechange = function () {
      if (pc.connectionState === 'connected') tile.classList.add('connected');
      else if (pc.connectionState === 'failed' && peers[member.user_id] === p) tile.classList.add('failed');
    };
    return p;
  }
  function flushIce(p) {
    var list = p.pending.splice(0);
    var chain = Promise.resolve();
    list.forEach(function (cand) {
      chain = chain.then(function () { return p.pc.addIceCandidate(cand).catch(function () {}); });
    });
    return chain;
  }
  function makeOffer(p) {
    if (ended || !p || p.makingOffer || p.startedSdp) return;
    p.makingOffer = true;
    p.pc.createOffer().then(function (offer) {
      return p.pc.setLocalDescription(offer);
    }).then(function () {
      p.startedSdp = true;
      return sendSignal(p.member.user_id, 'offer', p.pc.localDescription.sdp);
    }).catch(function () {}).then(function () { p.makingOffer = false; });
  }
  function ensureMemberPeer(member) {
    var p = peers[member.user_id];
    if (p && p.memberId === member.id) {
      p.member = member;
      var nm = p.tile.querySelector('.gc-name');
      if (nm) nm.textContent = member.name + (member.mic === false ? ' · muet' : '');
      p.tile.classList.toggle('cam-off', kind === 'audio' || member.cam === false);
      return p;
    }
    if (p) dropPeer(member.user_id);
    return createPeer(member);
  }
  function renderMembers(list) {
    lastMembers = list || [];
    var seen = {};
    lastMembers.forEach(function (m) {
      if (m.user_id === cfg.userId) return;
      seen[m.user_id] = true;
      ensureMemberPeer(m);
    });
    Object.keys(peers).forEach(function (uid) {
      if (!seen[uid]) dropPeer(uid);
    });
    lastMembers.forEach(function (m) {
      if (m.user_id === cfg.userId) return;
      var p = peers[m.user_id];
      if (p && selfMemberId !== null && selfMemberId > m.id && !p.started && !p.makingOffer && !p.startedSdp) {
        p.started = true;
        makeOffer(p);
      }
    });
    updateCount(lastMembers.length);
  }
  function handleSignal(sig) {
    var from = sig.sender_id;
    var p = peers[from];
    if (!p) {
      var member = null;
      for (var i = 0; i < lastMembers.length; i++) { if (lastMembers[i].user_id === from) { member = lastMembers[i]; break; } }
      if (!member) return Promise.resolve();
      p = createPeer(member);
    }
    if (sig.kind === 'offer') {
      if (p.pc.remoteDescription) return Promise.resolve();
      return p.pc.setRemoteDescription({ type: 'offer', sdp: normSdp(sig.payload) }).then(function () {
        return flushIce(p);
      }).then(function () {
        return p.pc.createAnswer();
      }).then(function (answer) {
        return p.pc.setLocalDescription(answer);
      }).then(function () {
        return sendSignal(from, 'answer', p.pc.localDescription.sdp);
      }).catch(function () {});
    }
    if (sig.kind === 'answer') {
      if (p.pc.signalingState !== 'have-local-offer') return Promise.resolve();
      return p.pc.setRemoteDescription({ type: 'answer', sdp: normSdp(sig.payload) }).then(function () {
        return flushIce(p);
      }).catch(function () {});
    }
    if (sig.kind === 'ice') {
      if (!sig.payload) return Promise.resolve();
      if (!p.pc.remoteDescription) { p.pending.push(sig.payload); return Promise.resolve(); }
      return p.pc.addIceCandidate(sig.payload).catch(function () {});
    }
    return Promise.resolve();
  }
  function drainQueue() {
    if (draining) return;
    if (!queue.length) return;
    draining = true;
    var sig = queue.shift();
    handleSignal(sig).then(function () {
      draining = false;
      drainQueue();
    });
  }
  function poll() {
    if (ended || polling || !localStream) return;
    polling = true;
    var url = cfg.stateUrl + '?since=' + signalsSince + '&mic=' + (micOn ? '1' : '0') + '&cam=' + (camOn ? '1' : '0');
    fetch(url, { headers: { 'Accept': 'application/json', 'X-Requested-With': 'XMLHttpRequest' }, cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        polling = false;
        if (!data || data.status === 'ended') { finish('Appel terminé'); return; }
        if (data.self_member_id) selfMemberId = data.self_member_id;
        renderMembers(data.members || []);
        var list = data.signals || [];
        if (list.length) {
          list.forEach(function (s) { if (s.id > signalsSince) signalsSince = s.id; });
          queue = queue.concat(list);
          drainQueue();
        }
      })
      .catch(function () { polling = false; });
  }
  function cleanupMedia() {
    if (timer) { clearInterval(timer); timer = null; }
    Object.keys(peers).forEach(dropPeer);
    if (localStream) {
      localStream.getTracks().forEach(function (t) { try { t.stop(); } catch (e) {} });
      localStream = null;
    }
  }
  function finish(message) {
    if (ended && !message) return;
    ended = true;
    cleanupMedia();
    setStatus(message || 'Appel terminé');
    if (waitEl) waitEl.hidden = true;
    setTimeout(function () { window.location.href = cfg.conversationUrl; }, 1600);
  }
  function leave() {
    if (leaving) return;
    leaving = true;
    ended = true;
    cleanupMedia();
    fetch(cfg.leaveUrl, { method: 'POST', headers: postHeaders(), keepalive: true, body: '{}' })
      .catch(function () {})
      .then(function () { window.location.href = cfg.conversationUrl; });
  }
  micBtn.addEventListener('click', function () {
    if (!localStream) return;
    micOn = !micOn;
    localStream.getAudioTracks().forEach(function (t) { t.enabled = micOn; });
    micBtn.classList.toggle('off', !micOn);
    var lab = document.getElementById('gc-mic-label');
    if (lab) lab.textContent = micOn ? 'Micro' : 'Micro coupé';
    micBtn.setAttribute('aria-label', micOn ? 'Couper le micro' : 'Réactiver le micro');
  });
  if (camBtn) camBtn.addEventListener('click', function () {
    if (!localStream || kind !== 'video') return;
    camOn = !camOn;
    localStream.getVideoTracks().forEach(function (t) { t.enabled = camOn; });
    localTile.classList.toggle('cam-off', !camOn);
    camBtn.classList.toggle('off', !camOn);
    var lab = document.getElementById('gc-cam-label');
    if (lab) lab.textContent = camOn ? 'Caméra' : 'Caméra coupée';
  });
  leaveBtn.addEventListener('click', leave);
  if (backBtn) backBtn.addEventListener('click', function (e) { e.preventDefault(); leave(); });
  if (endBtn) endBtn.addEventListener('click', function () {
    if (leaving) return;
    leaving = true;
    ended = true;
    cleanupMedia();
    fetch(cfg.endUrl, { method: 'POST', headers: postHeaders(), body: '{}' })
      .catch(function () {})
      .then(function () { window.location.href = cfg.conversationUrl; });
  });
  window.addEventListener('pagehide', function () {
    if (ended || leaving || !localStream) return;
    try {
      fetch(cfg.leaveUrl, { method: 'POST', headers: postHeaders(), keepalive: true, body: '{}' });
    } catch (e) {}
  });
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    setStatus('Ce navigateur ne permet pas les appels.');
    return;
  }
  navigator.mediaDevices.getUserMedia({ audio: true, video: kind === 'video' ? { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } } : false })
    .then(function (stream) {
      localStream = stream;
      localVideo.srcObject = stream;
      localVideo.muted = true;
      try { localVideo.play().catch(function () {}); } catch (e) {}
      if (kind === 'video' && stream.getVideoTracks().length) localTile.classList.add('video-on');
      setStatus('Connexion…');
      poll();
      timer = setInterval(poll, 850);
    })
    .catch(function () {
      setStatus('Autorisez le micro et la caméra, puis rechargez la page.');
    });
})();
