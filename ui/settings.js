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

    const selectTab = (inHistory) => {
        visible(settings, !inHistory);
        visible(history, inHistory);
        settingsTab.setAttribute('aria-selected', String(!inHistory));
        historyTab.setAttribute('aria-selected', String(inHistory));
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
