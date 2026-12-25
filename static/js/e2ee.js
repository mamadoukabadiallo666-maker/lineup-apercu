/* LineUp — chiffrement de bout en bout des discussions (v2).
   - Discussion privée : clé partagée ECDH + AES-GCM, texte préfixé par "lu1:".
   - Groupe : clé de message aléatoire, enveloppée pour chaque membre ("lu3:" + JSON).
   La clé privée reste sur le téléphone ; le serveur ne voit que du texte chiffré. */
(function () {
  'use strict';
  var CLE_PRIVEE = 'lu_e2ee_v1_priv';
  var CLE_PUBLIQUE = 'lu_e2ee_v1_pub';
  var P1 = 'lu1:';
  var P3 = 'lu3:';
  var P4 = 'lu4:';
  var clePrivee = null;
  var publiee = false;
  var chargement = null;
  var pubs = {};
  var partagees = {};

  function versBase64(buffer) {
    var octets = new Uint8Array(buffer), s = '';
    for (var i = 0; i < octets.length; i++) s += String.fromCharCode(octets[i]);
    return btoa(s);
  }
  function depuisBase64(texte) {
    var s = atob(texte), octets = new Uint8Array(s.length);
    for (var i = 0; i < s.length; i++) octets[i] = s.charCodeAt(i);
    return octets;
  }
  function jetonCsrf() {
    var el = document.querySelector('input[name=csrfmiddlewaretoken]');
    if (el && el.value) return el.value;
    var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }
  function stockageLire(cle) { try { return localStorage.getItem(cle); } catch (e) { return null; } }
  function stockageEcrire(cle, valeur) { try { localStorage.setItem(cle, valeur); } catch (e) {} }
  function zone() { return document.getElementById('messages'); }
  function data() { var z = zone(); return z && z.dataset ? z.dataset : {}; }
  function moi() { return data().moi || ''; }
  function peer() { return data().peer || ''; }
  function listeMembres() {
    var v = data().membres || '';
    return v ? v.split(',').filter(function (x) { return !!x; }) : [];
  }
  function mode() { return peer() ? 'prive' : (listeMembres().length ? 'groupe' : ''); }
  function estChiffre(texte) {
    return typeof texte === 'string' && (texte.indexOf(P1) === 0 || texte.indexOf(P3) === 0 || texte.indexOf(P4) === 0);
  }

  async function clePriveeChargee() {
    if (clePrivee) return clePrivee;
    var brut = stockageLire(CLE_PRIVEE);
    if (brut) {
      try {
        clePrivee = await crypto.subtle.importKey('jwk', JSON.parse(brut), { name: 'ECDH', namedCurve: 'P-256' }, false, ['deriveBits']);
        return clePrivee;
      } catch (e) {}
    }
    var paire = await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits']);
    var pj = await crypto.subtle.exportKey('jwk', paire.privateKey);
    var qj = await crypto.subtle.exportKey('jwk', paire.publicKey);
    stockageEcrire(CLE_PRIVEE, JSON.stringify(pj));
    stockageEcrire(CLE_PUBLIQUE, JSON.stringify(qj));
    clePrivee = await crypto.subtle.importKey('jwk', pj, { name: 'ECDH', namedCurve: 'P-256' }, false, ['deriveBits']);
    return clePrivee;
  }

  async function publierCle() {
    if (publiee) return;
    var pub = stockageLire(CLE_PUBLIQUE);
    if (!pub) return;
    try {
      await fetch('/discussions/cle/', {
        method: 'POST',
        headers: { 'X-Requested-With': 'XMLHttpRequest', 'X-CSRFToken': jetonCsrf(), 'Content-Type': 'application/x-www-form-urlencoded' },
        body: 'cle=' + encodeURIComponent(pub)
      });
      publiee = true;
    } catch (e) {}
  }

  async function publiqueDe(userId) {
    userId = String(userId);
    if (userId === moi()) {
      var p = stockageLire(CLE_PUBLIQUE);
      return p ? JSON.parse(p) : null;
    }
    if (pubs[userId]) return pubs[userId];
    var reponse = await fetch('/discussions/cle/' + encodeURIComponent(userId) + '/', { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
    var donnees = await reponse.json();
    if (!donnees || !donnees.cle) return null;
    pubs[userId] = JSON.parse(donnees.cle);
    return pubs[userId];
  }

  async function clePartagee(userId) {
    userId = String(userId);
    if (partagees[userId]) return partagees[userId];
    var pubJwk = await publiqueDe(userId);
    if (!pubJwk) return null;
    var privee = await clePriveeChargee();
    var pub = await crypto.subtle.importKey('jwk', pubJwk, { name: 'ECDH', namedCurve: 'P-256' }, false, []);
    var secret = await crypto.subtle.deriveBits({ name: 'ECDH', public: pub }, privee, 256);
    var k = await crypto.subtle.importKey('raw', secret, { name: 'AES-GCM' }, false, ['encrypt', 'decrypt']);
    partagees[userId] = k;
    return k;
  }

  async function preparer() {
    if (!mode()) return false;
    if (!window.crypto || !crypto.subtle) return false;
    await clePriveeChargee();
    await publierCle();
    if (mode() === 'prive') return !!(await clePartagee(peer()));
    var ids = listeMembres();
    for (var i = 0; i < ids.length; i++) { await clePartagee(ids[i]); }
    return true;
  }

  function pret() {
    if (!mode()) return Promise.resolve(false);
    if (clePrivee && (partagees[peer()] || mode() === 'groupe')) return Promise.resolve(true);
    if (chargement) return chargement;
    chargement = preparer().catch(function () { return false; }).then(function (ok) {
      chargement = null;
      return !!ok;
    });
    return chargement;
  }

  async function chiffrer(texte) {
    try {
      if (!mode()) return '';
      var ok = await pret();
      if (!ok) return '';
      if (mode() === 'prive') {
        partagees = {};
        pubs = {};
        var k = await clePartagee(peer());
        if (!k) return '';
        var iv = crypto.getRandomValues(new Uint8Array(12));
        var c = await crypto.subtle.encrypt({ name: 'AES-GCM', iv: iv }, k, new TextEncoder().encode(texte));
        var total = new Uint8Array(12 + c.byteLength);
        total.set(iv, 0);
        total.set(new Uint8Array(c), 12);
        return P1 + versBase64(total);
      }
      partagees = {};
      pubs = {};
      var ids = listeMembres();
      if (!ids.length) return '';
      var gk = await crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, true, ['encrypt', 'decrypt']);
      var ivg = crypto.getRandomValues(new Uint8Array(12));
      var cg = await crypto.subtle.encrypt({ name: 'AES-GCM', iv: ivg }, gk, new TextEncoder().encode(texte));
      var brut = await crypto.subtle.exportKey('raw', gk);
      var env = {};
      for (var i = 0; i < ids.length; i++) {
        var id = String(ids[i]);
        var kw = await clePartagee(id);
        if (!kw) return '';
        var ivk = crypto.getRandomValues(new Uint8Array(12));
        var w = await crypto.subtle.encrypt({ name: 'AES-GCM', iv: ivk }, kw, brut);
        var tot = new Uint8Array(12 + w.byteLength);
        tot.set(ivk, 0);
        tot.set(new Uint8Array(w), 12);
        env[id] = versBase64(tot);
      }
      return P3 + JSON.stringify({ v: 3, iv: versBase64(ivg), c: versBase64(cg), k: env });
    } catch (e) { return ''; }
  }

  async function dechiffrer(texte, auteur) {
    try {
      if (texte.indexOf(P1) === 0) {
        var k = await clePartagee(peer());
        if (!k) return '';
        var brut = depuisBase64(texte.slice(P1.length));
        var clair = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: brut.slice(0, 12) }, k, brut.slice(12));
        return new TextDecoder().decode(clair);
      }
      if (texte.indexOf(P3) === 0) {
        var d = JSON.parse(texte.slice(P3.length));
        var env = d.k && d.k[moi()];
        if (!env) return '';
        var kw = await clePartagee(String(auteur || ''));
        if (!kw) return '';
        var eb = depuisBase64(env);
        var brutk = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: eb.slice(0, 12) }, kw, eb.slice(12));
        var gk = await crypto.subtle.importKey('raw', brutk, { name: 'AES-GCM' }, false, ['decrypt']);
        var clairg = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: depuisBase64(d.iv) }, gk, depuisBase64(d.c));
        return new TextDecoder().decode(clairg);
      }
      return '';
    } catch (e) { return ''; }
  }

  async function cleEnveloppe(texte, auteur) {
    var d = JSON.parse(texte.slice(P4.length));
    var env = d.k && d.k[moi()];
    if (!env) return null;
    var kw = await clePartagee(String(auteur || ''));
    if (!kw) return null;
    var eb = depuisBase64(env);
    var brutk = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: eb.slice(0, 12) }, kw, eb.slice(12));
    return await crypto.subtle.importKey('raw', brutk, { name: 'AES-GCM' }, false, ['decrypt']);
  }

  function typeMime(url) {
    var m = String(url).split('?')[0].match(/\.([a-z0-9]+)$/i);
    var ext = m ? m[1].toLowerCase() : '';
    var t = {
      jpg: 'image/jpeg', jpeg: 'image/jpeg', jpe: 'image/jpeg', jfif: 'image/jpeg', png: 'image/png', apng: 'image/png',
      gif: 'image/gif', webp: 'image/webp', bmp: 'image/bmp', heic: 'image/heic', heif: 'image/heif', avif: 'image/avif',
      mp4: 'video/mp4', mov: 'video/quicktime', mkv: 'video/x-matroska',
      mp3: 'audio/mpeg', ogg: 'audio/ogg', wav: 'audio/wav', m4a: 'audio/mp4', aac: 'audio/aac', opus: 'audio/ogg', webm: 'audio/webm'
    };
    return t[ext] || 'application/octet-stream';
  }

  var urlsClaires = {};
  async function obtUrlClaire(url, cle) {
    if (urlsClaires[url]) return urlsClaires[url];
    var reponse = await fetch(url);
    var buf = await reponse.arrayBuffer();
    var iv = new Uint8Array(buf.slice(0, 12));
    var clair = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: iv }, cle, buf.slice(12));
    var u = URL.createObjectURL(new Blob([clair], { type: typeMime(url) }));
    urlsClaires[url] = u;
    return u;
  }

  async function media(wrap, texte, auteur) {
    try {
      if (!wrap || !texte || texte.indexOf(P4) !== 0) return;
      var cle = await cleEnveloppe(texte, auteur);
      if (!cle) return;
      var cibles = wrap.querySelectorAll('img.attachment-image, video.attachment-video, audio.wa-voice-audio, a.attachment, a.attach-download');
      for (var i = 0; i < cibles.length; i++) {
        var el = cibles[i];
        var url = el.getAttribute('src') || el.getAttribute('href');
        if (!url || url.indexOf('blob:') === 0) continue;
        try {
          var u = await obtUrlClaire(url, cle);
          if (el.tagName === 'IMG') { el.src = u; el.dataset.lightbox = u; }
          else if (el.tagName === 'VIDEO' || el.tagName === 'AUDIO') { el.src = u; try { el.load(); } catch (e) {} }
          else { el.href = u; }
        } catch (e) {}
      }
    } catch (e) {}
  }

  async function chiffrerFichier(file) {
    try {
      if (!mode() || !file || !file.size) return null;
      var ok = await pret();
      if (!ok) return null;
      partagees = {};
      pubs = {};
      var ids = listeMembres();
      if (!ids.length) return null;
      var gk = await crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, true, ['encrypt', 'decrypt']);
      var brut = await crypto.subtle.exportKey('raw', gk);
      var source = await file.arrayBuffer();
      var iv = crypto.getRandomValues(new Uint8Array(12));
      var chiffre = await crypto.subtle.encrypt({ name: 'AES-GCM', iv: iv }, gk, source);
      var sortie = new Uint8Array(12 + chiffre.byteLength);
      sortie.set(iv, 0);
      sortie.set(new Uint8Array(chiffre), 12);
      var env = {};
      for (var i = 0; i < ids.length; i++) {
        var id = String(ids[i]);
        var kw = await clePartagee(id);
        if (!kw) return null;
        var ivk = crypto.getRandomValues(new Uint8Array(12));
        var w = await crypto.subtle.encrypt({ name: 'AES-GCM', iv: ivk }, kw, brut);
        var tot = new Uint8Array(12 + w.byteLength);
        tot.set(ivk, 0);
        tot.set(new Uint8Array(w), 12);
        env[id] = versBase64(tot);
      }
      var nouveau = new File([sortie], file.name || 'fichier', { type: file.type || 'application/octet-stream' });
      return { fichier: nouveau, enveloppe: P4 + JSON.stringify({ v: 4, k: env }) };
    } catch (e) { return null; }
  }

  function dechiffrerDans(el, texte, auteur) {
    if (!el || !estChiffre(texte)) return;
    if (texte.indexOf(P4) === 0) { el.style.display = 'none'; return; }
    el.textContent = '🔒 Déchiffrement…';
    pret().then(function (ok) {
      if (!ok) {
        el.textContent = '🔒 Message chiffré (illisible sur cet appareil)';
        return;
      }
      dechiffrer(texte, auteur).then(function (clair) {
        if (clair !== '') el.textContent = clair;
        else el.textContent = '🔒 Message chiffré (illisible sur cet appareil)';
      });
    });
  }

  function dechiffrerPage() {
    if (!mode()) return;
    pret().then(function (ok) {
      if (!ok) return;
      var msgs = document.querySelectorAll('#messages .msg');
      for (var i = 0; i < msgs.length; i++) {
        var msg = msgs[i];
        var bulle = msg.querySelector('.bubble');
        var t = bulle ? (bulle.textContent || '').trim() : '';
        var auteur = msg.dataset ? msg.dataset.auteur : '';
        if (t.indexOf(P4) === 0) { bulle.style.display = 'none'; media(msg, t, auteur); continue; }
        if (estChiffre(t)) dechiffrerDans(bulle, t, auteur);
      }
    });
  }

  window.LineupE2EE = {
    chiffrer: chiffrer,
    chiffrerFichier: chiffrerFichier,
    media: media,
    dechiffrerDans: dechiffrerDans,
    dechiffrerPage: dechiffrerPage,
    estChiffre: estChiffre
  };
  document.addEventListener('DOMContentLoaded', dechiffrerPage);
})();
