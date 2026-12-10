const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');

function makeElement(overrides = {}) {
  const attrs = new Map(Object.entries(overrides.attrs || {}));
  const listeners = new Map();
  const classSet = new Set(overrides.classes || []);
  return {
    id: overrides.id || '',
    value: overrides.value || '',
    hidden: Boolean(overrides.hidden),
    disabled: false,
    textContent: overrides.textContent || '',
    title: '',
    options: overrides.options || [],
    scrollHeight: overrides.scrollHeight || 0,
    clientHeight: overrides.clientHeight || 0,
    dataset: Object.assign({}, overrides.dataset || {}),
    children: overrides.children || [],
    classList: {
      add: name => classSet.add(name),
      remove: name => classSet.delete(name),
      toggle: (name, force) => {
        if (force === undefined) {
          if (classSet.has(name)) classSet.delete(name);
          else classSet.add(name);
        } else if (force) classSet.add(name);
        else classSet.delete(name);
      },
      contains: name => classSet.has(name),
    },
    getAttribute: name => (attrs.has(name) ? attrs.get(name) : null),
    setAttribute: (name, val) => attrs.set(name, String(val)),
    addEventListener: (type, fn) => {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    dispatch(type, event = {}) {
      for (const fn of listeners.get(type) || []) fn(event);
    },
    querySelector: overrides.querySelector || (() => null),
    querySelectorAll: overrides.querySelectorAll || (() => []),
    closest: overrides.closest || (() => null),
    focus() { this.focused = true; },
  };
}

test('news.js filters collapsed source cards and matching inner articles cleanly', () => {
  const art1a = makeElement({dataset: {search: 'gpt release openai'}});
  const art1b = makeElement({dataset: {search: 'other note openai'}});
  const item1 = makeElement({
    dataset: {category: 'ai', source: 'openai', search: 'gpt release other note openai'},
    querySelectorAll: sel => (sel === '[data-news-article]' ? [art1a, art1b] : []),
  });
  const art2a = makeElement({dataset: {search: 'rates fed wsj'}});
  const item2 = makeElement({
    dataset: {category: 'economy', source: 'wsj', search: 'rates fed wsj'},
    querySelectorAll: sel => (sel === '[data-news-article]' ? [art2a] : []),
  });
  const btnAll = makeElement({dataset: {filterCat: 'all'}, classes: ['is-active'], attrs: {'aria-pressed': 'true'}});
  const btnAi = makeElement({dataset: {filterCat: 'ai'}, attrs: {'aria-pressed': 'false'}});
  const sourceSelect = makeElement({id: 'news-source-filter', value: 'all'});
  const searchInput = makeElement({id: 'news-search-input', value: ''});
  const clearBtn = makeElement({id: 'news-search-clear', hidden: true});
  const visibleCount = makeElement({id: 'news-visible-count'});
  const emptyState = makeElement({id: 'news-filter-empty', hidden: true});
  const resetBtn = makeElement({id: 'news-filter-reset'});
  const backTop = makeElement({id: 'news-back-top', hidden: true});

  const newsRoot = makeElement({
    id: 'news-feed-root',
    querySelectorAll: selector => {
      if (selector === '[data-news-item]') return [item1, item2];
      if (selector === '[data-filter-cat]') return [btnAll, btnAi];
      return [];
    },
  });

  const byId = new Map([
    ['news-feed-root', newsRoot],
    ['news-source-filter', sourceSelect],
    ['news-search-input', searchInput],
    ['news-search-clear', clearBtn],
    ['news-visible-count', visibleCount],
    ['news-filter-empty', emptyState],
    ['news-filter-reset', resetBtn],
    ['news-back-top', backTop],
  ]);

  const docListeners = new Map();
  const windowListeners = new Map();
  const document = {
    getElementById: id => byId.get(id) || null,
    querySelectorAll: () => [],
    addEventListener: (type, fn) => {
      if (!docListeners.has(type)) docListeners.set(type, []);
      docListeners.get(type).push(fn);
    },
  };
  const window = {
    scrollY: 0,
    addEventListener: (type, fn) => {
      if (!windowListeners.has(type)) windowListeners.set(type, []);
      windowListeners.get(type).push(fn);
    },
    scrollTo: opts => { window.scrolledTo = opts; },
    matchMedia: () => ({matches: false}),
    AppI18n: {
      t: (key, vals = {}) => key.replace(/\{(\w+)\}/g, (_, k) => String(vals[k])),
    },
  };
  window.window = window;

  vm.runInNewContext(readFileSync('static/js/news.js', 'utf8'), {document, window, Date});

  assert.equal(visibleCount.textContent, 'Showing 2 of 2');
  assert.equal(emptyState.hidden, true);

  btnAi.dispatch('click');
  assert.equal(item1.hidden, false);
  assert.equal(item2.hidden, true);
  assert.equal(visibleCount.textContent, 'Showing 1 of 2');

  searchInput.value = 'gpt';
  searchInput.dispatch('input');
  assert.equal(art1a.hidden, false);
  assert.equal(art1b.hidden, true);
  assert.equal(item1.hidden, false);

  searchInput.value = 'nonexistent';
  searchInput.dispatch('input');
  assert.equal(clearBtn.hidden, false);
  assert.equal(item1.hidden, true);
  assert.equal(emptyState.hidden, false);

  resetBtn.dispatch('click');
  assert.equal(item1.hidden, false);
  assert.equal(item2.hidden, false);
  assert.equal(art1a.hidden, false);
  assert.equal(art1b.hidden, false);
  assert.equal(emptyState.hidden, true);
  assert.equal(btnAll.classList.contains('is-active'), true);

  window.scrollY = 500;
  for (const fn of windowListeners.get('scroll') || []) fn();
  assert.equal(backTop.hidden, false);
  backTop.dispatch('click');
  assert.equal(window.scrolledTo.top, 0);
});

test('news.js restores RSS category, status, and search from URL and syncs changes', () => {
  const cardAi = makeElement({dataset: {category: 'Artificial Intelligence', status: 'ok', hasItems: 'true', search: 'openai'}});
  const cardNews = makeElement({dataset: {category: 'News', status: 'ok', hasItems: 'true', search: 'bbc'}});
  const secAi = makeElement({querySelector: () => (cardAi.hidden ? null : cardAi)});
  const secNews = makeElement({querySelector: () => (cardNews.hidden ? null : cardNews)});
  const chipAll = makeElement({dataset: {rssCat: 'all'}, classes: ['is-active'], attrs: {'aria-pressed': 'true'}});
  const chipAi = makeElement({dataset: {rssCat: 'Artificial Intelligence'}, attrs: {'aria-pressed': 'false'}});
  const statusSelect = makeElement({id: 'rss-status-filter', value: 'all', options: [{value: 'all'}, {value: 'has_items'}]});
  const searchInput = makeElement({id: 'rss-search-input', value: ''});
  const clearBtn = makeElement({id: 'rss-search-clear', hidden: true});
  const visibleCount = makeElement({id: 'rss-visible-count'});

  const rssRoot = makeElement({
    id: 'rss-stream',
    querySelectorAll: sel => {
      if (sel === '[data-rss-source]') return [cardAi, cardNews];
      if (sel === '[data-rss-section]') return [secAi, secNews];
      if (sel === '[data-rss-cat]') return [chipAll, chipAi];
      return [];
    },
  });

  const byId = new Map([
    ['rss-stream', rssRoot],
    ['rss-status-filter', statusSelect],
    ['rss-search-input', searchInput],
    ['rss-search-clear', clearBtn],
    ['rss-visible-count', visibleCount],
  ]);

  const replacedUrls = [];
  const window = {
    location: {
      href: 'https://example.com/news?tab=rss&cat=Artificial+Intelligence&status=has_items',
      search: '?tab=rss&cat=Artificial+Intelligence&status=has_items',
    },
    history: {replaceState: (_, __, url) => replacedUrls.push(url)},
    addEventListener: () => {},
    AppI18n: {t: (key, vals = {}) => key.replace(/\{(\w+)\}/g, (_, k) => String(vals[k]))},
  };
  window.window = window;

  vm.runInNewContext(readFileSync('static/js/news.js', 'utf8'), {
    document: {getElementById: id => byId.get(id) || null, querySelectorAll: () => [], addEventListener: () => {}},
    window,
    URL,
    URLSearchParams,
    Date,
  });

  assert.equal(chipAi.classList.contains('is-active'), true);
  assert.equal(chipAll.classList.contains('is-active'), false);
  assert.equal(statusSelect.value, 'has_items');
  assert.equal(cardAi.hidden, false);
  assert.equal(cardNews.hidden, true);
  assert.equal(visibleCount.textContent, 'Showing 1 of 2');

  chipAll.dispatch('click');
  assert.equal(cardNews.hidden, false);
  assert.ok(replacedUrls[0].includes('status=has_items'));
  assert.ok(!replacedUrls[0].includes('cat='));
});

for (const [scenario, clickedSource, started, updatedSource] of [
  ['one source', 'second', true, 'second'],
  ['all sources', undefined, true, undefined],
  ['an existing refresh', 'second', false, undefined],
]) {
  test(`RSS updates in place after ${scenario}`, async () => {
    const allButton = makeElement({classes: ['rss-refresh']});
    const status = makeElement();
    const badge = makeElement({classes: ['news-status-ok']});
    const activeCount = makeElement();
    const failedCount = makeElement({hidden: true});
    const searchInput = makeElement({value: 'latest'});
    const section = makeElement({querySelector: () => cards.find(card => !card.hidden) || null});
    const cards = [];
    const replaced = [];
    function makeCard(sourceId, search) {
      const button = makeElement({classes: ['rss-refresh'], dataset: {source: sourceId}});
      button.closest = selector => selector === '.rss-refresh' ? button : null;
      const card = makeElement({dataset: {sourceId, search}});
      card.button = button;
      Object.defineProperty(card, 'outerHTML', {set(value) {
        replaced.push(sourceId);
        cards[cards.indexOf(card)] = makeCard(sourceId, value);
      }});
      return card;
    }
    allButton.closest = () => allButton;
    cards.push(makeCard('first', 'latest'), makeCard('second', 'old'));
    const initialCards = [...cards];
    const root = makeElement({
      dataset: {
        refreshUrl: '/news/rss/refresh',
        statusUrl: '/news/rss/status',
        fragmentUrl: '/news/rss/fragment',
        csrf: 'tok',
        running: 'false',
      },
      querySelector: selector => selector === '.rss-refresh:not([data-source])' ? allButton : null,
      querySelectorAll: selector => {
        if (selector === '.rss-refresh') return [allButton, ...cards.map(card => card.button)];
        if (selector === '[data-rss-source]') return cards;
        if (selector === '[data-rss-section]') return [section];
        return [];
      },
    });
    root.dispatchEvent = event => root.dispatch(event.type, event);
    const byId = new Map([
      ['rss-stream', root],
      ['rss-status', status],
      ['rss-status-badge', badge],
      ['rss-active-count', activeCount],
      ['rss-failed-count', failedCount],
      ['rss-search-input', searchInput],
    ]);
    const fetchCalls = [];
    const fetch = async (url, opts) => {
      fetchCalls.push({url, opts});
      if (url === '/news/rss/refresh') return {ok: true, json: async () => ({started})};
      if (url === '/news/rss/status') return {ok: true, json: async () => ({running: false})};
      const cards = updatedSource ? {second: 'latest'} : {first: 'latest', second: 'latest'};
      return {ok: true, json: async () => ({cards, counts: {with_items: 2, failed: 1}})};
    };
    const navigations = [];
    const window = {
      AppI18n: {t: (key, values) => values ? key.replace('{count}', values.count) : key},
      location: {
        href: 'https://example.com/news?tab=rss',
        assign: url => navigations.push(url),
        reload: () => navigations.push('reload'),
      },
      addEventListener: () => {},
    };
    const context = {
      document: {getElementById: id => byId.get(id) || null, querySelectorAll: () => [], addEventListener: () => {}},
      window, fetch, URL, Event,
    };
    vm.runInNewContext(readFileSync('static/js/news.js', 'utf8'), context);
    vm.runInNewContext(readFileSync('static/js/rss-stream.js', 'utf8'), context);
    assert.equal(cards[1].hidden, true);

    root.dispatch('click', {target: clickedSource ? cards[1].button : allButton});
    await new Promise(resolve => setImmediate(resolve));

    assert.deepEqual(JSON.parse(fetchCalls[0].opts.body), {csrf_token: 'tok', ...(clickedSource && {source_id: clickedSource})});
    assert.equal(fetchCalls[1].url, '/news/rss/status');
    assert.equal(fetchCalls[2]?.url, '/news/rss/fragment' + (updatedSource ? '?source_id=' + updatedSource : ''));
    assert.deepEqual(navigations, []);
    assert.deepEqual(cards.map(card => card.dataset.sourceId), ['first', 'second']);
    assert.deepEqual(replaced, updatedSource ? ['second'] : ['first', 'second']);
    if (updatedSource) assert.equal(cards[0], initialCards[0]);
    assert.equal(cards[1].hidden, false);
    assert.equal(searchInput.value, 'latest');
    assert.equal(badge.textContent, 'Cached');
    assert.equal(cards[1].button.disabled, false);
    assert.equal(activeCount.textContent, '2 active');
    assert.equal(failedCount.textContent, '1 failed');
    assert.equal(failedCount.hidden, false);

    root.dispatch('click', {target: cards[1].button});
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(fetchCalls[3].url, '/news/rss/refresh');
    assert.deepEqual(navigations, []);
  });
}

test('news.js triggers NewsFeed collection, polls status, and preserves filters on reload', async () => {
  const btn = makeElement({id: 'news-refresh-btn'});
  const statusEl = makeElement({id: 'news-collect-status', hidden: true});
  const activeChip = makeElement({dataset: {filterCat: 'ai'}, classes: ['is-active']});
  const sourceSelect = makeElement({id: 'news-source-filter', value: 'openai'});
  const searchInput = makeElement({id: 'news-search-input', value: 'gpt'});
  const root = makeElement({
    id: 'news-feed-root',
    dataset: {
      refreshUrl: '/news/refresh',
      statusUrl: '/news/status',
      csrf: 'news-tok',
      running: 'false',
    },
    querySelector: sel => (sel === '[data-filter-cat].is-active' ? activeChip : null),
    querySelectorAll: () => [],
  });

  const byId = new Map([
    ['news-feed-root', root],
    ['news-refresh-btn', btn],
    ['news-collect-status', statusEl],
    ['news-source-filter', sourceSelect],
    ['news-search-input', searchInput],
  ]);

  const assignedUrls = [];
  const fetchCalls = [];
  const fetch = async (url, opts) => {
    fetchCalls.push({url, opts});
    if (url === '/news/refresh') return {ok: true, json: async () => ({running: true, started: true})};
    return {ok: true, json: async () => ({running: false})};
  };

  const window = {
    AppI18n: {t: key => key},
    location: {
      href: 'https://example.com/news',
      assign: url => { assignedUrls.push(url); },
      reload: () => {},
    },
    addEventListener: () => {},
    setTimeout: fn => fn(),
  };
  window.window = window;

  vm.runInNewContext(readFileSync('static/js/news.js', 'utf8'), {
    document: {
      getElementById: id => byId.get(id) || null,
      querySelectorAll: () => [],
      addEventListener: () => {},
    },
    window,
    fetch,
    URL,
    Date,
  });

  await btn.dispatch('click');
  await new Promise(resolve => setImmediate(resolve));

  assert.equal(fetchCalls[0].url, '/news/refresh');
  assert.deepEqual(JSON.parse(fetchCalls[0].opts.body), {csrf_token: 'news-tok'});
  assert.equal(statusEl.hidden, false);
  assert.equal(statusEl.textContent, 'Collecting latest news… Cached content remains available.');
  assert.equal(assignedUrls.length, 1);
  const reloaded = new URL(assignedUrls[0]);
  assert.equal(reloaded.searchParams.get('cat'), 'ai');
  assert.equal(reloaded.searchParams.get('source'), 'openai');
  assert.equal(reloaded.searchParams.get('q'), 'gpt');
});
