(() => {
    const panel = document.getElementById('english-panel-ielts');
    if (!panel) return;
    const t = message => (window.AppI18n ? window.AppI18n.t(message) : message);
    const MAX_POLL_MS = 900000;
    const FETCH_TIMEOUT_MS = 20000;

    let pollTimer = null;
    let elapsedTimer = null;
    let deadlineTimer = null;
    let activeController = null;
    let pollStartedAt = 0;
    let busy = false;
    let savedUngradedNode = null;
    const audioState = new WeakMap();

    const root = () => panel.querySelector('#listening');
    const csrf = () => panel.querySelector('[name="csrf_token"]')?.value || '';
    const statusEl = () => root()?.querySelector('[data-listening-status]');
    const elapsedEl = () => root()?.querySelector('[data-listening-elapsed]');
    const setStatus = message => { const el = statusEl(); if (el) el.textContent = message; };

    function getAudioState(audio) {
        let state = audioState.get(audio);
        if (!state) {
            state = { playedOnce: false, lastTime: 0 };
            audioState.set(audio, state);
        }
        return state;
    }

    function stopProgress() {
        clearTimeout(pollTimer);
        pollTimer = null;
        clearInterval(elapsedTimer);
        elapsedTimer = null;
        clearTimeout(deadlineTimer);
        deadlineTimer = null;
        pollStartedAt = 0;
        const el = elapsedEl();
        if (el) el.textContent = '';
    }

    function startProgress(message) {
        if (!pollStartedAt) {
            pollStartedAt = Date.now();
            setStatus(message);
            deadlineTimer = setTimeout(() => {
                if (activeController) activeController.abort();
                stopProgress();
                setStatus(t('Could not generate listening audio. Please try again.'));
                setButtonsDisabled(false);
            }, MAX_POLL_MS);
        }
        const renderElapsed = () => {
            const el = elapsedEl();
            if (!el) return;
            const seconds = Math.max(0, Math.floor((Date.now() - pollStartedAt) / 1000));
            el.textContent = seconds > 0 ? `(${seconds}s)` : '';
        };
        renderElapsed();
        if (!elapsedTimer) elapsedTimer = setInterval(renderElapsed, 1000);
    }

    function setButtonsDisabled(disabled) {
        const container = root();
        if (!container) return;
        container.querySelectorAll('[data-listening-generate], [data-listening-prepare-audio]').forEach(btn => {
            btn.disabled = disabled;
        });
    }

    function replaceListening(html, playerOnly = false) {
        stopProgress();
        const parsed = new DOMParser().parseFromString(html, 'text/html').getElementById('listening');
        const current = root();
        if (!parsed || !current) throw new Error();
        if (playerOnly) {
            const nextPlayer = parsed.querySelector('.english-listening-player');
            const currentPlayer = current.querySelector('.english-listening-player');
            if (nextPlayer && currentPlayer) {
                currentPlayer.replaceWith(nextPlayer);
                current.dataset.listeningAudioReady = parsed.dataset.listeningAudioReady || 'true';
                const box = current.querySelector('#listening-transcript');
                const btn = nextPlayer.querySelector('[data-listening-transcript-toggle]');
                if (box && btn) {
                    const visible = !box.hidden;
                    btn.setAttribute('aria-expanded', String(visible));
                    btn.textContent = t(visible ? 'Hide transcript' : 'Show transcript');
                }
                return current;
            }
        }
        current.replaceWith(parsed);
        return parsed;
    }

    async function requestListening(mode) {
        const container = root();
        if (!container || busy || pollTimer) return;
        busy = true;
        setButtonsDisabled(true);
        const testId = container.dataset.listeningTestId || '0';
        const url = container.dataset.listeningGenerateUrl;
        const isAudioOnly = mode === 'prepare_audio' || mode === 'poll_audio';
        const progressMsg = isAudioOnly
            ? t('Preparing listening audio…')
            : t('Generating a new listening test…');
        if (mode === 'manual' || mode === 'prepare_audio') startProgress(progressMsg);

        const controller = typeof AbortController === 'function' ? new AbortController() : null;
        activeController = controller;
        const fetchTimer = controller ? setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS) : null;
        try {
            const body = new URLSearchParams({ mode, test_id: testId, csrf_token: csrf() });
            const options = controller ? { method: 'POST', body, signal: controller.signal } : { method: 'POST', body };
            const response = await fetch(url, options);
            if (!response.ok || response.redirected) throw new Error();
            const result = await response.json();
            if (result.status === 'pending') {
                startProgress(progressMsg);
                if (Date.now() - pollStartedAt >= MAX_POLL_MS) throw new Error();
                const nextMode = isAudioOnly ? 'poll_audio' : 'poll';
                pollTimer = setTimeout(() => {
                    pollTimer = null;
                    requestListening(nextMode);
                }, 5000);
                return;
            }
            if (result.status === 'unavailable') {
                stopProgress();
                setStatus(t('Listening audio is unavailable because the local Piper converter is not configured on this server.'));
                return;
            }
            if (result.status !== 'ready') throw new Error();
            if (!isAudioOnly) savedUngradedNode = null;
            replaceListening(result.html, isAudioOnly);
            setStatus(t('Your listening audio is ready.'));
        } catch {
            stopProgress();
            setStatus(t('Could not generate listening audio. Please try again.'));
        } finally {
            clearTimeout(fetchTimer);
            if (activeController === controller) activeController = null;
            busy = false;
            setButtonsDisabled(Boolean(pollTimer));
        }
    }

    // Delegated controls survive IELTS workspace replacements from ielts-reading.js.
    panel.addEventListener('change', event => {
        const speed = event.target.closest('[data-listening-speed]');
        if (speed) {
            const audio = root()?.querySelector('#listening-audio');
            if (audio) audio.playbackRate = Number(speed.value) || 1;
            return;
        }
        const examToggle = event.target.closest('[data-listening-exam-mode]');
        if (examToggle) {
            const audio = root()?.querySelector('#listening-audio');
            if (!audio) return;
            const state = getAudioState(audio);
            if (!examToggle.checked) {
                audio.controls = true;
            } else if (state.playedOnce) {
                audio.controls = false;
            }
        }
    });

    panel.addEventListener('timeupdate', event => {
        const audio = event.target;
        if (!audio || audio.id !== 'listening-audio') return;
        const state = getAudioState(audio);
        if (!audio.seeking) state.lastTime = audio.currentTime;
    }, true);

    panel.addEventListener('seeking', event => {
        const audio = event.target;
        if (!audio || audio.id !== 'listening-audio') return;
        const examToggle = root()?.querySelector('[data-listening-exam-mode]');
        const state = getAudioState(audio);
        if (examToggle?.checked && Math.abs(audio.currentTime - state.lastTime) > 1.5) {
            audio.currentTime = state.lastTime;
        }
    }, true);

    panel.addEventListener('ended', event => {
        const audio = event.target;
        if (!audio || audio.id !== 'listening-audio') return;
        const examToggle = root()?.querySelector('[data-listening-exam-mode]');
        const state = getAudioState(audio);
        if (examToggle?.checked) {
            state.playedOnce = true;
            audio.controls = false;
        }
    }, true);

    panel.addEventListener('click', event => {
        const transcriptBtn = event.target.closest('[data-listening-transcript-toggle]');
        if (transcriptBtn) {
            const box = root()?.querySelector('#listening-transcript');
            if (box) {
                const showing = box.hidden;
                box.hidden = !showing;
                transcriptBtn.setAttribute('aria-expanded', String(showing));
                transcriptBtn.textContent = t(showing ? 'Hide transcript' : 'Show transcript');
            }
            return;
        }
        if (event.target.closest('[data-listening-generate]')) {
            requestListening('manual');
            return;
        }
        if (event.target.closest('[data-listening-prepare-audio]')) {
            requestListening('prepare_audio');
            return;
        }
        if (event.target.closest('[data-listening-retake]')) {
            const current = root();
            if (current && savedUngradedNode) {
                const clone = savedUngradedNode.cloneNode(true);
                clone.querySelectorAll('input[name^="lq"], select[name^="lq"]').forEach(f => { f.value = ''; });
                const btn = clone.querySelector('#listening-form [type="submit"]');
                if (btn) btn.disabled = false;
                current.replaceWith(clone);
            }
        }
    });

    panel.addEventListener('submit', async event => {
        const form = event.target.closest('#listening-form');
        if (!form) return;
        event.preventDefault();
        const container = root();
        const submitBtn = form.querySelector('[type="submit"]');
        const errorEl = form.querySelector('[data-listening-error]');
        if (!submitBtn || submitBtn.disabled) return;

        if (errorEl) errorEl.hidden = true;
        // Clone before disabling submitBtn so "Practice again" restores an active submit button.
        const ungradedSnapshot = container.cloneNode(true);
        submitBtn.disabled = true;
        const body = new FormData(form);
        try {
            const response = await fetch(form.action, { method: 'POST', body });
            if (!response.ok || response.redirected) throw new Error();
            const html = await response.text();
            savedUngradedNode = ungradedSnapshot;
            const review = replaceListening(html);
            if (review.getClientRects().length) review.scrollIntoView({ block: 'start' });
        } catch {
            if (errorEl) errorEl.hidden = false;
        } finally {
            submitBtn.disabled = false;
        }
    });
})();
