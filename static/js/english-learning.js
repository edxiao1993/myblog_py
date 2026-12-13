const zoneInput = document.querySelector("[data-browser-zone]");
if (zoneInput && !zoneInput.value) {
    zoneInput.value = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}

const hub = document.querySelector("[data-english-hub]");
if (hub) {
    const tabs = Array.from(hub.querySelectorAll("[data-english-tab]"));
    const panels = Array.from(hub.querySelectorAll("[data-english-panel]"));

    const languageNext = document.querySelector('#language-choice')?.closest('form')?.querySelector('input[name="next"]');

    const activateTab = (name, { syncUrl = false, focusTab = false } = {}) => {
        const targetTab = tabs.find((tab) => tab.dataset.englishTab === name);
        if (!targetTab) {
            return;
        }
        hub.dataset.activeTab = name;
        for (const tab of tabs) {
            const active = tab.dataset.englishTab === name;
            tab.classList.toggle("is-active", active);
            tab.setAttribute("aria-selected", active ? "true" : "false");
        }
        for (const panel of panels) {
            panel.hidden = panel.dataset.englishPanel !== name;
        }
        const href = targetTab.getAttribute("href");
        if (href) {
            if (languageNext) {
                languageNext.value = href;
            }
            if (syncUrl && window.history && typeof window.history.replaceState === "function") {
                window.history.replaceState(null, "", href);
            }
        }
        if (focusTab) {
            targetTab.focus();
        }
    };

    for (const tab of tabs) {
        tab.addEventListener("click", (event) => {
            if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) {
                return;
            }
            event.preventDefault();
            activateTab(tab.dataset.englishTab, { syncUrl: true });
        });

        tab.addEventListener("keydown", (event) => {
            const index = tabs.indexOf(tab);
            let nextIndex = -1;
            if (event.key === "ArrowRight") {
                nextIndex = (index + 1) % tabs.length;
            } else if (event.key === "ArrowLeft") {
                nextIndex = (index - 1 + tabs.length) % tabs.length;
            } else if (event.key === "Home") {
                nextIndex = 0;
            } else if (event.key === "End") {
                nextIndex = tabs.length - 1;
            }
            if (nextIndex !== -1) {
                event.preventDefault();
                activateTab(tabs[nextIndex].dataset.englishTab, { syncUrl: true, focusTab: true });
            }
        });
    }

    for (const trigger of hub.querySelectorAll("[data-switch-tab]")) {
        trigger.addEventListener("click", (event) => {
            if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) {
                return;
            }
            event.preventDefault();
            activateTab(trigger.dataset.switchTab, { syncUrl: true });
        });
    }

    const hash = window.location.hash;
    if (hash === "#ielts-vocabulary") {
        activateTab("vocabulary");
    } else if (hash && hash.startsWith("#ielts-")) {
        activateTab("ielts");
    }

    const filterButtons = Array.from(hub.querySelectorAll("[data-ielts-filter]"));
    const partSections = Array.from(hub.querySelectorAll("[data-ielts-part]"));
    for (const button of filterButtons) {
        button.addEventListener("click", () => {
            const selected = button.dataset.ieltsFilter;
            for (const btn of filterButtons) {
                const active = btn.dataset.ieltsFilter === selected;
                btn.classList.toggle("is-active", active);
                btn.setAttribute("aria-pressed", active ? "true" : "false");
            }
            for (const section of partSections) {
                section.hidden = selected !== "all" && section.dataset.ieltsPart !== selected;
            }
        });
    }

    for (const textarea of hub.querySelectorAll("[data-count-target]")) {
        const counter = hub.querySelector(`[data-char-counter="${textarea.dataset.countTarget}"]`);
        if (!counter) {
            continue;
        }
        const max = textarea.getAttribute("maxlength") || "";
        const update = () => {
            counter.textContent = `${textarea.value.length} / ${max}`;
        };
        textarea.addEventListener("input", update);
        update();
    }
}
