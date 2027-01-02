// discover-points.js
//
// The "Discover points" window on the Points page. It uses the API that is already there:
//
//   GET  /api/bacnet/device/{instance}/points   what a device offers (its BACnet objects, as points)
//   GET  /api/points                            the points already in the database
//   POST /api/point?device_id=...               save one point
//
// Steps:
//   1. Choose the device (the page lists the BACnet devices it has; the one the page is filtered to is
//      already chosen).
//   2. The device is asked what it has. That can take a while (it reads the device), and can be stopped.
//   3. The points are listed beside what the database already holds for that device. Those already there
//      are marked and cannot be picked. Every new one has a name you can change and a tick. The list can
//      be long, so it can be filtered, and "select all" means every point that matches the filter.
//   4. "Add" saves the ticked points, one request each (so each gets its own answer), and says which
//      were added and why any were not.
//
// The saved points are read again just before adding, so a point or name that appeared since the search
// is noticed. Every piece of text from the server is shown as text, never as markup.
//
// `key` is what the API calls the device in `device_id`. The page decides it (views.POINT_DEVICE_KEY) and
// hands it over with each device; this script just uses it.
//
// The decisions (what counts as new, names, what may be sent, filtering) are plain functions with no page
// needed.

(function (root) {
    'use strict';

    const DISCOVER_URL = (instance) => `/api/bacnet/device/${encodeURIComponent(instance)}/points`;
    const POINTS_URL = '/api/points';
    const SAVE_URL = (key) => `/api/point?device_id=${encodeURIComponent(key)}`;
    const MAX_NAME = 255;
    const MAX_FOUND = 3000; // a search keeps at most this many
    const MAX_ADD = 1000; // and adds at most this many at once
    const MAX_SHOWN = 300; // and the table draws at most this many rows at a time
    const MAX_FAILURES_LISTED = 100;
    const NOT_POINTS = new Set(['device', 'network-port']); // found with the points, but not points: not ticked for you
    const TYPE_LABELS = { NUMERIC: 'Numeric', BOOLEAN: 'On/off', ENUM: 'Multistate', STRING: 'Text' };

    // ---- the devices the page offers (pure) ----------------------------------------------------------------------

    // The devices from the button's data-devices (JSON). Anything unusable is left out; bad JSON is no devices.
    function parseDevices(text) {
        let list;
        try { list = JSON.parse(text); } catch { return []; }
        if (!Array.isArray(list)) return [];
        return list
            .filter((d) => d && typeof d === 'object' && typeof d.name === 'string' && Number.isInteger(d.id) && Number.isInteger(d.instance) && Number.isInteger(d.key))
            .map((d) => ({ id: d.id, name: d.name, instance: d.instance, key: d.key, points: Number.isInteger(d.points) && d.points > 0 ? d.points : 0 }));
    }

    // ---- telling new from known, and naming (pure) ------------------------------------------------------------------

    // Which object on the device it is: "analog-input:3".
    const objectKey = (p) => `${p.object_type}:${Number(p.instance)}`;

    // A point the server sent that can be shown and saved.
    const usable = (p) =>
        Boolean(p) && typeof p === 'object' && typeof p.object_type === 'string' && p.object_type !== '' &&
        Number.isInteger(p.instance) && p.instance >= 0;

    function nameProblem(raw) {
        const name = String(raw ?? '').trim();
        if (name === '') return 'Give the point a name.';
        if (name.length > MAX_NAME) return `A name can be at most ${MAX_NAME} characters.`;
        if (/[\u0000-\u001f\u007f]/.test(name)) return 'A name cannot contain control characters.';
        return null;
    }

    // A name for a new point that is not in `taken` (a Set of lower-case names): its own if free, otherwise
    // with what it is added ("Temp (analog-input 3)"), and a count if even that is taken.
    function uniqueName(base, objectType, instance, taken) {
        const tidy = String(base ?? '').split(/\s+/).filter(Boolean).join(' ').slice(0, MAX_NAME - 40) || `${objectType} ${instance}`;
        for (const candidate of [tidy, `${tidy} (${objectType} ${instance})`]) {
            if (!taken.has(candidate.toLowerCase())) return candidate;
        }
        let count = 2;
        while (taken.has(`${tidy} (${objectType} ${instance}-${count})`.toLowerCase())) count++;
        return `${tidy} (${objectType} ${instance}-${count})`;
    }

    // The points the database holds for this device, out of everything GET /api/points lists.
    const pointsOf = (existing, key) => existing.filter((p) => p && Number(p.device_id) === key);

    // The rows to show for a search. `found` is what the device offered, `existing` everything GET /api/points
    // lists, `key` the device's number in `device_id`. Each row is new or already added; an object that was
    // offered twice is shown once.
    function classify(found, existing, key) {
        const mine = pointsOf(existing, key);
        const known = new Map(mine.map((p) => [objectKey(p), p.name]));
        const taken = new Set(mine.map((p) => String(p.name).toLowerCase()));
        const order = [...found].filter(usable).sort((a, b) =>
            (a.object_type < b.object_type ? -1 : a.object_type > b.object_type ? 1 : 0) || a.instance - b.instance);
        const seen = new Set();
        const rows = [];
        for (const point of order) {
            const id = objectKey(point);
            if (seen.has(id)) continue;
            seen.add(id);
            const already = known.get(id);
            let name;
            if (already !== undefined) {
                name = already;
            } else {
                name = uniqueName(point.name, point.object_type, point.instance, taken);
                taken.add(name.toLowerCase()); // the next new point cannot suggest the same
            }
            rows.push({
                key: id, point, objectType: point.object_type, instance: point.instance,
                type: typeof point.type === 'string' ? point.type : '', units: point.units || null,
                value: point.present_value ?? null, writable: Boolean(point.writable),
                status: already !== undefined ? 'added' : 'new', existing_name: already ?? null,
                name, checked: already === undefined && !NOT_POINTS.has(point.object_type), reason: null,
            });
        }
        return rows;
    }

    // A warning when the database has points for this device but the API listed none under its number: the
    // sign that `device_id` means something other than what this page was told (views.POINT_DEVICE_KEY).
    function keyWarning(expected, listed) {
        if (expected > 0 && listed === 0) {
            return `The database has ${expected.toLocaleString()} point${expected === 1 ? '' : 's'} for this device, but the server listed none under its number. ` +
                'Points may show as new that are already added. If so, the page is using the wrong kind of device number (POINT_DEVICE_KEY in app/frontend/views.py).';
        }
        return null;
    }

    // ---- filtering the list (pure) --------------------------------------------------------------------------------------

    const typeLabel = (type) => TYPE_LABELS[type] ?? type;

    function haystack(row) {
        return `${row.name} ${row.point.description ?? ''} ${row.objectType} ${row.instance} ${typeLabel(row.type)} ${row.units ?? ''}`.toLowerCase();
    }

    // The rows that match the filter: every word typed must appear somewhere in the row; `onlyNew` hides what
    // is already added.
    function visibleRows(rows, filter) {
        const words = String(filter.text ?? '').toLowerCase().split(/\s+/).filter(Boolean);
        return rows.filter((row) => (!filter.onlyNew || row.status === 'new') && words.every((w) => haystack(row).includes(w)));
    }

    // ---- what may be added (pure) -----------------------------------------------------------------------------------------

    const picked = (rows) => rows.filter((r) => r.checked && r.status === 'new');

    // {picks: [{key, name, point}]} or {error}. Catches what can be caught before anything is sent.
    function addBody(rows) {
        const chosen = picked(rows);
        if (chosen.length === 0) return { error: 'Tick at least one point to add.' };
        if (chosen.length > MAX_ADD) return { error: `Add at most ${MAX_ADD.toLocaleString()} points at once. Untick some, or add these first and then the rest.` };
        const seen = new Set();
        for (const row of chosen) {
            const problem = nameProblem(row.name);
            if (problem) return { error: `${row.objectType} ${row.instance}: ${problem}` };
            const lower = row.name.trim().toLowerCase();
            if (seen.has(lower)) return { error: `“${row.name.trim()}” is the name of two points. Each needs its own.` };
            seen.add(lower);
        }
        return { picks: chosen.map((r) => ({ key: r.key, name: r.name.trim(), point: r.point })) };
    }

    // Which picks can go in, judged against the database as it is NOW (`mine`: this device's points from a
    // fresh GET /api/points). {ok: [{key, name, point}], failed: [{key, name, reason}]}
    function planAdditions(picks, mine) {
        const known = new Map(mine.map((p) => [objectKey(p), p.name]));
        const taken = new Set(mine.map((p) => String(p.name).toLowerCase()));
        const ok = [];
        const failed = [];
        const keys = new Set();
        for (const pick of picks) {
            const refuse = (reason) => failed.push({ key: pick.key, name: pick.name, reason });
            if (keys.has(pick.key)) { refuse('This point is in the list twice.'); continue; }
            keys.add(pick.key);
            if (known.has(pick.key)) { refuse(`Already added as “${known.get(pick.key)}”.`); continue; }
            const problem = nameProblem(pick.name);
            if (problem) { refuse(problem); continue; }
            if (taken.has(pick.name.toLowerCase())) { refuse(`A point named “${pick.name}” already exists on this device.`); continue; }
            taken.add(pick.name.toLowerCase()); // a second pick with this name in the same list is refused too
            ok.push(pick);
        }
        return { ok, failed };
    }

    // The body of the save request: the point as the device offered it, under the chosen name, belonging to the
    // chosen device, polled or not as asked.
    const pointBody = (pick, key, enabled) => ({ ...pick.point, name: pick.name, device_id: key, enabled: Boolean(enabled) });

    // Why saving one point failed, in words the person can act on.
    function failureReason(status, data, name) {
        const detail = data && data.detail;
        if (status === 401) return 'Your session has expired. Sign in again.';
        if (status === 403) return 'Your role cannot add points.';
        if (typeof detail === 'string') return detail;
        if (Array.isArray(detail)) return detail.map((d) => d.msg ?? String(d)).join('; ');
        if (status === 404) return 'The server could not find this point\'s device.';
        if (status === 409) return `A point named “${name}”, or this object, already exists.`;
        return `The server could not save it (HTTP ${status}). It may already exist.`;
    }

    // ---- what to show (pure) ----------------------------------------------------------------------------------------------------

    const plural = (n, one, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`;

    function summaryText(rows, deviceName) {
        const on = deviceName ? ` on ${deviceName}` : '';
        if (rows.length === 0) return `No points found${on}.`;
        const added = rows.filter((r) => r.status === 'added').length;
        const fresh = rows.length - added;
        if (added === 0) return `Found ${plural(rows.length, 'point')}${on}.`;
        return `Found ${plural(rows.length, 'point')}${on}: ${fresh.toLocaleString()} new and ${added.toLocaleString()} already added.`;
    }

    function errorText(status, data) {
        if (status === 401) return 'Your session has expired. Sign in again.';
        const detail = data && data.detail;
        if (typeof detail === 'string') return detail;
        if (Array.isArray(detail)) return detail.map((d) => d.msg ?? String(d)).join('; ');
        if (status === 403) return 'Your role cannot search for points.';
        if (status === 404) return 'The server does not know that device.';
        return `The request failed (HTTP ${status}).`;
    }

    // A present value, short enough for a table cell.
    function valueText(value) {
        if (value === null || value === undefined) return '';
        if (typeof value === 'boolean') return value ? 'true' : 'false';
        if (typeof value === 'number') return Number.isInteger(value) ? String(value) : String(Number(value.toFixed(2)));
        const text = String(value);
        return text.length > 24 ? `${text.slice(0, 23)}…` : text;
    }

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

    // ---- the window ---------------------------------------------------------------------------------------------------------------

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

    // config: {devices: [{id, name, instance, key, points}], selected: the id of the device to start on, or null}
    function open(config) {
        const devices = config.devices ?? [];
        const dialog = h('dialog', 'discover-dialog');
        dialog.setAttribute('aria-labelledby', 'discover-points-title');
        const title = h('h2', 'discover-title', 'Discover points');
        title.id = 'discover-points-title';
        const closeButton = button('Close');
        const head = h('div', 'discover-head');
        head.append(title, closeButton);
        const body = h('div', 'discover-body');
        const status = h('p', 'discover-status');
        status.setAttribute('role', 'status');
        const foot = h('div', 'discover-foot');
        dialog.append(head, body, status, foot);

        const start = devices.find((d) => d.id === config.selected) ?? devices[0] ?? null;
        const state = {
            deviceId: start ? start.id : null, text: '', onlyNew: true, enable: true,
            rows: [], note: null, warning: null,
            controller: null, ticker: null, serial: 0, busy: false, addedAny: false,
        };
        const chosen = () => devices.find((d) => d.id === state.deviceId) ?? null;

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

        // ---- 1. which device ----
        function showForm(message, tone = 'error') {
            stopTicker();
            state.busy = false;
            footer();
            if (devices.length === 0) {
                const none = h('div', 'discover-busy');
                none.append(
                    h('strong', undefined, 'There is no BACnet device to search.'),
                    h('span', undefined, 'Add one first, with Discover devices on the Devices page.'),
                );
                show(none);
                return say('');
            }
            const form = h('form', 'discover-form');
            const label = h('label', 'discover-field');
            const select = h('select');
            for (const d of devices) {
                const option = h('option', undefined, `${d.name} (device ${d.id})`);
                option.value = String(d.id);
                select.append(option);
            }
            select.value = String(state.deviceId);
            select.addEventListener('change', () => { state.deviceId = Number(select.value); });
            label.append(h('span', undefined, 'Device'), select);
            const search = button('Search', 'button');
            search.type = 'submit'; // Enter searches too
            const cancel = button('Cancel');
            cancel.addEventListener('click', () => dialog.close());
            const actions = h('div', 'discover-foot');
            actions.append(cancel, search);
            form.append(label, h('p', 'discover-hint', 'The device is asked for everything it has. A large device can take a little while.'), actions);
            form.addEventListener('submit', (event) => {
                event.preventDefault();
                runSearch();
            });
            show(h('p', 'discover-lede', 'Ask a device what points it has, then choose which to add.'), form);
            say(message ?? '', message ? tone : '');
            select.focus();
        }

        // ---- 2. searching ----
        async function runSearch() {
            const device = chosen();
            if (!device) return;
            const mine = ++state.serial;
            state.busy = true;
            state.controller = typeof AbortController === 'function' ? new AbortController() : { abort() {}, signal: undefined };
            let seconds = 0;
            const progress = h('p', undefined, '');
            const tick = () => { progress.textContent = `Asking ${device.name}… ${seconds} s`; };
            tick();
            const busy = h('div', 'discover-busy');
            busy.setAttribute('aria-busy', 'true');
            busy.append(h('strong', undefined, 'Reading the device'), progress, h('span', undefined, 'This can take a little while.'));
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
                // what the database holds is read at the same time, to tell new from known
                const [found, saved] = await Promise.all([
                    getJson(DISCOVER_URL(device.id), signal),
                    getJson(POINTS_URL, signal),
                ]);
                if (mine !== state.serial) return;
                if (!found.ok) return showForm(errorText(found.status, found.data));
                if (!saved.ok) {
                    // without it nothing can be called new, and adding could make duplicates
                    return showForm(`The points already saved could not be read. ${errorText(saved.status, saved.data)}`);
                }
                const offered = Array.isArray(found.data) ? found.data : [];
                const existing = Array.isArray(saved.data) ? saved.data : [];
                const rows = classify(offered, existing, device.key);
                state.rows = rows.slice(0, MAX_FOUND);
                state.note = rows.length > MAX_FOUND
                    ? `More than ${MAX_FOUND.toLocaleString()} points were found; only the first ${MAX_FOUND.toLocaleString()} are listed.`
                    : null;
                state.warning = keyWarning(device.points, pointsOf(existing, device.key).length);
                state.text = '';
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
            const device = chosen();
            const searchAgain = button('Search again');
            searchAgain.addEventListener('click', () => showForm());

            if (rows.length === 0) {
                const none = h('div', 'discover-busy');
                none.append(
                    h('strong', undefined, `No points found on ${device ? device.name : 'the device'}.`),
                    h('span', undefined, 'Check that the device is reachable and BACnet is connected, then search again.'),
                );
                show(none);
                footer(searchAgain);
                return say(message ?? '');
            }

            const summary = h('p', 'discover-summary', summaryText(rows, device ? device.name : ''));

            // the tools: a filter, and what to do with what is ticked
            const filterBox = h('input');
            filterBox.type = 'search';
            filterBox.placeholder = 'Filter by name, type, units…';
            filterBox.setAttribute('aria-label', 'Filter the points');
            filterBox.value = state.text;
            const onlyNew = h('input');
            onlyNew.type = 'checkbox';
            onlyNew.checked = state.onlyNew;
            const onlyNewLabel = h('label', 'discover-choice');
            onlyNewLabel.append(onlyNew, h('span', undefined, 'Only new points'));
            const enable = h('input');
            enable.type = 'checkbox';
            enable.checked = state.enable;
            const enableLabel = h('label', 'discover-choice');
            enableLabel.append(enable, h('span', undefined, 'Poll the points I add'));
            const tools = h('div', 'discover-tools');
            tools.append(filterBox, onlyNewLabel, enableLabel);

            const shownNote = h('p', 'discover-hint');
            const table = h('table', 'discover-table');
            const headRow = h('tr');
            const selectAll = h('input');
            selectAll.type = 'checkbox';
            selectAll.setAttribute('aria-label', 'Select every new point that matches the filter');
            const selectCell = h('th');
            selectCell.append(selectAll);
            headRow.append(selectCell);
            ['Name', 'Object', 'Type', 'Value', 'Status'].forEach((t) => headRow.append(h('th', undefined, t)));
            const thead = h('thead');
            thead.append(headRow);
            const tbody = h('tbody');
            table.append(thead, tbody);

            const addButton = button('Add', 'button');
            const refreshControls = (matching) => {
                const n = picked(rows).length;
                addButton.textContent = n === 0 ? 'Add points' : `Add ${plural(n, 'point')}`;
                addButton.disabled = n === 0 || state.busy;
                const fresh = matching.filter((r) => r.status === 'new');
                selectAll.checked = fresh.length > 0 && fresh.every((r) => r.checked);
                selectAll.disabled = fresh.length === 0;
            };

            // the table is drawn again from the rows, so a filter never loses a name or a tick
            function drawRows() {
                const matching = visibleRows(rows, { text: state.text, onlyNew: state.onlyNew });
                const shown = matching.slice(0, MAX_SHOWN);
                const items = shown.map((row) => {
                    const tr = h('tr', row.reason ? 'refused' : '');
                    const tickCell = h('td');
                    const box = h('input');
                    box.type = 'checkbox';
                    box.checked = row.checked;
                    box.disabled = row.status !== 'new';
                    box.setAttribute('aria-label', `Add ${row.objectType} ${row.instance}`);
                    tickCell.append(box);

                    const nameCell = h('td');
                    if (row.status === 'new') {
                        const input = h('input');
                        input.type = 'text';
                        input.value = row.name;
                        input.maxLength = MAX_NAME;
                        input.disabled = !row.checked;
                        input.setAttribute('aria-label', `Name for ${row.objectType} ${row.instance}`);
                        input.addEventListener('input', () => { row.name = input.value; });
                        box.addEventListener('change', () => { row.checked = box.checked; input.disabled = !box.checked; refreshControls(matching); });
                        nameCell.append(input);
                    } else {
                        nameCell.append(h('span', undefined, row.existing_name ?? row.name));
                    }
                    if (row.reason) nameCell.append(h('div', 'discover-reason', row.reason));
                    if (row.point.description) nameCell.append(h('div', 'sub', row.point.description));

                    const valueCell = h('td', 'num nowrap', valueText(row.value));
                    if (row.units) valueCell.append(h('span', 'units', row.units));
                    const statusCell = h('td');
                    statusCell.append(row.status === 'new' ? h('span', 'badge badge-ok', 'New') : h('span', 'badge badge-muted', 'Already added'));
                    tr.append(tickCell, nameCell, h('td', 'nowrap', `${row.objectType} ${row.instance}`), h('td', 'muted', typeLabel(row.type)), valueCell, statusCell);
                    return tr;
                });
                tbody.replaceChildren(...items);
                shownNote.textContent = matching.length === 0
                    ? 'No point matches the filter.'
                    : matching.length > shown.length
                        ? `Showing the first ${shown.length.toLocaleString()} of ${matching.length.toLocaleString()} matching points. Select all applies to all ${matching.length.toLocaleString()}.`
                        : `${plural(matching.length, 'point')} shown.`;
                refreshControls(matching);
                return matching;
            }

            filterBox.addEventListener('input', () => { state.text = filterBox.value; drawRows(); });
            onlyNew.addEventListener('change', () => { state.onlyNew = onlyNew.checked; drawRows(); });
            enable.addEventListener('change', () => { state.enable = enable.checked; });
            selectAll.addEventListener('change', () => {
                const matching = visibleRows(rows, { text: state.text, onlyNew: state.onlyNew });
                for (const row of matching) if (row.status === 'new') row.checked = selectAll.checked;
                drawRows();
            });
            addButton.addEventListener('click', addSelected);

            const wrap = h('div', 'table-wrap');
            wrap.append(table);
            const children = [summary];
            if (state.warning) children.push(h('p', 'discover-status warn', state.warning));
            if (state.note) children.push(h('p', 'discover-status warn', state.note));
            children.push(tools, shownNote, wrap);
            show(...children);
            footer(searchAgain, addButton);
            drawRows();
            say(message ?? '', message ? tone : '');
        }

        // ---- 4. adding ----
        async function addSelected() {
            if (state.busy) return;
            const device = chosen();
            const { picks, error } = addBody(state.rows);
            if (error) return say(error, 'error');

            const mine = ++state.serial;
            state.busy = true;
            holdButtons(true);
            say('Checking what is already saved…');
            const result = { added: [], failed: [] };
            try {
                // the database may have changed since the search: judge against it as it is now
                const saved = await getJson(POINTS_URL);
                if (mine !== state.serial) return;
                if (!saved.ok) {
                    state.busy = false;
                    holdButtons(false);
                    return say(`The points already saved could not be read, so nothing was added. ${errorText(saved.status, saved.data)}`, 'error');
                }
                const plan = planAdditions(picks, pointsOf(Array.isArray(saved.data) ? saved.data : [], device.key));
                result.failed.push(...plan.failed);

                for (let i = 0; i < plan.ok.length; i++) {
                    const item = plan.ok[i];
                    say(`Adding… ${(i + 1).toLocaleString()} of ${plan.ok.length.toLocaleString()}`);
                    let reply;
                    try {
                        reply = await postJson(SAVE_URL(device.key), pointBody(item, device.key, state.enable));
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
            if (added.length) nodes.push(h('p', 'discover-summary', `Added ${plural(added.length, 'point')}.`));
            if (failed.length) {
                nodes.push(h('p', 'discover-summary', `${plural(failed.length, 'point was', 'points were')} not added:`));
                const list = h('ul', 'discover-list');
                failed.slice(0, MAX_FAILURES_LISTED).forEach((f) => {
                    const item = h('li');
                    item.append(h('strong', undefined, f.name || f.key), ' ', h('span', 'bad', f.reason));
                    list.append(item);
                });
                if (failed.length > MAX_FAILURES_LISTED) list.append(h('li', undefined, `…and ${(failed.length - MAX_FAILURES_LISTED).toLocaleString()} more.`));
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
            if (state.addedAny) location.reload(); // the page behind shows the new points
        });

        document.body.append(dialog);
        dialog.showModal();
        showForm();
        return dialog;
    }

    // The buttons that open it: anything on the page marked data-discover-points. Each carries the devices it
    // may search (data-devices, JSON) and the one to start on (data-selected, a device id, or empty).
    function init(doc = document) {
        doc.querySelectorAll('[data-discover-points]').forEach((el) => el.addEventListener('click', () => {
            const selected = (el.getAttribute('data-selected') ?? '').trim();
            open({ devices: parseDevices(el.getAttribute('data-devices') ?? '[]'), selected: /^\d+$/.test(selected) ? Number(selected) : null });
        }));
    }

    const api = {
        open, init, parseDevices, objectKey, usable, nameProblem, uniqueName, pointsOf, classify, keyWarning, typeLabel, visibleRows,
        addBody, planAdditions, pointBody, failureReason, summaryText, errorText, valueText, applyAddResult,
        DISCOVER_URL, POINTS_URL, SAVE_URL, MAX_FOUND, MAX_ADD, MAX_SHOWN, MAX_NAME,
    };
    if (typeof module === 'object' && module.exports) {
        module.exports = api;
    } else {
        root.BmsDiscoverPoints = api;
        if (root.document) init(root.document); // loaded with `defer`, so the page is already read
    }
})(typeof window !== 'undefined' ? window : globalThis);