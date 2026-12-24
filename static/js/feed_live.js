/* Fil d'actualité de LineUp, à la façon de Facebook.

   - Toucher l'icône « Fil » de la barre du bas actualise le fil et remonte en haut.
   - Glisser vers le bas quand on est en haut du fil actualise aussi.
   - Les nouvelles publications arrivent d'elles-mêmes ; une pastille les signale
     quand on lit plus bas dans le fil.
   - Les publications plus anciennes se chargent au défilement, sans bouton. */
(function () {
  'use strict';

  var stream = document.getElementById('luFeedStream');
  if (!stream) return;

  var refreshUrl = stream.getAttribute('data-refresh-url') || '';
  var moreUrl = stream.getAttribute('data-more-url') || '';
  var topId = parseInt(stream.getAttribute('data-top-id') || '0', 10) || 0;
  var hasMore = stream.getAttribute('data-has-more') === '1';

  var refreshBar = document.getElementById('luFeedRefresh');
  var pill = document.getElementById('luNewPosts');
  var pillLabel = document.getElementById('luNewPostsLabel');
  var pull = document.getElementById('luFeedPull');
  var loading = document.getElementById('luFeedLoading');
  var endNote = document.getElementById('luFeedEnd');
  var emptyBox = document.getElementById('luFeedEmpty');
  var pager = document.getElementById('luFeedPager');
  var sentinel = document.getElementById('luFeedSentinel');

  if (pager) pager.hidden = true;

  var refreshing = false;
  var loadingMore = false;
  var hiddenAt = 0;

  function scrollY() {
    return window.pageYOffset || document.documentElement.scrollTop || document.body.scrollTop || 0;
  }

  function atTop() { return scrollY() < 40; }

  function goTop() {
    try { window.scrollTo({ top: 0, behavior: 'smooth' }); }
    catch (e) { window.scrollTo(0, 0); }
  }

  function ajax(url) {
    return fetch(url, {
      headers: { 'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json' },
      credentials: 'same-origin',
      cache: 'no-store'
    });
  }

  function withStamp(url) {
    return url + (url.indexOf('?') >= 0 ? '&' : '?') + '_=' + Date.now();
  }

  function initPosts() {
    if (window.LineUpFeed && typeof window.LineUpFeed.init === 'function') {
      try { window.LineUpFeed.init(); } catch (e) {}
    }
  }

  function firstPostId() {
    var post = stream.querySelector('.fb-post');
    return post ? (parseInt(post.getAttribute('data-post-id') || '0', 10) || 0) : 0;
  }

  function lastPostId() {
    var posts = stream.querySelectorAll('.fb-post');
    if (!posts.length) return 0;
    return parseInt(posts[posts.length - 1].getAttribute('data-post-id') || '0', 10) || 0;
  }

  function setPill(n) {
    if (!pill) return;
    if (n > 0) {
      if (pillLabel) {
        pillLabel.textContent = n + (n > 1 ? ' nouvelles publications' : ' nouvelle publication');
      }
      pill.hidden = false;
    } else {
      pill.hidden = true;
    }
  }

  function showBar(on) { if (refreshBar) refreshBar.hidden = !on; }

  function insertAtTop(html) {
    var heightBefore = stream.scrollHeight;
    var y = scrollY();
    stream.insertAdjacentHTML('afterbegin', html);
    if (y > 40) window.scrollTo(0, y + (stream.scrollHeight - heightBefore));
    if (emptyBox) emptyBox.hidden = true;
    initPosts();
  }

  function refresh(options) {
    var opts = options || {};
    if (!refreshUrl || refreshing) return;
    refreshing = true;
    if (!opts.quiet) showBar(true);
    var url = refreshUrl + (refreshUrl.indexOf('?') >= 0 ? '&' : '?') + 'after=' + topId;
    ajax(withStamp(url))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (!data) return;
        var count = data.count || 0;
        if (!count) {
          if (data.top && data.top > topId) topId = data.top;
          setPill(0);
          return;
        }
        if (opts.defer && !atTop()) {
          setPill(count);
          return;
        }
        if (data.html) insertAtTop(data.html);
        topId = Math.max(topId, firstPostId() || 0, data.top || 0);
        setPill(0);
        if (opts.announce && count > 0) {
          var t = document.getElementById('luToast');
          if (t) {
            t.textContent = count + (count > 1 ? ' nouvelles publications' : ' nouvelle publication');
            t.classList.add('show');
            clearTimeout(t._feedTimer);
            t._feedTimer = setTimeout(function () { t.classList.remove('show'); }, 2600);
          }
        }
      })
      .catch(function () {})
      .then(function () {
        refreshing = false;
        showBar(false);
      });
  }

  function loadMore() {
    if (!moreUrl || loadingMore || !hasMore) return;
    var last = lastPostId();
    if (!last) { hasMore = false; return; }
    loadingMore = true;
    if (loading) loading.hidden = false;
    var url = moreUrl + (moreUrl.indexOf('?') >= 0 ? '&' : '?') + 'before=' + last;
    ajax(withStamp(url))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data && data.html) {
          stream.insertAdjacentHTML('beforeend', data.html);
          initPosts();
        }
        hasMore = !!(data && data.more);
        if (endNote) endNote.hidden = hasMore;
      })
      .catch(function () {})
      .then(function () {
        loadingMore = false;
        if (loading) loading.hidden = true;
        if (hasMore && sentinel && sentinel.getBoundingClientRect().top < window.innerHeight + 240) {
          loadMore();
        }
      });
  }

  /* Nouvelles publications signalées par une pastille. */
  if (pill) {
    pill.addEventListener('click', function () {
      goTop();
      refresh({ announce: false });
    });
  }

  /* Le bouton d'actualisation de l'en-tête. */
  Array.prototype.forEach.call(document.querySelectorAll('[data-feed-refresh]'), function (btn) {
    btn.addEventListener('click', function () {
      goTop();
      refresh({});
    });
  });

  /* L'icône « Fil » de la barre du bas : actualise et remonte en haut. */
  Array.prototype.forEach.call(document.querySelectorAll('[data-feed-home]'), function (link) {
    link.addEventListener('click', function (e) {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.button === 1) return;
      e.preventDefault();
      goTop();
      setTimeout(function () { refresh({}); }, 180);
    });
  });

  /* Glisser vers le bas pour actualiser, comme sur Facebook. */
  var startY = null;
  var pullDistance = 0;
  var pulling = false;

  document.addEventListener('touchstart', function (e) {
    if (e.touches.length !== 1 || !atTop()) { startY = null; pulling = false; return; }
    startY = e.touches[0].clientY;
    pullDistance = 0;
    pulling = false;
  }, { passive: true });

  document.addEventListener('touchmove', function (e) {
    if (startY === null || e.touches.length !== 1) return;
    var dy = e.touches[0].clientY - startY;
    if (dy <= 0 || !atTop()) {
      if (pulling) {
        pulling = false;
        pullDistance = 0;
        if (pull) { pull.hidden = true; pull.style.height = '0px'; pull.classList.remove('ready'); }
      }
      return;
    }
    pulling = true;
    pullDistance = Math.min(dy * 0.45, 76);
    if (pull) {
      var label = pull.querySelector('span');
      pull.hidden = false;
      pull.style.height = pullDistance + 'px';
      pull.classList.toggle('ready', pullDistance >= 56);
      if (label) {
        label.textContent = pullDistance >= 56 ? 'Relâchez pour actualiser' : 'Tirez pour actualiser';
      }
    }
  }, { passive: true });

  document.addEventListener('touchend', function () {
    if (!pulling) { startY = null; return; }
    var ready = pullDistance >= 56;
    pulling = false;
    startY = null;
    pullDistance = 0;
    if (pull) {
      pull.hidden = true;
      pull.style.height = '0px';
      pull.classList.remove('ready');
    }
    if (ready) refresh({});
  }, { passive: true });

  /* Chargement des publications plus anciennes au défilement. */
  if (sentinel) {
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) { if (entry.isIntersecting) loadMore(); });
      }, { rootMargin: '600px 0px' }).observe(sentinel);
    } else {
      window.addEventListener('scroll', function () {
        if (sentinel.getBoundingClientRect().top < window.innerHeight + 400) loadMore();
      }, { passive: true });
    }
  }

  /* Arrivée de nouvelles publications pendant la lecture. */
  setInterval(function () {
    if (document.hidden || refreshing || !refreshUrl) return;
    refresh({ quiet: true, defer: !atTop() });
  }, 45000);

  document.addEventListener('visibilitychange', function () {
    if (document.hidden) { hiddenAt = Date.now(); return; }
    if (!hiddenAt || Date.now() - hiddenAt > 30000) {
      refresh({ quiet: true, defer: !atTop() });
    }
  });
})();
