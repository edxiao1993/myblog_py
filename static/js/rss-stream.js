(() => {
  const root = document.getElementById('rss-stream');
  if (!root) return;
  const t = (key, values) => window.AppI18n.t(key, values);
  const status = document.getElementById('rss-status');
  const statusBadge = document.getElementById('rss-status-badge');
  const activeCount = document.getElementById('rss-active-count');
  const failedCount = document.getElementById('rss-failed-count');
  const allButton = root.querySelector('.rss-refresh:not([data-source])');
  let busy = false;

  function setBusy(value, activeButton) {
    busy = value;
    root.querySelectorAll('.rss-refresh').forEach(button => {
      button.disabled = value;
      button.classList.toggle('is-refreshing', value && button === activeButton);
    });
    statusBadge.classList.toggle('news-status-running', value);
    statusBadge.classList.toggle('news-status-ok', !value);
    statusBadge.textContent = value ? t('Refreshing') : t('Cached');
  }

  async function updateCards(sourceId) {
    const url = sourceId
      ? `${root.dataset.fragmentUrl}?source_id=${encodeURIComponent(sourceId)}`
      : root.dataset.fragmentUrl;
    const response = await fetch(url, {cache: 'no-store'});
    if (!response.ok) throw new Error();
    const {cards, counts} = await response.json();
    root.querySelectorAll('[data-rss-source]').forEach(card => {
      const html = cards[card.dataset.sourceId];
      if (html) card.outerHTML = html;
    });
    activeCount.textContent = t('{count} active', {count: counts.with_items});
    failedCount.textContent = t('{count} failed', {count: counts.failed});
    failedCount.hidden = counts.failed === 0;
    root.dispatchEvent(new Event('rss:updated'));
  }

  async function poll(sourceId) {
    try {
      const response = await fetch(root.dataset.statusUrl, {cache: 'no-store'});
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (data.running) {
        window.setTimeout(() => poll(sourceId), 2000);
        return;
      }
      await updateCards(sourceId);
      status.textContent = t('Showing last loaded content.');
    } catch (_) {
      status.textContent = t('Unable to update RSS content. Try refreshing again.');
    }
    setBusy(false);
  }

  root.addEventListener('click', async event => {
    const button = event.target.closest('.rss-refresh');
    if (!button || busy) return;
    setBusy(true, button);
    try {
      const body = {csrf_token: root.dataset.csrf};
      if (button.dataset.source) body.source_id = button.dataset.source;
      const response = await fetch(root.dataset.refreshUrl, {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
      });
      if (!response.ok) throw new Error();
      const {started} = await response.json();
      if (!started) setBusy(true, allButton);
      status.textContent = t('Refreshing sources… Cached content remains available.');
      poll(started ? body.source_id : undefined);
    } catch (_) {
      status.textContent = t('Unable to start refresh. Try again.');
      setBusy(false);
    }
  });

  if (root.dataset.running === 'true') {
    setBusy(true, allButton);
    poll();
  }
})();
