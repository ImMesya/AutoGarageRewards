const element = (id) => document.getElementById(id);

function visible(node, shown) {
    if (shown) node.removeAttribute('hidden');
    else node.setAttribute('hidden', '');
}

function modelValue(name) {
    const value = window.model && window.model[name];
    return value && typeof value === 'object' ? value.value : value;
}

function send(name, args) {
    const target = window.model && window.model[name];
    if (typeof target === 'function') return target.call(window.model, args);
    if (target && typeof target.value === 'function') return target.value.call(target, args);
    throw new Error('Missing settings command ' + name);
}

function addText(parent, tag, text, className) {
    const node = document.createElement(tag);
    node.className = className;
    node.textContent = text;
    parent.appendChild(node);
    return node;
}

function createScrollbar(settings, history) {
    const content = element('panel-content');
    const bar = element('scrollbar');
    const thumb = element('scrollbar-thumb');
    let active = settings;
    let maxScroll = 0;
    let thumbTravel = 0;
    let pendingLayout = false;
    let drag = null;

    const updateThumb = (position) => {
        const progress = maxScroll ? Math.min(1, Math.max(0, position / maxScroll)) : 0;
        thumb.style.top = `${Math.round(progress * thumbTravel)}px`;
        bar.setAttribute('aria-valuenow', String(Math.round(progress * 100)));
    };

    const scrollTo = (position) => {
        const clamped = Math.round(Math.min(maxScroll, Math.max(0, position)));
        active.scrollTop = clamped;
        updateThumb(clamped);
    };

    const stopDrag = () => {
        if (!drag) return;
        drag = null;
        bar.classList.remove('dragging');
    };

    const refresh = () => {
        if (pendingLayout) return;
        pendingLayout = true;
        // Gameface reports dimensions from the previous layout frame.
        requestAnimationFrame(() => requestAnimationFrame(() => {
            pendingLayout = false;
            const viewport = active.clientHeight;
            const trackHeight = bar.clientHeight;
            maxScroll = Math.max(0, active.scrollHeight - viewport);
            const needed = viewport > 0 && maxScroll > 0 && trackHeight > 24;
            bar.setAttribute('aria-hidden', String(!needed));
            bar.setAttribute('tabindex', needed ? '0' : '-1');
            if (!needed) return;
            const proportionalHeight = Math.round(trackHeight * viewport / active.scrollHeight);
            const thumbHeight = Math.min(trackHeight - 1, Math.max(24, proportionalHeight));
            thumbTravel = trackHeight - thumbHeight;
            thumb.style.height = `${thumbHeight}px`;
            updateThumb(active.scrollTop);
        }));
    };

    content.addEventListener('wheel', (event) => {
        if (!maxScroll || !event.deltaY) return;
        event.preventDefault();
        // WoT's Gameface input sends a positive delta when the wheel moves up.
        scrollTo(active.scrollTop - Math.sign(event.deltaY) * 96);
    }, { passive: false });

    content.addEventListener('keydown', (event) => {
        if (!maxScroll) return;
        const position = active.scrollTop;
        switch (event.key) {
            case 'ArrowUp': scrollTo(position - 32); break;
            case 'ArrowDown': scrollTo(position + 32); break;
            case 'PageUp': scrollTo(position - active.clientHeight); break;
            case 'PageDown': scrollTo(position + active.clientHeight); break;
            case 'Home': scrollTo(0); break;
            case 'End': scrollTo(maxScroll); break;
            default: return;
        }
        event.preventDefault();
    });

    bar.addEventListener('mousedown', (event) => {
        if (event.button !== 0 || !maxScroll) return;
        event.preventDefault();
        bar.focus();
        if (event.target === thumb) {
            drag = { y: event.clientY, position: active.scrollTop };
            bar.classList.add('dragging');
        } else {
            const direction = Math.sign(event.clientY - thumb.getBoundingClientRect().top);
            scrollTo(active.scrollTop + direction * active.clientHeight);
        }
    });

    window.addEventListener('mousemove', (event) => {
        if (drag) scrollTo(drag.position + (event.clientY - drag.y) * maxScroll / thumbTravel);
    });
    window.addEventListener('mouseup', stopDrag);
    window.addEventListener('blur', stopDrag);
    window.addEventListener('resize', refresh);

    for (const section of [settings, history]) {
        section.addEventListener('scroll', () => {
            if (active === section) updateThumb(section.scrollTop);
        });
    }

    return {
        refresh,
        select(section) {
            stopDrag();
            if (active !== section) {
                maxScroll = 0;
                bar.setAttribute('aria-hidden', 'true');
                bar.setAttribute('tabindex', '-1');
            }
            active = section;
            bar.setAttribute('aria-controls', section.id);
            bar.setAttribute('aria-labelledby', section.getAttribute('aria-labelledby'));
            refresh();
        },
    };
}

function showPanel(data) {
    const labels = data.labels;
    const draft = {};
    const settings = element('settings');
    const history = element('history');
    const settingsTab = element('settings-tab');
    const historyTab = element('history-tab');
    const error = element('error');
    const cancel = element('cancel');
    const save = element('save');
    document.documentElement.lang = data.language.replace('_', '-');
    element('title').textContent = labels.mod_title;
    settingsTab.textContent = labels.settings;
    historyTab.textContent = labels.reward_history;
    cancel.textContent = labels.cancel;
    save.textContent = labels.save;

    for (const section of data.sections) {
        if (!section.options.length) continue;
        addText(settings, 'h2', section.label, 'group-title');
        for (const option of section.options) {
            draft[option.key] = option.enabled;
            const row = addText(settings, 'button', option.label, 'reward-row');
            row.type = 'button';
            row.setAttribute('role', 'switch');
            row.setAttribute('aria-checked', String(option.enabled));
            const track = addText(row, 'span', '', 'switch');
            track.setAttribute('aria-hidden', 'true');
            addText(track, 'span', '', 'switch-thumb');
            row.addEventListener('click', () => {
                draft[option.key] = !draft[option.key];
                row.setAttribute('aria-checked', String(draft[option.key]));
            });
        }
    }

    for (const line of (data.history.length ? data.history : [labels.empty_history])) {
        if (line === labels.totals || line === labels.recent) {
            addText(history, 'h2', line, 'history-heading');
        } else {
            addText(history, 'p', line, 'history-entry');
        }
    }

    const scrollbar = createScrollbar(settings, history);
    const selectTab = (inHistory) => {
        visible(settings, !inHistory);
        visible(history, inHistory);
        settingsTab.setAttribute('aria-selected', String(!inHistory));
        historyTab.setAttribute('aria-selected', String(inHistory));
        scrollbar.select(inHistory ? history : settings);
    };

    const close = () => send('onClose', {});
    settingsTab.addEventListener('click', () => selectTab(false));
    historyTab.addEventListener('click', () => selectTab(true));
    cancel.addEventListener('click', close);
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && !event.repeat) {
            event.preventDefault();
            close();
        }
    });
    save.addEventListener('click', () => {
        visible(error, false);
        scrollbar.refresh();
        try {
            send('onSave', { values: JSON.stringify(draft) });
        } catch (failure) {
            console.warn('[AutoGarageRewards] ' + failure);
            error.textContent = labels.save_error;
            visible(error, true);
        }
    });

    const subscription = viewEnv.addDataChangedCallback('model', 0, true);
    engine.on('viewEnv.onDataChanged', (_data, _indexes, callbacks) => {
        if (!callbacks || callbacks.indexOf(subscription) === -1) return;
        const message = modelValue('error');
        if (message) {
            error.textContent = message;
            visible(error, true);
            scrollbar.refresh();
        }
    });

    selectTab(false);
    visible(element('panel'), true);
    send('onPanelReady', {});
}

engine.whenReady.then(() => {
    const waitForModel = (attempt) => {
        const payload = modelValue('payload');
        if (payload) {
            try {
                showPanel(JSON.parse(payload));
            } catch (error) {
                console.warn('[AutoGarageRewards] Could not render settings: ' + error);
            }
        } else if (attempt < 40) {
            setTimeout(() => waitForModel(attempt + 1), 50);
        } else {
            console.warn('[AutoGarageRewards] Settings model did not load');
        }
    };
    waitForModel(0);
});
