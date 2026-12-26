// graphic.js
//
// 1. Places every element that has x and y attributes.
// 2. Keeps every <point id="..."> tag up to date with live values from the
//    server's Server-Sent Events stream (/api/stream/points). Points whose
//    alarm is active get the "alarm" class, which graphic.css draws in red.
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

// Map of point id -> list of <point> elements (a point may appear more than once)
function collectPoints() {
    const points = new Map();
    for (const el of document.querySelectorAll('point[id]')) {
        if (!points.has(el.id)) points.set(el.id, []);
        points.get(el.id).push(el);
        show(el, null);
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
                if ('value' in point) show(el, point.value);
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

function simulate(points) {
    document.body.classList.add('sim');
    setInterval(() => {
        for (const [id, els] of points) {
            const value = 50 + 20 * Math.sin(Date.now() / 4000 + id.length);
            els.forEach((el) => {
                show(el, value);
                setAlarm(el, value > 65);
            });
        }
    }, 1000);
}
