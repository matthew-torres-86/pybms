// graphic.js
//
// 1. Places every element that has x and y attributes.
// 2. Keeps every <point id="..."> tag up to date with live values from the
//    server's Server-Sent Events stream (/api/stream/points). Points whose
//    alarm is active get the "alarm" class, which graphic.css draws in red.
// 3. Shows, inside every <boundimg point-id="..."> tag, the one child <img>
//    that matches the point's value: by position (false or 0 = first image,
//    true or 1 = second) or by each image's value-range (see "bound images" below).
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

function show(el, value) {
    const missing = value === null || value === undefined;
    el.classList.toggle('bad', missing);

    if (missing) {
        el.textContent = '—';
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
function render(el, value) {
    if (isBound(el)) showImage(el, value);
    else show(el, value);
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
                if ('value' in point) render(el, point.value);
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
