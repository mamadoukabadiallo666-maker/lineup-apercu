/* LineUp — sondages du fil : voter en un appui, façon Facebook */
(function () {
  'use strict';

  function tokenDans(el) {
    var champ = el.querySelector('input[name="csrfmiddlewaretoken"]');
    return champ ? champ.value : '';
  }

  document.addEventListener('click', function (evenement) {
    var bouton = evenement.target.closest('[data-vote-url]');
    if (bouton) {
      evenement.preventDefault();
      var sondage = bouton.closest('.fb-poll');
      if (!sondage || sondage.dataset.busy === '1') return;
      sondage.dataset.busy = '1';
      bouton.classList.add('is-busy');
      fetch(bouton.dataset.voteUrl, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'X-CSRFToken': tokenDans(sondage),
          'X-Requested-With': 'XMLHttpRequest'
        },
        body: new FormData()
      })
        .then(function (reponse) { return reponse.json(); })
        .then(function (donnees) {
          if (!donnees || !donnees.ok) return;
          sondage.querySelectorAll('.fb-poll-opt').forEach(function (option) {
            var info = (donnees.options || []).filter(function (o) {
              return String(o.id) === String(option.dataset.option);
            })[0];
            if (info) {
              var remplissage = option.querySelector('.fb-poll-fill');
              if (remplissage) remplissage.style.width = info.percent + '%';
              var pourcentage = option.querySelector('.fb-poll-pct');
              if (pourcentage) pourcentage.textContent = info.percent + ' %';
              option.classList.add('has-results');
            }
            option.classList.toggle(
              'is-mine',
              String(option.dataset.option) === String(donnees.mine)
            );
          });
          var resume = sondage.querySelector('.fb-poll-meta');
          if (resume) {
            resume.textContent =
              donnees.total + (donnees.total > 1 ? ' votes' : ' vote') + ' · Vous avez voté';
          }
        })
        .catch(function () {})
        .then(function () {
          sondage.dataset.busy = '';
          bouton.classList.remove('is-busy');
        });
      return;
    }

    var bascule = evenement.target.closest('[data-poll-toggle]');
    if (bascule) {
      evenement.preventDefault();
      var formulaire = bascule.closest('form');
      var boite = formulaire && formulaire.querySelector('[data-poll-box]');
      if (!boite) return;
      boite.hidden = !boite.hidden;
      bascule.classList.toggle('is-on', !boite.hidden);
      if (!boite.hidden) {
        var champ = boite.querySelector('input[type="text"], textarea');
        if (champ) champ.focus();
      }
    }
  });
})();
