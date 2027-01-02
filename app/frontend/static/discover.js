// discover.js
//
// The "Discover devices" window on the Devices page. It uses the API that is already there:
//
//   GET  /api/bacnet/discover   search the network (admin only); returns the devices that answered
//   GET  /api/devices           the devices already in the database
//   POST /api/device            save one device
//
// Steps:
//   1. Options: which networks to search (known ones, or every network), an optional range of
//      device numbers, and optionally only certain BACnet network numbers.
//   2. The search runs on the server (it can take many seconds) and can be stopped.
//   3. What answered is listed next to what is already in the database. Devices already there are
//      marked and cannot be picked. Each new one has a name you can change, and a tick to add it.
//      A name is suggested from what the device calls itself, made unique if it clashes.
//   4. "Add" saves the ticked devices, one request each, so each gets its own answer. The window says
//      which were added and why any were not (a name in use, say) and lets you fix those and try
//      again without searching again.
//
// The device database is read again just before adding, so a device or name that appeared since the
// search is noticed. Every piece of text from the server is shown as text, never as markup.
//
// The decisions (what to ask, what counts as new, names, what may be sent) are plain functions with
// no page needed.

(function (root) {
    'use strict';

    const DISCOVER_URL = '/api/bacnet/discover';
    const DEVICES_URL = '/api/devices';
    const DEVICE_URL = '/api/device';
    const MAX_INSTANCE = 4194302;
    const MAX_NETWORK = 65534;
    const MAX_NETWORKS = 50;
    const MAX_NAME = 128;
    const MAX_FOUND = 500; // a search shows at most this many
    const MAX_ADD = 200; // and adds at most this many at once

    // ---- what to ask (pure) ------------------------------------------------------------------------

    // {value: number | null} (null when left empty) or {error}
    function wholeNumber(text, label, min, max) {
        const t = String(text ?? '').trim();
        if (t === '') return { value: null };
        if (!/^\d+$/.test(t)) return { error: `${label} must be a whole number.` };
        const n = Number(t);
        if (n < min || n > max) return { error: `${label} must be from ${min} to ${max}.` };
        return { value: n };
    }

    // "1001, 1002" -> {value: [1001, 1002]}; empty -> {value: null}; or {error}
    function parseNetworks(text) {
        const t = String(text ?? '').trim();
        if (t === '') return { value: null };
        const numbers = [];
        for (const part of t.split(/[\s,]+/).filter(Boolean)) {
            if (!/^\d+$/.test(part) || Number(part) > MAX_NETWORK) {
                return { error: `Network numbers are whole numbers from 0 to ${MAX_NETWORK}, separated by commas.` };
            }
            if (!numbers.includes(Number(part))) numbers.push(Number(part));
        }
        if (numbers.length > MAX_NETWORKS) return { error: `Search at most ${MAX_NETWORKS} networks at once.` };
        return { value: numbers };
    }

    // {query} (the part after "?") or {error}. raw: {scope, low, high, networks}, straight from the form.
    // Only what was filled in is sent, so the server's own defaults apply to the rest.
    function searchQuery(raw) {
        const low = wholeNumber(raw.low, 'The lowest device number', 0, MAX_INSTANCE);
        if (low.error) return low;
        const high = wholeNumber(raw.high, 'The highest device number', 0, MAX_INSTANCE);
        if (high.error) return high;
        if (low.value !== null && high.value !== null && low.value > high.value) {
            return { error: 'The lowest device number must not be above the highest.' };
        }
        const networks = parseNetworks(raw.networks);
        if (networks.error) return networks;

        const query = new URLSearchParams();
        if (raw.scope === 'global') query.set('global_broadcast', 'true');
        if (low.value !== null) query.set('range_start', String(low.value));
        if (high.value !== null) query.set('range_end', String(high.value));
        if (networks.value !== null) query.set('networks', networks.value.join(','));
        return { query: query.toString() };
    }

    // ---- telling new from known, and naming (pure) ---------------------------------------------------

    // Where a device is and which one it is: "10.0.0.5:47808#1234".
    const deviceKey = (d) => `${d.address}:${Number(d.port ?? 47808)}#${Number(d.instance)}`;

    // A device the server sent that can be shown and saved.
    const usable = (d) =>
        Boolean(d) && typeof d === 'object' && typeof d.address === 'string' && d.address !== '' &&
        Number.isInteger(d.instance) && d.instance >= 0 && d.instance <= MAX_INSTANCE;

    function nameProblem(raw) {
        const name = String(raw ?? '').trim();
        if (name === '') return 'Give the device a name.';
        if (name.length > MAX_NAME) return `Use ${MAX_NAME} characters or fewer.`;
        if (/[\u0000-\u001f\u007f]/.test(name)) return 'A name cannot contain control characters.';
        return null;
    }

    // A name for a new device that is not in `taken` (a Set of lower-case names): its own if that is free,
    // otherwise with its number added ("VAV-1 (1042)"), and a count if even that is taken.
    function uniqueName(base, instance, taken) {
        const tidy = String(base ?? '').split(/\s+/).filter(Boolean).join(' ').slice(0, MAX_NAME - 24) || `BACnet ${instance}`;
        for (const candidate of [tidy, `${tidy} (${instance})`]) {
            if (!taken.has(candidate.toLowerCase())) return candidate;
        }
        let count = 2;
        while (taken.has(`${tidy} (${instance}-${count})`.toLowerCase())) count++;
        return `${tidy} (${instance}-${count})`;
    }

    // The rows to show for a search. `found` is what /api/bacnet/discover returned, `existing` what
    // /api/devices holds. Each row is new or already added; a device that answered twice is shown once.
    function classify(found, existing) {
        const known = new Map(existing.map((d) => [deviceKey(d), d.name]));
        const taken = new Set(existing.map((d) => String(d.name).toLowerCase()));
        const order = [...found].filter(usable).sort((a, b) =>
            a.instance - b.instance || (a.address < b.address ? -1 : a.address > b.address ? 1 : 0) || (a.port ?? 47808) - (b.port ?? 47808));
        const seen = new Set();
        const rows = [];
        for (const device of order) {
            const key = deviceKey(device);
            if (seen.has(key)) continue;
            seen.add(key);
            const already = known.get(key);
            let name;
            if (already !== undefined) {
                name = already;
            } else {
                name = uniqueName(device.name, device.instance, taken);
                taken.add(name.toLowerCase()); // the next new device cannot suggest the same
            }
            rows.push({
                key, device, instance: device.instance, address: device.address, port: device.port ?? 47808,
                network: device.network_number ?? null, vendor: device.vendor_name ?? null,
                status: already !== undefined ? 'added' : 'new', existing_name: already ?? null,
                name, checked: already === undefined, reason: null,
            });
        }
        return rows;
    }

    // ---- what may be added (pure) ---------------------------------------------------------------------

    const picked = (rows) => rows.filter((r) => r.checked && r.status === 'new');

    // {picks: [{key, name, device}]} or {error}. Catches what can be caught before anything is sent.
    function addBody(rows) {
        const chosen = picked(rows);
        if (chosen.length === 0) return { error: 'Tick at least one device to add.' };
        if (chosen.length > MAX_ADD) return { error: `Add at most ${MAX_ADD} devices at once.` };
        const seen = new Set();
        for (const row of chosen) {
            const problem = nameProblem(row.name);
            if (problem) return { error: `Device ${row.instance}: ${problem}` };
            const lower = row.name.trim().toLowerCase();
            if (seen.has(lower)) return { error: `“${row.name.trim()}” is the name of two devices. Each needs its own.` };
            seen.add(lower);
        }
        return { picks: chosen.map((r) => ({ key: r.key, name: r.name.trim(), device: r.device })) };
    }

    // Which picks can go in, judged against the database as it is NOW (`existing`, a fresh /api/devices).
    // {ok: [{key, name, device}], failed: [{key, name, reason}]}
    function planAdditions(picks, existing) {
        const known = new Map(existing.map((d) => [deviceKey(d), d.name]));
        const taken = new Set(existing.map((d) => String(d.name).toLowerCase()));
        const ok = [];
        const failed = [];
        const keys = new Set();
        for (const pick of picks) {
            const refuse = (reason) => failed.push({ key: pick.key, name: pick.name, reason });
            if (keys.has(pick.key)) { refuse('This device is in the list twice.'); continue; }
            keys.add(pick.key);
            if (known.has(pick.key)) { refuse(`Already added as “${known.get(pick.key)}”.`); continue; }
            const problem = nameProblem(pick.name);
            if (problem) { refuse(problem); continue; }
            if (taken.has(pick.name.toLowerCase())) { refuse(`A device named “${pick.name}” already exists.`); continue; }
            taken.add(pick.name.toLowerCase()); // a second pick with this name in the same list is refused too
            ok.push(pick);
        }
        return { ok, failed };
    }

    // Why saving one device failed, in words the person can act on.
    function failureReason(status, data, name) {
        const detail = data && data.detail;
        if (status === 401) return 'Your session has expired. Sign in again.';
        if (status === 403) return 'Your role cannot add devices.';
        if (typeof detail === 'string') return detail;
        if (Array.isArray(detail)) return detail.map((d) => d.msg ?? String(d)).join('; ');
        if (status === 409) return `A device named “${name}”, or one at that address, already exists.`;
        return `The server could not save it (HTTP ${status}). It may already exist.`;
    }

    // ---- what to show (pure) ----------------------------------------------------------------------------

    const plural = (n, one, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;

    function summaryText(rows) {
        if (rows.length === 0) return 'No devices answered.';
        const added = rows.filter((r) => r.status === 'added').length;
        const fresh = rows.length - added;
        if (added === 0) return `Found ${plural(rows.length, 'device')}.`;
        return `Found ${plural(rows.length, 'device')}: ${fresh.toLocaleString()} new and ${added.toLocaleString()} already added.`;
    }

    function errorText(status, data) {
        if (status === 401) return 'Your session has expired. Sign in again.';
        const detail = data && data.detail;
        if (typeof detail === 'string') return detail;
        if (Array.isArray(detail)) return detail.map((d) => d.msg ?? String(d)).join('; ');
        if (status === 403) return 'Your role cannot search for devices.';
        return `The request failed (HTTP ${status}).`;
    }

    const addressText = (d) => `${d.address}:${d.port}${d.network ? ` (network ${d.network})` : ''}`;

    // The rows after an add: what was added is now "already added"; what was refused keeps its tick and
    // gets its reason, so it can be fixed and tried again.
    function applyAddResult(rows, result) {
        const added = new Map((result.added ?? []).map((a) => [a.key, a.name]));
        const failed = new Map((result.failed ?? []).map((f) => [f.key, f.reason]));
        return rows.map((row) => {
            if (added.has(row.key)) return { ...row, status: 'added', existing_name: added.get(row.key), checked: false, reason: null };
            if (failed.has(row.key)) return { ...row, reason: failed.get(row.key) };
            return { ...row, reason: null };
        });
    }

    // ---- the window --------------------------------------------------------------------------------------------

    function h(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function button(text, className = 'button secondary') {
        const b = h('button', className, text);
        b.type = 'button';
        return b;
    }

    async function getJson(url, signal) {
        const res = await fetch(url, { credentials: 'same-origin', headers: { Accept: 'application/json' }, signal });
        let data = null;
        try { data = await res.json(); } catch { /* no body */ }
        return { ok: res.ok, status: res.status, data };
    }

    async function postJson(url, body) {
        const res = await fetch(url, {
            method: 'POST', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
            body: JSON.stringify(body),
        });
        let data = null;
        try { data = await res.json(); } catch { /* no body */ }
        return { ok: res.ok, status: res.status, data };
    }

    function open() {
        const dialog = h('dialog', 'discover-dialog');
        dialog.setAttribute('aria-labelledby', 'discover-title');
        const title = h('h2', 'discover-title', 'Discover devices');
        title.id = 'discover-title';
        const closeButton = button('Close');
        const head = h('div', 'discover-head');
        head.append(title, closeButton);
        const body = h('div', 'discover-body');
        const status = h('p', 'discover-status');
        status.setAttribute('role', 'status');
        const foot = h('div', 'discover-foot');
        dialog.append(head, body, status, foot);

        const state = {
            scope: 'known', low: '', high: '', networks: '',
            rows: [], note: null,
            controller: null, ticker: null, serial: 0, busy: false, addedAny: false,
        };

        const say = (text, tone) => {
            status.textContent = text ?? '';
            status.className = `discover-status ${tone ?? ''}`.trim();
        };
        const show = (...nodes) => body.replaceChildren(...nodes);
        const footer = (...buttons) => foot.replaceChildren(...buttons);
        const holdButtons = (held) => foot.querySelectorAll('button').forEach((b) => { b.disabled = held; });

        function stopTicker() {
            if (state.ticker !== null) clearInterval(state.ticker);
            state.ticker = null;
        }

        // ---- 1. the options ----
        function showForm(message, tone = 'error') {
            stopTicker();
            state.busy = false;
            const form = h('form', 'discover-form');

            const scope = h('fieldset', 'discover-fieldset');
            scope.append(h('legend', undefined, 'Where to look'));
            const choices = [
                ['known', 'Networks this server knows about', 'Recommended. Quick, and kind to the network.'],
                ['global', 'Every network (global broadcast)', 'Finds devices on networks that are not set up here, but sends a message to all of them. Use it if the first finds nothing.'],
            ];
            const radios = [];
            for (const [value, label, hint] of choices) {
                const row = h('label', 'discover-choice');
                const radio = h('input');
                radio.type = 'radio';
                radio.name = 'scope';
                radio.value = value;
                radio.checked = state.scope === value;
                radio.addEventListener('change', () => { state.scope = value; });
                radios.push(radio);
                row.append(radio, h('span', undefined, label), h('span', 'discover-hint', hint));
                scope.append(row);
            }

            const field = (label, key, attrs) => {
                const wrap = h('label', 'discover-field');
                const input = h('input');
                input.type = 'text';
                Object.entries(attrs).forEach(([k, v]) => input.setAttribute(k, v));
                input.value = state[key];
                input.addEventListener('input', () => { state[key] = input.value; });
                wrap.append(h('span', undefined, label), input);
                return wrap;
            };
            const range = h('div', 'discover-row');
            range.append(
                field('Lowest device number', 'low', { placeholder: '0', inputmode: 'numeric' }),
                field('Highest device number', 'high', { placeholder: String(MAX_INSTANCE), inputmode: 'numeric' }),
                field('Only these network numbers', 'networks', { placeholder: 'e.g. 1001, 1002' }),
            );

            const search = button('Search', 'button');
            search.type = 'submit'; // Enter in any box searches too
            const cancel = button('Cancel');
            cancel.addEventListener('click', () => dialog.close());
            const actions = h('div', 'discover-foot');
            actions.append(cancel, search);
            form.append(
                scope,
                h('p', 'discover-hint', 'Leave the numbers empty to look for every device on every known network. A narrower search is faster.'),
                range, actions,
            );
            form.addEventListener('submit', (event) => {
                event.preventDefault();
                runSearch();
            });

            show(h('p', 'discover-lede', 'Search the network for BACnet devices, then choose which to add.'), form);
            footer();
            say(message ?? '', message ? tone : '');
            radios.find((r) => r.checked)?.focus();
        }

        // ---- 2. searching ----
        async function runSearch() {
            const { query, error } = searchQuery({ scope: state.scope, low: state.low, high: state.high, networks: state.networks });
            if (error) return say(error, 'error');

            const mine = ++state.serial;
            state.busy = true;
            state.controller = typeof AbortController === 'function' ? new AbortController() : { abort() {}, signal: undefined };
            let seconds = 0;
            const progress = h('p', undefined, '');
            const tick = () => { progress.textContent = `Searching… ${seconds} s`; };
            tick();
            const busy = h('div', 'discover-busy');
            busy.setAttribute('aria-busy', 'true');
            busy.append(h('strong', undefined, 'Searching the network'), progress, h('span', undefined, 'This can take a little while.'));
            show(busy);
            say('');
            stopTicker();
            state.ticker = setInterval(() => { seconds += 1; tick(); }, 1000);

            const stop = button('Stop searching');
            stop.addEventListener('click', () => {
                state.serial++; // the answer, if it comes, is not wanted
                state.controller.abort();
                showForm('Search stopped. The server may take a moment to finish.', 'warn');
            });
            footer(stop);

            try {
                const signal = state.controller.signal;
                // the devices already saved are read at the same time, to tell new from known
                const [found, saved] = await Promise.all([
                    getJson(`${DISCOVER_URL}${query ? `?${query}` : ''}`, signal),
                    getJson(DEVICES_URL, signal),
                ]);
                if (mine !== state.serial) return;
                if (!found.ok) return showForm(errorText(found.status, found.data));
                if (!saved.ok) {
                    // without it nothing can be called new, and adding could make duplicates
                    return showForm(`The devices already saved could not be read. ${errorText(saved.status, saved.data)}`);
                }
                const devices = Array.isArray(found.data) ? found.data : [];
                const rows = classify(devices, Array.isArray(saved.data) ? saved.data : []);
                state.rows = rows.slice(0, MAX_FOUND);
                state.note = rows.length > MAX_FOUND
                    ? `More than ${MAX_FOUND} devices answered; only the lowest numbers are shown. Search a narrower range for the rest.`
                    : null;
                showResults();
            } catch (error) {
                if (mine !== state.serial || (error && error.name === 'AbortError')) return;
                showForm('Could not reach the server.');
            }
        }

        // ---- 3. what was found ----
        function showResults(message, tone) {
            stopTicker();
            state.busy = false;
            const rows = state.rows;
            const searchAgain = button('Search again');
            searchAgain.addEventListener('click', () => showForm());

            if (rows.length === 0) {
                const none = h('div', 'discover-busy');
                none.append(
                    h('strong', undefined, 'No devices answered.'),
                    h('span', undefined, 'Check that BACnet is connected and the devices are powered and reachable. Try a wider search, or every network.'),
                );
                show(none);
                footer(searchAgain);
                return say(message ?? '');
            }

            const summary = h('p', 'discover-summary', summaryText(rows));
            const table = h('table', 'discover-table');
            const headRow = h('tr');
            const selectAll = h('input');
            selectAll.type = 'checkbox';
            selectAll.setAttribute('aria-label', 'Select every new device');
            const selectCell = h('th');
            selectCell.append(selectAll);
            headRow.append(selectCell);
            ['Name', 'Device no.', 'Address', 'Vendor', 'Status'].forEach((t) => headRow.append(h('th', undefined, t)));
            const thead = h('thead');
            thead.append(headRow);
            const tbody = h('tbody');
            table.append(thead, tbody);

            const addButton = button('Add', 'button');
            const refresh = () => {
                const n = picked(rows).length;
                addButton.textContent = n === 0 ? 'Add devices' : `Add ${plural(n, 'device')}`;
                addButton.disabled = n === 0 || state.busy;
                const fresh = rows.filter((r) => r.status === 'new');
                selectAll.checked = fresh.length > 0 && fresh.every((r) => r.checked);
                selectAll.disabled = fresh.length === 0;
            };

            const controls = [];
            for (const row of rows) {
                const tr = h('tr', row.reason ? 'refused' : '');
                const tick = h('td');
                const box = h('input');
                box.type = 'checkbox';
                box.checked = row.checked;
                box.disabled = row.status !== 'new';
                box.setAttribute('aria-label', `Add device ${row.instance}`);
                tick.append(box);

                const nameCell = h('td');
                if (row.status === 'new') {
                    const input = h('input');
                    input.type = 'text';
                    input.value = row.name;
                    input.maxLength = MAX_NAME;
                    input.disabled = !row.checked;
                    input.setAttribute('aria-label', `Name for device ${row.instance}`);
                    input.addEventListener('input', () => { row.name = input.value; });
                    controls.push({ row, box, input });
                    box.addEventListener('change', () => { row.checked = box.checked; input.disabled = !box.checked; refresh(); });
                    nameCell.append(input);
                } else {
                    nameCell.append(h('span', undefined, row.existing_name ?? row.name));
                }
                if (row.reason) nameCell.append(h('div', 'discover-reason', row.reason));

                const statusCell = h('td');
                statusCell.append(row.status === 'new' ? h('span', 'badge badge-ok', 'New') : h('span', 'badge badge-muted', 'Already added'));
                tr.append(
                    tick, nameCell, h('td', 'num', String(row.instance)), h('td', 'nowrap', addressText(row)),
                    h('td', 'muted', row.vendor ?? ''), statusCell,
                );
                tbody.append(tr);
            }
            selectAll.addEventListener('change', () => {
                for (const { row, box, input } of controls) {
                    row.checked = selectAll.checked;
                    box.checked = selectAll.checked;
                    input.disabled = !selectAll.checked;
                }
                refresh();
            });

            addButton.addEventListener('click', addSelected);
            const wrap = h('div', 'table-wrap');
            wrap.append(table);
            const children = [summary];
            if (state.note) children.push(h('p', 'discover-status warn', state.note));
            children.push(wrap);
            show(...children);
            footer(searchAgain, addButton);
            refresh();
            say(message ?? '', message ? tone : '');
        }

        // ---- 4. adding ----
        async function addSelected() {
            if (state.busy) return;
            const { picks, error } = addBody(state.rows);
            if (error) return say(error, 'error');

            const mine = ++state.serial;
            state.busy = true;
            holdButtons(true);
            say('Checking what is already saved…');
            const result = { added: [], failed: [] };
            try {
                // the database may have changed since the search: judge against it as it is now
                const saved = await getJson(DEVICES_URL);
                if (mine !== state.serial) return;
                if (!saved.ok) {
                    state.busy = false;
                    holdButtons(false);
                    return say(`The devices already saved could not be read, so nothing was added. ${errorText(saved.status, saved.data)}`, 'error');
                }
                const plan = planAdditions(picks, Array.isArray(saved.data) ? saved.data : []);
                result.failed.push(...plan.failed);

                for (let i = 0; i < plan.ok.length; i++) {
                    const item = plan.ok[i];
                    say(`Adding… ${i + 1} of ${plan.ok.length}`);
                    let reply;
                    try {
                        reply = await postJson(DEVICE_URL, { ...item.device, name: item.name });
                    } catch {
                        // the connection went: it is not known whether this one was saved, and the rest were not sent
                        result.failed.push({ key: item.key, name: item.name, reason: 'The connection was lost. It may or may not have been saved: search again to check.' });
                        for (const rest of plan.ok.slice(i + 1)) result.failed.push({ key: rest.key, name: rest.name, reason: 'Not sent: the connection was lost.' });
                        break;
                    }
                    if (mine !== state.serial) return;
                    if (reply.ok) {
                        result.added.push({ key: item.key, name: item.name });
                        state.addedAny = true;
                    } else {
                        result.failed.push({ key: item.key, name: item.name, reason: failureReason(reply.status, reply.data, item.name) });
                        if (reply.status === 401) {
                            for (const rest of plan.ok.slice(i + 1)) result.failed.push({ key: rest.key, name: rest.name, reason: 'Not sent: your session has expired.' });
                            break;
                        }
                    }
                }
            } catch (error) {
                if (mine !== state.serial) return;
                state.busy = false;
                holdButtons(false);
                return say('Could not reach the server. Nothing may have been added: search again to check.', 'error');
            }
            if (mine !== state.serial) return;
            state.rows = applyAddResult(state.rows, result);
            showOutcome(result);
        }

        function showOutcome(result) {
            state.busy = false;
            const { added, failed } = result;
            const nodes = [];
            if (added.length) {
                nodes.push(h('p', 'discover-summary', `Added ${plural(added.length, 'device')}:`));
                const list = h('ul', 'discover-list');
                added.forEach((a) => list.append(h('li', undefined, a.name)));
                nodes.push(list);
            }
            if (failed.length) {
                nodes.push(h('p', 'discover-summary', `${plural(failed.length, 'device was', 'devices were')} not added:`));
                const list = h('ul', 'discover-list');
                failed.forEach((f) => {
                    const item = h('li');
                    item.append(h('strong', undefined, f.name || f.key), ' ', h('span', 'bad', f.reason));
                    list.append(item);
                });
                nodes.push(list);
            }
            show(...nodes);
            say('');
            const done = button('Done', 'button');
            done.addEventListener('click', () => dialog.close());
            if (failed.length) {
                const back = button('Back to the list');
                back.addEventListener('click', () => showResults());
                footer(back, done);
            } else {
                footer(done);
            }
            done.focus();
        }

        // ---- closing ----
        closeButton.addEventListener('click', () => dialog.close());
        dialog.addEventListener('close', () => {
            state.serial++; // whatever is still on its way, including the rest of an add, is dropped
            stopTicker();
            if (state.controller) state.controller.abort();
            dialog.remove();
            if (state.addedAny) location.reload(); // the page behind shows the new devices
        });

        document.body.append(dialog);
        dialog.showModal();
        showForm();
        return dialog;
    }

    // The buttons that open it: anything on the page marked data-discover.
    function init(doc = document) {
        doc.querySelectorAll('[data-discover]').forEach((el) => el.addEventListener('click', () => open()));
    }

    const api = {
        open, init, wholeNumber, parseNetworks, searchQuery, deviceKey, usable, nameProblem, uniqueName, classify,
        addBody, planAdditions, failureReason, summaryText, errorText, addressText, applyAddResult,
        DISCOVER_URL, DEVICES_URL, DEVICE_URL, MAX_FOUND, MAX_ADD, MAX_NAME,
    };
    if (typeof module === 'object' && module.exports) {
        module.exports = api;
    } else {
        root.BmsDiscover = api;
        if (root.document) init(root.document); // loaded with `defer`, so the page is already read
    }
})(typeof window !== 'undefined' ? window : globalThis);
