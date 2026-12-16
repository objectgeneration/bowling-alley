// The object diagram of a world: one box per object with its set fields, lifecycle state and
// the derived values a step changed; composition arrows from a parent to its children, dashed
// arrows for other references; created objects green, changed ones amber, changed values bold.
// Shared by studio.html and watch.html, which the server inlines it into (one self-contained
// page each, no CDN: docs/diagrams.md). `objects` and `changed` are snapshot(world) and
// diff(before, after) of object_cases/examples.py; `types` is describe(cls) per type name.
'use strict';
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function memberType(types, tname, name) {
  const t = types[tname];
  const f = t.fields.find(f => f.name === name); if (f) return f.type;
  const r = t.rules.find(r => r.name === name); if (r) return r.type;
  if (t.lifecycle && (name === t.lifecycle.name || name === 'stage')) return t.lifecycle.enum;
  return null;
}
function tv(v, type) {
  if (v === null || v === undefined) return 'None';
  if (v === true) return 'True'; if (v === false) return 'False';
  if (typeof v === 'number') return String(v);
  if (v && typeof v === 'object' && v.ref) return v.ref + '(' + v.id + ')';     // a reference: `Customer(42)`
  return JSON.stringify(String(v));                                            // text, a date, an enum value
}
const AUDIT_FIELDS = new Set(['created_at', 'updated_at', 'created_by_id', 'updated_by_id', 'is_archived']);
function objectDiagramSvg(objects, changed, types, opts) {
  objects = objects.filter(o => types[o.type]);
  const showAudit = !!(opts && opts.showAudit);
  const W = 200, RH = 15, HDR = 20, PADX = 8, GY = 14, INDENT = 20, COL_GAP = 40;
  const byKey = {}; objects.forEach(o => byKey[o.type + ':' + o.id] = o);
  const key = o => o.type + ':' + o.id, label = o => o.type + ' ' + o.id;
  const parentKey = o => (o.parent && o.parent.id !== null && byKey[o.parent.type + ':' + o.parent.id]) ? o.parent.type + ':' + o.parent.id : null;
  // An object is "new" if it was created in a when step (green); otherwise it is a given object (white/amber)
  const isNew = o => !!(changed[label(o)] && changed[label(o)].kind === 'created');
  // rows per box: plain fields (audit hidden by default), lifecycle, derived values changed this step
  const rows = {};
  objects.forEach(o => {
    const ch = changed[label(o)] || {}; const names = new Set(ch.names || []);
    const t = types[o.type]; const r = [];
    for (const f of t.fields) {
      if (f.name === 'id' || f.ref) continue;
      if (!showAudit && AUDIT_FIELDS.has(f.name)) continue;
      const v = o.fields[f.name]; if (v === null || v === undefined || v === false || v === '') continue;
      r.push([f.name, tv(v, f.type), names.has(f.name)]);
    }
    if (o.lifecycle) r.push([t.lifecycle.name, o.lifecycle.state, names.has('state')]);
    for (const d of Object.keys(o.derived)) if (names.has(d)) r.push([d, tv(o.derived[d], memberType(types, o.type, d)), true]);
    rows[key(o)] = r;
  });
  const height = o => HDR + rows[key(o)].length * RH + 6;
  // Two-column layout: given objects (white/amber) on the left, new objects (green) on the right.
  // Given objects do not move when new objects appear.
  const givenObjs = objects.filter(o => !isNew(o));
  const newObjs   = objects.filter(o =>  isNew(o));
  // children restricted to each column (so layout DFS stays within one column)
  const leftKids = {}, rightKids = {};
  givenObjs.forEach(o => { const pk = parentKey(o); if (pk && byKey[pk] && !isNew(byKey[pk])) (leftKids[pk]  = leftKids[pk]  || []).push(o); });
  newObjs  .forEach(o => { const pk = parentKey(o); if (pk && byKey[pk] &&  isNew(byKey[pk])) (rightKids[pk] = rightKids[pk] || []).push(o); });
  const pos = {};
  // left column: given objects
  let yLeft = 10, maxDepthLeft = 0;
  const placeLeft = (o, depth) => {
    pos[key(o)] = {x: 10 + depth * INDENT, y: yLeft};
    maxDepthLeft = Math.max(maxDepthLeft, depth);
    yLeft += height(o) + GY;
    (leftKids[key(o)] || []).forEach(c => placeLeft(c, depth + 1));
  };
  givenObjs.filter(o => { const pk = parentKey(o); return !pk || !byKey[pk] || isNew(byKey[pk]); }).forEach(o => placeLeft(o, 0));
  // right column: new objects
  const leftMaxX = givenObjs.length ? 10 + maxDepthLeft * INDENT + W : 0;
  const rightX0  = (givenObjs.length && newObjs.length) ? leftMaxX + COL_GAP : 10;
  let yRight = 10, maxDepthRight = 0;
  const placeRight = (o, depth) => {
    pos[key(o)] = {x: rightX0 + depth * INDENT, y: yRight};
    maxDepthRight = Math.max(maxDepthRight, depth);
    yRight += height(o) + GY;
    (rightKids[key(o)] || []).forEach(c => placeRight(c, depth + 1));
  };
  newObjs.filter(o => { const pk = parentKey(o); return !pk || !byKey[pk] || !isNew(byKey[pk]); }).forEach(o => placeRight(o, 0));
  const rightMaxX = newObjs.length ? rightX0 + maxDepthRight * INDENT + W : leftMaxX;
  const width = Math.max(leftMaxX, rightMaxX) + 10, total = Math.max(yLeft + 10, yRight + 10, 60);
  let out = '<svg viewBox="0 0 ' + width + ' ' + total + '" width="100%" style="display:block;max-width:' + width + 'px">' +
    '<defs><marker id="oarr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#6b7280"/></marker>' +
    '<marker id="odia" viewBox="0 0 12 10" refX="1" refY="5" markerWidth="10" markerHeight="8" orient="auto"><path d="M1,5 L6,1 L11,5 L6,9 z" fill="#1f2328"/></marker></defs>';
  // edges
  objects.forEach(o => {
    const p = pos[key(o)]; if (!p) return;
    const t = types[o.type];
    for (const f of t.fields) {
      if (!f.ref) continue; const v = o.fields[f.name]; if (!v || !byKey[v.ref + ':' + v.id]) continue;
      const refObj = byKey[v.ref + ':' + v.id]; const q = pos[key(refObj)]; if (!q) continue;
      const isParent = parentKey(o) === key(refObj);
      const sameCol  = isNew(o) === isNew(refObj);
      if (isParent && sameCol) {
        // L-shape composition within same column: down from parent bottom (left of child), right to child left edge
        const xr = p.x - 10, y1 = q.y + height(refObj), y2 = p.y + height(o) / 2;
        out += '<path d="M' + xr + ',' + y1 + ' L' + xr + ',' + y2 + ' L' + p.x + ',' + y2 + '" fill="none" stroke="#1f2328" marker-start="url(#odia)"><title>' + esc(label(o) + '.' + f.name + ' = ' + label(refObj)) + '</title></path>';
      } else {
        // smart nearest-edge routing for cross-column composition and all reference arrows
        const th = height(refObj);
        const sx = p.x + W / 2, sy = p.y + height(o) / 2, tx = q.x + W / 2, ty = q.y + th / 2;
        const dx = tx - sx, dy = ty - sy;
        let x1, y1, x2, y2, cx1, cy1, cx2, cy2;
        if (Math.abs(dx) >= Math.abs(dy)) {
          const right = dx > 0;
          x1 = right ? p.x + W : p.x; y1 = sy; x2 = right ? q.x : q.x + W; y2 = ty;
          const cdx = right ? 30 : -30; cx1 = x1 + cdx; cy1 = y1; cx2 = x2 - cdx; cy2 = y2;
        } else {
          const below = dy > 0;
          x1 = sx; y1 = below ? p.y + height(o) : p.y; x2 = tx; y2 = below ? q.y : q.y + th;
          const cdy = below ? 25 : -25; cx1 = x1; cy1 = y1 + cdy; cx2 = x2; cy2 = y2 - cdy;
        }
        const stroke = isParent ? '#1f2328' : '#6b7280';
        const dash   = isParent ? '' : ' stroke-dasharray="4 3"';
        const marker = isParent ? 'marker-start="url(#odia)"' : 'marker-end="url(#oarr)"';
        out += '<path d="M' + x1 + ',' + y1 + ' C' + cx1 + ',' + cy1 + ' ' + cx2 + ',' + cy2 + ' ' + x2 + ',' + y2 + '" fill="none" stroke="' + stroke + '"' + dash + ' ' + marker + '><title>' + esc(label(o) + '.' + f.name + (isParent ? ' = ' : ' → ') + label(refObj)) + '</title></path>';
      }
    }
  });
  // boxes
  objects.forEach(o => {
    const p = pos[key(o)]; if (!p) return;
    const ch = changed[label(o)]; const h = height(o);
    const fill = ch ? (ch.kind === 'created' ? '#e9f7ee' : '#fff6e0') : '#fff';
    const stroke = ch ? (ch.kind === 'created' ? '#1a7f37' : '#9a6700') : '#9aa3ad';
    out += '<g class="objbox" data-k="' + key(o) + '" style="cursor:pointer">' +
      '<rect x="' + p.x + '" y="' + p.y + '" width="' + W + '" height="' + h + '" rx="5" fill="' + fill + '" stroke="' + stroke + '" stroke-width="' + (ch ? 2 : 1) + '"/>' +
      '<text x="' + (p.x + PADX) + '" y="' + (p.y + 14) + '" font-size="12.5" font-weight="600" fill="#1f2328">' + esc(label(o)) + '</text>' +
      '<line x1="' + p.x + '" y1="' + (p.y + HDR) + '" x2="' + (p.x + W) + '" y2="' + (p.y + HDR) + '" stroke="' + stroke + '"/>';
    rows[key(o)].forEach(([k, v, hot], i) => {
      const text = k + ' = ' + v; const shown = text.length > 30 ? text.slice(0, 29) + '…' : text;
      out += '<text x="' + (p.x + PADX) + '" y="' + (p.y + HDR + 12 + i * RH) + '" font-size="11" font-family="ui-monospace, monospace"' + (hot ? ' font-weight="700" fill="#9a6700"' : ' fill="#1f2328"') + '>' + esc(shown) + '<title>' + esc(text) + '</title></text>';
    });
    out += '<title>' + esc(label(o) + (ch ? ' (' + ch.kind + (ch.names && ch.names.length ? ': ' + ch.names.join(', ') : '') + ')' : '')) + '</title></g>';
  });
  return out + '</svg>';
}
