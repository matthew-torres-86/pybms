// device-edit.js
//
// The "Edit" window for a row of the Devices table.
//
// Each Edit button carries that device's values as data-* attributes (name, description, enabled, and for a
// BACnet device its address, port and network number). The window starts from them and, on Save, sends
// PATCH /api/devices/{id} with ONLY what was changed. The server checks everything again, says why in plain
// words if it refuses (a name in use, another device at that address), and changes nothing in that case.
//
// A device's number and vendor are what the device says about itself: they are shown, not editable.
//
// What to send, and what to warn about, are plain functions with no page needed. Every piece of text from
// the page or the server is shown as text, never as markup.

(function (root) {
    'use strict';

    const DEVICE_URL = (id) => `/api/devices/${encodeURIComponent(id)}`;
    const MAX_NAME = 128;
    const MAX_DESCRIPTION = 512;
    const MAX_NETWORK = 65534;

    // ---- the starting values (pure) ---------------------------------------------------------------------

    // The device as the Edit button describes it. `read(name)` gives an attribute's text, or null.
    function fieldsFrom(read) {
        const text = (name) => read(name) ?? '';
        return {
            id: text('data-id'),
            name: text('data-name'),
            description: text('data-description'),
            enabled: read('data-enabled') === 'true',
            bacnet: read('data-bacnet') === 'true',
            protocol: text('data-protocol'),
            address: text('data-address'),
            port: text('data-port'),
            network: text('data-network'),
            instance: text('data-instance'),
            vendor: text('data-vendor'),
        };
    }

    // ---- checking what was typed (pure) ---------------------------------------------------------------------

    const hasControlCharacters = (text) => /[\u0000-\u001f\u007f]/.test(text);

    function nameProblem(raw) {
        const name = String(raw ?? '').trim();
        if (name === '') return 'Give the device a name.';
        if (name.length > MAX_NAME) return `A name can be at most ${MAX_NAME} characters.`;
        if (hasControlCharacters(name)) return 'A name cannot contain control characters.';
        return null;
    }

    function descriptionProblem(raw) {
        const text = String(raw ?? '').trim();
        if (text.length > MAX_DESCRIPTION) return `A description can be at most ${MAX_DESCRIPTION} characters.`;
        if (hasControlCharacters(text)) return 'A description cannot contain control characters.';
        return null;
    }

    // Four numbers 0 to 255, no leading zeros (which could mean octal), and not an address no device can be at.
    function addressProblem(raw) {
        const text = String(raw ?? '').trim();
        const bad = 'The address must be an IPv4 address such as 10.0.0.5.';
        const parts = text.split('.');
        if (parts.length !== 4 || !parts.every((p) => /^(0|[1-9]\d{0,2})$/.test(p) && Number(p) <= 255)) return bad;
        const [a] = parts.map(Number);
        if (text === '0.0.0.0' || text === '255.255.255.255' || (a >= 224 && a <= 239)) {
            return 'That is not an address a device can be at (0.0.0.0, a multicast or the broadcast address).';
        }
        return null;
    }

    function portProblem(raw) {
        const text = String(raw ?? '').trim();
        return /^\d+$/.test(text) && Number(text) >= 1 && Number(text) <= 65535 ? null : 'The port must be a whole number from 1 to 65535.';
    }

    // The network number may be empty (no router in between).
    function networkProblem(raw) {
        const text = String(raw ?? '').trim();
        if (text === '') return null;
        return /^\d+$/.test(text) && Number(text) >= 1 && Number(text) <= MAX_NETWORK ? null : `The network number must be empty, or a whole number from 1 to ${MAX_NETWORK}.`;
    }

    // ---- what to send (pure) ---------------------------------------------------------------------------------

    // Compare the form with the device as it was. One of:
    //   {error}      something typed is not acceptable
    //   {unchanged}  nothing is different
    //   {changes}    the fields to send, in the API's words: only those that differ
    // `form`: {name, description, enabled, address, port, network}. Connection fields matter only to a BACnet device.
    function editBody(original, form) {
        const problem =
            nameProblem(form.name) ?? descriptionProblem(form.description) ??
            (original.bacnet ? (addressProblem(form.address) ?? portProblem(form.port) ?? networkProblem(form.network)) : null);
        if (problem) return { error: problem };

        const changes = {};
        if (form.name.trim() !== original.name.trim()) changes.name = form.name.trim();
        if (form.description.trim() !== original.description.trim()) changes.description = form.description.trim() === '' ? null : form.description.trim();
        if (Boolean(form.enabled) !== Boolean(original.enabled)) changes.enabled = Boolean(form.enabled);
        if (original.bacnet) {
            if (form.address.trim() !== original.address.trim()) changes.address = form.address.trim();
            if (Number(form.port) !== Number(original.port)) changes.port = Number(form.port);
            if (form.network.trim() !== original.network.trim()) changes.network_number = form.network.trim() === '' ? null : Number(form.network);
        }
        return Object.keys(changes).length === 0 ? { unchanged: true } : { changes };
    }

    // What the person should know before saving, as they change things.
    function notes(original, form) {
        const found = [];
        if (original.enabled && !form.enabled) found.push('Polling stops for this device, and it will show as disabled.');
        if (!original.enabled && form.enabled) found.push('Polling starts again from the next cycle.');
        if (original.bacnet) {
            const moved = form.address.trim() !== original.address.trim() || form.port.trim() !== original.port.trim() || form.network.trim() !== original.network.trim();
            if (moved) found.push('The server will look for this device at the new address from the next poll. If that is wrong it will show as offline.');
        }
        return found;
    }

    function errorText(status, data) {
        if (status === 401) return 'Your session has expired. Sign in again.';
        const detail = data && data.detail;
        if (typeof detail === 'string') return detail;
        if (Array.isArray(detail)) return detail.map((d) => d.msg ?? String(d)).join('; ');
        if (status === 403) return 'Your role cannot edit devices.';
        if (status === 404) return 'That device no longer exists. Reload the page.';
        return `The change could not be saved (HTTP ${status}).`;
    }

    // ---- the window --------------------------------------------------------------------------------------------------

    function h(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function open(original) {
        const dialog = h('dialog', 'edit-dialog');
        dialog.setAttribute('aria-labelledby', 'edit-title');
        const title = h('h2', 'edit-title', 'Edit device');
        title.id = 'edit-title';
        const head = h('div', 'edit-head');
        head.append(title);

        // what the device says about itself: shown, not editable
        const facts = [original.protocol || null, original.instance ? `Device number ${original.instance}` : null, original.vendor ? original.vendor : null].filter(Boolean);
        const factsLine = h('p', 'edit-facts', facts.join(' · '));

        const form = h('form', 'edit-form');
        const inputs = {};
        const field = (label, key, control, hint) => {
            const wrap = h('label', 'edit-field');
            wrap.append(h('span', undefined, label), control);
            if (hint) wrap.append(h('span', 'edit-hint', hint));
            inputs[key] = control;
            return wrap;
        };
        const text = (value, attrs = {}) => {
            const input = h('input');
            input.type = 'text';
            Object.entries(attrs).forEach(([k, v]) => input.setAttribute(k, v));
            input.value = value;
            return input;
        };

        const description = h('textarea');
        description.setAttribute('rows', '2');
        description.value = original.description;

        const enabled = h('input');
        enabled.type = 'checkbox';
        enabled.checked = original.enabled;
        const enabledRow = h('label', 'edit-check');
        enabledRow.append(enabled, h('span', undefined, 'Poll this device'));
        inputs.enabled = enabled;

        form.append(
            field('Name', 'name', text(original.name, { maxlength: String(MAX_NAME) })),
            field('Description', 'description', description),
            enabledRow,
        );

        if (original.bacnet) {
            const group = h('fieldset', 'edit-group');
            group.append(h('legend', undefined, 'Where it is on the network'));
            group.append(
                field('Address', 'address', text(original.address, { inputmode: 'decimal', autocomplete: 'off' })),
                field('Port', 'port', text(original.port, { inputmode: 'numeric' })),
                field('Network number', 'network', text(original.network, { inputmode: 'numeric' }), 'Only if the device is behind a BACnet router. Otherwise leave it empty.'),
            );
            form.append(group);
        }

        const notesBox = h('div', 'edit-notes');
        const status = h('p', 'edit-status');
        status.setAttribute('role', 'status');
        const cancel = h('button', 'button secondary', 'Cancel');
        cancel.type = 'button';
        const save = h('button', 'button', 'Save changes');
        save.type = 'submit';
        const foot = h('div', 'edit-foot');
        foot.append(cancel, save);
        form.append(notesBox, status, foot);
        dialog.append(head, factsLine, form);

        const state = { busy: false };
        const say = (message, tone) => {
            status.textContent = message ?? '';
            status.className = `edit-status ${tone ?? ''}`.trim();
        };
        const current = () => ({
            name: inputs.name.value, description: inputs.description.value, enabled: inputs.enabled.checked,
            address: inputs.address ? inputs.address.value : '', port: inputs.port ? inputs.port.value : '', network: inputs.network ? inputs.network.value : '',
        });
        const showNotes = () => notesBox.replaceChildren(...notes(original, current()).map((n) => h('p', 'edit-note', n)));
        Object.values(inputs).forEach((input) => {
            input.addEventListener('input', showNotes);
            input.addEventListener('change', showNotes);
        });

        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            if (state.busy) return;
            const result = editBody(original, current());
            if (result.error) return say(result.error, 'error');
            if (result.unchanged) return say('Nothing has changed.', 'warn');

            state.busy = true;
            save.disabled = true;
            cancel.disabled = true;
            say('Saving…');
            try {
                const res = await fetch(DEVICE_URL(original.id), {
                    method: 'PATCH', credentials: 'same-origin',
                    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
                    body: JSON.stringify(result.changes),
                });
                let data = null;
                try { data = await res.json(); } catch { /* no body */ }
                if (res.ok) {
                    // saved: the page behind shows the old values until it is reloaded, even if this window was closed meanwhile
                    const changed = data && Array.isArray(data.changed) ? data.changed : [true];
                    if (dialog.open) dialog.close();
                    if (changed.length > 0) location.reload();
                    return;
                }
                say(errorText(res.status, data), 'error');
            } catch {
                say('Could not reach the server. The change may not have been saved.', 'error');
            }
            state.busy = false;
            save.disabled = false;
            cancel.disabled = false;
        });

        cancel.addEventListener('click', () => dialog.close());
        dialog.addEventListener('close', () => dialog.remove());

        document.body.append(dialog);
        dialog.showModal();
        showNotes();
        inputs.name.focus();
        return dialog;
    }

    // The Edit buttons: anything on the page marked data-edit-device.
    function init(doc = document) {
        doc.querySelectorAll('[data-edit-device]').forEach((button) => {
            button.addEventListener('click', () => open(fieldsFrom((name) => button.getAttribute(name))));
        });
    }

    const api = {
        open, init, fieldsFrom, nameProblem, descriptionProblem, addressProblem, portProblem, networkProblem,
        editBody, notes, errorText, DEVICE_URL, MAX_NAME, MAX_DESCRIPTION,
    };
    if (typeof module === 'object' && module.exports) {
        module.exports = api;
    } else {
        root.BmsDeviceEdit = api;
        if (root.document) init(root.document); // loaded with `defer`, so the page is already read
    }
})(typeof window !== 'undefined' ? window : globalThis);