(() => {
  const t = (key, values) => (window.AppI18n ? window.AppI18n.t(key, values) : key);

  function formatRelative(isoString) {
    const time = Date.parse(isoString);
    if (Number.isNaN(time)) return '';
    const diffSeconds = Math.floor((Date.now() - time) / 1000);
    if (diffSeconds < 0) return '';
    if (diffSeconds < 60) return t('Just now');
    const diffMinutes = Math.floor(diffSeconds / 60);
    if (diffMinutes < 60) return t('{count}m ago', {count: diffMinutes});
    const diffHours = Math.floor(diffMinutes / 60);
    if (diffHours < 24) return t('{count}h ago', {count: diffHours});
    const diffDays = Math.floor(diffHours / 24);
    if (diffDays <= 30) return t('{count}d ago', {count: diffDays});
    return '';
  }

  function enhanceTimes(scope = document) {
    scope.querySelectorAll('time[data-relative-time]').forEach(el => {
      if (el.title) return;
      const iso = el.getAttribute('datetime');
      if (!iso) return;
      const rel = formatRelative(iso);
      if (!rel) return;
      el.title = el.textContent.trim();
      const suffix = el.dataset.relativeMode === 'replace' ? rel : `${el.textContent.trim()} · ${rel}`;
      el.textContent = suffix;
    });
  }

  function refreshSummaryToggles() {
    document.querySelectorAll('[data-summary-box]').forEach(box => {
      const text = box.querySelector('[data-summary]');
      const btn = box.querySelector('[data-summary-toggle]');
      if (!text || !btn) return;
      if (btn.getAttribute('aria-expanded') === 'true') {
        btn.hidden = false;
        return;
      }
      text.classList.add('is-clamped');
      const overflowing = text.scrollHeight > text.clientHeight + 2;
      btn.hidden = !overflowing;
    });
  }

  function setupSummaryToggles() {
    document.addEventListener('click', event => {
      const btn = event.target.closest('[data-summary-toggle]');
      if (!btn) return;
      const box = btn.closest('[data-summary-box]');
      const text = box && box.querySelector('[data-summary]');
      if (!text) return;
      const expanded = btn.getAttribute('aria-expanded') === 'true';
      const nextExpanded = !expanded;
      text.classList.toggle('is-clamped', !nextExpanded);
      btn.setAttribute('aria-expanded', nextExpanded ? 'true' : 'false');
      btn.textContent = t(nextExpanded ? 'Show less' : 'Show more');
    });
    refreshSummaryToggles();
    window.addEventListener('resize', refreshSummaryToggles);
  }

  function setupSearchClear(input, clearBtn, onClear) {
    if (!input || !clearBtn) return;
    const sync = () => { clearBtn.hidden = !input.value; };
    input.addEventListener('input', sync);
    clearBtn.addEventListener('click', () => {
      input.value = '';
      sync();
      onClear();
      input.focus();
    });
    sync();
  }

  function setupNewsFeedFilters() {
    const root = document.getElementById('news-feed-root');
    if (!root) return;
    const items = [...root.querySelectorAll('[data-news-item]')];
    if (!items.length) return;

    const catButtons = [...root.querySelectorAll('[data-filter-cat]')];
    const sourceSelect = document.getElementById('news-source-filter');
    const searchInput = document.getElementById('news-search-input');
    const clearBtn = document.getElementById('news-search-clear');
    const visibleCount = document.getElementById('news-visible-count');
    const emptyState = document.getElementById('news-filter-empty');
    const resetBtn = document.getElementById('news-filter-reset');

    let activeCat = 'all';

    function setActiveCat(cat) {
      activeCat = cat || 'all';
      catButtons.forEach(btn => {
        const active = btn.dataset.filterCat === activeCat;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
    }

    function syncNewsUrl() {
      if (!window.history || !window.history.replaceState || !window.location || typeof URL === 'undefined') return;
      const url = new URL(window.location.href);
      if (activeCat && activeCat !== 'all') url.searchParams.set('cat', activeCat);
      else url.searchParams.delete('cat');
      const srcVal = sourceSelect ? sourceSelect.value : 'all';
      if (srcVal && srcVal !== 'all') url.searchParams.set('source', srcVal);
      else url.searchParams.delete('source');
      const queryVal = searchInput ? searchInput.value.trim() : '';
      if (queryVal) url.searchParams.set('q', queryVal);
      else url.searchParams.delete('q');
      window.history.replaceState(null, '', url.toString());
    }

    function restoreNewsFromUrl() {
      if (!window.location || !window.location.search || typeof URLSearchParams === 'undefined') return;
      const params = new URLSearchParams(window.location.search);
      const savedCat = params.get('cat');
      if (savedCat && catButtons.some(btn => btn.dataset.filterCat === savedCat)) {
        setActiveCat(savedCat);
      }
      const savedSource = params.get('source');
      if (savedSource && sourceSelect && [...sourceSelect.options].some(opt => opt.value === savedSource)) {
        sourceSelect.value = savedSource;
      }
      const savedQuery = params.get('q');
      if (savedQuery && searchInput) {
        searchInput.value = savedQuery;
        if (clearBtn) clearBtn.hidden = false;
      }
    }

    function applyFilters() {
      const selectedSource = sourceSelect ? sourceSelect.value : 'all';
      const query = searchInput ? searchInput.value.trim().toLowerCase() : '';
      let shown = 0;

      items.forEach(item => {
        const matchCat = activeCat === 'all' || item.dataset.category === activeCat;
        const matchSource = selectedSource === 'all' || item.dataset.source === selectedSource;
        const articles = [...item.querySelectorAll('[data-news-article]')];
        let matchQuery = !query || (item.dataset.search || '').includes(query);
        if (articles.length) {
          let matchedArticles = 0;
          articles.forEach(article => {
            const articleMatches = !query || (article.dataset.search || '').includes(query);
            article.hidden = !articleMatches;
            if (articleMatches) matchedArticles += 1;
          });
          matchQuery = matchedArticles > 0;
        }
        const visible = matchCat && matchSource && matchQuery;
        item.hidden = !visible;
        if (visible) shown += 1;
      });

      if (visibleCount) {
        visibleCount.textContent = t('Showing {shown} of {total}', {shown, total: items.length});
      }
      if (emptyState) {
        emptyState.hidden = shown > 0;
      }
      refreshSummaryToggles();
    }

    catButtons.forEach(btn => btn.addEventListener('click', () => {
      setActiveCat(btn.dataset.filterCat || 'all');
      syncNewsUrl();
      applyFilters();
    }));

    if (sourceSelect) {
      sourceSelect.addEventListener('change', () => {
        syncNewsUrl();
        applyFilters();
      });
    }
    if (searchInput) {
      searchInput.addEventListener('input', () => {
        syncNewsUrl();
        applyFilters();
      });
    }
    setupSearchClear(searchInput, clearBtn, () => {
      syncNewsUrl();
      applyFilters();
    });

    if (resetBtn) {
      resetBtn.addEventListener('click', () => {
        setActiveCat('all');
        if (sourceSelect) sourceSelect.value = 'all';
        if (searchInput) searchInput.value = '';
        if (clearBtn) clearBtn.hidden = true;
        syncNewsUrl();
        applyFilters();
      });
    }

    restoreNewsFromUrl();
    applyFilters();
  }

  function setupNewsRefresh() {
    const root = document.getElementById('news-feed-root');
    const button = document.getElementById('news-refresh-btn');
    if (!root || !button || !root.dataset.refreshUrl || !root.dataset.statusUrl) return;
    const statusEl = document.getElementById('news-collect-status');
    let busy = false;

    function setBusy(value) {
      busy = value;
      button.disabled = value;
      button.classList.toggle('is-refreshing', value);
    }

    function showStatus(text) {
      if (!statusEl) return;
      statusEl.textContent = text;
      statusEl.hidden = !text;
    }

    function reloadPage() {
      if (window.location && window.location.href && typeof URL !== 'undefined' && typeof window.location.assign === 'function') {
        const url = new URL(window.location.href);
        const activeChip = root.querySelector('[data-filter-cat].is-active');
        const cat = activeChip && activeChip.dataset.filterCat ? activeChip.dataset.filterCat : 'all';
        if (cat && cat !== 'all') url.searchParams.set('cat', cat);
        else url.searchParams.delete('cat');
        const sourceSelect = document.getElementById('news-source-filter');
        if (sourceSelect && sourceSelect.value && sourceSelect.value !== 'all') url.searchParams.set('source', sourceSelect.value);
        else url.searchParams.delete('source');
        const searchInput = document.getElementById('news-search-input');
        if (searchInput && searchInput.value.trim()) url.searchParams.set('q', searchInput.value.trim());
        else url.searchParams.delete('q');
        window.location.assign(url.toString());
        return;
      }
      if (window.location && typeof window.location.reload === 'function') window.location.reload();
    }

    async function poll() {
      try {
        const response = await fetch(root.dataset.statusUrl, {cache: 'no-store'});
        if (!response.ok) throw new Error();
        const data = await response.json();
        if (!data.running) { reloadPage(); return; }
        window.setTimeout(poll, 2000);
      } catch (_) {
        showStatus(t('Unable to check collection status. Reload to see cached content.'));
        setBusy(false);
      }
    }

    button.addEventListener('click', async () => {
      if (busy) return;
      setBusy(true);
      try {
        const response = await fetch(root.dataset.refreshUrl, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({csrf_token: root.dataset.csrf}),
        });
        if (response.status === 409) {
          showStatus(t('News collection is disabled by server configuration.'));
          setBusy(false);
          return;
        }
        if (!response.ok) throw new Error();
        showStatus(t('Collecting latest news… Cached content remains available.'));
        poll();
      } catch (_) {
        showStatus(t('Unable to start collection. Reload the page and try again.'));
        setBusy(false);
      }
    });

    if (root.dataset.running === 'true') {
      setBusy(true);
      showStatus(t('Collecting latest news… Cached content remains available.'));
      poll();
    }
  }

  function setupRssFilters() {
    const root = document.getElementById('rss-stream');
    if (!root) return;
    if (!root.querySelectorAll('[data-rss-source]').length) return;
    const sections = [...root.querySelectorAll('[data-rss-section]')];

    const catButtons = [...root.querySelectorAll('[data-rss-cat]')];
    const statusSelect = document.getElementById('rss-status-filter');
    const searchInput = document.getElementById('rss-search-input');
    const clearBtn = document.getElementById('rss-search-clear');
    const visibleCount = document.getElementById('rss-visible-count');
    const emptyState = document.getElementById('rss-filter-empty');
    const resetBtn = document.getElementById('rss-filter-reset');

    let activeCat = 'all';

    function setActiveCat(cat) {
      activeCat = cat || 'all';
      catButtons.forEach(btn => {
        const active = btn.dataset.rssCat === activeCat;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
    }

    function syncUrl() {
      if (!window.history || !window.history.replaceState || !window.location || typeof URL === 'undefined') return;
      const url = new URL(window.location.href);
      url.searchParams.set('tab', 'rss');
      if (activeCat && activeCat !== 'all') url.searchParams.set('cat', activeCat);
      else url.searchParams.delete('cat');

      const statusVal = statusSelect ? statusSelect.value : 'all';
      if (statusVal && statusVal !== 'all') url.searchParams.set('status', statusVal);
      else url.searchParams.delete('status');

      const queryVal = searchInput ? searchInput.value.trim() : '';
      if (queryVal) url.searchParams.set('q', queryVal);
      else url.searchParams.delete('q');

      window.history.replaceState(null, '', url.toString());
    }

    function restoreFromUrl() {
      if (!window.location || !window.location.search || typeof URLSearchParams === 'undefined') return;
      const params = new URLSearchParams(window.location.search);
      const savedCat = params.get('cat');
      if (savedCat && catButtons.some(btn => btn.dataset.rssCat === savedCat)) {
        setActiveCat(savedCat);
      }
      const savedStatus = params.get('status');
      if (savedStatus && statusSelect && [...statusSelect.options].some(opt => opt.value === savedStatus)) {
        statusSelect.value = savedStatus;
      }
      const savedQuery = params.get('q');
      if (savedQuery && searchInput) {
        searchInput.value = savedQuery;
        if (clearBtn) clearBtn.hidden = false;
      }
    }

    function applyFilters() {
      const sources = root.querySelectorAll('[data-rss-source]');
      const statusFilter = statusSelect ? statusSelect.value : 'all';
      const query = searchInput ? searchInput.value.trim().toLowerCase() : '';
      let shown = 0;

      sources.forEach(card => {
        const matchCat = activeCat === 'all' || card.dataset.category === activeCat;
        const hasItems = card.dataset.hasItems === 'true';
        const cardStatus = card.dataset.status || 'never';
        let matchStatus = true;
        if (statusFilter === 'has_items') matchStatus = hasItems;
        else if (statusFilter === 'failed') matchStatus = cardStatus === 'failed';
        else if (statusFilter === 'never') matchStatus = cardStatus === 'never';
        const matchQuery = !query || (card.dataset.search || '').includes(query);
        const visible = matchCat && matchStatus && matchQuery;
        card.hidden = !visible;
        if (visible) shown += 1;
      });

      sections.forEach(section => {
        const anyVisible = section.querySelector('[data-rss-source]:not([hidden])') !== null;
        section.hidden = !anyVisible;
      });

      if (visibleCount) {
        visibleCount.textContent = t('Showing {shown} of {total}', {shown, total: sources.length});
      }
      if (emptyState) {
        emptyState.hidden = shown > 0;
      }
      refreshSummaryToggles();
    }

    catButtons.forEach(btn => btn.addEventListener('click', () => {
      setActiveCat(btn.dataset.rssCat || 'all');
      syncUrl();
      applyFilters();
    }));

    if (statusSelect) {
      statusSelect.addEventListener('change', () => {
        syncUrl();
        applyFilters();
      });
    }
    if (searchInput) {
      searchInput.addEventListener('input', () => {
        syncUrl();
        applyFilters();
      });
    }
    setupSearchClear(searchInput, clearBtn, () => {
      syncUrl();
      applyFilters();
    });

    if (resetBtn) {
      resetBtn.addEventListener('click', () => {
        setActiveCat('all');
        if (statusSelect) statusSelect.value = 'all';
        if (searchInput) searchInput.value = '';
        if (clearBtn) clearBtn.hidden = true;
        syncUrl();
        applyFilters();
      });
    }

    restoreFromUrl();
    applyFilters();
    root.addEventListener('rss:updated', () => {
      enhanceTimes(root);
      applyFilters();
    });
  }

  function setupBackToTop() {
    const btn = document.getElementById('news-back-top');
    if (!btn) return;
    const toggle = () => { btn.hidden = window.scrollY < 420; };
    window.addEventListener('scroll', toggle, {passive: true});
    btn.addEventListener('click', () => {
      const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      window.scrollTo({top: 0, behavior: reduced ? 'auto' : 'smooth'});
    });
    toggle();
  }

  enhanceTimes();
  setupSummaryToggles();
  setupNewsFeedFilters();
  setupNewsRefresh();
  setupRssFilters();
  setupBackToTop();
})();
