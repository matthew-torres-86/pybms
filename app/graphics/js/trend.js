// trend.js
//
// The Trend window: a line chart of the values recorded for a point.
//
// graphic.js loads this file the first time someone chooses "Trend" from a point's
// menu, so a graphic that never shows a trend never downloads it. It then calls
// BmsTrend.open(info), where info is the menu's answer for the point.
//
//   * Range: quick choices (last hour ... last month, Today, Yesterday, This week ...)
//     or a custom start and end. Days, weeks and months are the viewer's own, in the
//     browser's time zone; weeks start on Monday (WEEK_STARTS_ON).
//   * Up to a week is shown sample by sample. Longer ranges are summarised by the
//     server (average, lowest, highest per stretch) so a month is still one screenful.
//   * A gap in the data (a device offline) is drawn as a gap, not joined by a line.
//   * On/off and multistate points are drawn as steps, with their state names on the axis.
//   * Point at the chart (or use the arrow keys) to read a value.
//
// Everything that decides something (ranges, scales, ticks, gaps) is a plain function
// with no page needed, so it can be tested on its own. No libraries are used.

(function (root) {
    'use strict';

    // ---- settings ------------------------------------------------------------------

    const RAW_MAX_SPAN_S = 7 * 86400; // up to this long, ask for every sample
    const RAW_LIMIT = 5000; // the most samples asked for at once (the server's own default)
    const TARGET_BUCKETS = 500; // longer ranges are summarised into about this many stretches
    const BUCKET_STEPS_S = [60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800];
    const MAX_RANGE_MS = 5 * 366 * 86400e3;
    const MIN_RANGE_MS = 60e3;
    const WEEK_STARTS_ON = 1; // 1 = Monday, 0 = Sunday
    const DEFAULT_PRESET = '24h';
    const SVG = 'http://www.w3.org/2000/svg';

    const trendUrl = (id) => `/api/points/${encodeURIComponent(id)}/trend`;
    const samplesUrl = (id) => `${trendUrl(id)}/samples`;

    // ---- time ranges (pure) ----------------------------------------------------------

    const PRESETS = [
        { id: '1h', label: 'Last hour' },
        { id: '6h', label: 'Last 6 hours' },
        { id: '24h', label: 'Last 24 hours' },
        { id: 'today', label: 'Today' },
        { id: 'yesterday', label: 'Yesterday' },
        { id: '7d', label: 'Last 7 days' },
        { id: 'week', label: 'This week' },
        { id: 'lastweek', label: 'Last week' },
        { id: '30d', label: 'Last 30 days' },
        { id: 'month', label: 'This month' },
        { id: 'lastmonth', label: 'Last month' },
        { id: 'custom', label: 'Custom range…' },
    ];

    const ROLLING_MS = { '1h': 3600e3, '6h': 6 * 3600e3, '24h': 86400e3, '7d': 7 * 86400e3, '30d': 30 * 86400e3 };

    // Calendar arithmetic is done in local time, by date, so a day with a clock change in it
    // is 23 or 25 hours long, as it really is.
    const startOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
    const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
    const startOfWeek = (d) => addDays(startOfDay(d), -((d.getDay() - WEEK_STARTS_ON + 7) % 7));
    const startOfMonth = (d, offset = 0) => new Date(d.getFullYear(), d.getMonth() + offset, 1);

    // {start, end} for a quick choice. `end` is exclusive. Rolling choices end now; calendar
    // ones cover the whole day, week or month, so the axis shows it all even if it is half over.
    function presetRange(id, now = new Date()) {
        if (ROLLING_MS[id]) return { start: new Date(now.getTime() - ROLLING_MS[id]), end: new Date(now.getTime()) };
        const today = startOfDay(now);
        switch (id) {
            case 'today': return { start: today, end: addDays(today, 1) };
            case 'yesterday': return { start: addDays(today, -1), end: today };
            case 'week': return { start: startOfWeek(now), end: addDays(startOfWeek(now), 7) };
            case 'lastweek': return { start: addDays(startOfWeek(now), -7), end: startOfWeek(now) };
            case 'month': return { start: startOfMonth(now), end: startOfMonth(now, 1) };
            case 'lastmonth': return { start: startOfMonth(now, -1), end: startOfMonth(now) };
            default: return null;
        }
    }

    const pad = (n) => String(n).padStart(2, '0');

    // What <input type="datetime-local"> holds: "2026-12-31T08:30", in local time.
    function formatLocalInput(d) {
        return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
    }

    function parseLocalInput(text) {
        const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?$/.exec(String(text ?? '').trim());
        if (!m) return null;
        const [y, mo, d, h, mi, s] = m.slice(1).map((part) => (part === undefined ? 0 : Number(part)));
        const date = new Date(y, mo - 1, d, h, mi, s);
        // 31 February would silently become 3 March: refuse it
        const same = date.getFullYear() === y && date.getMonth() === mo - 1 && date.getDate() === d && date.getHours() === h;
        return same ? date : null;
    }

    // An error message, or null if the range is fine.
    function checkRange(start, end) {
        if (!(start instanceof Date) || !(end instanceof Date) || isNaN(start) || isNaN(end)) {
            return 'Enter both a start and an end.';
        }
        if (end - start < MIN_RANGE_MS) return 'The end must be at least a minute after the start.';
        if (end - start > MAX_RANGE_MS) return 'Choose a range of 5 years or less.';
        return null;
    }

    // ---- what to ask the server for (pure) ---------------------------------------------

    function niceBucket(secondsPerBucket) {
        return BUCKET_STEPS_S.find((s) => s >= secondsPerBucket) ?? BUCKET_STEPS_S[BUCKET_STEPS_S.length - 1];
    }

    // {mode: 'raw'} up to a week; longer ranges are summarised: {mode: 'buckets', bucket_s}.
    // An on/off or multistate point is always asked for sample by sample (its samples are its
    // changes, few even over a year, and an average of states means little); only if that is
    // still too many does the caller ask again with forceBuckets.
    function planRequest(startMs, endMs, forceBuckets = false, preferRaw = false) {
        const span = (endMs - startMs) / 1000;
        if (!forceBuckets && (preferRaw || span <= RAW_MAX_SPAN_S)) return { mode: 'raw' };
        return { mode: 'buckets', bucket_s: niceBucket(span / TARGET_BUCKETS) };
    }

    function samplesQuery(plan, start, end) {
        const query = { start: start.toISOString(), end: end.toISOString() };
        if (plan.mode === 'raw') query.limit = String(RAW_LIMIT);
        else query.bucket_s = String(plan.bucket_s);
        return new URLSearchParams(query).toString();
    }

    // ---- the data, shaped for drawing (pure) ---------------------------------------------

    // The server's answer as parallel arrays. t is the time each value is drawn at (a
    // bucket's middle); v the value (a bucket's average); lo, hi and n (a bucket's lowest,
    // highest and sample count) are null for raw samples.
    function normalize(data) {
        const rows = [];
        const carried = data.before ? { t: Date.parse(data.before.time), v: data.before.value } : null;
        const before = carried && !isNaN(carried.t) ? carried : null; // the newest sample ahead of the range
        if (Array.isArray(data.buckets)) {
            const width = (data.bucket_s ?? 0) * 1000;
            for (const b of data.buckets) {
                const time = Date.parse(b.time);
                if (!isNaN(time)) rows.push({ t: time + width / 2, v: b.avg, lo: b.min, hi: b.max, n: b.count });
            }
            return { bucketed: true, bucketMs: width, before, t: rows.map((r) => r.t), v: rows.map((r) => r.v), lo: rows.map((r) => r.lo), hi: rows.map((r) => r.hi), n: rows.map((r) => r.n) };
        }
        for (const s of data.samples ?? []) {
            const time = Date.parse(s.time);
            if (!isNaN(time)) rows.push({ t: time, v: s.value });
        }
        return { bucketed: false, bucketMs: 0, before, t: rows.map((r) => r.t), v: rows.map((r) => r.v), lo: null, hi: null, n: null };
    }

    // {count, min, max, avg, last} of what is on the chart, or null if nothing is.
    function summarize(series) {
        const size = series.v.length;
        if (size === 0) return null;
        let min = Infinity, max = -Infinity, sum = 0, count = 0;
        for (let i = 0; i < size; i++) {
            const weight = series.n ? series.n[i] : 1;
            min = Math.min(min, series.lo ? series.lo[i] : series.v[i]);
            max = Math.max(max, series.hi ? series.hi[i] : series.v[i]);
            sum += series.v[i] * weight;
            count += weight;
        }
        return { count, min, max, avg: sum / count, last: series.v[size - 1] };
    }

    // A gap longer than this is left blank. With a schedule (interval_s) a sample is due every
    // interval, so 2.5 intervals without one means the point was not being read. Without one
    // (change of value only) a long quiet stretch is normal, so nothing is ever a gap.
    function gapMs(config, series) {
        const interval = config && config.interval_s;
        if (!interval) return Infinity;
        return Math.max(2.5 * interval * 1000, series.bucketed ? 1.5 * series.bucketMs : 0);
    }

    // A point recorded only when it CHANGES leaves quiet stretches with no samples, and in those
    // the value is the last one recorded. So: the sample from before the range is carried in to
    // the start, and the latest is held out to now (or the end of the range, if that is past).
    // {from: {t, v} | null, until: {t, v} | null}, or null when there is nothing to hold.
    // Not for a scheduled trend (a missing sample there is a gap), nor a summary, nor a trend
    // that is switched off (nothing is being recorded, so nothing can be said about now).
    function holdFor(config, enabled, series, startMs, endMs, nowMs) {
        if (!config || config.interval_s || series.bucketed) return null;
        const from = series.before ? { t: startMs, v: series.before.v } : null;
        const count = series.t.length;
        const last = count ? { t: series.t[count - 1], v: series.v[count - 1] } : from;
        const reach = enabled === false ? null : Math.min(endMs, nowMs);
        const until = last && reach !== null && reach > last.t ? { t: reach, v: last.v } : null;
        return from || until ? { from, until } : null;
    }

    // Indexes of unbroken stretches: [[from, to), ...]
    function splitRuns(times, maxGap) {
        const runs = [];
        let from = 0;
        for (let i = 1; i <= times.length; i++) {
            if (i === times.length || times[i] - times[i - 1] > maxGap) {
                if (i > from) runs.push([from, i]);
                from = i;
            }
        }
        return runs;
    }

    // The index of the time closest to ms (times is sorted), or -1 if there are none.
    function nearestIndex(times, ms) {
        if (times.length === 0) return -1;
        let lo = 0, hi = times.length - 1;
        while (lo < hi) {
            const mid = (lo + hi) >> 1;
            if (times[mid] < ms) lo = mid + 1;
            else hi = mid;
        }
        return lo > 0 && ms - times[lo - 1] <= times[lo] - ms ? lo - 1 : lo;
    }

    // ---- axes (pure) ---------------------------------------------------------------------

    function decimalsFor(step) {
        let d = 0;
        while (d < 8 && Math.abs(step * 10 ** d - Math.round(step * 10 ** d)) > 1e-9) d++;
        return d;
    }

    function niceStep(range, count) {
        const raw = range / count;
        const magnitude = 10 ** Math.floor(Math.log10(raw));
        const f = raw / magnitude;
        return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * magnitude;
    }

    // Round-number ticks that cover lo..hi: {ticks, lo, hi, step, decimals}. lo and hi are
    // widened to the first and last tick.
    function niceTicks(lo, hi, maxTicks = 6) {
        if (!(hi > lo)) {
            const pad1 = Math.abs(lo) > 1 ? Math.abs(lo) * 0.05 : 1;
            lo -= pad1;
            hi += pad1;
        }
        const step = niceStep(hi - lo, Math.max(1, maxTicks - 1));
        const decimals = decimalsFor(step);
        const first = Math.floor(lo / step + 1e-9);
        const last = Math.ceil(hi / step - 1e-9);
        const ticks = [];
        for (let i = first; i <= last; i++) ticks.push(Number((i * step).toFixed(decimals)));
        return { ticks, lo: ticks[0], hi: ticks[ticks.length - 1], step, decimals };
    }

    function formatNumber(v, decimals = 2) {
        return Number(v).toLocaleString(undefined, { maximumFractionDigits: decimals });
    }

    function withUnits(text, units) {
        return units ? `${text} ${units}` : text;
    }

    // The words for a state number, if the point has state names; otherwise the number.
    function stateText(value, states, kind) {
        const n = Math.round(value);
        const hit = (states ?? []).find((s) => Number(s.value) === n);
        if (hit) return hit.text;
        if (kind === 'binary') return n ? 'On' : 'Off';
        return String(n);
    }

    const isDiscrete = (kind) => kind === 'binary' || kind === 'multistate';

    // The vertical scale: {lo, hi, ticks: [{v, label}]}.
    function yDomain(series, { kind, states, maxTicks = 6, extra = [] }) {
        let lo = Infinity, hi = -Infinity;
        for (const v of extra) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
        for (let i = 0; i < series.v.length; i++) {
            lo = Math.min(lo, series.lo ? series.lo[i] : series.v[i]);
            hi = Math.max(hi, series.hi ? series.hi[i] : series.v[i]);
        }

        if (isDiscrete(kind)) {
            // one tick per state, so the chart says "Running" and "Stopped", not 0 and 1
            const all = (states ?? []).map((s) => Number(s.value));
            if (kind === 'binary') all.push(0, 1); // both states are always shown
            if (isFinite(lo)) all.push(Math.floor(lo), Math.ceil(hi));
            if (all.length === 0) all.push(0, 1);
            const low = Math.min(...all), high = Math.max(...all); // a multistate axis runs over its own states: no forced zero
            const values = [];
            for (let v = Math.ceil(low); v <= Math.floor(high); v++) values.push(v);
            const stride = Math.ceil(values.length / maxTicks);
            const shown = values.filter((_, i) => i % stride === 0);
            return { lo: low - 0.4, hi: high + 0.4, ticks: shown.map((v) => ({ v, label: stateText(v, states, kind) })) };
        }

        if (!isFinite(lo)) ({ lo, hi } = { lo: 0, hi: 1 });
        const margin = (hi - lo) * 0.06;
        const nice = niceTicks(lo - margin, hi + margin, maxTicks);
        return { lo: nice.lo, hi: nice.hi, ticks: nice.ticks.map((v) => ({ v, label: formatNumber(v, nice.decimals) })) };
    }

    const LADDER = [
        { unit: 'min', n: 1 }, { unit: 'min', n: 5 }, { unit: 'min', n: 10 }, { unit: 'min', n: 15 }, { unit: 'min', n: 30 },
        { unit: 'hour', n: 1 }, { unit: 'hour', n: 2 }, { unit: 'hour', n: 3 }, { unit: 'hour', n: 6 }, { unit: 'hour', n: 12 },
        { unit: 'day', n: 1 }, { unit: 'day', n: 2 }, { unit: 'day', n: 7 },
        { unit: 'month', n: 1 }, { unit: 'month', n: 3 }, { unit: 'month', n: 6 },
        { unit: 'year', n: 1 },
    ];
    const UNIT_MS = { min: 60e3, hour: 3600e3, day: 86400e3, month: 30.44 * 86400e3, year: 365.25 * 86400e3 };

    // The ticks for one step of the ladder, on the viewer's own clock
    function ticksFor(step, startMs, endMs) {
        const start = new Date(startMs);
        const ticks = [];
        const add = (date) => {
            const t = date.getTime();
            if (t >= startMs && t <= endMs && (ticks.length === 0 || t > ticks[ticks.length - 1])) ticks.push(t);
        };

        if (step.unit === 'min' || step.unit === 'hour') {
            const minutes = step.unit === 'min' ? step.n : step.n * 60;
            const [y, m, d] = [start.getFullYear(), start.getMonth(), start.getDate()];
            const first = Math.max(0, Math.floor((startMs - new Date(y, m, d).getTime()) / 60e3 / minutes) - 1);
            for (let k = first; k < first + 5000; k++) {
                const date = new Date(y, m, d, 0, k * minutes);
                if (date.getTime() > endMs) break;
                add(date);
            }
        } else if (step.unit === 'day') {
            const base = step.n === 7 ? startOfWeek(start) : startOfDay(start);
            for (let k = 0; k < 5000; k++) {
                const date = new Date(base.getFullYear(), base.getMonth(), base.getDate() + k * step.n);
                if (date.getTime() > endMs) break;
                add(date);
            }
        } else if (step.unit === 'month') {
            const first = Math.floor(start.getMonth() / step.n) * step.n;
            for (let k = 0; k < 5000; k++) {
                const date = new Date(start.getFullYear(), first + k * step.n, 1);
                if (date.getTime() > endMs) break;
                add(date);
            }
        } else {
            for (let k = 0; k < 500; k++) {
                const date = new Date(start.getFullYear() + k, 0, 1);
                if (date.getTime() > endMs) break;
                add(date);
            }
        }
        return ticks;
    }

    // Where to put the labels along the bottom: {step, ticks: [ms ...]}. Ticks are on the
    // viewer's own clock: whole hours, midnights, the first of the month. The step is the
    // coarsest round one that keeps to maxTicks. But a range can hold no month start, say, so
    // if that gives fewer than two ticks a finer step is tried (a chart with no labels is no
    // use), as long as it does not crowd the axis. If nothing suits, the two ends are labelled.
    function timeTicks(startMs, endMs, maxTicks = 8) {
        const span = endMs - startMs;
        let index = LADDER.findIndex((s) => span / (s.n * UNIT_MS[s.unit]) <= maxTicks);
        if (index < 0) index = LADDER.length - 1;
        for (let i = index; i >= 0; i--) {
            const ticks = ticksFor(LADDER[i], startMs, endMs);
            if (ticks.length >= 2 && ticks.length <= maxTicks + 3) return { step: LADDER[i], ticks };
        }
        return { step: LADDER[0], ticks: [startMs, endMs] };
    }

    function isMidnight(ms) {
        const d = new Date(ms);
        return d.getHours() === 0 && d.getMinutes() === 0;
    }

    function tickLabel(ms, step, spanMs, locale) {
        const d = new Date(ms);
        if (step.unit === 'min' || step.unit === 'hour') {
            if (isMidnight(ms) && spanMs > 86400e3) return d.toLocaleDateString(locale, { weekday: 'short', day: 'numeric' });
            return d.toLocaleTimeString(locale, { hour: 'numeric', minute: '2-digit' });
        }
        if (step.unit === 'day') {
            return d.toLocaleDateString(locale, spanMs > 15 * 86400e3 ? { month: 'short', day: 'numeric' } : { weekday: 'short', day: 'numeric' });
        }
        if (step.unit === 'month') {
            return d.toLocaleDateString(locale, d.getMonth() === 0 ? { month: 'short', year: 'numeric' } : { month: 'short' });
        }
        return d.toLocaleDateString(locale, { year: 'numeric' });
    }

    function formatMoment(ms, locale) {
        return new Date(ms).toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short' });
    }

    // ---- the chart's shape (pure) ------------------------------------------------------------

    const f1 = (n) => (Math.round(n * 10) / 10).toString();

    function linePath(runs, xs, ys) {
        return runs.map(([from, to]) => {
            if (to - from === 1) return `M${f1(xs[from])} ${f1(ys[from])}h0.01`; // one sample alone: a dot
            let d = `M${f1(xs[from])} ${f1(ys[from])}`;
            for (let i = from + 1; i < to; i++) d += `L${f1(xs[i])} ${f1(ys[i])}`;
            return d;
        });
    }

    // Step after: the value holds until the next sample. Right for on/off and states.
    function stepPath(runs, xs, ys) {
        return runs.map(([from, to]) => {
            if (to - from === 1) return `M${f1(xs[from])} ${f1(ys[from])}h0.01`;
            let d = `M${f1(xs[from])} ${f1(ys[from])}`;
            for (let i = from + 1; i < to; i++) d += `H${f1(xs[i])}V${f1(ys[i])}`;
            return d;
        });
    }

    // The shaded band between each stretch's lowest and highest value.
    function bandPath(runs, xs, yHi, yLo) {
        return runs.filter(([from, to]) => to - from > 1).map(([from, to]) => {
            let d = `M${f1(xs[from])} ${f1(yHi[from])}`;
            for (let i = from + 1; i < to; i++) d += `L${f1(xs[i])} ${f1(yHi[i])}`;
            for (let i = to - 1; i >= from; i--) d += `L${f1(xs[i])} ${f1(yLo[i])}`;
            return `${d}Z`;
        });
    }

    // Everything needed to draw, as numbers and strings. cfg: {width, height, startMs, endMs,
    // kind, states, gap (ms), locale, hold}. `hold` (see holdFor) adds points to the LINE only:
    // xs and ys are the real samples, which is what hovering and the keyboard move between.
    function layoutChart(series, cfg) {
        const { width, height, startMs, endMs, kind, states } = cfg;
        const hold = cfg.hold || {};
        const heldPoints = [hold.from, hold.until].filter(Boolean);
        const domain = yDomain(series, { kind, states, maxTicks: Math.max(2, Math.floor((height - 50) / 42)), extra: heldPoints.map((p) => p.v) });
        const longest = Math.max(1, ...domain.ticks.map((t) => t.label.length));
        const left = Math.min(150, 20 + 7 * longest);
        const plot = { x0: left, x1: width - 16, y0: 22, y1: height - 30 };

        const xOf = (ms) => plot.x0 + ((ms - startMs) / (endMs - startMs)) * (plot.x1 - plot.x0);
        const yOf = (v) => plot.y1 - ((v - domain.lo) / (domain.hi - domain.lo)) * (plot.y1 - plot.y0);

        const { step, ticks } = timeTicks(startMs, endMs, Math.max(2, Math.floor((plot.x1 - plot.x0) / 90)));
        const xs = series.t.map(xOf);
        const ys = series.v.map(yOf);
        const lineT = [...(hold.from ? [hold.from.t] : []), ...series.t, ...(hold.until ? [hold.until.t] : [])];
        const lineV = [...(hold.from ? [hold.from.v] : []), ...series.v, ...(hold.until ? [hold.until.v] : [])];
        const runs = splitRuns(lineT, cfg.gap ?? Infinity);

        return {
            width, height, plot, domain, xOf, yOf,
            xTicks: ticks.map((t) => ({ x: xOf(t), label: tickLabel(t, step, endMs - startMs, cfg.locale), major: isMidnight(t) })),
            yTicks: domain.ticks.map((t) => ({ y: yOf(t.v), label: t.label })),
            xs, ys,
            line: (isDiscrete(kind) ? stepPath : linePath)(runs, lineT.map(xOf), lineV.map(yOf)),
            band: series.bucketed ? bandPath(runs, xs, series.hi.map(yOf), series.lo.map(yOf)) : [],
        };
    }

    // ---- words for the page (pure) ---------------------------------------------------------------

    function errorText(status, data) {
        if (status === 401) return 'Your session has expired. Sign in again.';
        if (status === 404) return 'This point is not trended.';
        const detail = data && data.detail;
        if (typeof detail === 'string') return detail;
        if (Array.isArray(detail)) return detail.map((d) => d.msg ?? String(d)).join('; ');
        return `The trend could not be loaded (HTTP ${status}).`;
    }

    // What the pointer is over: {time, value, range} as text.
    function hoverText(series, i, { units, kind, states, locale }) {
        const when = series.bucketed
            ? `${formatMoment(series.t[i] - series.bucketMs / 2, locale)} – ${new Date(series.t[i] + series.bucketMs / 2).toLocaleTimeString(locale, { hour: 'numeric', minute: '2-digit' })}`
            : formatMoment(series.t[i], locale);
        const discrete = isDiscrete(kind);
        if (discrete && series.bucketed) {
            // an average of states is not a state: say what it means
            const value = kind === 'binary'
                ? `${stateText(1, states, kind)} ${Math.round(series.v[i] * 100)}% of the time`
                : `Average state ${formatNumber(series.v[i], 1)}`;
            return { when, value, range: `${series.n[i]} samples` };
        }
        const value = discrete ? stateText(series.v[i], states, kind) : withUnits(formatNumber(series.v[i]), units);
        const range = series.bucketed ? `${formatNumber(series.lo[i])} to ${formatNumber(series.hi[i])} (${series.n[i]} samples)` : '';
        return { when, value, range };
    }

    // ---- the window ------------------------------------------------------------------------------

    function h(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function svg(tag, attrs = {}) {
        const node = document.createElementNS(SVG, tag);
        for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
        return node;
    }

    let clipCounter = 0;

    function drawSvg(model, series, cfg, label) {
        const { width, height, plot } = model;
        const root = svg('svg', { viewBox: `0 0 ${width} ${height}`, width, height, class: 'trend-svg', role: 'img', 'aria-label': label });
        const clipId = `trend-clip-${++clipCounter}`;
        const clip = svg('clipPath', { id: clipId });
        clip.append(svg('rect', { x: plot.x0, y: plot.y0, width: plot.x1 - plot.x0, height: plot.y1 - plot.y0 }));
        const defs = svg('defs');
        defs.append(clip);
        root.append(defs);

        const grid = svg('g', { class: 'trend-grid' });
        for (const t of model.yTicks) grid.append(svg('line', { x1: plot.x0, x2: plot.x1, y1: t.y, y2: t.y }));
        for (const t of model.xTicks) grid.append(svg('line', { x1: t.x, x2: t.x, y1: plot.y0, y2: plot.y1, class: t.major ? 'major' : '' }));
        root.append(grid);

        const axis = svg('g', { class: 'trend-axis' });
        for (const t of model.yTicks) {
            const text = svg('text', { x: plot.x0 - 8, y: t.y + 4, 'text-anchor': 'end' });
            text.textContent = t.label;
            axis.append(text);
        }
        for (const t of model.xTicks) {
            const anchor = t.x > plot.x1 - 30 ? 'end' : 'middle'; // a label centred on the right-hand end would be cut off
            const text = svg('text', { x: t.x, y: plot.y1 + 18, 'text-anchor': anchor, class: t.major ? 'major' : '' });
            text.textContent = t.label;
            axis.append(text);
        }
        if (cfg.units && !isDiscrete(cfg.kind)) {
            const units = svg('text', { x: plot.x0 - 8, y: plot.y0 - 8, 'text-anchor': 'end', class: 'trend-units' });
            units.textContent = cfg.units;
            axis.append(units);
        }
        root.append(axis);

        const data = svg('g', { 'clip-path': `url(#${clipId})` });
        for (const d of model.band) data.append(svg('path', { d, class: 'trend-band' }));
        for (const d of model.line) data.append(svg('path', { d, class: 'trend-line' }));
        root.append(data);

        const cursor = svg('g', { class: 'trend-cursor', visibility: 'hidden' });
        cursor.append(svg('line', { y1: plot.y0, y2: plot.y1 }), svg('circle', { r: 4 }));
        root.append(cursor);

        const overlay = svg('rect', { x: plot.x0, y: plot.y0, width: plot.x1 - plot.x0, height: plot.y1 - plot.y0, class: 'trend-overlay', tabindex: 0 });
        root.append(overlay);
        return { root, overlay, cursor };
    }

    function open(info) {
        const pointId = info.point_id;
        const dialog = h('dialog', 'trend-dialog');
        const titleId = `trend-title-${pointId}`;
        dialog.setAttribute('aria-labelledby', titleId);

        const title = h('h2', 'trend-title', info.label ?? `Point ${pointId}`);
        title.id = titleId;
        const closeButton = h('button', 'trend-button', 'Close');
        closeButton.type = 'button';
        const head = h('div', 'trend-head');
        head.append(title, closeButton);
        const sub = h('p', 'trend-sub', '');

        // the range choosers
        const select = h('select', 'trend-select');
        for (const p of PRESETS) {
            const option = h('option', undefined, p.label);
            option.value = p.id;
            select.append(option);
        }
        select.value = DEFAULT_PRESET;
        const rangeLabel = h('label', 'trend-field');
        rangeLabel.append(h('span', 'trend-label', 'Range'), select);

        const refresh = h('button', 'trend-button', 'Refresh');
        refresh.type = 'button';

        const custom = h('form', 'trend-custom');
        custom.hidden = true;
        const fromInput = h('input');
        fromInput.type = 'datetime-local';
        const toInput = h('input');
        toInput.type = 'datetime-local';
        const apply = h('button', 'trend-button primary', 'Apply');
        apply.type = 'submit';
        const fromLabel = h('label', 'trend-field');
        fromLabel.append(h('span', 'trend-label', 'From'), fromInput);
        const toLabel = h('label', 'trend-field');
        toLabel.append(h('span', 'trend-label', 'To'), toInput);
        custom.append(fromLabel, toLabel, apply);

        const controls = h('div', 'trend-controls');
        controls.append(rangeLabel, custom, refresh);

        const chart = h('div', 'trend-chart');
        const stats = h('p', 'trend-stats');
        const status = h('p', 'trend-status');
        status.setAttribute('role', 'status');
        dialog.append(head, sub, controls, chart, stats, status);

        // ---- state ----
        let detail = null; // the trend's description, from the server
        let range = presetRange(DEFAULT_PRESET); // {start, end}
        let preset = DEFAULT_PRESET;
        let series = null; // what is on the chart
        let summary = '';
        let cursorAt = -1;
        let serial = 0; // so an answer to an earlier request is ignored
        let controller = null;
        let drawn = null; // {model, overlay, cursor, tip, cfg}

        const say = (text, tone) => {
            status.textContent = text ?? '';
            status.className = `trend-status ${tone ?? ''}`.trim();
        };

        const view = () => ({
            kind: detail ? detail.kind : info.kind,
            states: detail ? detail.states : info.states,
            units: (detail && detail.units) || info.units,
            locale: undefined,
        });

        async function getJson(url, signal) {
            const res = await fetch(url, { credentials: 'same-origin', headers: { Accept: 'application/json' }, signal });
            let data = null;
            try {
                data = await res.json();
            } catch {
                /* no body */
            }
            return { ok: res.ok, status: res.status, data };
        }

        function describeTrend() {
            if (!detail) return;
            const parts = [];
            if (detail.enabled === false) parts.push('Recording is turned off; this is what was recorded before.');
            else if (detail.schedule) parts.push(`Recorded ${detail.schedule}.`);
            if (detail.first_sample) parts.push(`Data since ${formatMoment(Date.parse(detail.first_sample))}.`);
            sub.textContent = parts.join(' ');
            if (detail.label) title.textContent = detail.label;
        }

        async function load({ withDetail = false } = {}) {
            const mine = ++serial;
            if (controller) controller.abort();
            controller = typeof AbortController === 'function' ? new AbortController() : { abort() {}, signal: undefined };
            const signal = controller.signal;

            chart.setAttribute('aria-busy', 'true');
            say('Loading…');
            try {
                let plan = planRequest(range.start.getTime(), range.end.getTime());
                const wantDetail = withDetail || !detail;
                const [detailRes, samplesRes] = await Promise.all([
                    wantDetail ? getJson(trendUrl(pointId), signal) : Promise.resolve(null),
                    getJson(`${samplesUrl(pointId)}?${samplesQuery(plan, range.start, range.end)}`, signal),
                ]);
                if (mine !== serial) return;

                if (detailRes) {
                    if (!detailRes.ok) return fail(errorText(detailRes.status, detailRes.data));
                    detail = detailRes.data;
                    describeTrend();
                }
                if (!samplesRes.ok) return fail(errorText(samplesRes.status, samplesRes.data));

                let data = samplesRes.data;
                let note = '';
                if (data.truncated) {
                    // more samples than one request returns: ask for a summary instead
                    plan = planRequest(range.start.getTime(), range.end.getTime(), true);
                    const again = await getJson(`${samplesUrl(pointId)}?${samplesQuery(plan, range.start, range.end)}`, signal);
                    if (mine !== serial) return;
                    if (!again.ok) return fail(errorText(again.status, again.data));
                    data = again.data;
                    note = `This range has more than ${RAW_LIMIT.toLocaleString()} samples, so it is shown as a summary.`;
                }
                series = normalize(data);
                summary = note;
                cursorAt = -1;
                chart.setAttribute('aria-busy', 'false');
                draw();
            } catch (error) {
                if (mine !== serial || (error && error.name === 'AbortError')) return;
                fail('Could not reach the server.');
            }
        }

        function fail(message) {
            chart.setAttribute('aria-busy', 'false');
            chart.replaceChildren();
            stats.textContent = '';
            drawn = null;
            say(message, 'error');
        }

        function showEmpty() {
            chart.replaceChildren();
            drawn = null;
            const box = h('div', 'trend-empty', 'Nothing was recorded in this range.');
            if (detail && detail.last_sample) {
                const last = Date.parse(detail.last_sample);
                box.append(h('br'), `The latest sample is from ${formatMoment(last)}. `);
                const jump = h('button', 'trend-link', 'Show the latest data');
                jump.type = 'button';
                jump.addEventListener('click', () => {
                    const end = new Date(last + 60e3);
                    setRange({ start: new Date(end.getTime() - 86400e3), end }, 'custom');
                });
                box.append(jump);
            }
            chart.append(box);
            stats.textContent = '';
            say('');
        }

        function draw() {
            if (!series) return;
            if (series.t.length === 0) return showEmpty();

            const v = view();
            const width = Math.max(300, Math.min(1100, chart.clientWidth || 900));
            const height = Math.max(220, Math.min(420, Math.round(width * 0.42)));
            const cfg = {
                width, height, startMs: range.start.getTime(), endMs: range.end.getTime(),
                kind: v.kind, states: v.states, units: v.units, gap: gapMs(detail && detail.config, series), locale: v.locale,
            };
            const model = layoutChart(series, cfg);
            const total = summarize(series);
            const label = `Line chart of ${title.textContent}, ${formatMoment(cfg.startMs)} to ${formatMoment(cfg.endMs)}. `
                + (isDiscrete(v.kind) ? `Latest: ${stateText(total.last, v.states, v.kind)}.` : `Lowest ${withUnits(formatNumber(total.min), v.units)}, highest ${withUnits(formatNumber(total.max), v.units)}.`);
            const parts = drawSvg(model, series, cfg, label);

            const tip = h('div', 'trend-tip');
            tip.hidden = true;
            tip.setAttribute('role', 'presentation');
            chart.replaceChildren(parts.root, tip);
            drawn = { model, tip, cfg, ...parts };
            bindHover();

            renderStats(total, v);
            say(summary, summary ? 'warn' : '');
        }

        function renderStats(total, v) {
            stats.replaceChildren();
            const item = (name, text) => {
                const span = h('span', 'trend-stat');
                span.append(h('b', undefined, `${name} `), text);
                stats.append(span, ' '); // a real space too, so a screen reader does not run them together
            };
            if (isDiscrete(v.kind)) {
                item('Now', stateText(total.last, v.states, v.kind));
                item('Samples', total.count.toLocaleString());
            } else {
                item('Lowest', withUnits(formatNumber(total.min), v.units));
                item('Highest', withUnits(formatNumber(total.max), v.units));
                item('Average', withUnits(formatNumber(total.avg), v.units));
                item('Samples', total.count.toLocaleString());
            }
        }

        // ---- reading a value off the chart ----
        function showCursor(index) {
            if (!drawn || index < 0) return hideCursor();
            cursorAt = index;
            const { model, cursor, tip, cfg } = drawn;
            const x = model.xs[index], y = model.ys[index];
            cursor.setAttribute('visibility', 'visible');
            cursor.firstChild.setAttribute('x1', x);
            cursor.firstChild.setAttribute('x2', x);
            cursor.lastChild.setAttribute('cx', x);
            cursor.lastChild.setAttribute('cy', y);

            const text = hoverText(series, index, view());
            tip.replaceChildren(h('div', 'trend-tip-when', text.when), h('div', 'trend-tip-value', text.value));
            if (text.range) tip.append(h('div', 'trend-tip-range', text.range));
            tip.hidden = false;
            const box = drawn.root.getBoundingClientRect();
            const scale = box.width ? box.width / cfg.width : 1;
            const px = x * scale;
            tip.style.left = `${Math.round(px > box.width * 0.6 ? px - 12 : px + 12)}px`;
            tip.style.transform = px > box.width * 0.6 ? 'translateX(-100%)' : 'none';
            tip.style.top = `${Math.round(model.plot.y0 * scale)}px`;
        }

        function hideCursor() {
            cursorAt = -1;
            if (!drawn) return;
            drawn.cursor.setAttribute('visibility', 'hidden');
            drawn.tip.hidden = true;
        }

        function bindHover() {
            const { overlay, cfg } = drawn;
            overlay.addEventListener('pointermove', (event) => {
                const box = drawn.root.getBoundingClientRect();
                const scale = box.width ? cfg.width / box.width : 1;
                const x = (event.clientX - box.left) * scale;
                const ms = cfg.startMs + ((x - drawn.model.plot.x0) / (drawn.model.plot.x1 - drawn.model.plot.x0)) * (cfg.endMs - cfg.startMs);
                showCursor(nearestIndex(series.t, ms));
            });
            overlay.addEventListener('pointerleave', hideCursor);
            overlay.addEventListener('blur', hideCursor);
            overlay.addEventListener('keydown', (event) => {
                const last = series.t.length - 1;
                const moves = { ArrowLeft: cursorAt < 0 ? last : Math.max(0, cursorAt - 1), ArrowRight: cursorAt < 0 ? 0 : Math.min(last, cursorAt + 1), Home: 0, End: last };
                if (!(event.key in moves)) return;
                event.preventDefault();
                showCursor(moves[event.key]);
            });
        }

        // ---- choosing a range ----
        function setRange(next, presetId) {
            range = next;
            preset = presetId;
            select.value = presetId;
            custom.hidden = presetId !== 'custom';
            fromInput.value = formatLocalInput(next.start);
            toInput.value = formatLocalInput(next.end);
            return load();
        }

        select.addEventListener('change', () => {
            const id = select.value;
            if (id === 'custom') {
                // reveal the start and end, filled in with what is showing now
                preset = 'custom';
                custom.hidden = false;
                fromInput.value = formatLocalInput(range.start);
                toInput.value = formatLocalInput(range.end);
                return;
            }
            setRange(presetRange(id), id);
        });

        custom.addEventListener('submit', (event) => {
            event.preventDefault();
            const start = parseLocalInput(fromInput.value);
            const end = parseLocalInput(toInput.value);
            const problem = checkRange(start, end);
            if (problem) return say(problem, 'error');
            range = { start, end };
            preset = 'custom';
            load();
        });

        refresh.addEventListener('click', () => {
            // a rolling range moves with the clock; a chosen one stays where it is
            if (preset !== 'custom') range = presetRange(preset);
            load({ withDetail: true });
        });

        const onResize = () => { if (series) draw(); };
        window.addEventListener('resize', onResize);

        closeButton.addEventListener('click', () => dialog.close());
        dialog.addEventListener('click', (event) => {
            // a click on the dimmed area around the window closes it
            if (event.target !== dialog) return;
            const box = dialog.getBoundingClientRect();
            const outside = event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom;
            if (outside) dialog.close();
        });
        dialog.addEventListener('close', () => {
            serial++; // anything still on its way is ignored
            if (controller) controller.abort();
            window.removeEventListener('resize', onResize);
            dialog.remove();
        });

        document.body.append(dialog);
        dialog.showModal();
        fromInput.value = formatLocalInput(range.start);
        toInput.value = formatLocalInput(range.end);
        select.focus();
        return load({ withDetail: true });
    }

    const api = {
        open, PRESETS, presetRange, formatLocalInput, parseLocalInput, checkRange,
        niceBucket, planRequest, samplesQuery, normalize, summarize, gapMs, splitRuns, nearestIndex,
        niceTicks, yDomain, timeTicks, tickLabel, layoutChart, stateText, errorText, hoverText, formatNumber,
        linePath, stepPath, bandPath, WEEK_STARTS_ON, RAW_LIMIT, RAW_MAX_SPAN_S,
    };

    if (typeof module === 'object' && module.exports) module.exports = api;
    else root.BmsTrend = api;
})(typeof window !== 'undefined' ? window : globalThis);