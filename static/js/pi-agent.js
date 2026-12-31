(() => {
  const i18n = window.AppI18n || {t: (msg, vals = {}) => msg.replace(/\{(\w+)\}/g, (m, k) => vals[k] ?? m), locale: 'en'};
  const t = (msg, vals) => i18n.t(msg, vals);
  const locale = i18n.locale;
  const el = id => document.getElementById(`pi-${id}`);
  const csrf = el('app').dataset.csrf;
  const presets = JSON.parse(document.getElementById('pi-presets').textContent);
  const tools = new Map();
  const thoughts = new Map();
  const runningTools = new Map();
  let activity = '', activityBase = '', activityKind = '', activityTool = '', activityStartTime = 0, activityTimer = null;
  let followOutput = true, touchingMessages = false, touchGesture = false, lastScrollTop = 0, scrolledDown = false;
  let sid = '', busy = false, streaming = false, appending = false, started = false, assistant = null;
  let sessions = [], attachments = [], chosenFiles = [], promptSnapshot = null, knownOutputs = new Set();
  let optionModels = [], optionLevels = [];

  if (typeof marked !== 'undefined') {
    marked.setOptions({
      gfm: true,
      breaks: true
    });
  }

  if (typeof DOMPurify !== 'undefined') {
    DOMPurify.addHook('afterSanitizeAttributes', node => {
      if (node.tagName === 'A' && !node.hasAttribute('download')) {
        node.setAttribute('target', '_blank');
        node.setAttribute('rel', 'noopener noreferrer');
      }
    });
  }

  async function api(path, data) {
    const headers = {'X-CSRF-Token': csrf};
    const multipart = data instanceof FormData;
    if (data !== undefined && !multipart) headers['Content-Type'] = 'application/json';
    const response = await fetch(`/api/pi${path}`, data === undefined ? {} : {
      method: 'POST', headers, body: multipart ? data : JSON.stringify(data)
    });
    if (!response.ok || response.redirected) {
      const body = await response.json().catch(() => ({}));
      if (response.status === 413) {
        throw new Error(body.error || t('Upload failed (413). The server or proxy rejected the upload as too large. Application limit: {limit} MB per request.',
          {limit: el('app').dataset.uploadLimit || '200'}));
      }
      throw new Error(body.error || t('Request failed ({status}). Check your login and try again.', {status: response.status}));
    }
    return response;
  }

  const status = text => {
    el('status').textContent = t(text);
    el('status-line')?.classList.toggle('pi-status-idle', text === 'Ready' || text === t('Ready'));
    el('status-line')?.classList.toggle('pi-status-working', text === 'Working…' || text === t('Working…'));
    const dot = document.getElementById('pi-status-indicator');
    if (dot) {
      dot.className = 'pi-pulse-dot';
      if (/working|running|loading|connecting|stopping|处理中|运行|加载|连接|停止/i.test(text)) {
        dot.classList.add('pi-dot-busy');
      } else if (/failed|error|ended before|失败|错误|中断/i.test(text)) {
        dot.classList.add('pi-dot-error');
      } else {
        dot.classList.add('pi-dot-ready');
      }
    }
  };

  function closeMobileDrawer() {
    const drawer = document.getElementById('pi-sidebar-drawer');
    if (drawer && window.innerWidth < 768 && typeof bootstrap !== 'undefined' && bootstrap.Offcanvas) {
      const inst = bootstrap.Offcanvas.getInstance(drawer);
      if (inst) inst.hide();
    }
  }

  function updateBadges() {
    const modelBadge = document.getElementById('pi-badge-model');
    const thinkingBadge = document.getElementById('pi-badge-thinking');
    if (modelBadge) {
      const opt = el('model').selectedOptions[0];
      const modelVal = opt?.textContent || el('model').value;
      modelBadge.textContent = '🤖 ' + (modelVal || t('Default'));
    }
    if (thinkingBadge) {
      const val = el('thinking').value;
      thinkingBadge.textContent = '🧠 ' + (val ? t('Thinking: {level}', {level: t(val)}) : t('Thinking: Default'));
    }
  }

  function autoExpandInput() {
    const input = el('input');
    input.style.height = 'auto';
    const newHeight = Math.min(Math.max(input.scrollHeight, 46), 160);
    input.style.height = `${newHeight}px`;
  }

  function setBusy(value, activeStream = false) {
    busy = value;
    streaming = value && activeStream;
    if (streaming) setActivity(t('Working…'));
    if (!value) { setActivity(''); runningTools.clear(); }
    ['new', 'archive', 'mobile-archive', 'model', 'upload', 'folder-upload', 'search', 'save-prompt', 'custom-prompt-name', 'custom-prompt-text'].forEach(id => { el(id).disabled = value; });
    el('input').disabled = value && !streaming;
    el('send').disabled = appending || (value && !streaming);
    el('thinking').disabled = value || optionLevels.length < 2;
    el('prompt').disabled = value || started;
    el('stop').disabled = !(value && streaming && sid);
    document.querySelectorAll('#pi-history button, #pi-files button, #pi-attachments button').forEach(button => { button.disabled = value; });
    el('messages').setAttribute('aria-busy', String(value));
  }

  const selectedSettings = () => ({model: el('model').value, thinking: el('thinking').value, prompt: el('prompt').value});
  const shortName = name => name.replace(/^[0-9a-f]{12}-/, '');

  function fileURL(path) {
    return `/api/pi/sessions/${sid}/files/${path.split('/').map(encodeURIComponent).join('/')}`;
  }

  function triggerFileDownload(path, link = null, targetSid = sid) {
    const activeSid = targetSid || sid;
    if (!activeSid) return Promise.resolve();
    const filename = shortName(path.split('/').pop());
    if (link?.getAttribute('aria-busy') === 'true') return Promise.resolve();
    if (link) link.setAttribute('aria-busy', 'true');
    status(t('Downloading {filename}…', {filename}));
    return api(`/sessions/${activeSid}/files/${path.split('/').map(encodeURIComponent).join('/')}`)
      .then(response => response.blob())
      .then(blob => {
        const url = URL.createObjectURL(blob);
        const save = document.createElement('a');
        save.href = url; save.download = filename;
        document.body.append(save); save.click(); save.remove();
        const revokeTimer = setTimeout(() => URL.revokeObjectURL(url), 60000);
        if (revokeTimer?.unref) revokeTimer.unref();
        status(t('Download ready: {filename}', {filename}));
      })
      .catch(error => {
        const hint = error instanceof TypeError ? t(" Check that the server's HTTPS certificate is trusted by your browser.") : '';
        status(t('Download failed: {error}{hint}', {error: t(error.message), hint}));
      })
      .finally(() => {
        if (link) link.removeAttribute('aria-busy');
      });
  }

  function fileLink(path) {
    const link = document.createElement('a');
    const filename = shortName(path.split('/').pop());
    link.href = fileURL(path); link.textContent = filename; link.setAttribute('download', filename);
    link.setAttribute('data-path', path);
    link.onclick = async event => {
      event.preventDefault();
      await triggerFileDownload(path, link);
    };
    return link;
  }

  function promptPreview() {
    const preset = presets[el('prompt').value];
    el('prompt-text').textContent = (promptSnapshot ?? preset?.text) || t('Use Pi’s native system prompt.');
    el('prompt-note').textContent = started
      ? t('This conversation keeps its saved prompt. Start a new conversation to choose another preset.')
      : t('Appended to Pi’s native instructions. Choose the preset before the first message. Pi also receives the conversation file paths.');
  }

  function confirmDelete(title) {
    const dialog = el('delete-dialog');
    el('delete-description').textContent = t('Delete "{title}" from history? Pi transcript files will be preserved.', {title});
    return new Promise(resolve => {
      dialog.returnValue = '';
      dialog.onclose = () => { dialog.onclose = null; resolve(dialog.returnValue === 'delete'); };
      el('delete-cancel').onclick = () => dialog.close('cancel');
      el('delete-confirm').onclick = () => dialog.close('delete');
      dialog.showModal(); el('delete-cancel').focus();
    });
  }
  async function deleteConversation(item) {
    if (busy || el('delete-dialog').open) return;
    if (!await confirmDelete(item.title) || busy) return;
    setBusy(true);
    try {
      await api('/sessions/' + item.id + '/delete', {});
      sessions = sessions.filter(session => session.id !== item.id);
      if (sid === item.id) resetConversation(); else renderHistory();
      status('Conversation deleted from history.');
      el('new').focus();
    } catch (error) { status(error.message); }
    finally { setBusy(false); }
  }

  function editSessionName(row, item) {
    if (busy || row.dataset.editing) return;
    row.dataset.editing = 'true';
    const original = Array.from(row.children);
    const input = document.createElement('input');
    input.className = 'form-control'; input.value = item.title; input.maxLength = 200;
    input.setAttribute('aria-label', t('Session name'));
    const save = document.createElement('button'), cancel = document.createElement('button');
    save.type = cancel.type = 'button';
    save.className = 'btn btn-sm btn-primary'; save.textContent = t('Save');
    cancel.className = 'btn btn-sm btn-outline-secondary'; cancel.textContent = t('Cancel');
    const restore = () => {
      delete row.dataset.editing; row.replaceChildren(...original); original[0].focus();
    };
    cancel.onclick = restore;
    save.onclick = async () => {
      if (busy || !row.dataset.editing) return;
      const name = input.value.trim();
      if (name === item.title) { restore(); return; }
      if (!name) { status('Enter a session name of 1–200 characters.'); input.focus(); return; }
      setBusy(true); input.disabled = true;
      try {
        const result = await (await api(`/sessions/${item.id}/name`, {name})).json();
        item.title = result.title;
        if (sid === item.id) el('title').textContent = item.title;
        renderHistory();
      } catch (error) { status(error.message); input.disabled = false; input.focus(); }
      finally { setBusy(false); }
    };
    input.onkeydown = event => {
      if (event.isComposing || event.keyCode === 229) return;
      if (event.key === 'Escape') { event.preventDefault(); restore(); }
      if (event.key === 'Enter') { event.preventDefault(); return save.onclick(); }
    };
    row.replaceChildren(input, save, cancel); input.focus(); input.select();
  }

  function renderHistory() {
    const filter = el('search').value.toLowerCase();
    el('history').replaceChildren();
    const visible = sessions.filter(item => item.title.toLowerCase().includes(filter));
    if (!visible.length) {
      const emptyDiv = document.createElement('div');
      emptyDiv.className = 'text-center text-muted py-4 small';
      emptyDiv.innerHTML = `<div class="fs-4 mb-1">💬</div><div>${sessions.length ? t('No matching conversations.') : t('No conversations yet.')}</div>`;
      el('history').append(emptyDiv);
      return;
    }
    const today = new Date(), yesterday = new Date(today);
    yesterday.setDate(today.getDate() - 1);
    const dayFormat = new Intl.DateTimeFormat(locale, {year:'numeric', month:'short', day:'numeric'});
    const timeFormat = new Intl.DateTimeFormat(locale, {hour:'2-digit', minute:'2-digit'});
    let previousDay;
    visible.forEach(item => {
      const activity = new Date((item.updated || item.created) * 1000);
      const day = activity.toDateString();
      if (day !== previousDay) {
        const heading = document.createElement('h3');
        heading.className = 'small fw-semibold text-muted mt-2 mb-1 px-1';
        heading.textContent = day === today.toDateString() ? t('Today')
          : day === yesterday.toDateString() ? t('Yesterday') : dayFormat.format(activity);
        el('history').append(heading);
        previousDay = day;
      }
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn pi-history-btn text-start flex-grow-1 p-2 d-flex flex-column border';
      button.style.minWidth = '0';
      button.setAttribute('aria-current', String(item.id === sid));
      button.disabled = busy;

      const title = document.createElement('div');
      title.className = 'text-truncate fw-semibold w-100 small';
      title.textContent = item.title;

      const date = document.createElement('small');
      date.className = 'text-muted';
      date.style.fontSize = '0.75rem';
      date.textContent = timeFormat.format(activity);

      button.append(title, date);
      const row = document.createElement('div'); row.className = 'pi-history-row position-relative d-flex mb-1';
      let clickTimer;
      const rename = () => { clearTimeout(clickTimer); editSessionName(row, item); };
      const open = () => { if (!busy && !row.dataset.editing) { openConversation(item.id); closeMobileDrawer(); } };
      button.title = t('Double-click to rename. Enter to save, Escape to cancel.');
      button.setAttribute('aria-keyshortcuts', 'F2');
      button.onclick = event => {
        clearTimeout(clickTimer);
        if (!event.detail || event.pointerType === 'touch') return open();
        if (event.detail === 1) clickTimer = setTimeout(() => { if (button.isConnected) open(); }, 350);
      };
      button.ondblclick = rename;
      button.onkeydown = event => { if (event.key === 'F2') { event.preventDefault(); rename(); } };
      const edit = document.createElement('button'); edit.type = 'button';
      edit.className = 'btn btn-sm btn-outline-secondary pi-history-rename';
      edit.disabled = busy; edit.title = t('Rename conversation'); edit.textContent = '✎';
      edit.setAttribute('aria-label', t('Rename conversation: {title}', {title: item.title}));
      edit.onclick = rename;
      const remove = document.createElement('button'); remove.type = 'button';
      remove.className = 'btn btn-sm btn-outline-danger pi-history-delete';
      remove.disabled = busy; remove.title = t('Delete');
      remove.setAttribute('aria-label', t('Delete conversation: {title}', {title: item.title}));
      const icon = document.createElement('span'); icon.setAttribute('aria-hidden', 'true'); icon.textContent = '×'; remove.append(icon);
      remove.onclick = () => { clearTimeout(clickTimer); return deleteConversation(item); };
      row.append(button, remove, edit); el('history').append(row);
    });
  }

  async function refreshHistory() {
    sessions = await (await api('/sessions')).json();
    renderHistory();
  }

  function locationForConversation() {
    const url = new URL(location.href);
    if (sid) url.searchParams.set('conversation', sid); else url.searchParams.delete('conversation');
    history.replaceState(null, '', url);
  }

  function formatActivityText(base, kind, tool, elapsed) {
    if (elapsed < 5) return base;
    if (kind === 'thinking') {
      if (elapsed >= 30) {
        return t('Still thinking, working through complex steps… ({seconds}s)', {seconds: elapsed});
      }
      if (elapsed >= 15) {
        return t('Thinking deeply, analyzing the problem… ({seconds}s)', {seconds: elapsed});
      }
      return t('{action} ({seconds}s)', {action: base, seconds: elapsed});
    }
    if (kind === 'tool') {
      const toolName = tool || t('command');
      if (elapsed >= 30) {
        return t('Tool {tool} is still running, waiting for results… ({seconds}s)', {tool: toolName, seconds: elapsed});
      }
      if (elapsed >= 15) {
        return t('Still executing {tool}… ({seconds}s)', {tool: toolName, seconds: elapsed});
      }
      return t('{action} ({seconds}s)', {action: base, seconds: elapsed});
    }
    if (kind === 'connecting') {
      if (elapsed >= 8) {
        return t('Connecting to Pi, waiting for response… ({seconds}s)', {seconds: elapsed});
      }
      return t('{action} ({seconds}s)', {action: base, seconds: elapsed});
    }
    if (elapsed >= 15) {
      return t('Still working on your request… ({seconds}s)', {seconds: elapsed});
    }
    return t('{action} ({seconds}s)', {action: base, seconds: elapsed});
  }

  function updateActivityDisplay(overrideElapsed = null) {
    if (!activityBase) return;
    const elapsed = overrideElapsed !== null ? overrideElapsed : Math.max(0, Math.floor((Date.now() - activityStartTime) / 1000));
    activity = formatActivityText(activityBase, activityKind, activityTool, elapsed);
    refreshActivityTip();
  }

  function setActivity(text, kind = '', toolName = '') {
    if (!text) {
      if (activityTimer) { clearInterval(activityTimer); activityTimer = null; }
      activity = '';
      activityBase = '';
      activityKind = '';
      activityTool = '';
      activityStartTime = 0;
      refreshActivityTip();
      return;
    }
    if (!kind) {
      if (toolName) kind = 'tool';
      else if (text.includes('Thinking') || text.includes('思考')) kind = 'thinking';
      else if (text.includes('Running') || text.includes('运行') || text.includes('执行')) kind = 'tool';
      else if (text.includes('Connecting') || text.includes('连接')) kind = 'connecting';
      else if (text.includes('Preparing') || text.includes('准备')) kind = 'preparing';
      else kind = 'working';
    }
    const isSameActivity = activityBase === text && activityKind === kind && (toolName ? activityTool === toolName : true);
    activityBase = text;
    activityKind = kind;
    if (toolName) activityTool = toolName;
    if (!isSameActivity || !activityStartTime) {
      activityStartTime = Date.now();
    }
    const elapsed = Math.max(0, Math.floor((Date.now() - activityStartTime) / 1000));
    activity = formatActivityText(activityBase, activityKind, activityTool, elapsed);
    refreshActivityTip();

    if (!activityTimer && typeof setInterval === 'function') {
      activityTimer = setInterval(updateActivityDisplay, 1000);
      if (activityTimer?.unref) activityTimer.unref();
    }
  }

  function refreshActivityTip() {
    if (el('activity-text').textContent !== activity) el('activity-text').textContent = activity;
    el('activity-tip').hidden = !activity || !el('app').classList.contains('hide-tools');
    followMessages();
  }

  const nearBottom = () => el('messages').scrollHeight - el('messages').clientHeight - el('messages').scrollTop <= 24;
  function updateJumpButton() {
    el('jump-latest').hidden = followOutput || nearBottom();
  }

  let restoringHistory = false;
  function followMessages() {
    if (restoringHistory) return;
    if (followOutput && !touchingMessages) {
      el('messages').scrollTop = el('messages').scrollHeight;
      lastScrollTop = el('messages').scrollTop;
    }
    updateJumpButton();
  }

  function pauseFollowing() {
    followOutput = false;
    updateJumpButton();
  }

  function startReading() {
    if (touchingMessages) return;
    touchingMessages = true;
    scrolledDown = false;
    lastScrollTop = el('messages').scrollTop;
    pauseFollowing();
  }

  function finishReadingGesture() {
    if (!touchingMessages) return;
    touchingMessages = false;
    if (scrolledDown && nearBottom()) followOutput = true;
    updateJumpButton();
  }

  el('messages').addEventListener('pointerdown', startReading, {passive: true});
  el('messages').addEventListener('touchstart', () => {
    touchGesture = true;
    startReading();
  }, {passive: true});
  for (const type of ['pointerup', 'pointercancel']) {
    // Native touch scrolling cancels pointer events before the finger is lifted.
    window.addEventListener(type, () => { if (!touchGesture) finishReadingGesture(); }, {passive: true});
  }
  for (const type of ['touchend', 'touchcancel']) {
    window.addEventListener(type, event => {
      if (event.touches?.length) return;
      touchGesture = false;
      finishReadingGesture();
    }, {passive: true});
  }
  el('messages').addEventListener('wheel', pauseFollowing, {passive: true});
  el('messages').addEventListener('keydown', event => {
    if (['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '].includes(event.key)) pauseFollowing();
  });
  el('messages').addEventListener('toggle', event => {
    if (event.target?.open && event.target.classList?.contains('pi-tool-details')) pauseFollowing();
  }, true);
  el('messages').addEventListener('scroll', () => {
    const top = el('messages').scrollTop;
    if (top !== lastScrollTop) {
      if (touchingMessages) scrolledDown = top > lastScrollTop;
      else followOutput = top > lastScrollTop && nearBottom();
    }
    lastScrollTop = top;
    updateJumpButton();
  }, {passive: true});
  function resumeFollowing() {
    followOutput = true;
    touchingMessages = false; touchGesture = false;
    followMessages();
  }
  el('jump-latest').onclick = resumeFollowing;

  function updateEmptyState() {
    const empty = el('empty-state');
    if (empty) empty.hidden = el('messages').children.length > 0;
  }

  function resetMessages() {
    assistant = null;
    tools.clear();
    thoughts.clear();
    runningTools.clear();
    knownOutputs.clear();
    setActivity('');
    followOutput = true; touchingMessages = false; touchGesture = false; lastScrollTop = 0;
    el('messages').replaceChildren();
    updateJumpButton();
    updateEmptyState();
  }

  function render(body, text) {
    body.dataset.text = text;
    body.innerHTML = DOMPurify.sanitize(marked.parse(text));

    body.querySelectorAll('a').forEach(link => {
      const href = link.getAttribute('href') || link.href || '';
      let fileSid = sid;
      let cleanPath = '';
      const apiMatch = href.match(/^\/api\/pi\/sessions\/([^/]+)\/files\/(.+)$/);
      if (apiMatch) {
        fileSid = apiMatch[1];
        const rawPath = apiMatch[2].split(/[?#]/)[0];
        try { cleanPath = decodeURIComponent(rawPath); } catch { cleanPath = rawPath; }
      } else {
        const normalized = href.replace(/^\.\//, '').split(/[?#]/)[0];
        if (normalized.startsWith('outputs/') || normalized.startsWith('uploads/')) {
          try { cleanPath = decodeURIComponent(normalized); } catch { cleanPath = normalized; }
        }
      }
      if (cleanPath && fileSid) {
        const targetPath = cleanPath;
        const targetSid = fileSid;
        const filename = shortName(targetPath.split('/').pop());
        link.setAttribute('download', filename);
        link.setAttribute('data-path', targetPath);
        link.classList.add('pi-file-download-link');
        link.onclick = async event => {
          event.preventDefault();
          await triggerFileDownload(targetPath, link, targetSid);
        };
      }
    });

    body.querySelectorAll('pre').forEach(pre => {
      if (pre.querySelector('.copy-code-btn')) return;
      const copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'copy-code-btn';
      copyBtn.textContent = t('Copy');
      copyBtn.onclick = () => {
        const code = pre.querySelector('code')?.innerText || pre.innerText;
        navigator.clipboard.writeText(code).then(() => {
          copyBtn.textContent = t('✓ Copied!');
          copyBtn.classList.add('copied');
          setTimeout(() => {
            copyBtn.textContent = t('Copy');
            copyBtn.classList.remove('copied');
          }, 2000);
        }).catch(() => {
          copyBtn.textContent = t('Error');
        });
      };
      pre.style.position = 'relative';
      pre.appendChild(copyBtn);
    });

    body.querySelectorAll('table').forEach(tbl => {
      if (!tbl.parentElement.classList.contains('table-responsive')) {
        const wrapper = document.createElement('div');
        wrapper.className = 'table-responsive my-2';
        tbl.parentNode.insertBefore(wrapper, tbl);
        wrapper.appendChild(tbl);
        tbl.classList.add('table', 'table-sm', 'table-bordered', 'table-hover', 'mb-0');
      }
    });

    followMessages();
  }

  function attachFilesToBubble(body, paths, isUser = false) {
    if (!body || !paths || !paths.length) return;
    const wrap = body._bubbleWrap || body.closest?.('.pi-bubble-wrap');
    if (!wrap) return;
    let attachBox = wrap.querySelector?.('.pi-msg-attachments') || (wrap.children || []).find?.(c => c.classList?.contains?.('pi-msg-attachments'));
    if (!attachBox) {
      attachBox = document.createElement('div');
      attachBox.className = `pi-msg-attachments d-flex flex-wrap gap-1 mt-2 ${isUser ? 'justify-content-end' : 'justify-content-start'}`;
      wrap.append(attachBox);
    }
    paths.forEach(path => {
      const filename = shortName(path.split('/').pop());
      const existingLinks = Array.from(attachBox.querySelectorAll?.('a') || attachBox.children || []);
      const existing = existingLinks.some(
        a => (a.getAttribute?.('data-path') || a['data-path']) === path
      );
      if (existing) return;
      const isOutput = path.startsWith('outputs/');
      const pill = document.createElement('span');
      pill.className = `badge ${isOutput ? 'bg-success-subtle text-success border border-success-subtle' : 'bg-light text-primary border'} d-inline-flex align-items-center gap-1 py-1 px-2`;
      pill.textContent = isOutput ? '📥 ' : '📎 ';
      if (/^uploads\/[a-f0-9]{32}\/[^/]+$/.test(path)) {
        pill.textContent = '📁 ' + filename;
        attachBox.append(pill);
        return;
      }
      const link = fileLink(path);
      if (isOutput) {
        link.title = t('Download {filename}', {filename});
      }
      pill.append(link);
      attachBox.append(pill);
    });
  }

  function formatMessageTime(value) {
    if (value == null || value === '') return '';
    const date = typeof value === 'number'
      ? new Date(value < 1e12 ? value * 1000 : value)
      : new Date(value);
    if (Number.isNaN(date.getTime())) return '';
    const pad = n => String(n).padStart(2, '0');
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }

  function bubble(role, text, attached = [], timestamp = null) {
    const isUser = role === 'You';
    const section = document.createElement('section');
    section.className = `pi-msg-row d-flex ${isUser ? 'justify-content-end' : 'justify-content-start'} mb-3`;

    const wrap = document.createElement('div');
    wrap.className = `pi-bubble-wrap ${isUser ? 'text-end' : 'text-start'}`;

    const meta = document.createElement('div');
    meta.className = `small text-muted mb-1 ${isUser ? 'pe-1' : 'ps-1 d-flex align-items-center gap-2'}`;
    if (isUser) {
      const timeText = formatMessageTime(timestamp);
      const timeHtml = timeText ? ` <time class="pi-msg-time">${timeText}</time>` : '';
      meta.innerHTML = `<span class="fw-semibold">${t('You')}</span>${timeHtml} <span class="pi-avatar">👤</span>`;
    } else {
      meta.innerHTML = `<span class="pi-avatar-ai">🤖</span> <span class="fw-bold text-dark">${t('Pi Agent')}</span>`;
    }

    const bubbleCard = document.createElement('div');
    bubbleCard.className = `pi-bubble ${isUser ? 'pi-user-bubble' : 'pi-assistant-bubble'} text-start shadow-sm`;

    const body = document.createElement('div');
    body.className = 'pi-msg-body markdown-body';
    body._bubbleWrap = wrap;
    bubbleCard.append(body);
    wrap.append(meta, bubbleCard);

    if (attached && attached.length) {
      attachFilesToBubble(body, attached, isUser);
    }

    section.append(wrap);
    el('messages').append(section);
    updateEmptyState();
    render(body, text);
    return body;
  }

  function content(message) {
    if (typeof message.content === 'string') return message.content;
    return (message.content || []).filter(block => block.type === 'text').map(block => block.text).join('\n');
  }

  function activityCard(label, icon) {
    const wrapper = document.createElement('div');
    wrapper.className = 'pi-tool-card card border mb-2 shadow-xs';
    const details = document.createElement('details');
    details.className = 'pi-tool-details';
    details.open = false;
    const summary = document.createElement('summary');
    summary.className = 'pi-tool-summary card-header py-2 px-3 small user-select-none text-break';
    // Tool names and thinking are untrusted agent output.
    summary.textContent = `${icon} ${label}`;
    const cardBody = document.createElement('div');
    cardBody.className = 'card-body p-2 bg-light border-top';
    const body = document.createElement('pre');
    body.className = 'tool-output mb-0 small text-wrap';
    cardBody.append(body);
    details.append(summary, cardBody);
    wrapper.append(details);
    el('messages').append(wrapper);
    updateEmptyState();
    return body;
  }

  function tool(id, name, text) {
    let body = tools.get(id);
    if (!body) {
      body = activityCard(name || t('command'), '⚙️');
      tools.set(id, body);
    }
    body.textContent = text;
    followMessages();
  }

  function thinking(index, text, append = false) {
    let body = thoughts.get(index);
    if (!body) {
      body = activityCard(t('Thinking'), '🧠');
      thoughts.set(index, body);
    }
    body.textContent = (append ? body.textContent : '') + text;
    followMessages();
  }

  function assistantDetails(message) {
    for (const [index, block] of (Array.isArray(message.content) ? message.content : []).entries()) {
      if (block.type === 'thinking' && block.thinking) thinking(index, block.thinking);
      if (block.type === 'toolCall') tool(block.id, block.name, JSON.stringify(block.arguments, null, 2));
    }
  }

  function renderAttachments() {
    el('attachments').replaceChildren();
    const entries = [
      ...attachments.map(path => ({name: shortName(path.split('/').pop()), path})),
      ...chosenFiles.map((item, index) => ({name: item.files ? t('📁 {name} ({count} files)', {name: item.name, count: item.files.length}) : item.name, index}))
    ];
    entries.forEach(item => {
      const pill = document.createElement('span');
      pill.className = 'badge bg-primary-subtle text-primary border border-primary-subtle d-inline-flex align-items-center gap-1 py-1 px-2';
      const nameSpan = document.createElement('span');
      nameSpan.textContent = '📎 ' + item.name;
      nameSpan.className = 'text-truncate';
      nameSpan.style.maxWidth = '180px';
      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'btn-close btn-close-sm ms-1';
      removeBtn.style.fontSize = '0.65rem';
      removeBtn.title = t('Remove attachment');
      removeBtn.disabled = busy;
      removeBtn.onclick = () => {
        if (item.path) attachments = attachments.filter(path => path !== item.path);
        else chosenFiles.splice(item.index, 1);
        renderAttachments();
      };
      pill.append(nameSpan, removeBtn);
      el('attachments').append(pill);
    });
  }

  function renderFiles(files) {
    el('files').replaceChildren();
    const countEl = document.getElementById('pi-files-count');
    if (countEl) countEl.textContent = String(files.length);
    if (!files.length) {
      el('files').innerHTML = `<div class="text-muted text-center py-3">${t('No files uploaded or generated yet.')}</div>`;
      return;
    }
    files.forEach(file => {
      const isOutput = file.path.startsWith('outputs/');
      const card = document.createElement('div');
      card.className = 'd-flex flex-wrap justify-content-between align-items-center gap-2 border-bottom py-2';

      const left = document.createElement('div');
      left.className = 'd-flex align-items-center gap-2 min-width-0';
      const badge = document.createElement('span');
      badge.className = `badge ${isOutput ? 'bg-success-subtle text-success border border-success-subtle' : 'bg-secondary-subtle text-secondary border border-secondary-subtle'}`;
      badge.textContent = isOutput ? t('Output') : t('Upload');

      const link = fileLink(file.path);
      if (/^uploads\/[a-f0-9]{32}\//.test(file.path)) link.textContent = file.path.split('/').slice(2).join('/');
      link.className = 'fw-medium text-break text-decoration-none';
      const size = document.createElement('small');
      size.className = 'text-muted';
      size.textContent = `(${Math.ceil(file.size / 1024)} KB)`;

      left.append(badge, link, size);

      const actions = document.createElement('div');
      actions.className = 'd-flex align-items-center gap-1 flex-shrink-0';

      if (file.path.startsWith('uploads/')) {
        const attachBtn = document.createElement('button');
        attachBtn.type = 'button';
        attachBtn.className = 'btn btn-sm btn-outline-primary py-0 px-2';
        attachBtn.style.fontSize = '0.78rem';
        attachBtn.textContent = t('+ Attach');
        attachBtn.disabled = busy;
        attachBtn.onclick = () => {
          if (attachments.length + chosenFiles.length >= 20) { status('Attach up to 20 files or folders.'); return; }
          if (!attachments.includes(file.path)) attachments.push(file.path);
          renderAttachments();
        };
        actions.append(attachBtn);
      }
      card.append(left, actions);
      el('files').append(card);
    });
  }

  async function refreshFiles(targetAssistant = null) {
    if (!sid) return;
    const files = await (await api(`/sessions/${sid}/files`)).json();
    renderFiles(files);
    const newOutputs = files.filter(f => f.path.startsWith('outputs/') && !knownOutputs.has(f.path)).map(f => f.path);
    if (newOutputs.length) {
      newOutputs.forEach(p => knownOutputs.add(p));
      const target = targetAssistant || Array.from(el('messages').querySelectorAll?.('.pi-assistant-bubble .pi-msg-body') || []).pop();
      if (target) attachFilesToBubble(target, newOutputs, false);
    }
  }

  let recentOptions;
  async function loadOptions(model = '', thinking = '', reuse = false) {
    if (!reuse || recentOptions?.model !== model || Date.now() >= recentOptions.expires) {
      const data = await (await api(`/options?model=${encodeURIComponent(model)}`)).json();
      recentOptions = {model, data, expires: Date.now() + 60000};
    }
    const options = recentOptions.data;
    optionModels = options.models; optionLevels = options.levels;
    el('model').replaceChildren(new Option(t('Pi default') + (!model && options.current_model ? ` (${options.current_model})` : ''), ''));
    const groups = new Map();
    optionModels.forEach(item => {
      if (!groups.has(item.provider)) {
        const group = document.createElement('optgroup'); group.label = item.provider; groups.set(item.provider, group); el('model').append(group);
      }
      groups.get(item.provider).append(new Option(item.name || item.id, `${item.provider}/${item.id}`));
    });
    if (model && !optionModels.some(item => `${item.provider}/${item.id}` === model)) el('model').add(new Option(model, model));
    el('model').value = model;
    el('thinking').replaceChildren(new Option(t('Pi default') + (options.current_thinking ? ` (${t(options.current_thinking)})` : ''), ''));
    optionLevels.forEach(level => el('thinking').add(new Option(t(level), level)));
    el('thinking').value = optionLevels.includes(thinking) ? thinking : '';
    updateBadges();
  }

  async function openConversation(id) {
    if (busy) return;
    setBusy(true); el('status-line').hidden = true; el('loading').hidden = false;
    try {
      const detail = await (await api(`/sessions/${id}/detail`)).json();
      sid = id; started = detail.messages.length > 0; attachments = []; chosenFiles = []; el('upload').value = ''; el('input').value = '';
      autoExpandInput();
      restoringHistory = true;
      resetMessages(); renderAttachments();
      el('title').textContent = detail.session.title;
      const settings = detail.session.settings;
      if (!Array.from(el('model').options).some(option => option.value === settings.model)) el('model').add(new Option(settings.model, settings.model));
      el('model').value = settings.model;
      if (!Array.from(el('thinking').options).some(option => option.value === settings.thinking)) el('thinking').add(new Option(settings.thinking, settings.thinking));
      el('thinking').value = settings.thinking;
      el('prompt').value = settings.prompt; promptSnapshot = detail.session.prompt_text; promptPreview();
      knownOutputs = new Set(detail.files.filter(f => f.path.startsWith('outputs/')).map(f => f.path));
      for (const message of detail.messages) {
        if (message.role === 'toolResult') tool(message.toolCallId, message.toolName, content(message));
        else if (['user', 'assistant'].includes(message.role)) {
          if (content(message) || (message.role === 'assistant' && message.attachments?.length)) {
            bubble(
              message.role === 'user' ? 'You' : 'Assistant',
              content(message) || '',
              message.attachments,
              message.role === 'user' ? (message.timestamp ?? message.created_at ?? null) : null
            );
          }
          if (message.role === 'assistant') { thoughts.clear(); assistantDetails(message); }
        }
      }
      const assistantBodies = Array.from(el('messages').querySelectorAll?.('.pi-assistant-bubble .pi-msg-body') || []);
      if (assistantBodies.length) {
        const lastBody = assistantBodies[assistantBodies.length - 1];
        const attachedPaths = new Set(
          Array.from(el('messages').querySelectorAll?.('.pi-msg-attachments a') || [])
            .map(a => a.getAttribute?.('data-path') || a['data-path'])
            .filter(Boolean)
        );
        const unattachedOutputs = Array.from(knownOutputs).filter(p => !attachedPaths.has(p));
        if (unattachedOutputs.length) {
          attachFilesToBubble(lastBody, unattachedOutputs, false);
        }
      }
      renderFiles(detail.files); locationForConversation(); renderHistory();
      restoringHistory = false; followMessages();
      el('loading').hidden = true; el('status-line').hidden = false;
      status('Loading Pi settings…');
      await loadOptions(settings.model, settings.thinking, true);
      status('Conversation restored. Send a message to continue with Pi’s saved context.');
      el('input').placeholder = t('Continue this conversation…');
    } catch (error) { status(error.message); }
    finally { restoringHistory = false; el('loading').hidden = true; el('status-line').hidden = false; setBusy(false); }
  }

  function event(record) {
    if (record.type === 'message_end' && record.message?.role === 'custom') {
      const text = content(record.message);
      if (text) bubble('Assistant', text);
    }
    if (record.type === 'message_start' && record.message?.role === 'assistant') { assistant = null; thoughts.clear(); }
    if (record.type === 'message_update' && record.assistantMessageEvent?.type === 'text_delta') {
      setActivity('');
      assistant ||= bubble('Assistant', ''); render(assistant, assistant.dataset.text + record.assistantMessageEvent.delta);
    }
    if (record.type === 'message_update') {
      const update = record.assistantMessageEvent;
      if (['thinking_start', 'thinking_delta'].includes(update?.type) && !runningTools.size) setActivity(t('Thinking…'));
      if (update?.type === 'thinking_delta') thinking(update.contentIndex, update.delta, true);
      if (update?.type === 'thinking_end') {
        thinking(update.contentIndex, update.content);
        if (!runningTools.size) setActivity(t('Preparing a response…'));
      }
    }
    if (record.type === 'message_end' && record.message.role === 'assistant') {
      assistantDetails(record.message);
      const text = content(record.message);
      if (text || record.message.attachments?.length) {
        setActivity('');
        assistant ||= bubble('Assistant', '');
        if (text) render(assistant, text);
      }
      if (record.message.attachments?.length && assistant) {
        attachFilesToBubble(assistant, record.message.attachments, false);
        record.message.attachments.forEach(p => {
          if (p.startsWith('outputs/')) knownOutputs.add(p);
        });
      }
      if (record.message.errorMessage) { setActivity(''); throw new Error(record.message.errorMessage); }
      assistant = null;
    }
    if (record.type === 'tool_execution_start') {
      assistant = null; tool(record.toolCallId, record.toolName, JSON.stringify(record.args, null, 2));
      const toolName = record.toolName || t('command');
      runningTools.set(record.toolCallId, toolName);
      setActivity(t('Running {tool}…', {tool: toolName}), 'tool', toolName);
    }
    if (['tool_execution_update', 'tool_execution_end'].includes(record.type)) {
      if (record.type === 'tool_execution_end') runningTools.delete(record.toolCallId);
      const toolName = runningTools.values().next().value;
      if (toolName) setActivity(t('Running {tool}…', {tool: toolName}), 'tool', toolName);
      else setActivity(t('Preparing a response…'), 'preparing');
      const result = record.result || record.partialResult;
      tool(record.toolCallId, record.toolName, `${record.isError ? t('Failed') + '\n' : ''}${content(result || {}) || JSON.stringify(result, null, 2)}`);
    }
    if (record.type === 'status') status(record.message);
    if (record.type === 'error') { setActivity(''); runningTools.clear(); throw new Error(record.message); }
    if (record.type === 'done') { setActivity(''); runningTools.clear(); status('Ready'); }
  }

  el('search').oninput = renderHistory;
  el('prompt').onchange = () => { promptSnapshot = null; promptPreview(); };
  el('custom-prompt-form').onsubmit = async e => {
    e.preventDefault();
    if (busy) return;
    const name = el('custom-prompt-name').value.trim();
    const text = el('custom-prompt-text').value.trim();
    setBusy(true);
    try {
      const preset = await (await api('/prompts', {name, text})).json();
      presets[preset.id] = preset;
      el('prompt').add(new Option(preset.name, preset.id));
      if (!started) { el('prompt').value = preset.id; promptSnapshot = null; promptPreview(); }
      el('custom-prompt-form').reset();
      el('custom-prompt-status').textContent = t(started
        ? 'Prompt saved. Start a new conversation to use it.' : 'Prompt saved and selected.');
    } catch (error) { el('custom-prompt-status').textContent = error.message; }
    finally { setBusy(false); }
  };
  el('thinking').onchange = () => {
    updateBadges();
    status('Settings will apply to your next message.');
  };
  el('model').onchange = async () => {
    const model = el('model').value, thinking = el('thinking').value;
    setBusy(true); status('Loading supported thinking levels…');
    try {
      await loadOptions(model, thinking);
      updateBadges();
      status('Settings will apply to your next message.');
    } catch (error) { status(error.message); }
    finally { setBusy(false); }
  };
  const batchLimit = () => Number(el('app').dataset.uploadLimit || 200) * 1024 * 1024 - 16384;
  const skipPart = name => name.startsWith('.') || /^(node_modules|venv|__pycache__)$/i.test(name) || /\.(pem|key|p8|p12|pfx|pyc)$/i.test(name);
  function queueFiles(entries) {
    const incoming = [], folders = new Map();
    let skipped = 0;
    for (const {file, path} of entries) {
      if (path && path.split('/').some(skipPart)) { skipped++; continue; }
      if (file.size > batchLimit()) { status(t('File too large: {name}', {name: file.name})); return; }
      if (!path) { incoming.push(file); continue; }
      const name = path.split('/')[0];
      if (!folders.has(name)) {
        const folder = {name, files: [], offset: 0};
        folders.set(name, folder); incoming.push(folder);
      }
      folders.get(name).files.push({file, path});
    }
    if (!incoming.length) { status('No eligible files found.'); return; }
    if (attachments.length + chosenFiles.length + incoming.length > 20) { status('Attach up to 20 files or folders.'); return; }
    chosenFiles.push(...incoming); renderAttachments();
    status(skipped ? t('Skipped {count} hidden or excluded files.', {count: skipped}) : 'Ready');
  }
  for (const id of ['upload', 'folder-upload']) {
    const input = el(id);
    input.onchange = () => {
      const files = Array.from(input.files); input.value = '';
      if (!busy && files.length) queueFiles(files.map(file => ({file, path: file.webkitRelativePath})));
    };
  }
  async function collectEntry(entry, prefix, entries) {
    if (entry.isFile) {
      const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
      entries.push({file, path: prefix ? prefix + entry.name : ''});
    } else if (entry.isDirectory && !skipPart(entry.name)) {
      const reader = entry.createReader();
      while (true) {
        const children = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
        if (!children.length) break;
        for (const child of children) await collectEntry(child, prefix + entry.name + '/', entries);
      }
    }
  }
  for (const zone of [el('form'), el('files-collapse')]) {
    zone.ondragover = event => {
      if (!Array.from(event.dataTransfer.types).includes('Files')) return;
      event.preventDefault();
      if (!busy) zone.classList.add('pi-drop-active');
    };
    zone.ondragleave = event => { if (!zone.contains(event.relatedTarget)) zone.classList.remove('pi-drop-active'); };
    zone.ondrop = async event => {
      if (!Array.from(event.dataTransfer.types).includes('Files')) return;
      event.preventDefault(); zone.classList.remove('pi-drop-active');
      if (busy) return;
      const transfer = event.dataTransfer;
      const items = Array.from(transfer.items || []).filter(item => item.kind === 'file');
      const entries = [];
      setBusy(true); status('Reading dropped files…');
      try {
        // Capture handles synchronously before the browser clears the drag data.
        const roots = items.map(item => item.webkitGetAsEntry?.() || item.getAsFile());
        const folderNames = roots.filter(root => root?.isDirectory).map(root => root.name);
        if (new Set(folderNames).size !== folderNames.length) { status('Drop folders with the same name separately.'); return; }
        if (!items.length) roots.push(...transfer.files);
        for (const root of roots) {
          if (!root) throw new Error();
          if (root.isDirectory || root.isFile) await collectEntry(root, '', entries);
          else entries.push({file: root});
        }
        queueFiles(entries);
      } catch { status('Unable to read the drop. Use the file or folder picker.'); }
      finally { setBusy(false); }
    };
  }
  async function uploadChosen() {
    while (chosenFiles.length) {
      const first = chosenFiles[0], form = new FormData();
      let count = 0, size = 0;
      if (first.files) {
        if (first.folderId) form.append('folder_id', first.folderId);
        while (count < 20 && first.offset + count < first.files.length) {
          const {file, path} = first.files[first.offset + count];
          if (count && size + file.size > batchLimit()) break;
          form.append('files', file); form.append('relative_path', path);
          size += file.size; count++;
        }
        status(t('Uploading {name}: {count}/{total}', {name: first.name, count: first.offset + count, total: first.files.length}));
      } else {
        for (const file of chosenFiles) {
          if (file.files || (count && size + file.size > batchLimit())) break;
          form.append('files', file); size += file.size; count++;
        }
      }
      const uploaded = await (await api(`/sessions/${sid}/files`, form)).json();
      if (first.files) {
        first.folderId = uploaded.folder.split('/')[1]; first.offset += count;
        if (first.offset < first.files.length) continue;
        attachments.push(uploaded.folder); chosenFiles.shift();
      } else {
        attachments.push(...uploaded.files.map(file => file.path)); chosenFiles.splice(0, count);
      }
      renderAttachments();
    }
  }
  function resetConversation() {
    sid = ''; started = false; promptSnapshot = null; attachments = []; chosenFiles = [];
    resetMessages(); renderAttachments(); renderFiles([]); el('upload').value = ''; el('input').value = '';
    autoExpandInput();
    el('title').textContent = t('New conversation'); el('input').placeholder = t('Message Pi…');
    el('prompt').value = 'general'; locationForConversation(); renderHistory(); promptPreview();
    closeMobileDrawer();
  }
  el('new').onclick = async () => {
    if (busy) return;
    resetConversation(); setBusy(true);
    try { await loadOptions(); updateBadges(); status('Ready'); } catch (error) { status(error.message); }
    finally { setBusy(false); el('input').focus({preventScroll: true}); }
  };
  el('archive').onclick = async () => {
    if (!sid || !started) { status('Send a message first.'); return; }
    setBusy(true);
    try {
      const result = await (await api(`/sessions/${sid}/archive`, {})).json();
      const link = document.createElement('a');
      link.href = result.url;
      link.className = 'btn btn-sm btn-outline-success py-0 px-2 ms-1';
      link.textContent = t('View saved archive →');
      el('status-line').classList.remove('pi-status-idle');
      el('status').replaceChildren(document.createTextNode(t('Snapshot saved! ')), link);
    } catch (error) { status(error.message); }
    finally { setBusy(false); }
  };
  el('mobile-archive').onclick = () => el('archive').click();
  el('stop').onclick = async () => {
    el('stop').disabled = true;
    try { await api(`/sessions/${sid}/stop`, {}); status('Stopping…'); }
    catch (error) { status(error.message); el('stop').disabled = false; }
  };

  el('input').addEventListener('input', autoExpandInput);
  el('input').addEventListener('keydown', e => {
    if (e.key !== 'Enter' || e.shiftKey || e.altKey || e.isComposing || e.keyCode === 229) return;
    e.preventDefault();
    if (!e.repeat && !el('send').disabled) el('form').requestSubmit();
  });

  el('form').onsubmit = async e => {
    e.preventDefault();
    const text = el('input').value.trim();
    if (streaming) {
      if (!text || appending) return;
      appending = true; el('send').disabled = true;
      try {
        await api(`/sessions/${sid}/append`, {message: text});
        resumeFollowing();
        bubble('You', text, [], Date.now());
        if (el('input').value.trim() === text) { el('input').value = ''; autoExpandInput(); }
        status('Message queued for Pi.');
      } catch (error) { status(error.message); }
      finally { appending = false; el('send').disabled = busy && !streaming; }
      return;
    }
    if (busy || (!text && !attachments.length && !chosenFiles.length)) return;
    const message = text || t('Please review the attached files.');
    resumeFollowing();
    setBusy(true); status('Connecting…'); assistant = null;
    setActivity(t('Connecting to Pi…'), 'connecting');
    let reader;
    try {
      if (!sid) {
        sid = (await (await api('/sessions', selectedSettings())).json()).id;
        locationForConversation();
      }
      if (chosenFiles.length) await uploadChosen();
      const response = await api(`/sessions/${sid}/messages`, {message, settings: selectedSettings(), attachments});
      bubble('You', message, attachments, Date.now()); started = true; promptPreview();
      attachments = []; renderAttachments(); el('input').value = ''; autoExpandInput(); setBusy(true, true);
      reader = response.body.getReader();
      const decoder = new TextDecoder(); let pending = '', doneEvent = false;
      status('Working…');
      while (true) {
        const {value, done} = await reader.read(); pending += decoder.decode(value, {stream: !done});
        let boundary;
        while ((boundary = pending.indexOf('\n\n')) >= 0) {
          const frame = pending.slice(0, boundary); pending = pending.slice(boundary + 2);
          if (frame.startsWith('data: ')) {
            const record = JSON.parse(frame.slice(6)); if (record.type === 'done') doneEvent = true; event(record);
          }
        }
        if (done) break;
      }
      if (!doneEvent) throw new Error(t('Connection ended before completion. Reopen the conversation to recover saved messages.'));
    } catch (error) {
      setActivity(''); runningTools.clear();
      status(error.message); if (reader) await reader.cancel().catch(() => {});
    }
    finally {
      try {
        await refreshHistory(); await refreshFiles();
        el('title').textContent = sessions.find(item => item.id === sid)?.title || t('New conversation');
      } catch (error) { status(error.message); }
      setBusy(false); if (followOutput) el('input').focus({preventScroll: true});
    }
  };

  function setToolsVisibility(show) {
    if (show) {
      el('app').classList.remove('hide-tools');
    } else {
      el('app').classList.add('hide-tools');
    }
    const t1 = document.getElementById('pi-toggle-tools');
    const t2 = document.getElementById('pi-settings-toggle-tools');
    if (t1) t1.checked = show;
    if (t2) t2.checked = show;
    refreshActivityTip();
  }

  const toggleTools = document.getElementById('pi-toggle-tools');
  if (toggleTools) {
    toggleTools.onchange = e => setToolsVisibility(e.target.checked);
  }
  const settingsToggleTools = document.getElementById('pi-settings-toggle-tools');
  if (settingsToggleTools) {
    settingsToggleTools.onchange = e => setToolsVisibility(e.target.checked);
  }

  function setDesktopSidebarHidden(hidden) {
    if (hidden) {
      el('app').classList.add('pi-desktop-sidebar-hidden');
    } else {
      el('app').classList.remove('pi-desktop-sidebar-hidden');
    }
    try { localStorage.setItem('pi_sidebar_desktop_hidden', String(hidden)); } catch (_) {}
  }

  const sidebarToggle = document.getElementById('pi-sidebar-toggle');
  if (sidebarToggle) {
    sidebarToggle.onclick = () => {
      if (window.innerWidth < 768) {
        const drawer = document.getElementById('pi-sidebar-drawer');
        if (drawer && typeof bootstrap !== 'undefined' && bootstrap.Offcanvas) {
          const inst = bootstrap.Offcanvas.getOrCreateInstance(drawer);
          inst.toggle();
        }
      } else {
        const isHidden = el('app').classList.contains('pi-desktop-sidebar-hidden');
        setDesktopSidebarHidden(!isHidden);
      }
    };
  }

  const hideDesktopBtn = document.getElementById('pi-sidebar-hide-desktop');
  if (hideDesktopBtn) {
    hideDesktopBtn.onclick = () => setDesktopSidebarHidden(true);
  }

  const showDesktopBtn = document.getElementById('pi-sidebar-show-desktop');
  if (showDesktopBtn) {
    showDesktopBtn.onclick = () => setDesktopSidebarHidden(false);
  }

  function fitMobileViewport() {
    if (window.innerWidth < 768) {
      const viewport = window.visualViewport;
      if (viewport && viewport.scale > 1) return;
      const height = `${viewport?.height || window.innerHeight}px`;
      el('app').style.height = height;
      document.body.style.height = height;
      document.body.style.top = `${viewport?.offsetTop || 0}px`;
    } else {
      el('app').style.removeProperty('height');
      document.body.style.removeProperty('height');
      document.body.style.removeProperty('top');
    }
    followMessages();
  }
  window.addEventListener('resize', fitMobileViewport);
  window.visualViewport?.addEventListener('resize', fitMobileViewport);
  window.visualViewport?.addEventListener('scroll', fitMobileViewport);

  async function initialize() {
    fitMobileViewport();
    setToolsVisibility(false);
    try {
      setDesktopSidebarHidden(localStorage.getItem('pi_sidebar_desktop_hidden') !== 'false');
    } catch (_) {}

    autoExpandInput();
    setBusy(true);
    try { await refreshHistory(); } catch (error) { status(error.message); }
    const requested = new URL(location.href).searchParams.get('conversation');
    setBusy(false);
    if (requested) { await openConversation(requested); return; }
    setBusy(true);
    try { await loadOptions(); updateBadges(); status('Ready'); }
    catch (error) { status(t('{error} You can still use Pi’s default settings.', {error: t(error.message)})); }
    finally { setBusy(false); promptPreview(); }
  }

  initialize();
})();
