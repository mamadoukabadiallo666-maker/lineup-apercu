/* Visionneuse de statuts LineUp, façon WhatsApp. */
(function () {
  var dataEl = document.getElementById('waStoryData');
  if (!dataEl) return;
  var DATA;
  try { DATA = JSON.parse(dataEl.textContent); } catch (e) { return; }
  var items = DATA.items || [];
  var SAVE = document.documentElement.getAttribute('data-saver') === '1';
  var root = document.getElementById('waStory');
  if (!root) return;
  if (!items.length) { window.location.href = DATA.home || '/statuts/'; return; }

  var idx = DATA.start || 0;

  var bgEl = document.getElementById('waBg');
  var bodyEl = document.getElementById('waBody');
  var barsEl = document.getElementById('waBars');
  var picEl = document.getElementById('waPic');
  var nameEl = document.getElementById('waName');
  var whenEl = document.getElementById('waWhen');
  var ownEl = document.getElementById('waOwn');
  var sendEl = document.getElementById('waSend');
  var reactsEl = document.getElementById('waReacts');
  var viewsLabel = document.getElementById('waViewsLabel');
  var toastEl = document.getElementById('waToast');
  var sheet = document.getElementById('waSheet');
  var sheetList = document.getElementById('waSheetList');
  var sheetTitle = document.getElementById('waSheetTitle');
  var replyForm = document.getElementById('waReplyForm');
  var replyInput = document.getElementById('waReplyInput');
  var pauseBtn = document.getElementById('waPause');

  var csrfInput = document.querySelector('input[name="csrfmiddlewaretoken"]');
  var CSRF = csrfInput ? csrfInput.value : '';

  var bars = [];
  var curFill = null;
  var videoEl = null;
  var raf = null, startTs = 0, duration = 5000, paused = false, pauseStamp = 0;
  var toastTimer = null, suppressUntil = 0, downAt = 0;

  function post(url, params) {
    var body = new URLSearchParams();
    Object.keys(params || {}).forEach(function (k) { body.append(k, params[k]); });
    return fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'X-CSRFToken': CSRF, 'X-Requested-With': 'XMLHttpRequest' },
      body: body
    }).then(function (r) {
      return r.json().catch(function () { return { ok: false, error: 'Réponse inattendue du serveur.' }; });
    }).catch(function () { return { ok: false, error: 'Connexion impossible. Réessayez.' }; });
  }

  function toast(text) {
    if (!toastEl) return;
    toastEl.textContent = text;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.hidden = true; }, 2400);
  }

  function fillAvatar(el, it) {
    el.innerHTML = '';
    if (it.avatar) {
      var im = document.createElement('img');
      im.src = it.avatar; im.alt = '';
      el.appendChild(im);
    } else {
      el.textContent = it.initials || '';
    }
  }

  function groupRange() {
    var it = items[idx];
    var a = idx, b = idx;
    while (a > 0 && items[a - 1].username === it.username) a--;
    while (b < items.length - 1 && items[b + 1].username === it.username) b++;
    return { a: a, b: b };
  }

  function buildBars() {
    var r = groupRange();
    barsEl.innerHTML = '';
    bars = [];
    for (var k = r.a; k <= r.b; k++) {
      var bar = document.createElement('span'); bar.className = 'wa-bar';
      var fill = document.createElement('i'); bar.appendChild(fill); barsEl.appendChild(bar);
      bars.push(fill);
    }
    for (var j = 0; j < idx - r.a; j++) bars[j].style.width = '100%';
    curFill = bars[idx - r.a];
  }

  function setPaused(p) {
    if (paused === p) return;
    paused = p;
    pauseBtn.classList.toggle('is-paused', p);
    var use = pauseBtn.querySelector('use');
    if (use) use.setAttribute('href', p ? '#i-play' : '#i-pause');
    if (videoEl) {
      if (p) { try { videoEl.pause(); } catch (e) {} }
      else { try { var pr = videoEl.play(); if (pr && pr.catch) pr.catch(function () {}); } catch (e) {} }
    }
    if (p) { pauseStamp = performance.now(); }
    else if (pauseStamp) { startTs += performance.now() - pauseStamp; pauseStamp = 0; }
  }

  function stopLoop() {
    if (raf) { cancelAnimationFrame(raf); raf = null; }
  }

  function markSeen(it) {
    if (it.mine || it.seen) return;
    it.seen = true;
    post(it.seenUrl, {}).then(function (res) {
      if (res && res.ok) it.views = res.views;
    });
  }

  function step(ts) {
    if (paused) { raf = requestAnimationFrame(step); return; }
    if (!curFill) { stopLoop(); return; }
    if (videoEl && !videoEl.error) {
      var d = videoEl.duration;
      if (d && isFinite(d) && d > 0) {
        curFill.style.width = Math.min(100, (videoEl.currentTime / d) * 100) + '%';
      }
      raf = requestAnimationFrame(step);
      return;
    }
    var e = ts - startTs;
    if (e >= duration) { curFill.style.width = '100%'; stopLoop(); next(); return; }
    curFill.style.width = Math.max(0, Math.min(100, (e / duration) * 100)) + '%';
    raf = requestAnimationFrame(step);
  }

  function closeViewer() { window.location.href = DATA.home || '/statuts/'; }

  function next() {
    if (idx >= items.length - 1) { closeViewer(); return; }
    idx++; render();
  }

  function prev() {
    if (idx <= 0) { render(); return; }
    idx--; render();
  }

  function render() {
    stopLoop();
    if (videoEl) { try { videoEl.pause(); } catch (e) {} videoEl = null; }
    paused = false; pauseStamp = 0;
    var useIcon = pauseBtn.querySelector('use');
    if (useIcon) useIcon.setAttribute('href', '#i-pause');
    pauseBtn.classList.remove('is-paused');

    var it = items[idx];
    bgEl.style.background = it.kind === 'text' ? it.bg : '#000';

    buildBars();
    fillAvatar(picEl, it);
    nameEl.textContent = it.author;
    whenEl.textContent = it.when;

    bodyEl.innerHTML = '';
    duration = 5000;
    if (it.kind === 'video' && it.media) {
      var v = document.createElement('video');
      v.className = 'wa-story-video';
      v.setAttribute('playsinline', '');
      v.playsInline = true;
      if (SAVE) {
        v.controls = true;
        v.autoplay = false;
        v.preload = 'none';
      } else {
        v.src = it.media;
        v.autoplay = true;
        v.preload = 'auto';
      }
      v.addEventListener('ended', function () { if (items[idx] && items[idx].id === it.id && !paused) next(); });
      v.addEventListener('loadedmetadata', function () { if (isFinite(v.duration) && v.duration > 0) duration = v.duration * 1000; });
      v.addEventListener('error', function () { if (items[idx] && items[idx].id === it.id) setTimeout(next, 1200); });
      bodyEl.appendChild(v);
      videoEl = v;
      if (SAVE) {
        var playBtn = document.createElement('button');
        playBtn.type = 'button';
        playBtn.className = 'wa-story-loadvideo';
        playBtn.innerHTML = '<svg class="icon"><use href="#i-play"></use></svg><span>Lire la vidéo</span>';
        bodyEl.appendChild(playBtn);
        playBtn.addEventListener('click', function (e) {
          e.stopPropagation();
          playBtn.remove();
          v.src = it.media;
          v.preload = 'auto';
          try {
            var p2 = v.play();
            if (p2 && p2.catch) p2.catch(function () { try { v.muted = true; v.play().catch(function () {}); } catch (err) {} });
          } catch (err) {}
        });
      } else {
        try {
          var pr = v.play();
          if (pr && pr.catch) {
            pr.catch(function () { try { v.muted = true; v.play().catch(function () {}); } catch (e) {} });
          }
        } catch (e) {}
      }
    } else if (it.kind === 'photo' && it.media) {
      var im = document.createElement('img');
      im.className = 'wa-story-photo';
      im.src = it.media; im.alt = 'Statut de ' + it.author;
      bodyEl.appendChild(im);
    } else {
      var tx = document.createElement('div');
      tx.className = 'wa-story-text';
      tx.style.fontFamily = it.font;
      tx.textContent = it.text;
      bodyEl.appendChild(tx);
    }
    if (it.kind !== 'text' && it.text) {
      var cap = document.createElement('div');
      cap.className = 'wa-story-caption';
      cap.textContent = it.text;
      bodyEl.appendChild(cap);
    }

    ownEl.hidden = !it.mine;
    sendEl.hidden = it.mine || !DATA.me;
    if (it.mine) {
      viewsLabel.textContent = it.views + (it.views > 1 ? ' vues' : ' vue');
    }
    markSeen(it);

    startTs = performance.now();
    raf = requestAnimationFrame(step);
  }

  document.getElementById('waNextBtn').addEventListener('click', function () {
    if (Date.now() < suppressUntil) return;
    next();
  });
  document.getElementById('waPrevBtn').addEventListener('click', function () {
    if (Date.now() < suppressUntil) return;
    prev();
  });

  ['waNextBtn', 'waPrevBtn'].forEach(function (id) {
    var zone = document.getElementById(id);
    zone.addEventListener('pointerdown', function () {
      downAt = Date.now();
      setPaused(true);
    });
    var release = function () {
      if (!downAt) return;
      var held = Date.now() - downAt;
      downAt = 0;
      setPaused(false);
      if (held > 400) suppressUntil = Date.now() + 600;
    };
    zone.addEventListener('pointerup', release);
    zone.addEventListener('pointercancel', release);
    zone.addEventListener('pointerleave', release);
  });

  pauseBtn.addEventListener('click', function (e) {
    e.stopPropagation();
    setPaused(!paused);
  });

  document.getElementById('waClose').addEventListener('click', closeViewer);

  (DATA.reactions || []).forEach(function (emoji) {
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'wa-reactbtn'; b.textContent = emoji;
    b.setAttribute('aria-label', 'Réagir ' + emoji);
    b.addEventListener('click', function () { react(emoji); });
    reactsEl.appendChild(b);
  });

  function react(emoji) {
    var it = items[idx];
    if (!it || it.mine) return;
    post(it.reactUrl, { emoji: emoji }).then(function (res) {
      if (!res.ok) { toast(res.error || 'Réaction impossible.'); return; }
      it.reactions = res.reactions || it.reactions;
      toast('Réaction envoyée ' + emoji);
    });
  }

  replyForm.addEventListener('submit', function (e) {
    e.preventDefault();
    var it = items[idx];
    if (!it) return;
    var text = (replyInput.value || '').trim();
    if (!text) return;
    post(it.replyUrl, { body: text }).then(function (res) {
      if (!res.ok) { toast(res.error || 'Réponse impossible.'); return; }
      replyInput.value = '';
      replyInput.blur();
      toast('Réponse envoyée ✓');
    });
  });

  function openSheet() {
    var it = items[idx];
    if (!it || !it.mine) return;
    sheetTitle.textContent = 'Vus par ' + it.views;
    sheetList.innerHTML = '';
    var list = it.viewers || [];
    if (!list.length) {
      var empty = document.createElement('div');
      empty.className = 'wa-sheet-empty';
      empty.textContent = "Personne n'a encore vu ce statut.";
      sheetList.appendChild(empty);
    } else {
      list.forEach(function (v) {
        var row = document.createElement('a');
        row.className = 'wa-sheet-row'; row.href = v.url;
        var av = document.createElement('span'); av.className = 'avatar';
        fillAvatar(av, v); row.appendChild(av);
        var nm = document.createElement('span'); nm.className = 'wa-sheet-name';
        var st = document.createElement('strong'); st.textContent = v.name; nm.appendChild(st);
        var sm = document.createElement('small'); sm.textContent = v.when; nm.appendChild(sm);
        row.appendChild(nm);
        if (v.emoji) { var em = document.createElement('span'); em.className = 'wa-sheet-emoji'; em.textContent = v.emoji; row.appendChild(em); }
        sheetList.appendChild(row);
      });
    }
    sheet.hidden = false;
    setPaused(true);
  }

  document.getElementById('waViewersBtn').addEventListener('click', openSheet);
  document.getElementById('waSheetClose').addEventListener('click', function () {
    sheet.hidden = true;
    setPaused(false);
  });
  sheet.addEventListener('click', function (e) {
    if (e.target === sheet) { sheet.hidden = true; setPaused(false); }
  });

  document.getElementById('waDelete').addEventListener('click', function () {
    var it = items[idx];
    if (!it || !it.mine) return;
    post(it.deleteUrl, {}).then(function (res) {
      if (!res.ok) { toast(res.error || 'Suppression impossible.'); return; }
      window.location.href = res.redirect || DATA.home;
    });
  });

  var tStartY = null, tStartX = null;
  root.addEventListener('touchstart', function (e) {
    if (e.touches.length === 1) { tStartY = e.touches[0].clientY; tStartX = e.touches[0].clientX; }
  }, { passive: true });
  root.addEventListener('touchend', function (e) {
    if (tStartY === null) return;
    var t = e.changedTouches[0];
    var dy = t.clientY - tStartY;
    var dx = Math.abs(t.clientX - tStartX);
    tStartY = null;
    if (dy > 90 && dx < 80) closeViewer();
  }, { passive: true });

  document.addEventListener('keydown', function (e) {
    if (sheet.hidden === false) return;
    if (e.key === 'Escape') closeViewer();
    else if (e.key === 'ArrowRight') next();
    else if (e.key === 'ArrowLeft') prev();
    else if (e.key === ' ') { e.preventDefault(); setPaused(!paused); }
  });

  root.hidden = false;
  document.documentElement.style.overflow = 'hidden';
  render();
})();
