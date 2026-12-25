/* LineUp — sauvegarde de la clé de chiffrement protégée par le code personnel choisi par l'utilisateur. */
(function () {
  'use strict';
  var CLE_PRIVEE = 'lu_e2ee_v1_priv';
  var CLE_PUBLIQUE = 'lu_e2ee_v1_pub';
  var PREFIXE = 'LUSB1.';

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
  function ecrire(el, texte) { if (el) el.textContent = texte; }
  async function cleDepuisCode(code, sel) {
    var mat = await crypto.subtle.importKey('raw', new TextEncoder().encode(code), 'PBKDF2', false, ['deriveKey']);
    return crypto.subtle.deriveKey({ name: 'PBKDF2', salt: sel, iterations: 200000, hash: 'SHA-256' }, mat, { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);
  }

  var btnCreer = document.getElementById('e2ee-creer');
  var btnRestaurer = document.getElementById('e2ee-restaurer');
  var champ1 = document.getElementById('e2ee-code-perso');
  var champ2 = document.getElementById('e2ee-code-restaure');
  var etat1 = document.getElementById('e2ee-etat1');
  var etat2 = document.getElementById('e2ee-etat2');
  if (!btnCreer && !btnRestaurer) return;

  if (btnCreer) {
    btnCreer.addEventListener('click', async function () {
      try {
        var code = (champ1.value || '').trim();
        if (code.length < 8) { ecrire(etat1, "Choisissez un code d'au moins 8 caractères (une phrase que vous retiendrez)."); return; }
        var brut = localStorage.getItem(CLE_PRIVEE);
        if (!brut) { ecrire(etat1, "Aucune clé sur cet appareil pour l'instant : ouvrez d'abord une discussion privée, puis revenez ici."); return; }
        if (!window.crypto || !crypto.subtle) { ecrire(etat1, "Ce navigateur ne permet pas la sauvegarde chiffrée."); return; }
        var sel = crypto.getRandomValues(new Uint8Array(16));
        var iv = crypto.getRandomValues(new Uint8Array(12));
        var cle = await cleDepuisCode(code, sel);
        var chiffre = await crypto.subtle.encrypt({ name: 'AES-GCM', iv: iv }, cle, new TextEncoder().encode(brut));
        var blob = PREFIXE + JSON.stringify({ s: versBase64(sel), i: versBase64(iv), c: versBase64(chiffre) });
        var rep = await fetch('/discussions/cle/secours/', {
          method: 'POST',
          headers: { 'X-Requested-With': 'XMLHttpRequest', 'X-CSRFToken': jetonCsrf(), 'Content-Type': 'application/x-www-form-urlencoded' },
          body: 'blob=' + encodeURIComponent(blob)
        });
        var d = await rep.json();
        if (d && d.ok) { champ1.value = ''; ecrire(etat1, "Sauvegarde créée. Retenez bien votre code : lui seul ouvre vos messages sur un autre appareil. Personne d'autre ne le connaît."); }
        else ecrire(etat1, "La sauvegarde n'a pas pu être enregistrée. Réessayez.");
      } catch (e) { ecrire(etat1, "La sauvegarde a échoué. Réessayez."); }
    });
  }

  if (btnRestaurer) {
    btnRestaurer.addEventListener('click', async function () {
      try {
        var code = (champ2.value || '').trim();
        if (!code) { ecrire(etat2, "Saisissez votre code de récupération."); return; }
        var rep = await fetch('/discussions/cle/secours/lire/', { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
        var d = await rep.json();
        if (!d || !d.blob || d.blob.indexOf(PREFIXE) !== 0) { ecrire(etat2, "Aucune sauvegarde trouvée pour ce compte. Créez-la d'abord sur votre ancien appareil."); return; }
        var data = JSON.parse(d.blob.slice(PREFIXE.length));
        var cle = await cleDepuisCode(code, depuisBase64(data.s));
        var clair;
        try {
          clair = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: depuisBase64(data.i) }, cle, depuisBase64(data.c));
        } catch (e) { ecrire(etat2, "Code incorrect : vérifiez-le et réessayez."); return; }
        var jwkPriv = JSON.parse(new TextDecoder().decode(clair));
        var jwkPub = { kty: 'EC', crv: 'P-256', x: jwkPriv.x, y: jwkPriv.y, ext: true, key_ops: [] };
        localStorage.setItem(CLE_PRIVEE, JSON.stringify(jwkPriv));
        localStorage.setItem(CLE_PUBLIQUE, JSON.stringify(jwkPub));
        ecrire(etat2, "Code accepté. Cet appareil peut maintenant relire vos anciens messages chiffrés. Rechargement…");
        setTimeout(function () { location.reload(); }, 1200);
      } catch (e) { ecrire(etat2, "La restauration a échoué. Réessayez."); }
    });
  }
})();
