/* LineUp — chiffrement de bout en bout des discussions privées (v1).
   La clé privée reste sur le téléphone (stockage local du navigateur) ;
   le serveur ne reçoit que la clé publique et des textes chiffrés. */
(function () {
  'use strict';
  var CLE_PRIVEE = 'lu_e2ee_v1_priv';
  var CLE_PUBLIQUE = 'lu_e2ee_v1_pub';
  var PREFIXE = 'lu1:';
  var etat = { cle: null, peer: '', promesse: null, publiee: false };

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
  function estChiffre(texte) {
    return typeof texte === 'string' && texte.indexOf(PREFIXE) === 0;
  }
  function zoneMessages() { return document.getElementById('messages'); }
  function peerActuel() {
    var zone = zoneMessages();
    return (zone && zone.dataset && zone.dataset.peer) || '';
  }
  function stockageLire(cle) {
    try { return localStorage.getItem(cle); } catch (e) { return null; }
  }
  function stockageEcrire(cle, valeur) {
    try { localStorage.setItem(cle, valeur); } catch (e) {}
  }

  async function chargerOuCreer() {
    var brut = stockageLire(CLE_PRIVEE);
    if (brut) {
      try {
        return await crypto.subtle.importKey('jwk', JSON.parse(brut), { name: 'ECDH', namedCurve: 'P-256' }, false, ['deriveBits']);
      } catch (e) {}
    }
    var paire = await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits']);
    var priveJwk = await crypto.subtle.exportKey('jwk', paire.privateKey);
    var pubJwk = await crypto.subtle.exportKey('jwk', paire.publicKey);
    stockageEcrire(CLE_PRIVEE, JSON.stringify(priveJwk));
    stockageEcrire(CLE_PUBLIQUE, JSON.stringify(pubJwk));
    return await crypto.subtle.importKey('jwk', priveJwk, { name: 'ECDH', namedCurve: 'P-256' }, false, ['deriveBits']);
  }

  async function preparer() {
    var peer = peerActuel();
    if (!peer) return false;
    if (!window.crypto || !crypto.subtle) return false;
    var privee = await chargerOuCreer();
    var pub = stockageLire(CLE_PUBLIQUE);
    if (pub && !etat.publiee) {
      try {
        await fetch('/discussions/cle/', {
          method: 'POST',
          headers: { 'X-Requested-With': 'XMLHttpRequest', 'X-CSRFToken': jetonCsrf(), 'Content-Type': 'application/x-www-form-urlencoded' },
          body: 'cle=' + encodeURIComponent(pub)
        });
        etat.publiee = true;
      } catch (e) {}
    }
    var reponse = await fetch('/discussions/cle/' + encodeURIComponent(peer) + '/', { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
    var donnees = await reponse.json();
    if (!donnees || !donnees.cle) return false;
    var pubPeer = await crypto.subtle.importKey('jwk', JSON.parse(donnees.cle), { name: 'ECDH', namedCurve: 'P-256' }, false, []);
    var secret = await crypto.subtle.deriveBits({ name: 'ECDH', public: pubPeer }, privee, 256);
    etat.cle = await crypto.subtle.importKey('raw', secret, { name: 'AES-GCM' }, false, ['encrypt', 'decrypt']);
    etat.peer = peer;
    return true;
  }

  function pret(rafraichir) {
    var peer = peerActuel();
    if (!peer) return Promise.resolve(false);
    if (!rafraichir && etat.cle && etat.peer === peer) return Promise.resolve(true);
    if (etat.promesse) return etat.promesse;
    etat.promesse = preparer().catch(function () { return false; }).then(function (ok) {
      etat.promesse = null;
      return !!ok && !!etat.cle;
    });
    return etat.promesse;
  }

  async function chiffrer(texte) {
    try {
      var ok = await pret(true);
      if (!ok || !etat.cle) return '';
      var iv = crypto.getRandomValues(new Uint8Array(12));
      var clair = new TextEncoder().encode(texte);
      var chiffre = await crypto.subtle.encrypt({ name: 'AES-GCM', iv: iv }, etat.cle, clair);
      var total = new Uint8Array(12 + chiffre.byteLength);
      total.set(iv, 0);
      total.set(new Uint8Array(chiffre), 12);
      return PREFIXE + versBase64(total);
    } catch (e) { return ''; }
  }

  async function dechiffrer(texte) {
    try {
      var ok = await pret(false);
      if (!ok || !etat.cle) return '';
      var brut = depuisBase64(texte.slice(PREFIXE.length));
      var iv = brut.slice(0, 12);
      var chiffre = brut.slice(12);
      var clair = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: iv }, etat.cle, chiffre);
      return new TextDecoder().decode(clair);
    } catch (e) { return ''; }
  }

  function dechiffrerDans(el, texte) {
    if (!el || !estChiffre(texte)) return;
    el.textContent = '🔒 Déchiffrement…';
    dechiffrer(texte).then(function (clair) {
      if (clair !== '') el.textContent = clair;
      else el.textContent = '🔒 Message chiffré (illisible sur cet appareil)';
    });
  }

  function dechiffrerPage() {
    if (!peerActuel()) return;
    pret(false).then(function (ok) {
      if (!ok) return;
      var bulles = document.querySelectorAll('#messages .bubble');
      for (var i = 0; i < bulles.length; i++) {
        var el = bulles[i];
        var t = (el.textContent || '').trim();
        if (estChiffre(t)) dechiffrerDans(el, t);
      }
    });
  }

  window.LineupE2EE = {
    chiffrer: chiffrer,
    dechiffrerDans: dechiffrerDans,
    dechiffrerPage: dechiffrerPage,
    estChiffre: estChiffre
  };
  document.addEventListener('DOMContentLoaded', dechiffrerPage);
})();
