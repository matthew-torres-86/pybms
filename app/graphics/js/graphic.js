// graphic.js
//
// 1. Places every element that has x and y attributes.
// 2. Keeps every <point id="..."> tag up to date with live values from the
//    server's Server-Sent Events stream (/api/stream/points). Points whose
//    alarm is active get the "alarm" class, which graphic.css draws in red.
// 3. Shows, inside every <boundimg point-id="..."> tag, the one child <img>
//    that matches the point's value: by position (false or 0 = first image,
//    true or 1 = second) or by each image's value-range (see "bound images" below).
// 4. Clicking a point opens a menu of what the signed-in user may do with it:
//    "Write", which opens a form to send a value to the equipment, and "Trend",
//    for a point whose values are being recorded, which opens a line chart of them
//    (js/trend.js, fetched the first time it is asked for).
//    A point with state text ("Running"/"Stopped") shows those words everywhere:
//    on the graphic, in the menu and in the Write form.
//
// Add ?sim to the page URL to preview with fake values and no server.
// In sim mode, any value above 65 shows as an alarm.

const STREAM_PATH = '/api/stream/points';

document.addEventListener('DOMContentLoaded', () => {
    place();
    const points = collectPoints();

    if (new URLSearchParams(location.search).has('sim')) {
        simulate(points);
    } else {
        connect(points);
        // Click a point for its menu. Not in preview mode (no server), and not in the
        // editor, where a click selects the element and a drag moves it.
        if (!document.body.hasAttribute('data-editing')) enableActions();
    }
});

// ---- layout ---------------------------------------------------------------

function place() {
    for (const el of document.querySelectorAll('[x][y]')) {
        el.style.position = el.getAttribute('position') || 'absolute';
        el.style.left = el.getAttribute('x') + 'px';
        el.style.top = el.getAttribute('y') + 'px';
    }
}

// ---- points ---------------------------------------------------------------

// Map of point id -> list of elements that display it: <point> tags and
// <boundimg> tags. A point may be shown by any number of either.
function collectPoints() {
    const points = new Map();
    const add = (id, el) => {
        if (!points.has(id)) points.set(id, []);
        points.get(id).push(el);
    };

    for (const el of document.querySelectorAll('point[id]')) {
        add(el.id, el);
        show(el, null);
    }
    for (const el of document.querySelectorAll('boundimg[point-id]')) {
        add(el.getAttribute('point-id').trim(), el);
        prepareBound(el);
        showImage(el, null);
    }
    return points;
}

// `text` is the point's state text ("Running"), sent by the server when the point
// has some for this value. It is shown instead of the value, and the units are
// hidden (the "state" class), since "Running %" would make no sense.
function show(el, value, text) {
    const missing = value === null || value === undefined;
    const named = !missing && typeof text === 'string' && text !== '';
    el.classList.toggle('bad', missing);
    el.classList.toggle('state', named);

    if (missing) {
        el.textContent = '—';
    } else if (named) {
        el.textContent = text;
    } else if (typeof value === 'boolean') {
        el.textContent = value ? 'On' : 'Off';
    } else if (typeof value === 'number') {
        const digits = Number(el.getAttribute('decimals') ?? 1);
        el.textContent = value.toLocaleString(undefined, {
            minimumFractionDigits: digits,
            maximumFractionDigits: digits,
        });
    } else {
        el.textContent = String(value);
    }
}

function setAlarm(el, inAlarm) {
    el.classList.toggle('alarm', Boolean(inAlarm));
}

// ---- bound images ---------------------------------------------------------
//
// A <boundimg> holds several <img>. The one that matches the point's value is shown.
//
// By position (no value-range attributes):
//
//   <boundimg point-id="4" alt="Supply fan" position="absolute" x="1200" y="200" height="180">
//       <img src="Fan-OFF.svg"/>      false or 0
//       <img src="Fan-ON.svg"/>       true or 1
//   </boundimg>
//
//   With more than two images, a whole number picks the image at that position
//   (counting from 0).
//
// By value range:
//
//   <boundimg point-id="2" alt="Heating valve" ...>
//       <img value-range="0:20"  src="Coil-12.5.svg"/>
//       <img value-range="20:40" src="Coil-37.5.svg"/>
//       <img value-range="80:"   src="Coil-87.5.svg"/>     "80:" is 80 and above, ":20" is 20 and below
//       <img src="Coil-unknown.svg"/>                       no value-range: shown when nothing matches
//   </boundimg>
//
//   - A range includes both ends: "20:40" matches 20 and 40, "1:1" matches exactly 1.
//   - Where ranges touch, the first one listed wins.
//   - true counts as 1 and false as 0, so "1:1" is the ON image of a status point.
//
// With no value, or a value nothing matches, an image without a value-range is
// shown if there is one. Otherwise the first image is shown dimmed (class "bad"
// on the <boundimg>).

const TRUE_WORDS = new Set(['true', 'on', 'active', 'yes', 'running']);
const FALSE_WORDS = new Set(['false', 'off', 'inactive', 'no', 'stopped']);

const isBound = (el) => el.tagName === 'BOUNDIMG';
const boundImages = (el) => Array.from(el.children).filter((c) => c.tagName === 'IMG');

// <boundimg> -> [{img, ranged, range}], worked out once by prepareBound
const boundStates = new WeakMap();

// A value as a number: true/false become 1/0, "active"/"off" and the like too.
// NaN when it is not usable.
function numberOf(value) {
    let n = NaN;
    if (typeof value === 'boolean') {
        n = value ? 1 : 0;
    } else if (typeof value === 'number') {
        n = value;
    } else if (typeof value === 'string') {
        const word = value.trim().toLowerCase();
        if (TRUE_WORDS.has(word)) n = 1;
        else if (FALSE_WORDS.has(word)) n = 0;
        else if (word !== '') n = Number(word);
    }
    return Number.isFinite(n) ? n : NaN;
}

// "20:40" -> {lo: 20, hi: 40}   ":20" -> {lo: -Infinity, hi: 20}
// "80:"   -> {lo: 80, hi: Infinity}   "5" -> {lo: 5, hi: 5}
// Anything else is reported in the console and never matches.
function parseRange(text, img) {
    const parts = text.split(':').map((s) => s.trim());
    const [from, to = from] = parts;
    const lo = from === '' ? -Infinity : Number(from);
    const hi = to === '' ? Infinity : Number(to);
    if (text.trim() === '' || parts.length > 2 || Number.isNaN(lo) || Number.isNaN(hi) || lo > hi) {
        console.warn(`graphic.js: ignoring invalid value-range "${text}"`, img);
        return null;
    }
    return { lo, hi };
}

// Which image a value selects. `matched` is false when nothing fits;
// `fallback` is true when the image shown is the page's own "no match" image.
function chooseImage(states, value) {
    const n = numberOf(value);

    if (states.some((s) => s.ranged)) {
        const hit = Number.isNaN(n)
            ? undefined
            : states.find((s) => s.range && n >= s.range.lo && n <= s.range.hi);
        if (hit) return { state: hit, matched: true, fallback: false };
        const fallback = states.find((s) => !s.ranged);
        return { state: fallback ?? states[0], matched: false, fallback: Boolean(fallback) };
    }

    const hit = Number.isInteger(n) ? states[n] : undefined; // a negative or too-large n gives undefined
    return { state: hit ?? states[0], matched: Boolean(hit), fallback: false };
}

function showImage(el, value) {
    const states = boundStates.get(el) ?? [];
    const { state, matched, fallback } = chooseImage(states, value);
    el.classList.toggle('bad', !matched);
    for (const s of states) {
        s.img.classList.toggle('active', s === state);
        s.img.classList.toggle('fallback', s === state && fallback);
    }
}

// The page sizes the <boundimg>: pass its width, height and alt down to the
// images, and read each image's value-range once.
function prepareBound(el) {
    const px = (v) => (/^\d+(\.\d+)?$/.test(v) ? `${v}px` : v);
    const states = [];
    for (const img of boundImages(el)) {
        for (const dim of ['width', 'height']) {
            const v = el.getAttribute(dim);
            if (v) img.style[dim] = px(v);
        }
        if (!img.hasAttribute('alt')) img.alt = el.getAttribute('alt') ?? '';

        const ranged = img.hasAttribute('value-range');
        states.push({
            img,
            ranged,
            range: ranged ? parseRange(img.getAttribute('value-range'), img) : null,
        });
    }
    boundStates.set(el, states);
}

// Show a value on whatever kind of element displays it
function render(el, value, text) {
    if (isBound(el)) showImage(el, value);
    else show(el, value, text);
}

// ---- live data ------------------------------------------------------------

function connect(points) {
    const ids = encodeURIComponent([...points.keys()].join(','));
    const source = new EventSource(`${STREAM_PATH}?ids=${ids}`);

    // An entry holds only what changed: {value, ...} from the poller,
    // {alarm} from the alarm engine, or both. A snapshot has everything.
    const apply = (event) => {
        const message = JSON.parse(event.data);
        for (const [id, point] of Object.entries(message.points ?? {})) {
            for (const el of points.get(id) ?? []) {
                if ('value' in point) render(el, point.value, point.text);
                if ('alarm' in point) setAlarm(el, point.alarm);
            }
        }
    };
    source.addEventListener('snapshot', apply);
    source.addEventListener('update', apply);

    source.onopen = () => document.body.classList.remove('offline');
    source.onerror = () => {
        document.body.classList.add('offline');
        // The browser retries dropped connections by itself. It gives up
        // (CLOSED) when the server answers with an error such as 401, so
        // retry that case manually.
        if (source.readyState === EventSource.CLOSED) {
            source.close();
            setTimeout(() => connect(points), 5000);
        }
    };
}

// ---- preview mode (?sim) --------------------------------------------------

// A preview value for a bound image. With value-ranges it steps through them, one
// every 3 seconds, so every picture gets shown. By position it is just on/off.
function simValue(el, value) {
    const ranged = (boundStates.get(el) ?? []).filter((s) => s.range);
    if (ranged.length === 0) return value > 50;
    const { lo, hi } = ranged[Math.floor(Date.now() / 3000) % ranged.length].range;
    if (Number.isFinite(lo) && Number.isFinite(hi)) return (lo + hi) / 2;
    return Number.isFinite(lo) ? lo : hi;
}

function simulate(points) {
    document.body.classList.add('sim');
    setInterval(() => {
        for (const [id, els] of points) {
            const value = 50 + 20 * Math.sin(Date.now() / 4000 + id.length);
            els.forEach((el) => {
                render(el, isBound(el) ? simValue(el, value) : value);
                setAlarm(el, value > 65);
            });
        }
    }, 1000);
}

// ---- point actions: click a point for a menu ------------------------------
//
// Clicking a <point> or a <boundimg> asks the server what this user may do with
// that point (GET /api/points/{id}/menu). If the answer is "nothing", for
// example because the point is read-only, nothing opens. Otherwise a small menu
// lists the actions.
//
// The server decides which actions are offered. The page only shows the ones it
// knows how to run, so adding another means adding one line to ACTIONS (and having
// the server list it).

const MENU_URL = (id) => `/api/points/${encodeURIComponent(id)}/menu`;
const WRITE_URL = (id) => `/api/points/${encodeURIComponent(id)}/write`;

// Where trend.js is: beside this file. (document.currentScript is only set while this
// file is first running, so it is read now.)
const TREND_SCRIPT = (() => {
    try {
        return new URL('trend.js', document.currentScript.src).href;
    } catch {
        return '/graphics/js/trend.js';
    }
})();

const ACTIONS = {
    write: { label: 'Write', run: openWriteDialog },
    trend: { label: 'Trend', run: openTrend },
};

let openMenu = null; // the menu on screen, if any
let menuRequest = 0; // so a slow answer for an earlier click can be ignored

function enableActions() {
    document.addEventListener('click', onPageClick);
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') closeMenu();
    });
    window.addEventListener('scroll', closeMenu, true);
    window.addEventListener('resize', closeMenu);
}

async function onPageClick(event) {
    const target = event.target instanceof Element ? event.target : null;
    const el = target ? target.closest('point, boundimg') : null;

    if (!el) {
        if (!(target && target.closest('.point-menu'))) closeMenu();
        return;
    }
    const id = (el.id || el.getAttribute('point-id') || '').trim();
    if (!id) return;

    closeMenu();
    const mine = ++menuRequest;
    const { clientX, clientY } = event;
    try {
        const res = await fetch(MENU_URL(id), {
            credentials: 'same-origin',
            headers: { Accept: 'application/json' },
        });
        if (!res.ok || mine !== menuRequest) return; // signed out, unknown point, or superseded
        showMenu(await res.json(), clientX, clientY);
    } catch {
        /* offline: nothing to show */
    }
}

// DOM helper. Text always goes in as textContent, never as HTML.
function h(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

function showMenu(info, x, y) {
    const names = (info.actions ?? []).filter((name) => ACTIONS[name]);
    if (names.length === 0) return; // nothing to offer: stay out of the way

    closeMenu();
    const menu = h('div', 'point-menu');
    menu.setAttribute('role', 'menu');
    menu.append(h('div', 'point-menu-title', info.label ?? `Point ${info.point_id}`));
    for (const name of names) {
        const item = h('button', 'point-menu-item', ACTIONS[name].label);
        item.type = 'button';
        item.setAttribute('role', 'menuitem');
        item.addEventListener('click', () => {
            closeMenu();
            ACTIONS[name].run(info);
        });
        menu.append(item);
    }

    document.body.append(menu);
    // keep it on screen
    const box = menu.getBoundingClientRect();
    menu.style.left = `${Math.max(4, Math.min(x, window.innerWidth - box.width - 4))}px`;
    menu.style.top = `${Math.max(4, Math.min(y, window.innerHeight - box.height - 4))}px`;
    menu.querySelector('button').focus();
    openMenu = menu;
}

function closeMenu() {
    if (openMenu) openMenu.remove();
    openMenu = null;
}

// ---- the Trend window -----------------------------------------------------
//
// The chart code is a separate file, fetched the first time it is needed, so a graphic
// nobody trends from never downloads it.

let trendLoading = null; // the download in progress or done, so it is only asked for once

function loadTrendScript() {
    if (window.BmsTrend) return Promise.resolve(window.BmsTrend);
    if (!trendLoading) {
        trendLoading = new Promise((resolve, reject) => {
            const script = document.createElement('script');
            script.src = TREND_SCRIPT;
            script.onload = () => resolve(window.BmsTrend);
            script.onerror = () => {
                trendLoading = null; // try again next time
                reject(new Error('trend.js could not be loaded'));
            };
            document.head.append(script);
        });
    }
    return trendLoading;
}

async function openTrend(info) {
    try {
        (await loadTrendScript()).open(info);
    } catch {
        notice('The trend could not be loaded. Check your connection and try again.');
    }
}

// A short message at the bottom of the screen, for something a click needed that failed
function notice(text) {
    const box = h('div', 'point-notice', text);
    box.setAttribute('role', 'alert');
    document.body.append(box);
    setTimeout(() => box.remove(), 5000);
}

// ---- the Write window -----------------------------------------------------

// Pure helpers (no page needed)

function formatValue(value, units) {
    if (value === null || value === undefined) return '—';
    if (typeof value === 'boolean') return value ? 'On' : 'Off';
    const text =
        typeof value === 'number'
            ? value.toLocaleString(undefined, { maximumFractionDigits: 2 })
            : String(value);
    return units ? `${text} ${units}` : text;
}

function priorityLabel(p) {
    return p === 8 ? '8 (manual operator)' : String(p);
}

// What to send, from the form's raw inputs. {body} to send, or {error} to show.
// The server checks everything again; this just saves a round trip.
function writeBody({ kind, raw, priority, release }) {
    const base = { priority: Number(priority) };
    if (release) return { body: { ...base, release: true } };
    if (kind === 'binary') return { body: { ...base, value: raw === 'true' || raw === true } };

    const text = String(raw).trim();
    const n = Number(text);
    if (text === '' || !Number.isFinite(n)) return { error: 'Enter a number.' };
    if (kind === 'multistate' && (!Number.isInteger(n) || n < 1)) {
        return { error: 'Enter a state number: 1, 2, 3, ...' };
    }
    return { body: { ...base, value: n } };
}

function errorText(status, data) {
    if (status === 401) return 'Your session has expired. Sign in again.';
    const detail = data && data.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return detail.map((d) => d.msg ?? String(d)).join('; ');
    if (status === 403) return 'You do not have permission to write this point.';
    return `The write failed (HTTP ${status}).`;
}

function labelled(text, control, suffix) {
    const row = h('label', 'write-row');
    row.append(h('span', 'write-label', text), control);
    if (suffix) row.append(h('span', 'write-suffix', suffix));
    return row;
}

function openWriteDialog(info) {
    const kind = info.kind;
    const dialog = h('dialog', 'write-dialog');
    const form = h('form');

    // the value control depends on the kind of point
    let control;
    if (Array.isArray(info.states) && info.states.length > 0) {
        // the point has state text: choose by name
        control = h('select');
        for (const state of info.states) {
            const option = h('option', '', state.text);
            option.value = String(state.value); // "true" or "false" for binary, "1", "2" ... for an enum
            option.selected = state.value === info.value;
            control.append(option);
        }
    } else if (kind === 'binary') {
        control = h('select');
        for (const [value, text] of [['true', 'On'], ['false', 'Off']]) {
            const option = h('option', '', text);
            option.value = value;
            control.append(option);
        }
    } else {
        control = h('input');
        control.type = 'number';
        control.required = true;
        control.step = kind === 'multistate' ? '1' : 'any';
        if (kind === 'multistate') control.min = '1';
        if (info.minimum !== null && info.minimum !== undefined) control.min = String(info.minimum);
        if (info.maximum !== null && info.maximum !== undefined) control.max = String(info.maximum);
    }
    control.setAttribute('aria-label', 'New value');

    const priority = h('select');
    for (const p of info.priorities ?? [info.priority]) {
        const option = h('option', '', priorityLabel(p));
        option.value = String(p);
        option.selected = p === info.priority;
        priority.append(option);
    }

    const message = h('p', 'write-message');
    message.setAttribute('role', 'status');
    const say = (text, tone) => {
        message.textContent = text;
        message.className = `write-message ${tone ?? ''}`.trim();
    };

    const release = h('button', 'write-button', 'Release');
    release.type = 'button';
    release.title = 'Give up this priority so the point returns to automatic control';
    const cancel = h('button', 'write-button', 'Cancel');
    cancel.type = 'button';
    const submit = h('button', 'write-button primary', 'Write');
    submit.type = 'submit';
    const buttons = h('div', 'write-buttons');
    buttons.append(release, cancel, submit);

    form.append(
        h('h2', '', `Write ${info.label ?? `point ${info.point_id}`}`),
        h('p', 'write-current', `Current value: ${info.text || formatValue(info.value, info.units)}`),
        labelled('New value', control, kind === 'analog' ? info.units : null),
        labelled('Priority', priority),
        message,
        buttons,
    );
    dialog.append(form);

    let finished = false;
    const setBusy = (busy) => {
        for (const c of form.querySelectorAll('input, select, button')) c.disabled = busy;
    };

    async function send(isRelease) {
        const { body, error } = writeBody({
            kind,
            raw: control.value,
            priority: priority.value,
            release: isRelease,
        });
        if (error) return say(error, 'error');

        setBusy(true);
        say('Writing…');
        try {
            const res = await fetch(WRITE_URL(info.point_id), {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
                body: JSON.stringify(body),
            });
            const data = await res.json().catch(() => null);
            if (!res.ok) {
                say(errorText(res.status, data), 'error');
            } else if (data.confirmed) {
                say(data.message, 'ok');
                finished = true;
                setTimeout(() => dialog.close(), 1500);
            } else {
                say(data.message, 'warn'); // sent, but it did not read back as written
            }
        } catch {
            say('Could not reach the server.', 'error');
        } finally {
            if (!finished) setBusy(false);
        }
    }

    form.addEventListener('submit', (e) => {
        e.preventDefault();
        send(false);
    });
    release.addEventListener('click', () => send(true));
    cancel.addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => dialog.remove());

    document.body.append(dialog);
    dialog.showModal();
    control.focus();
}
