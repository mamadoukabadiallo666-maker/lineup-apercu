/* LineUp — code de récupération du chiffrement (sauvegarde de clé de l'appareil). */
(function () {
  'use strict';
  var CLE_PRIVEE = 'lu_e2ee_v1_priv';
  var CLE_PUBLIQUE = 'lu_e2ee_v1_pub';
  var PREFIXE = 'LUSC1.';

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
  function ecrire(el, texte) { if (el) el.textContent = texte; }

  var btnVoir = document.getElementById('e2ee-voir');
  var zoneCode = document.getElementById('e2ee-code');
  var etat1 = document.getElementById('e2ee-etat');
  var btnRestaurer = document.getElementById('e2ee-restaurer');
  var zoneCollage = document.getElementById('e2ee-collage');
  var etat2 = document.getElementById('e2ee-etat2');
  if (!btnVoir && !btnRestaurer) return;

  if (btnVoir) {
    btnVoir.addEventListener('click', async function () {
      try {
        var brut = localStorage.getItem(CLE_PRIVEE);
        if (!brut) {
          ecrire(etat1, "Aucune clé sur cet appareil pour l'instant : ouvrez d'abord une discussion privée, puis revenez ici.");
          return;
        }
        var cle = await crypto.subtle.importKey('jwk', JSON.parse(brut), { name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits']);
        var der = await crypto.subtle.exportKey('pkcs8', cle);
        zoneCode.value = PREFIXE + versBase64(der);
        zoneCode.hidden = false;
        ecrire(etat1, "Code créé. Copiez-le et gardez-le en lieu sûr : sans lui, un nouvel appareil ne pourra pas relire vos anciens messages chiffrés. Ne le donnez à personne.");
        try { zoneCode.focus(); zoneCode.select(); } catch (e) {}
      } catch (e) {
        ecrire(etat1, "Impossible de lire la clé sur cet appareil.");
      }
    });
  }

  if (btnRestaurer) {
    btnRestaurer.addEventListener('click', async function () {
      var code = (zoneCollage.value || '').trim();
      if (code.indexOf(PREFIXE) !== 0) { ecrire(etat2, "Ce code n'est pas un code de récupération LineUp."); return; }
      try {
        var der = depuisBase64(code.slice(PREFIXE.length));
        var cle = await crypto.subtle.importKey('pkcs8', der, { name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits']);
        var jwkPriv = await crypto.subtle.exportKey('jwk', cle);
        var jwkPub = { kty: 'EC', crv: 'P-256', x: jwkPriv.x, y: jwkPriv.y, ext: true, key_ops: [] };
        localStorage.setItem(CLE_PRIVEE, JSON.stringify(jwkPriv));
        localStorage.setItem(CLE_PUBLIQUE, JSON.stringify(jwkPub));
        ecrire(etat2, "Code accepté. Cet appareil peut maintenant relire vos anciens messages chiffrés. Rechargement…");
        setTimeout(function () { location.reload(); }, 1200);
      } catch (e) {
        ecrire(etat2, "Code refusé : vérifiez qu'il est complet et identique à celui affiché sur l'ancien appareil.");
      }
    });
  }
})();
