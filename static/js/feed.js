/* Interactions Facebook de LineUp : réactions, commentaires et partages. */
(function () {
  'use strict';
  var REACTIONS = {
    like: { label: "J'aime" },
    love: { label: "J'adore" },
    haha: { label: 'Haha' },
    wow: { label: 'Wouah' },
    sad: { label: 'Triste' },
    angry: { label: 'Grr' }
  };
  var ORDER = ['like', 'love', 'haha', 'wow', 'sad', 'angry'];
  function each(list, fn) { Array.prototype.forEach.call(list || [], fn); }
  function closest(el, sel) { return el && el.closest ? el.closest(sel) : null; }
  function toast(text) {
    var t = document.getElementById('luToast');
    if (!t) { alert(text); return; }
    t.textContent = text;
    t.classList.add('show');
    clearTimeout(t._fbTimer);
    t._fbTimer = setTimeout(function () { t.classList.remove('show'); }, 2600);
  }
  function csrfFrom(post) {
    var el = post ? post.querySelector('input[name="csrfmiddlewaretoken"]') : null;
    if (el && el.value) return el.value;
    var m = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }
  function authGuard(post) {
    if (post && post.getAttribute('data-authenticated') === '1') return true;
    if (post) window.location.href = post.getAttribute('data-login-url') + '?next=' + encodeURIComponent(window.location.pathname + window.location.search);
    return false;
  }
  function request(url, opts) {
    opts = opts || {};
    opts.credentials = 'same-origin';
    opts.headers = opts.headers || {};
    opts.headers['X-Requested-With'] = 'XMLHttpRequest';
    return fetch(url, opts).then(function (r) {
      return r.text().then(function (txt) {
        var data = null;
        try { data = JSON.parse(txt); } catch (e) {}
        if (!r.ok || !data) {
          if (r.url && r.url.indexOf('/connexion') >= 0) window.location.href = r.url;
          throw new Error((data && data.error) || 'La requête a échoué.');
        }
        return data;
      });
    });
  }
  function postForm(url, body, post) {
    return request(url, { method: 'POST', headers: { 'X-CSRFToken': csrfFrom(post) }, body: body });
  }
  function closeAllPops(except) {
    each(document.querySelectorAll('[data-reaction-pop]'), function (pop) { if (pop !== except) pop.hidden = true; });
  }
  function updateReaction(post, data) {
    var mine = data.mine || '';
    post.setAttribute('data-my-reaction', mine);
    post.setAttribute('data-reactions-count', String(data.reactions || 0));
    var btn = post.querySelector('[data-like-btn]');
    if (btn) {
      var use = btn.querySelector('.fb-act-icon use');
      if (use) use.setAttribute('href', '#i-rxn-' + (mine || 'like'));
      var label = btn.querySelector('.fb-like-label');
      if (label) label.textContent = mine ? REACTIONS[mine].label : "J'aime";
      btn.classList.remove('is-active', 'kind-like', 'kind-love', 'kind-haha', 'kind-wow', 'kind-sad', 'kind-angry');
      if (mine) btn.classList.add('is-active', 'kind-' + mine);
      btn.setAttribute('aria-pressed', mine ? 'true' : 'false');
    }
    var summary = post.querySelector('[data-rxn-summary]');
    if (summary) {
      var sum = data.summary || {};
      summary.innerHTML = '';
      var any = false;
      ORDER.forEach(function (k) {
        if (sum[k]) {
          any = true;
          var badge = document.createElement('span');
          badge.className = 'fb-rxn-icon fb-rxn-' + k;
          badge.setAttribute('aria-hidden', 'true');
          badge.innerHTML = '<svg class="icon"><use href="#i-rxn-' + k + '"></use></svg>';
          summary.appendChild(badge);
        }
      });
      if (any) {
        var total = document.createElement('span');
        total.className = 'fb-rxn-total';
        total.setAttribute('data-rxn-total', '');
        total.textContent = String(data.reactions || 0);
        summary.appendChild(total);
        summary.hidden = false;
      } else { summary.hidden = true; }
    }
  }
  function sendReaction(post, kind) {
    if (!post || !authGuard(post) || post._reactBusy) return;
    post._reactBusy = true;
    var body = new URLSearchParams();
    body.set('kind', kind);
    postForm(post.getAttribute('data-react-url'), body, post).then(function (data) {
      updateReaction(post, data);
    }).catch(function (err) {
      toast(err.message || "Impossible d'enregistrer la réaction.");
    }).then(function () { post._reactBusy = false; });
  }
  function updateCommentCount(post, count) {
    count = Number(count) || 0;
    post.setAttribute('data-comments-count', String(count));
    each(post.querySelectorAll('[data-comment-count]'), function (el) {
      el.textContent = count + ' commentaire' + (count > 1 ? 's' : '');
    });
  }
  function updateShareCount(post, count) {
    count = Number(count) || 0;
    post.setAttribute('data-shares-count', String(count));
    var wrap = post.querySelector('[data-share-count-wrap]');
    var dot = post.querySelector('[data-share-dot]');
    if (wrap) {
      wrap.hidden = !(count > 0);
      if (count > 0) wrap.innerHTML = '<span data-share-count>' + count + '</span> partage' + (count > 1 ? 's' : '');
    }
    if (dot) dot.hidden = !(count > 0);
  }
  function initLike(post) {
    var wrap = post.querySelector('.fb-like-wrap');
    if (!wrap) return;
    var btn = wrap.querySelector('[data-like-btn]');
    var more = wrap.querySelector('[data-react-more]');
    var pop = wrap.querySelector('[data-reaction-pop]');
    if (!btn || !pop) return;
    var timer = null, longFired = false;
    function clearTimer() { if (timer) { clearTimeout(timer); timer = null; } }
    function openPop() { closeAllPops(pop); pop.hidden = false; }
    function closePop() { pop.hidden = true; }
    btn.addEventListener('pointerdown', function (e) {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      longFired = false;
      clearTimer();
      timer = setTimeout(function () { longFired = true; openPop(); }, 430);
    });
    ['pointerup', 'pointercancel', 'pointerleave'].forEach(function (evt) {
      btn.addEventListener(evt, clearTimer);
    });
    btn.addEventListener('click', function (e) {
      e.preventDefault();
      if (longFired) { longFired = false; e.stopPropagation(); return; }
      closePop();
      var current = post.getAttribute('data-my-reaction') || '';
      sendReaction(post, current || 'like');
    });
    if (more) more.addEventListener('click', function (e) {
      e.preventDefault(); e.stopPropagation();
      if (pop.hidden) openPop(); else closePop();
    });
    pop.addEventListener('click', function (e) {
      e.stopPropagation();
      var choice = closest(e.target, '[data-rxn-kind]');
      if (!choice) return;
      e.preventDefault();
      var kind = choice.getAttribute('data-rxn-kind');
      closePop();
      sendReaction(post, kind);
    });
    wrap.addEventListener('mouseenter', function () {
      if (window.matchMedia && window.matchMedia('(hover:hover)').matches) { clearTimer(); timer = setTimeout(openPop, 230); }
    });
    wrap.addEventListener('mouseleave', function () {
      clearTimer();
      if (window.matchMedia && window.matchMedia('(hover:hover)').matches) {
        setTimeout(function () { if (!wrap.matches(':hover')) closePop(); }, 150);
      }
    });
  }
  document.addEventListener('click', function (e) {
    var choice = closest(e.target, '[data-rxn-kind]');
    if (choice) {
      e.preventDefault(); e.stopPropagation();
      var post = closest(choice, '.fb-post');
      closeAllPops(null);
      if (post) sendReaction(post, choice.getAttribute('data-rxn-kind'));
      return;
    }
    closeAllPops(null);
  });
  document.addEventListener('click', function (e) {
    var commentBtn = closest(e.target, '[data-comment-open]');
    if (commentBtn) {
      e.preventDefault();
      var post = closest(commentBtn, '.fb-post');
      if (!post) return;
      var panel = post.querySelector('[data-comments-panel]');
      if (panel) {
        panel.hidden = false;
        var field = panel.querySelector('[data-comment-form] input[name="body"]');
        if (field) setTimeout(function () { try { field.focus(); } catch (err) {} }, 30);
      }
      return;
    }
    var moreComments = closest(e.target, '[data-more-comments]');
    if (moreComments) {
      e.preventDefault();
      var p2 = closest(moreComments, '.fb-post');
      if (!p2) return;
      each(p2.querySelectorAll('.fb-comment-extra[hidden]'), function (item) { item.hidden = false; });
      moreComments.hidden = true;
      return;
    }
    var replyToggle = closest(e.target, '[data-reply-toggle]');
    if (replyToggle) {
      e.preventDefault();
      var commentEl = closest(replyToggle, '.fb-comment');
      if (!commentEl) return;
      var form = commentEl.querySelector('.fb-reply-form');
      if (!form) return;
      form.hidden = !form.hidden;
      if (!form.hidden) {
        var replyInput = form.querySelector('input[name="body"]');
        if (replyInput) setTimeout(function () { try { replyInput.focus(); } catch (err) {} }, 20);
      }
    }
  });
  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (!form || !form.matches) return;
    if (form.matches('[data-comment-form]')) {
      e.preventDefault();
      var post = closest(form, '.fb-post');
      if (!post || !authGuard(post)) return;
      var input = form.querySelector('input[name="body"]');
      var value = (input.value || '').trim();
      if (!value) { input.focus(); return; }
      var btn = form.querySelector('button[type="submit"]');
      if (btn) btn.disabled = true;
      var data = new FormData(form);
      data.set('body', value);
      postForm(post.getAttribute('data-comment-url'), data, post).then(function (res) {
        var list = post.querySelector('[data-comments-list]');
        if (list && res.html) list.insertAdjacentHTML('beforeend', res.html);
        input.value = '';
        var panel = post.querySelector('[data-comments-panel]');
        if (panel) panel.hidden = false;
        updateCommentCount(post, res.comments_count);
        if (list && list.lastElementChild && list.lastElementChild.scrollIntoView) {
          try { list.lastElementChild.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); } catch (err) { list.lastElementChild.scrollIntoView(false); }
        }
      }).catch(function (err) {
        toast(err.message || "Impossible d'envoyer le commentaire.");
      }).then(function () { if (btn) btn.disabled = false; try { input.focus(); } catch (err) {} });
      return;
    }
    if (form.matches('[data-reply-form]')) {
      e.preventDefault();
      var postReply = closest(form, '.fb-post');
      if (!postReply || !authGuard(postReply)) return;
      var rInput = form.querySelector('input[name="body"]');
      var rValue = (rInput.value || '').trim();
      if (!rValue) { rInput.focus(); return; }
      var rBtn = form.querySelector('button[type="submit"]');
      if (rBtn) rBtn.disabled = true;
      var rData = new FormData(form);
      rData.set('body', rValue);
      postForm(form.action, rData, postReply).then(function (res) {
        var parentComment = closest(form, '.fb-comment');
        var replies = parentComment ? parentComment.querySelector('.fb-replies') : null;
        if (replies && res.html) replies.insertAdjacentHTML('beforeend', res.html);
        rInput.value = '';
        form.hidden = true;
        updateCommentCount(postReply, res.comments_count);
      }).catch(function (err) {
        toast(err.message || "Impossible d'envoyer la réponse.");
      }).then(function () { if (rBtn) rBtn.disabled = false; });
    }
  });
  var shareModal = document.getElementById('fbShareModal');
  var shareForm = document.getElementById('fbShareForm');
  var shareText = document.getElementById('fbShareText');
  var shareTarget = document.getElementById('fbShareTarget');
  var sharePreviewAuthor = document.getElementById('fbSharePreviewAuthor');
  var sharePreviewText = document.getElementById('fbSharePreviewText');
  var shareSubmit = document.getElementById('fbShareSubmit');
  var sharePost = null;
  function closeShare() {
    if (!shareModal) return;
    shareModal.hidden = true;
    document.body.classList.remove('lu-locked');
    sharePost = null;
    if (shareForm) shareForm.reset();
  }
  function openShare(post) {
    if (!authGuard(post) || !shareModal || !shareForm) return;
    sharePost = post;
    shareForm.action = post.getAttribute('data-share-url');
    if (shareText) shareText.value = '';
    if (sharePreviewAuthor) sharePreviewAuthor.textContent = 'Publication de ' + (post.getAttribute('data-share-author') || '');
    if (sharePreviewText) sharePreviewText.textContent = post.getAttribute('data-share-excerpt') || 'Publication';
    if (shareTarget) {
      shareTarget.innerHTML = '<option value="">Mon profil (publication)</option>';
      shareTarget.disabled = true;
    }
    shareModal.hidden = false;
    document.body.classList.add('lu-locked');
    if (shareText) setTimeout(function () { try { shareText.focus(); } catch (err) {} }, 40);
    request(post.getAttribute('data-share-targets-url'), { method: 'GET' }).then(function (data) {
      if (!shareTarget) return;
      (data.conversations || []).forEach(function (conv) {
        var option = document.createElement('option');
        option.value = String(conv.id);
        option.textContent = 'Envoyer dans : ' + conv.title;
        shareTarget.appendChild(option);
      });
      shareTarget.disabled = false;
    }).catch(function () { if (shareTarget) shareTarget.disabled = false; });
  }
  document.addEventListener('click', function (e) {
    var openBtn = closest(e.target, '[data-share-open]');
    if (openBtn) {
      e.preventDefault();
      var post = closest(openBtn, '.fb-post');
      if (post) openShare(post);
      return;
    }
    var closeBtn = closest(e.target, '[data-share-close]');
    if (closeBtn) { e.preventDefault(); closeShare(); }
  });
  if (shareForm) shareForm.addEventListener('submit', function (e) {
    e.preventDefault();
    if (!sharePost) return;
    if (shareSubmit) shareSubmit.disabled = true;
    var fd = new FormData(shareForm);
    postForm(shareForm.action, fd, sharePost).then(function (data) {
      if (data.shares_count !== undefined) updateShareCount(sharePost, data.shares_count);
      var msg = data.message || 'Publication partagée.';
      var redirect = data.redirect;
      closeShare();
      toast(msg);
      if (redirect) setTimeout(function () { window.location.href = redirect; }, 500);
    }).catch(function (err) {
      toast(err.message || 'Impossible de partager la publication.');
    }).then(function () { if (shareSubmit) shareSubmit.disabled = false; });
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
      closeAllPops(null);
      if (shareModal && !shareModal.hidden) closeShare();
    }
  });
  function init() {
    each(document.querySelectorAll('.fb-post'), function (post) {
      if (post.getAttribute('data-fb-ready') === '1') return;
      post.setAttribute('data-fb-ready', '1');
      initLike(post);
      var extras = post.querySelectorAll('.fb-comment-extra');
      var more = post.querySelector('[data-more-comments]');
      if (more && extras.length) {
        more.hidden = false;
        more.textContent = 'Voir les ' + extras.length + (extras.length > 1 ? ' autres commentaires' : ' autre commentaire');
      }
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
  window.LineUpFeed = { init: init };
})();
