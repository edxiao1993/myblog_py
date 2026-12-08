(() => {
  const root = document.getElementById('rss-stream');
  if (!root) return;
  const t = (key, values) => window.AppI18n.t(key, values);
  const status = document.getElementById('rss-status');
  const buttons = [...root.querySelectorAll('.rss-refresh')];
  let busy = false;
  function setBusy(value) {
    busy = value;
    buttons.forEach(button => { button.disabled = value; });
  }
  async function poll() {
    try {
      const response = await fetch(root.dataset.statusUrl, {cache: 'no-store'});
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (!data.running) { window.location.reload(); return; }
      window.setTimeout(poll, 2000);
    } catch (_) {
      status.textContent = t('Unable to check refresh status. Reload to see cached content.');
      setBusy(false);
    }
  }
  buttons.forEach(button => button.addEventListener('click', async () => {
    if (busy) return;
    setBusy(true);
    try {
      const body = {csrf_token: root.dataset.csrf};
      if (button.dataset.source) body.source_id = button.dataset.source;
      const response = await fetch(root.dataset.refreshUrl, {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
      });
      if (!response.ok) throw new Error();
      status.textContent = t('Refreshing sources… Cached content remains available.');
      poll();
    } catch (_) {
      status.textContent = t('Unable to start refresh. Reload the page and try again.');
      setBusy(false);
    }
  }));
  if (root.dataset.running === 'true') { setBusy(true); poll(); }
})();
