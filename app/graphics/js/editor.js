// editor.js
//
// Drag-and-drop editing of a graphic. The server adds this file only to the edit
// page (/graphics/_edit/<graphic>), and only for users allowed to edit graphics.
//
//   * Drag a point, image or bound image to move it. Its new x and y are saved to
//     the graphic's file when you let go. Positions snap to a 5 px grid; hold Alt
//     to place freely.
//   * Drag an item from the palette onto the page, or press its "Add" button, to
//     put a new one on the page.
//   * Select something and press Delete to remove it.
//
// Every movable element carries data-eid: its number on the page, stamped by the
// server. Each save also carries the file's version. If someone else changed the
// file since this page loaded, the server refuses and nothing is moved.
//
// This builds on graphic.js, which loads first (it uses h() and errorText()).

const EDITOR_GRID = 5; // pixels
const EDITOR_MAX = 20000; // the largest x or y the server accepts
const EDITOR_MIME = 'application/x-graphic-item';
const EDITOR_BASE = '/graphics/';
const EDITOR_DRAG_THRESHOLD = 3; // pixels a press must travel before it counts as a drag

let editorGraphic = ''; // "building-a/floor-2/ahu1"
let editorVersion = ''; // the file's version, kept current after every save
let editorCanvas = null; // the element x and y are measured from
let editorSelected = null;
let editorDrag = null; // the drag in progress, if any
let editorSaving = Promise.resolve(); // saves run one at a time, each using the version the last returned
let editorStatus = null; // the status line in the palette
const editorLists = { points: null, images: null }; // <datalist>s used by the bound-image window

// ---- pure helpers (no page needed) --------------------------------------------

function snapTo(value, free) {
    return free ? Math.round(value) : Math.round(value / EDITOR_GRID) * EDITOR_GRID;
}

function clampCoord(n) {
    return Math.min(EDITOR_MAX, Math.max(0, n));
}

// Where an element ends up after being dragged by (dx, dy) from its starting spot
function movedPosition(originX, originY, dx, dy, free) {
    return {
        x: clampCoord(snapTo(originX + dx, free)),
        y: clampCoord(snapTo(originY + dy, free)),
    };
}

// Where a drop landed, measured from the top-left of the page area
function dropPosition(clientX, clientY, rect, free) {
    return {
        x: clampCoord(snapTo(clientX - rect.left, free)),
        y: clampCoord(snapTo(clientY - rect.top, free)),
    };
}

// "12 — Supply fan" (a choice from the points list) -> 12
function pointFromChoice(text) {
    const match = /^\s*(\d+)\b/.exec(String(text));
    return match ? Number(match[1]) : null;
}

// The request for a new bound image, from the window's raw fields: {body} or {error}.
// The server checks everything again; this just saves a round trip.
function boundImageBody({ pointText, alt, height, rows, x, y }) {
    const pointId = pointFromChoice(pointText);
    if (pointId === null || pointId < 1) return { error: 'Choose a point from the list.' };

    const images = rows
        .map((row) => ({ src: String(row.src).trim(), range: String(row.range).trim() }))
        .filter((row) => row.src !== '');
    if (images.length === 0) return { error: 'Add at least one image.' };

    const body = {
        point_id: pointId,
        x,
        y,
        images: images.map((row) => (row.range ? { src: row.src, value_range: row.range } : { src: row.src })),
    };
    if (String(height).trim() !== '') {
        const n = Number(height);
        if (!Number.isInteger(n) || n < 1) return { error: 'Height must be a whole number of pixels.' };
        body.height = n;
    }
    if (String(alt).trim() !== '') body.alt = String(alt).trim();
    return { body };
}

function editorDebounce(fn, ms) {
    let timer = null;
    return () => {
        clearTimeout(timer);
        timer = setTimeout(fn, ms);
    };
}

// ---- talking to the server ------------------------------------------------------

function editorUrl(suffix) {
    const path = editorGraphic.split('/').map(encodeURIComponent).join('/');
    return `${EDITOR_BASE}${path}${suffix}`;
}

async function editorRequest(method, url, body) {
    try {
        const res = await fetch(url, {
            method,
            credentials: 'same-origin',
            headers: {
                Accept: 'application/json',
                ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
            },
            body: body === undefined ? undefined : JSON.stringify(body),
        });
        const data = await res.json().catch(() => null);
        return { ok: res.ok, status: res.status, data };
    } catch {
        return { ok: false, status: 0, data: { detail: 'Could not reach the server.' } };
    }
}

// A readable message for a failed request. The server's own explanation wins; an
// expired session and a dropped connection have wording of their own.
function editorError(res) {
    const hasDetail = res.data && res.data.detail !== undefined;
    if (res.status === 401 || hasDetail) return errorText(res.status, res.data);
    return `The server sent something unexpected (HTTP ${res.status || 'no response'}).`;
}

function editorSay(text, tone) {
    if (!editorStatus) return;
    editorStatus.textContent = text;
    editorStatus.className = `editor-status ${tone ?? ''}`.trim();
}

// Saves run one after another: a second drag waits for the first, so it is
// sent with the version the first one returned, not a stale one.
function editorQueue(task) {
    editorSaving = editorSaving.then(task).catch(() => {});
    return editorSaving;
}

// ---- selecting and moving ------------------------------------------------------------

function selectElement(el) {
    if (editorSelected) editorSelected.classList.remove('editor-selected');
    editorSelected = el;
    if (el) el.classList.add('editor-selected');
}

function applyPosition(el, x, y) {
    el.setAttribute('x', String(x));
    el.setAttribute('y', String(y));
    el.style.left = `${x}px`;
    el.style.top = `${y}px`;
}

function onEditorPointerDown(event) {
    if (event.button !== 0) return;
    const target = event.target instanceof Element ? event.target : null;
    const el = target ? target.closest('[data-eid]') : null;
    if (!el) {
        // a click on empty page deselects; a click in the palette or a window does not
        if (target && !target.closest('.editor-palette') && !target.closest('dialog')) selectElement(null);
        return;
    }
    event.preventDefault(); // no text selection, no native image drag
    selectElement(el);
    editorDrag = {
        el,
        id: event.pointerId,
        startX: event.clientX,
        startY: event.clientY,
        originX: Number(el.getAttribute('x')),
        originY: Number(el.getAttribute('y')),
        moved: false,
    };
    if (el.setPointerCapture) el.setPointerCapture(event.pointerId);
}

function onEditorPointerMove(event) {
    const drag = editorDrag;
    if (!drag || event.pointerId !== drag.id) return;
    const dx = event.clientX - drag.startX;
    const dy = event.clientY - drag.startY;
    if (!drag.moved && Math.hypot(dx, dy) < EDITOR_DRAG_THRESHOLD) return;
    drag.moved = true;
    const { x, y } = movedPosition(drag.originX, drag.originY, dx, dy, event.altKey);
    applyPosition(drag.el, x, y);
    editorSay(`x ${x}, y ${y}`);
}

function onEditorPointerUp(event) {
    const drag = editorDrag;
    if (!drag || event.pointerId !== drag.id) return;
    editorDrag = null;
    if (!drag.moved) return; // just a click: it selected the element
    const x = Number(drag.el.getAttribute('x'));
    const y = Number(drag.el.getAttribute('y'));
    if (x === drag.originX && y === drag.originY) {
        editorSay('');
        return;
    }
    editorQueue(() => editorSavePosition(drag.el, drag.originX, drag.originY, x, y));
}

function onEditorPointerCancel(event) {
    const drag = editorDrag;
    if (!drag || event.pointerId !== drag.id) return;
    editorDrag = null;
    applyPosition(drag.el, drag.originX, drag.originY);
    editorSay('');
}

async function editorSavePosition(el, originX, originY, x, y) {
    editorSay('Saving…');
    const res = await editorRequest('PATCH', editorUrl(`/elements/${el.getAttribute('data-eid')}`), {
        version: editorVersion,
        x,
        y,
    });
    if (res.ok && res.data && res.data.version) {
        editorVersion = res.data.version;
        editorSay(`Saved (x ${x}, y ${y})`, 'ok');
    } else {
        applyPosition(el, originX, originY); // put it back where the file still has it
        editorSay(editorError(res), 'error');
    }
}

// ---- deleting -----------------------------------------------------------------------------

function onEditorKeyDown(event) {
    if (event.key !== 'Delete' && event.key !== 'Backspace') return;
    const target = event.target;
    const typing =
        target && (/^(INPUT|SELECT|TEXTAREA)$/.test(target.tagName || '') || target.isContentEditable);
    if (typing || !editorSelected) return;
    event.preventDefault();
    deleteSelected();
}

async function deleteSelected() {
    const el = editorSelected;
    if (!window.confirm('Remove this from the graphic?')) return;
    await editorQueue(async () => {
        const url = editorUrl(
            `/elements/${el.getAttribute('data-eid')}?version=${encodeURIComponent(editorVersion)}`,
        );
        const res = await editorRequest('DELETE', url);
        if (res.ok) location.reload();
        else editorSay(editorError(res), 'error');
    });
}

// ---- adding from the palette --------------------------------------------------------------

// Where a new item goes when it is added with the button instead of dropped
function defaultSpot() {
    const rect = editorCanvas.getBoundingClientRect();
    return {
        x: clampCoord(snapTo(Math.max(0, -rect.left) + 40)),
        y: clampCoord(snapTo(Math.max(0, -rect.top) + 40)),
    };
}

async function addFromPalette(payload, spot) {
    let url;
    let body;
    if (payload.kind === 'point') {
        url = editorUrl('/points');
        body = { point_id: payload.id, x: spot.x, y: spot.y };
    } else if (payload.kind === 'image') {
        url = editorUrl('/images');
        body = { src: payload.src, x: spot.x, y: spot.y };
        if (payload.height) body.height = payload.height;
    } else {
        return;
    }
    editorSay('Adding…');
    const res = await editorRequest('POST', url, body);
    if (res.ok) location.reload(); // the page comes back with the new item in place, numbered
    else editorSay(editorError(res), 'error');
}

function onEditorDragOver(event) {
    const types = event.dataTransfer ? Array.from(event.dataTransfer.types || []) : [];
    if (types.includes(EDITOR_MIME)) {
        event.preventDefault(); // allow the drop
        event.dataTransfer.dropEffect = 'copy';
    }
}

function onEditorDrop(event) {
    const raw = event.dataTransfer ? event.dataTransfer.getData(EDITOR_MIME) : '';
    if (!raw) return;
    event.preventDefault();
    const target = event.target instanceof Element ? event.target : null;
    if (target && target.closest('.editor-palette')) return; // dropped back on the palette
    let payload;
    try {
        payload = JSON.parse(raw);
    } catch {
        return;
    }
    addFromPalette(payload, dropPosition(event.clientX, event.clientY, editorCanvas.getBoundingClientRect(), event.altKey));
}

// A palette row: drag it onto the page, or press Add. `payload` is a function so
// the row reads settings (like the image height box) at the moment of use.
function paletteItem(content, payload) {
    const row = h('li', 'editor-item');
    row.draggable = true;
    row.addEventListener('dragstart', (event) => {
        event.dataTransfer.setData(EDITOR_MIME, JSON.stringify(payload()));
        event.dataTransfer.effectAllowed = 'copy';
    });
    const add = h('button', 'editor-button', 'Add');
    add.type = 'button';
    add.addEventListener('click', () => addFromPalette(payload(), defaultSpot()));
    row.append(content, add);
    return row;
}

// ---- the palette ---------------------------------------------------------------------------

async function fillList(kind, query) {
    const list = editorLists[kind];
    if (!list) return;
    const res = await editorRequest('GET', `${EDITOR_BASE}_api/${kind}?q=${encodeURIComponent(query)}`);
    if (!res.ok || !Array.isArray(res.data)) return;
    list.textContent = '';
    for (const item of res.data) {
        const option = h('option');
        option.value = kind === 'points' ? `${item.id} — ${item.name ?? ''}`.trim() : item;
        list.append(option);
    }
}

function searchBox(label, placeholder) {
    const input = h('input');
    input.type = 'search';
    input.placeholder = placeholder;
    input.setAttribute('aria-label', label);
    return input;
}

function pointsSection() {
    const section = h('details', 'editor-section');
    section.open = true;
    section.append(h('summary', '', 'Points'));
    const search = searchBox('Search points', 'Name or number');
    const list = h('ul', 'editor-list');

    const load = async (query) => {
        const res = await editorRequest('GET', `${EDITOR_BASE}_api/points?q=${encodeURIComponent(query)}`);
        list.textContent = '';
        if (!res.ok || !Array.isArray(res.data)) return editorSay(editorError(res), 'error');
        for (const point of res.data) {
            const units = point.units ? ` (${point.units})` : '';
            const label = h('span', 'editor-label', `${point.id}  ${point.name ?? ''}${units}`.trim());
            list.append(paletteItem(label, () => ({ kind: 'point', id: point.id })));
        }
        if (res.data.length === 0) list.append(h('li', 'editor-empty', 'No matches'));
    };
    search.addEventListener('input', editorDebounce(() => load(search.value), 250));
    section.append(search, list);
    load('');
    return section;
}

function imagesSection() {
    const section = h('details', 'editor-section');
    section.open = true;
    section.append(h('summary', '', 'Images'));
    const search = searchBox('Search images', 'Part of the file name');
    const height = h('input');
    height.type = 'number';
    height.min = '1';
    height.placeholder = 'Height in px (optional)';
    height.setAttribute('aria-label', 'Height of new images in pixels');
    const list = h('ul', 'editor-list');

    const chosenHeight = () => {
        const n = Number(height.value);
        return Number.isInteger(n) && n > 0 ? n : null;
    };
    const load = async (query) => {
        const res = await editorRequest('GET', `${EDITOR_BASE}_api/images?q=${encodeURIComponent(query)}`);
        list.textContent = '';
        if (!res.ok || !Array.isArray(res.data)) return editorSay(editorError(res), 'error');
        for (const src of res.data) {
            const thumb = h('img', 'editor-thumb');
            thumb.src = `${EDITOR_BASE}${src}`;
            thumb.alt = '';
            thumb.loading = 'lazy';
            thumb.draggable = false;
            const content = h('span', 'editor-content');
            content.append(thumb, h('span', 'editor-label', src));
            list.append(paletteItem(content, () => ({ kind: 'image', src, height: chosenHeight() })));
        }
        if (res.data.length === 0) list.append(h('li', 'editor-empty', 'No matches'));
    };
    search.addEventListener('input', editorDebounce(() => load(search.value), 250));
    section.append(search, height, list);
    load('');
    return section;
}

function boundSection() {
    const section = h('details', 'editor-section');
    section.open = true;
    section.append(h('summary', '', 'Bound image'));
    section.append(
        h('p', 'editor-note', 'An image that changes with a point: a fan that shows on or off, a valve that shows how open it is.'),
    );
    const open = h('button', 'editor-button primary', 'New bound image…');
    open.type = 'button';
    open.addEventListener('click', openBoundDialog);
    section.append(open);
    return section;
}

function openBoundDialog() {
    const dialog = h('dialog', 'editor-dialog');
    const form = h('form');
    const message = h('p', 'editor-status');
    message.setAttribute('role', 'status');
    const say = (text, tone) => {
        message.textContent = text;
        message.className = `editor-status ${tone ?? ''}`.trim();
    };

    const pointInput = h('input');
    pointInput.setAttribute('list', 'editor-points-list');
    pointInput.placeholder = 'Start typing a point name or number';
    pointInput.required = true;
    pointInput.addEventListener('input', editorDebounce(() => fillList('points', pointInput.value), 250));

    const altInput = h('input');
    altInput.placeholder = 'Optional: a description for screen readers';
    const heightInput = h('input');
    heightInput.type = 'number';
    heightInput.min = '1';
    heightInput.placeholder = 'Optional';

    const rowsBox = h('div', 'editor-rows');
    const rows = [];
    function addRow(src = '', range = '') {
        const row = h('div', 'editor-row');
        const srcInput = h('input');
        srcInput.setAttribute('list', 'editor-images-list');
        srcInput.placeholder = 'Image file, e.g. images/Fans/Fan-ON.svg';
        srcInput.value = src;
        srcInput.addEventListener('input', editorDebounce(() => fillList('images', srcInput.value), 250));
        const rangeInput = h('input');
        rangeInput.placeholder = 'Range';
        rangeInput.title = 'The values this image is shown for: 20:40, :20 (up to 20), 80: (80 and over), 1 (exactly 1). Leave empty to pick by position.';
        rangeInput.value = range;
        const remove = h('button', 'editor-button', '×');
        remove.type = 'button';
        remove.setAttribute('aria-label', 'Remove this image');
        const entry = { row, src: srcInput, range: rangeInput };
        remove.addEventListener('click', () => {
            row.remove();
            rows.splice(rows.indexOf(entry), 1);
        });
        row.append(srcInput, rangeInput, remove);
        rowsBox.append(row);
        rows.push(entry);
    }
    addRow();
    addRow();

    const preset = h('button', 'editor-button', 'On / Off');
    preset.type = 'button';
    preset.title = 'Two images: the first for off (0), the second for on (1)';
    preset.addEventListener('click', () => {
        for (const entry of rows) entry.row.remove();
        rows.length = 0;
        addRow('', '0:0');
        addRow('', '1:1');
    });
    const more = h('button', 'editor-button', 'Add an image');
    more.type = 'button';
    more.addEventListener('click', () => addRow());
    const cancel = h('button', 'editor-button', 'Cancel');
    cancel.type = 'button';
    cancel.addEventListener('click', () => dialog.close());
    const submit = h('button', 'editor-button primary', 'Add to graphic');
    submit.type = 'submit';
    const buttons = h('div', 'editor-buttons');
    buttons.append(cancel, submit);
    const tools = h('div', 'editor-buttons');
    tools.append(preset, more);

    form.append(
        h('h2', '', 'New bound image'),
        labelled('Point', pointInput),
        labelled('Height', heightInput),
        labelled('Description', altInput),
        h('p', 'editor-note', 'Images, in order. Give each a range of values it is shown for, or leave the ranges empty to pick by position: first image for off or 0, second for on or 1.'),
        rowsBox,
        tools,
        message,
        buttons,
    );
    dialog.append(form);

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const { body, error } = boundImageBody({
            pointText: pointInput.value,
            alt: altInput.value,
            height: heightInput.value,
            rows: rows.map((entry) => ({ src: entry.src.value, range: entry.range.value })),
            ...defaultSpot(),
        });
        if (error) return say(error, 'error');
        say('Adding…');
        const res = await editorRequest('POST', editorUrl('/boundimages'), body);
        if (res.ok) location.reload();
        else say(editorError(res), 'error');
    });
    dialog.addEventListener('close', () => dialog.remove());

    document.body.append(dialog);
    dialog.showModal();
    pointInput.focus();
}

function buildPalette() {
    const aside = h('aside', 'editor-palette');
    const back = h('a', 'editor-back', '← View this graphic');
    back.href = `${EDITOR_BASE}${editorGraphic}`;

    editorStatus = h('p', 'editor-status');
    editorStatus.setAttribute('role', 'status');
    editorLists.points = h('datalist');
    editorLists.points.id = 'editor-points-list';
    editorLists.images = h('datalist');
    editorLists.images.id = 'editor-images-list';

    aside.append(
        h('h2', '', 'Edit graphic'),
        back,
        h('p', 'editor-note', 'Drag things on the page to move them. Drag from here, or press Add, to put something new on the page. Select something and press Delete to remove it. Hold Alt while dragging to place freely instead of on a 5 px grid.'),
        editorStatus,
        pointsSection(),
        imagesSection(),
        boundSection(),
        editorLists.points,
        editorLists.images,
    );
    return aside;
}

function initEditor() {
    const path = document.querySelector('meta[name="graphic-path"]');
    const version = document.querySelector('meta[name="graphic-version"]');
    if (!path || !version) return; // not the edit page
    editorGraphic = path.content;
    editorVersion = version.content;
    editorCanvas = document.querySelector('.graphic-canvas') || document.body;

    document.body.append(buildPalette());

    document.addEventListener('pointerdown', onEditorPointerDown);
    document.addEventListener('pointermove', onEditorPointerMove);
    document.addEventListener('pointerup', onEditorPointerUp);
    document.addEventListener('pointercancel', onEditorPointerCancel);
    document.addEventListener('keydown', onEditorKeyDown);
    document.addEventListener('dragstart', (event) => {
        // the browser would otherwise drag an image as a file
        if (event.target instanceof Element && event.target.closest('[data-eid]')) event.preventDefault();
    });
    editorCanvas.addEventListener('dragover', onEditorDragOver);
    editorCanvas.addEventListener('drop', onEditorDrop);
}

document.addEventListener('DOMContentLoaded', initEditor);