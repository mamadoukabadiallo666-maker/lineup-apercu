/* LineUp — aperçus avant envoi : publications façon Facebook, pièces jointes façon WhatsApp */
(function () {
  'use strict';
  function humanSize(n) {
    if (n < 1024) return n + ' o';
    if (n < 1048576) return Math.round(n / 1024) + ' Ko';
    return (n / 1048576).toFixed(1).replace('.', ',') + ' Mo';
  }
  function svgIcon(id) { return '<svg class="icon"><use href="#' + id + '"></use></svg>'; }
  function closeButton(label) {
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'up-remove';
    b.title = 'Retirer';
    b.setAttribute('aria-label', label);
    b.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>';
    return b;
  }

  /* ---------- Publication : aperçu de la photo, de la vidéo ou de la note vocale ---------- */
  document.querySelectorAll('form[data-upload="post"]').forEach(function (form) {
    var box = form.querySelector('.up-preview');
    if (!box) return;
    var inputs = form.querySelectorAll('input[type="file"][name="image"], input[type="file"][name="video"], input[type="file"][name="audio"]');
    var urls = [];
    function clear() {
      urls.forEach(function (u) { try { URL.revokeObjectURL(u); } catch (e) {} });
      urls = [];
      box.innerHTML = '';
      box.hidden = true;
      form.classList.remove('has-media');
    }
    function refresh() {
      clear();
      var cards = [];
      inputs.forEach(function (inp) {
        var f = inp.files && inp.files[0];
        if (!f) return;
        var kind = inp.name;
        var url = URL.createObjectURL(f);
        urls.push(url);
        var card = document.createElement('div');
        card.className = 'up-card up-' + kind;
        if (kind === 'image') {
          var img = document.createElement('img');
          img.src = url; img.alt = 'Aperçu de la photo';
          card.appendChild(img);
        } else if (kind === 'video') {
          var vid = document.createElement('video');
          vid.src = url; vid.controls = true; vid.muted = true; vid.playsInline = true; vid.preload = 'metadata';
          card.appendChild(vid);
        } else {
          card.innerHTML = '<span class="up-file-ico">' + svgIcon('i-mic') + '</span><span class="up-file-meta"><strong></strong><span></span></span>';
          card.querySelector('strong').textContent = f.name;
          card.querySelector('.up-file-meta span').textContent = 'Note vocale · ' + humanSize(f.size);
        }
        var rm = closeButton('Retirer ce fichier');
        rm.addEventListener('click', function () { inp.value = ''; refresh(); });
        card.appendChild(rm);
        cards.push(card);
      });
      if (!cards.length) return;
      cards.forEach(function (c) { box.appendChild(c); });
      box.hidden = false;
      form.classList.add('has-media');
    }
    inputs.forEach(function (inp) { inp.addEventListener('change', refresh); });
    form.addEventListener('reset', function () { setTimeout(refresh, 0); });
  });

  /* ---------- Discussion : aperçu de la pièce jointe avant l'envoi ---------- */
  document.querySelectorAll('form[data-upload="chat"]').forEach(function (form) {
    var box = form.querySelector('.wa-attach-preview');
    var input = form.querySelector('input[type="file"][name="attachment"]');
    if (!box || !input) return;
    var url = null;
    function clear() {
      if (url) { try { URL.revokeObjectURL(url); } catch (e) {} url = null; }
      box.innerHTML = '';
      box.classList.add('hidden');
      form.classList.remove('has-attachment');
    }
    window.LineupClearChatPreview = clear;
    input.addEventListener('change', function () {
      clear();
      var f = input.files && input.files[0];
      if (!f) return;
      url = URL.createObjectURL(f);
      var t = (f.type || '').toLowerCase();
      var card = document.createElement('div');
      card.className = 'wa-attach-card';
      if (t.indexOf('image/') === 0) {
        var img = document.createElement('img'); img.src = url; img.alt = 'Aperçu de la photo'; card.appendChild(img);
      } else if (t.indexOf('video/') === 0) {
        var vid = document.createElement('video'); vid.src = url; vid.controls = true; vid.muted = true; vid.playsInline = true; vid.preload = 'metadata'; card.appendChild(vid);
      } else {
        var ic = document.createElement('span');
        ic.className = 'wa-attach-ico';
        ic.innerHTML = svgIcon(t.indexOf('audio/') === 0 ? 'i-mic' : 'i-clip');
        var meta = document.createElement('span');
        meta.className = 'wa-attach-meta';
        var strong = document.createElement('strong'); strong.textContent = f.name;
        var sub = document.createElement('span');
        sub.textContent = (t.indexOf('audio/') === 0 ? 'Audio' : 'Pièce jointe') + ' · ' + humanSize(f.size);
        meta.appendChild(strong); meta.appendChild(sub);
        card.appendChild(ic); card.appendChild(meta);
        if (t.indexOf('audio/') === 0) { var au = document.createElement('audio'); au.src = url; au.controls = true; au.preload = 'metadata'; card.appendChild(au); }
      }
      var rm = closeButton('Retirer la pièce jointe');
      rm.addEventListener('click', function () { input.value = ''; clear(); });
      card.appendChild(rm);
      box.appendChild(card);
      box.classList.remove('hidden');
      form.classList.add('has-attachment');
    });
    form.addEventListener('reset', function () { setTimeout(clear, 0); });
  });
})();
