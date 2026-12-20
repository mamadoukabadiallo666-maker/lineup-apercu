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
    var inputs = Array.prototype.slice.call(form.querySelectorAll('input[type="file"][name="attachment"]'));
    if (!box || !inputs.length) return;
    var url = null;
    function clear() {
      if (url) { try { URL.revokeObjectURL(url); } catch (e) {} url = null; }
      box.innerHTML = '';
      box.classList.add('hidden');
      form.classList.remove('has-attachment');
    }
    window.LineupClearChatPreview = clear;
    inputs.forEach(function (input) {
      input.addEventListener('change', function () {
        clear();
        inputs.forEach(function (other) { if (other !== input) other.value = ''; });
        var f = input.files && input.files[0];
        if (!f) return;
        url = URL.createObjectURL(f);
        var t = (f.type || '').toLowerCase();
        var card = document.createElement('div');
        card.className = 'wa-attach-card';
        var rm = closeButton('Retirer la pièce jointe');
        rm.addEventListener('click', function () { input.value = ''; clear(); });
        if (t.indexOf('image/') === 0 || /\.(jpe?g|jfif|png|apng|gif|webp|bmp|tiff?|heic|heif|avif|jxl|svg|ico|psd|dng|cr[23]|nef|arw|raf|rw2|orf|pef|srw)$/i.test(f.name || '')) {
          var img = document.createElement('img'); img.src = url; img.alt = 'Aperçu de la photo'; card.appendChild(img);
          card.appendChild(rm);
        } else if (t.indexOf('video/') === 0) {
          var vid = document.createElement('video'); vid.src = url; vid.controls = true; vid.muted = true; vid.playsInline = true; vid.preload = 'metadata'; card.appendChild(vid);
          card.appendChild(rm);
        } else if (t.indexOf('audio/') === 0) {
          var ic = document.createElement('span'); ic.className = 'wa-attach-ico'; ic.innerHTML = svgIcon('i-mic');
          var meta = document.createElement('span'); meta.className = 'wa-attach-meta';
          var strong = document.createElement('strong'); strong.textContent = f.name;
          var sub = document.createElement('span'); sub.textContent = 'Audio · ' + humanSize(f.size);
          meta.appendChild(strong); meta.appendChild(sub);
          card.appendChild(ic); card.appendChild(meta);
          var au;
          if (window.LineupCreateVoice) {
            au = window.LineupCreateVoice(url, 'metadata');
            au.classList.add('wa-voice-preview');
          } else {
            au = document.createElement('audio'); au.src = url; au.controls = true; au.preload = 'metadata';
          }
          card.appendChild(au);
          card.appendChild(rm);
        } else {
          var ic2 = document.createElement('span'); ic2.className = 'wa-attach-ico'; ic2.innerHTML = svgIcon('i-clip');
          var meta2 = document.createElement('span'); meta2.className = 'wa-attach-meta';
          var strong2 = document.createElement('strong'); strong2.textContent = f.name;
          var sub2 = document.createElement('span'); sub2.textContent = 'Document · ' + humanSize(f.size);
          meta2.appendChild(strong2); meta2.appendChild(sub2);
          card.appendChild(ic2); card.appendChild(meta2);
          card.appendChild(rm);
        }
        box.appendChild(card);
        box.classList.remove('hidden');
        form.classList.add('has-attachment');
      });
    });
    form.addEventListener('reset', function () { setTimeout(clear, 0); });
  });
})();
