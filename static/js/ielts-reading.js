function initializeReading(reading, key, draft) {
    const form = reading.querySelector('#reading-test');
    const start = reading.querySelector('#reading-start');
    const mode = reading.querySelector('#reading-mode');
    const fields = Array.from(form.querySelectorAll('[name^="q"]'));
    const clock = form.querySelector('#reading-time');
    const submit = form.querySelector('[type="submit"]');
    const error = form.querySelector('#reading-error');
    let timer;

    function save() {
        draft.answers = fields.map(field => field.value);
        try { sessionStorage.setItem(key, JSON.stringify(draft)); } catch { /* Storage unavailable. */ }
    }

    async function finish() {
        if (submit.disabled) return;
        error.hidden = true;
        submit.disabled = true;
        const body = new FormData(form);
        body.set('passage', draft.passage ?? '0');
        fields.forEach(field => { field.disabled = true; });
        try {
            const response = await fetch(form.action, { method: 'POST', body });
            if (!response.ok || response.redirected) throw new Error();
            const page = new DOMParser().parseFromString(await response.text(), 'text/html');
            const review = page.getElementById('reading');
            const retake = review?.querySelector('#reading-retake');
            if (!retake) throw new Error();
            clearInterval(timer);
            try { sessionStorage.removeItem(key); } catch { /* Storage unavailable. */ }
            reading.replaceWith(review);
            if (review.getClientRects().length) review.scrollIntoView({ block: 'start' });
            retake.addEventListener('click', () => {
                review.replaceWith(reading);
                draft = null;
                form.hidden = true;
                reading.querySelector('#reading-intro').hidden = false;
                mode.focus();
            });
        } catch {
            error.hidden = false;
        } finally {
            submit.disabled = false;
            fields.forEach(field => { field.disabled = false; });
        }
    }

    function tick() {
        const seconds = Math.max(0, Math.ceil((draft.deadline - Date.now()) / 1000));
        clock.textContent = [Math.floor(seconds / 60), seconds % 60]
            .map(value => String(value).padStart(2, '0')).join(':');
        if (!seconds) {
            clearInterval(timer);
            finish();
        }
    }

    function begin() {
        reading.querySelector('#reading-intro').hidden = true;
        form.hidden = false;
        draft ??= { testId: form.elements.test_id.value, passage: mode.value,
            deadline: Date.now() + (mode.value === '0' ? 60 : 20) * 60000, answers: [] };
        mode.value = draft.passage ?? '0';
        const practice = mode.value !== '0';
        form.querySelectorAll('.reading-section').forEach(section => {
            section.hidden = practice && section.id !== `passage-${mode.value}`;
        });
        form.querySelectorAll('a[href^="#passage-"]').forEach(link => { link.hidden = practice; });
        fields.forEach((field, index) => { field.value = draft.answers[index] ?? ''; });
        save();
        timer = setInterval(tick, 1000);
        tick();
    }

    form.addEventListener('input', save);
    form.addEventListener('submit', event => {
        event.preventDefault();
        if (Date.now() >= draft.deadline || window.confirm(window.AppI18n.t('Submit your answers and finish the test?'))) {
            finish();
        }
    });
    start.addEventListener('click', begin);
    if (draft) begin();
}

(() => {
    const panel = document.getElementById('english-panel-ielts');
    if (!panel) return;
    const key = `ielts-reading-v1:${panel.querySelector('#reading').dataset.user}`;
    const t = message => window.AppI18n.t(message);
    let draft, pendingHtml, pollTimer, busy = false;
    try { draft = JSON.parse(sessionStorage.getItem(key)); } catch { /* Storage unavailable. */ }

    const workspace = () => panel.querySelector('.english-ielts');
    const button = () => panel.querySelector('[data-generate-test]');
    const status = message => { panel.querySelector('[data-test-status]').textContent = message; };
    const active = () => panel.querySelector('#reading-test:not([hidden])');
    const hasReply = () => Array.from(panel.querySelectorAll('textarea')).some(field => field.value.trim());

    function display(html, saved = null) {
        const selected = panel.querySelector('[data-ielts-filter].is-active')?.dataset.ieltsFilter;
        const next = new DOMParser().parseFromString(html, 'text/html').querySelector('.english-ielts');
        if (!next) throw new Error();
        workspace().replaceWith(next);
        const badge = document.querySelector('#english-tab-ielts .english-tab-badge');
        if (badge) badge.textContent = `${next.dataset.practiced}/${next.dataset.total}`;
        panel.querySelector(`[data-ielts-filter="${selected}"]`)?.click();
        initializeReading(panel.querySelector('#reading'), key, saved);
        pendingHtml = null;
    }

    async function request(mode, id = workspace().dataset.testId) {
        if (busy || pollTimer) return;
        busy = true;
        button().disabled = true;
        if (mode === 'manual') status(t('Generating a new test. You can keep practicing.'));
        try {
            const body = new URLSearchParams({ mode, test_id: id,
                csrf_token: panel.querySelector('[name="csrf_token"]').value });
            const response = await fetch(workspace().dataset.generateUrl, { method: 'POST', body });
            if (!response.ok || response.redirected) throw new Error();
            const result = await response.json();
            if (result.status === 'pending') {
                status(t('Generating a new test. You can keep practicing.'));
                pollTimer = setTimeout(() => {
                    pollTimer = null;
                    request('poll', id);
                }, 5000);
                return;
            }
            if (result.status !== 'ready') throw new Error();
            if (mode === 'restore') {
                display(result.html, draft);
            } else if (active() || hasReply() || workspace().dataset.prompt) {
                pendingHtml = result.html;
                button().textContent = t('Use New Test');
                status(t('Your new test is ready. Finish your current work before switching.'));
            } else {
                display(result.html);
                status(t('Your new test is ready.'));
            }
        } catch {
            status(mode === 'restore' ? t('Could not restore your test. Reload to try again.') :
                t('Could not generate a new test. Your current test is still available.'));
        } finally {
            busy = false;
            button().disabled = Boolean(pollTimer);
        }
    }

    panel.addEventListener('click', event => {
        if (!event.target.closest('[data-generate-test]')) return;
        if (!pendingHtml) return request('manual');
        if (panel.querySelector('#reading-time') && active()) {
            status(t('Submit your reading test before switching.'));
            return;
        }
        if (hasReply() && !window.confirm(t('Discard your unsent replies and switch tests?'))) return;
        display(pendingHtml);
    });
    if (draft && (draft.testId ?? '0') !== workspace().dataset.testId) {
        panel.querySelector('#reading-start').disabled = true;
        request('restore', draft.testId ?? '0');
    } else {
        initializeReading(panel.querySelector('#reading'), key, draft);
    }
})();
