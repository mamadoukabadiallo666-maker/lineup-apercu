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

  /* ---------- Réduction des photos sur le téléphone avant l'envoi ---------- */
  function compresserPhoto(fichier) {
    return new Promise(function (resolve) {
      try {
        if (!fichier || !/^image\//.test(fichier.type || '') || fichier.size < 300 * 1024) {
          resolve(fichier);
          return;
        }
        var lecteur = new FileReader();
        lecteur.onload = function () {
          var image = new Image();
          image.onload = function () {
            try {
              var maximum = 1600;
              var rapport = Math.min(1, maximum / Math.max(image.width || maximum, image.height || maximum));
              var largeur = Math.max(1, Math.round((image.width || maximum) * rapport));
              var hauteur = Math.max(1, Math.round((image.height || maximum) * rapport));
              var toile = document.createElement('canvas');
              toile.width = largeur;
              toile.height = hauteur;
              toile.getContext('2d').drawImage(image, 0, 0, largeur, hauteur);
              toile.toBlob(function (morceau) {
                if (!morceau || morceau.size >= fichier.size) { resolve(fichier); return; }
                var nom = (fichier.name || 'photo').replace(/\.[^.]+$/, '') + '.jpg';
                try {
                  resolve(new File([morceau], nom, { type: 'image/jpeg', lastModified: Date.now() }));
                } catch (e) {
                  resolve(fichier);
                }
              }, 'image/jpeg', 0.82);
            } catch (e) { resolve(fichier); }
          };
          image.onerror = function () { resolve(fichier); };
          image.src = lecteur.result;
        };
        lecteur.onerror = function () { resolve(fichier); };
        lecteur.readAsDataURL(fichier);
      } catch (e) { resolve(fichier); }
    });
  }

  /* ---------- Publication : aperçu et cumul des photos, vidéos, notes vocales ---------- */
  document.querySelectorAll('form[data-upload="post"]').forEach(function (form) {
    var box = form.querySelector('.up-preview');
    if (!box) return;
    var inputs = form.querySelectorAll('input[type="file"][name="image"], input[type="file"][name="video"], input[type="file"][name="audio"]');
    var urls = [];
    var memoire = {};
    var MAX = { image: 7, video: 1, audio: 1 };

    function cleDe(f) { return f.name + '|' + f.size + '|' + (f.lastModified || 0); }

    function listeDe(inp) {
      if (memoire[inp.name]) return memoire[inp.name];
      return inp.files ? Array.prototype.slice.call(inp.files) : [];
    }

    function poser(inp, liste) {
      var max = MAX[inp.name] || 1;
      liste = liste.slice(0, max);
      memoire[inp.name] = liste;
      try {
        var dt = new DataTransfer();
        liste.forEach(function (f) { dt.items.add(f); });
        inp.files = dt.files;
      } catch (e) {
        // Navigateur ancien : on garde la dernière photo choisie
        if (liste.length) {
          memoire[inp.name] = [liste[liste.length - 1]];
        } else {
          memoire[inp.name] = [];
        }
      }
    }

    function clear() {
      urls.forEach(function (adresse) { try { URL.revokeObjectURL(adresse); } catch (e) {} });
      urls = [];
      box.innerHTML = '';
      box.hidden = true;
      form.classList.remove('has-media');
    }

    function retirer(inp, fichier) {
      poser(inp, listeDe(inp).filter(function (autre) { return cleDe(autre) !== cleDe(fichier); }));
      refresh();
    }

    function apercuPhoto(card, fichier) {
      var img = document.createElement('img');
      img.alt = '';
      img.onerror = function () {
        card.innerHTML = '';
        var ph = document.createElement('span');
        ph.className = 'up-ph';
        ph.textContent = 'Photo';
        card.appendChild(ph);
      };
      card.appendChild(img);
      try {
        var lecteur = new FileReader();
        lecteur.onload = function () { img.src = lecteur.result; };
        lecteur.onerror = img.onerror;
        lecteur.readAsDataURL(fichier);
      } catch (e) {
        img.onerror();
      }
    }

    function refresh() {
      clear();
      var total = 0;
      inputs.forEach(function (inp) {
        var liste = listeDe(inp);
        if (!liste.length) return;
        var kind = inp.name;
        // Les photos choisies restent ensemble dans une seule case, en grille.
        var conteneur = null;
        if (kind === 'image') {
          conteneur = document.createElement('div');
          conteneur.className = 'up-grid up-grid-' + (liste.length >= 5 ? 'many' : liste.length);
          box.appendChild(conteneur);
        }
        liste.forEach(function (f) {
          var url = URL.createObjectURL(f);
          urls.push(url);
          var card = document.createElement('div');
          card.className = 'up-card up-' + kind;
          if (kind === 'image') {
            apercuPhoto(card, f);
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
          rm.addEventListener('click', function () { retirer(inp, f); });
          card.appendChild(rm);
          if (conteneur) { conteneur.appendChild(card); } else { box.appendChild(card); }
          total += 1;
        });
      });
      if (!total) return;
      box.hidden = false;
      form.classList.add('has-media');
    }

    inputs.forEach(function (inp) {
      inp.addEventListener('change', function () {
        var nouveaux = inp.files ? Array.prototype.slice.call(inp.files) : [];
        if (!nouveaux.length) {
          poser(inp, listeDe(inp));
          refresh();
          return;
        }
        form.classList.add('is-compressing');
        Promise.all(nouveaux.map(function (f) {
          return inp.name === 'image' ? compresserPhoto(f) : Promise.resolve(f);
        })).then(function (prets) {
          var deja = listeDe(inp).slice();
          var vus = {};
          deja.forEach(function (f) { vus[cleDe(f)] = true; });
          prets.forEach(function (f) {
            if (!f) return;
            var marque = cleDe(f);
            if (!vus[marque]) { deja.push(f); vus[marque] = true; }
          });
          poser(inp, deja);
          refresh();
        }).then(function () {
          form.classList.remove('is-compressing');
        });
      });
    });
    form.addEventListener('reset', function () {
      memoire = {};
      setTimeout(refresh, 0);
    });
  });

  /* ---------- Publication : enregistrement d'une vraie note vocale ---------- */
  document.querySelectorAll('form[data-upload="post"]').forEach(function (form) {
    var micBtn = form.querySelector('.post-voice-btn');
    var audioInput = form.querySelector('input[type="file"][name="audio"]');
    if (!micBtn || !audioInput) return;
    var previewBox = form.querySelector('.up-preview');
    var bar = document.createElement('div');
    bar.className = 'post-voice-bar';
    bar.hidden = true;
    bar.innerHTML = '<span class="voice-dot"></span><span class="voice-time">0:00</span><span class="voice-hint">Enregistrement… Appuyez sur le micro pour arrêter</span><button type="button" class="voice-ctl post-voice-cancel" title="Effacer l\'enregistrement" aria-label="Effacer l\'enregistrement"><svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"></path></svg></button>';
    if (previewBox && previewBox.parentNode === form) form.insertBefore(bar, previewBox); else form.appendChild(bar);
    var barTime = bar.querySelector('.voice-time');
    var barHint = bar.querySelector('.voice-hint');
    var cancelBtn = bar.querySelector('.post-voice-cancel');
    var labelSpan = micBtn.querySelector('span');
    var baseLabel = labelSpan ? labelSpan.textContent : '';
    var recorder = null, streamRef = null, chunks = [], recording = false, discardOnStop = false, pendingSubmit = false;
    var timer = null, seconds = 0, recordingStart = 0, currentMime = 'audio/webm';
    function fmt(n) { var m = Math.floor(n / 60), s = n % 60; return m + ':' + (s < 10 ? '0' : '') + s; }
    function stopTimer() { if (timer) { clearInterval(timer); timer = null; } }
    function tick() { if (!recording) return; seconds = Math.floor((Date.now() - recordingStart) / 1000); barTime.textContent = fmt(seconds); if (seconds >= 120) stopRecording(false); }
    function startTimer() { stopTimer(); recordingStart = Date.now() - seconds * 1000; timer = setInterval(tick, 250); tick(); }
    function resetUI() {
      recording = false; stopTimer(); bar.hidden = true; bar.classList.remove('paused');
      form.classList.remove('post-voice-recording'); micBtn.classList.remove('recording');
      micBtn.setAttribute('aria-pressed', 'false'); micBtn.title = 'Enregistrer une note vocale'; micBtn.setAttribute('aria-label', 'Enregistrer une note vocale');
      if (labelSpan) labelSpan.textContent = baseLabel;
    }
    function stopRecording(discard) {
      discardOnStop = !!discard;
      if (!discard) pendingSubmit = pendingSubmit || false;
      if (!recorder || recorder.state === 'inactive') { resetUI(); return; }
      try { recorder.stop(); } catch (e) { resetUI(); }
    }
    micBtn.addEventListener('click', function (event) {
      event.preventDefault();
      if (recording) { stopRecording(false); return; }
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder) {
        try { audioInput.click(); } catch (e) {}
        return;
      }
      if (audioInput.value) { try { audioInput.value = ''; audioInput.dispatchEvent(new Event('change', { bubbles: true })); } catch (e) {} }
      micBtn.disabled = true;
      navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
        micBtn.disabled = false;
        streamRef = stream;
        var mime = '';
        if (MediaRecorder.isTypeSupported) {
          if (MediaRecorder.isTypeSupported('audio/webm;codecs=opus')) mime = 'audio/webm;codecs=opus';
          else if (MediaRecorder.isTypeSupported('audio/webm')) mime = 'audio/webm';
          else if (MediaRecorder.isTypeSupported('audio/mp4')) mime = 'audio/mp4';
          else if (MediaRecorder.isTypeSupported('audio/ogg;codecs=opus')) mime = 'audio/ogg;codecs=opus';
        }
        try { recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream); }
        catch (e) { recorder = new MediaRecorder(stream); mime = recorder.mimeType || 'audio/webm'; }
        currentMime = recorder.mimeType || mime || 'audio/webm';
        chunks = []; seconds = 0; discardOnStop = false; pendingSubmit = false; recording = true;
        recorder.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
        recorder.onstop = function () {
          stopTimer();
          if (streamRef) { streamRef.getTracks().forEach(function (t) { t.stop(); }); streamRef = null; }
          var wasDiscard = discardOnStop, shouldSubmit = pendingSubmit, collected = chunks.slice();
          resetUI(); recorder = null; chunks = []; discardOnStop = false; pendingSubmit = false;
          if (wasDiscard || !collected.length) return;
          var blob = new Blob(collected, { type: currentMime || 'audio/webm' });
          if (blob.size < 200) { alert("L'enregistrement est vide. Réessayez en parlant plus près du micro."); return; }
          var ext = currentMime.indexOf('mp4') !== -1 ? 'm4a' : (currentMime.indexOf('ogg') !== -1 ? 'ogg' : 'webm');
          var file = new File([blob], 'note-vocale-' + Date.now() + '.' + ext, { type: currentMime || 'audio/webm' });
          try {
            var dt = new DataTransfer(); dt.items.add(file); audioInput.files = dt.files;
            audioInput.dispatchEvent(new Event('change', { bubbles: true }));
          } catch (e) { alert("Impossible d'ajouter la note vocale."); return; }
          if (shouldSubmit) { if (form.requestSubmit) form.requestSubmit(); else form.submit(); }
        };
        recorder.start(250);
        barTime.textContent = '0:00'; barHint.textContent = 'Enregistrement… Appuyez sur le micro pour arrêter';
        bar.hidden = false; form.classList.add('post-voice-recording');
        micBtn.classList.add('recording'); micBtn.setAttribute('aria-pressed', 'true');
        micBtn.title = "Arrêter l'enregistrement"; micBtn.setAttribute('aria-label', "Arrêter l'enregistrement");
        if (labelSpan) labelSpan.textContent = 'Arrêter'; startTimer();
      }).catch(function () {
        micBtn.disabled = false;
        alert("Micro refusé. Autorisez le microphone dans les réglages du téléphone.");
      });
    });
    cancelBtn.addEventListener('click', function () { if (recording) { pendingSubmit = false; stopRecording(true); } });
    form.addEventListener('submit', function (event) {
      if (!recording) return;
      event.preventDefault(); event.stopImmediatePropagation(); pendingSubmit = true; stopRecording(false);
    }, true);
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
