/* LineUp — envoi de la position exacte du téléphone, avec l'accord de l'utilisateur */
(function () {
  "use strict";
  var cfgEl = document.getElementById("geolocCfg");
  if (!cfgEl || !navigator.geolocation) return;
  var cfg = {};
  try { cfg = JSON.parse(cfgEl.textContent || "{}"); } catch (e) { return; }
  if (!cfg.url) return;
  var lastSent = 0, lastLat = null, lastLon = null;
  function token() {
    if (cfg.token) return cfg.token;
    var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  }
  function send(pos) {
    try {
      var c = pos && pos.coords;
      if (!c || c.latitude === null || c.latitude === undefined || c.longitude === null || c.longitude === undefined) return;
      var now = Date.now();
      var moved = 0;
      if (lastLat !== null) {
        var dLat = (c.latitude - lastLat) * 111320;
        var dLon = (c.longitude - lastLon) * 111320 * Math.cos(c.latitude * Math.PI / 180);
        moved = Math.sqrt(dLat * dLat + dLon * dLon);
      }
      if (now - lastSent < 20000 && moved < 15) return;
      lastSent = now; lastLat = c.latitude; lastLon = c.longitude;
      var body = JSON.stringify({ lat: c.latitude, lon: c.longitude, acc: (c.accuracy || null) });
      fetch(cfg.url, {
        method: "POST",
        credentials: "same-origin",
        keepalive: true,
        headers: { "Content-Type": "application/json", "X-CSRFToken": token(), "X-Requested-With": "XMLHttpRequest" },
        body: body
      }).catch(function () {});
    } catch (e) {}
  }
  function ignored() {}
  try {
    navigator.geolocation.watchPosition(send, ignored, { enableHighAccuracy: true, maximumAge: 30000, timeout: 25000 });
  } catch (e) {}
  function poke() {
    if (document.visibilityState === "hidden") return;
    try {
      navigator.geolocation.getCurrentPosition(send, ignored, { enableHighAccuracy: true, maximumAge: 30000, timeout: 20000 });
    } catch (e) {}
  }
  poke();
  setInterval(poke, 60000);
  document.addEventListener("visibilitychange", function () { if (document.visibilityState === "visible") poke(); });
})();
