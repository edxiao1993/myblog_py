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

    const t = (key, params) => {
        if (window.AppI18n && typeof window.AppI18n.t === "function") {
            return window.AppI18n.t(key, params);
        }
        return key.replace(/\{(\w+)\}/g, (_, name) => (params && name in params ? String(params[name]) : `{${name}}`));
    };

    for (const textarea of hub.querySelectorAll("[data-count-target]")) {
        const counter = hub.querySelector(`[data-char-counter="${textarea.dataset.countTarget}"]`);
        if (!counter) {
            continue;
        }
        const max = textarea.getAttribute("maxlength") || "";
        const softLimit = Number(textarea.dataset.softLimit || 0);
        const update = () => {
            const len = textarea.value.length;
            counter.textContent = `${len} / ${max}`;
            if (softLimit > 0) {
                counter.hidden = len < softLimit;
            }
        };
        textarea.addEventListener("input", update);
        update();
    }

    const wizard = hub.querySelector("[data-placement-wizard]");
    if (wizard) {
        const steps = Array.from(wizard.querySelectorAll("[data-wizard-step]"));
        const header = wizard.querySelector("[data-wizard-header]");
        const label = wizard.querySelector("[data-wizard-label]");
        const bar = wizard.querySelector("[data-wizard-bar]");
        const errorBox = wizard.querySelector("[data-wizard-error]");
        const prevBtn = wizard.querySelector("[data-wizard-prev]");
        const nextBtn = wizard.querySelector("[data-wizard-next]");
        const submitBtn = wizard.querySelector("[data-wizard-submit]");
        const form = wizard.querySelector("[data-wizard-form]");

        if (steps.length > 1 && prevBtn && nextBtn && submitBtn && form) {
            let current = 0;

            const clearError = () => {
                if (errorBox) {
                    errorBox.textContent = "";
                    errorBox.hidden = true;
                }
            };

            const showError = (message) => {
                if (errorBox) {
                    errorBox.textContent = message;
                    errorBox.hidden = false;
                }
            };

            const validateStep = (index) => {
                const step = steps[index];
                const type = step.dataset.stepType;
                if (type === "choice") {
                    const checked = step.querySelector('input[type="radio"]:checked');
                    if (!checked) {
                        showError(t("Please choose an option to continue."));
                        return false;
                    }
                } else if (type === "writing") {
                    const textarea = step.querySelector("textarea");
                    if (!textarea || !textarea.value.trim()) {
                        showError(t("Please write a short reply before continuing."));
                        if (textarea) {
                            textarea.focus();
                        }
                        return false;
                    }
                } else if (type === "schedule") {
                    const zone = step.querySelector('input[name="zone"]');
                    if (!zone || !zone.value.trim()) {
                        showError(t("Please enter a time zone."));
                        if (zone) {
                            zone.focus();
                        }
                        return false;
                    }
                }
                clearError();
                return true;
            };

            const renderStep = (index) => {
                current = index;
                for (let i = 0; i < steps.length; i += 1) {
                    steps[i].hidden = i !== current;
                }
                const isFirst = current === 0;
                const isLast = current === steps.length - 1;
                prevBtn.hidden = isFirst;
                nextBtn.hidden = isLast;
                submitBtn.hidden = !isLast;
                if (header) {
                    header.hidden = false;
                }
                if (label) {
                    label.textContent = t("Step {current} of {total}", {
                        current: current + 1,
                        total: steps.length,
                    });
                }
                if (bar) {
                    bar.style.width = `${Math.round(((current + 1) / steps.length) * 100)}%`;
                }
                clearError();
            };

            prevBtn.addEventListener("click", () => {
                if (current > 0) {
                    renderStep(current - 1);
                }
            });

            nextBtn.addEventListener("click", () => {
                if (validateStep(current) && current < steps.length - 1) {
                    renderStep(current + 1);
                }
            });

            form.addEventListener("change", clearError);
            form.addEventListener("input", clearError);

            form.addEventListener("keydown", (event) => {
                const tag = event.target && event.target.tagName;
                if (event.key === "Enter" && tag && tag !== "TEXTAREA" && tag !== "BUTTON" && tag !== "A" && current < steps.length - 1) {
                    event.preventDefault();
                    if (validateStep(current)) {
                        renderStep(current + 1);
                    }
                }
            });

            form.addEventListener("submit", (event) => {
                for (let i = 0; i < steps.length; i += 1) {
                    if (!validateStep(i)) {
                        event.preventDefault();
                        renderStep(i);
                        validateStep(i);
                        return;
                    }
                }
            });

            renderStep(0);
        }
    }
}
