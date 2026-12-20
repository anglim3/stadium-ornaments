// Puts a date on a ready-made ornament 3MF. Runs in the browser (and in Node, for testing); nothing is uploaded.
const enc = new TextEncoder(), dec = new TextDecoder();

async function pipe(bytes, stream) {
  return new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(stream)).arrayBuffer());
}
const crcTable = Array.from({ length: 256 }, (_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n >>> 0; });
const crc32 = b => { let c = ~0; for (const x of b) c = crcTable[(c ^ x) & 255] ^ (c >>> 8); return ~c >>> 0; };

export async function unzip(buf) {
  const u = new Uint8Array(buf), d = new DataView(u.buffer, u.byteOffset, u.byteLength), files = new Map();
  let end = u.length - 22;
  while (d.getUint32(end, true) !== 0x06054b50) end--;
  let p = d.getUint32(end + 16, true);
  for (let i = 0; i < d.getUint16(end + 10, true); i++) {
    const method = d.getUint16(p + 10, true), size = d.getUint32(p + 20, true), nameLen = d.getUint16(p + 28, true), at = d.getUint32(p + 42, true);
    const name = dec.decode(u.subarray(p + 46, p + 46 + nameLen));
    const start = at + 30 + d.getUint16(at + 26, true) + d.getUint16(at + 28, true);
    const data = u.subarray(start, start + size);
    files.set(name, method === 0 ? data : await pipe(data, new DecompressionStream("deflate-raw")));
    p += 46 + nameLen + d.getUint16(p + 30, true) + d.getUint16(p + 32, true);
  }
  return files;
}

export async function zip(files) {
  const parts = [], dir = [];
  let at = 0;
  for (const [name, data] of files) {
    const n = enc.encode(name), packed = await pipe(data, new CompressionStream("deflate-raw")), crc = crc32(data);
    // local and central headers hold the same fields, two bytes apart
    const header = (sig, length, b) => {
      const h = new Uint8Array(length), v = new DataView(h.buffer);
      v.setUint32(0, sig, true); v.setUint16(b, 20, true); v.setUint16(b + 4, 8, true); v.setUint32(b + 6, 0x00210000, true);
      v.setUint32(b + 10, crc, true); v.setUint32(b + 14, packed.length, true); v.setUint32(b + 18, data.length, true);
      v.setUint16(b + 22, n.length, true);
      return h;
    };
    const local = header(0x04034b50, 30, 4), central = header(0x02014b50, 46, 6), cv = new DataView(central.buffer);
    cv.setUint16(4, 20, true); cv.setUint32(42, at, true);
    parts.push(local, n, packed); dir.push(central, n);
    at += local.length + n.length + packed.length;
  }
  const size = dir.reduce((s, x) => s + x.length, 0), end = new Uint8Array(22), v = new DataView(end.buffer);
  v.setUint32(0, 0x06054b50, true); v.setUint16(8, files.size, true); v.setUint16(10, files.size, true);
  v.setUint32(12, size, true); v.setUint32(16, at, true);
  return new Blob([...parts, ...dir, end], { type: "model/3mf" });
}

export const widthOf = (glyphs, text) => [...text].reduce((s, c) => s + glyphs[c].a, 0);

// Returns {mesh} for the date, or {error}.
export function dateMesh(glyphs, raw) {
  const text = raw.trim().replace(/['‘]/g, "’").replace(/[“”]/g, '"');
  if (!text) return { error: "Type a date." };
  if ([...text].some(c => !glyphs[c])) return { error: "Use plain letters, numbers and punctuation." };
  // capital height 5 mm, smaller only when a long date would not fit on the arc
  const h = Math.min(5, 55 / widthOf(glyphs, text));
  if (h < 2.8) return { error: "That is too long to print legibly. Keep it to about 24 characters." };
  const R = 33, V = [], T = [];
  let s = -widthOf(glyphs, text) * h / 2;
  for (const c of text) {
    const g = glyphs[c], half = g.a * h / 2, a = 1.5 * Math.PI + (s + half) / R;
    s += 2 * half;
    const cos = Math.cos(a), sin = Math.sin(a), n = g.v.length / 2, base = V.length;
    for (const z of [3, 4.2])
      for (let i = 0; i < n; i++) {
        const x = g.v[2 * i] * h - half, y = g.v[2 * i + 1] * h;
        V.push([R * cos - sin * x - cos * y, R * sin + cos * x - sin * y, z]);
      }
    for (let i = 0; i < g.t.length; i += 3) {
      const [p, q, r] = [g.t[i], g.t[i + 1], g.t[i + 2]];
      T.push([base + p, base + r, base + q], [base + n + p, base + n + q, base + n + r]);
    }
    for (let i = 0; i < g.e.length; i += 2) {
      const [p, q] = [g.e[i], g.e[i + 1]];
      T.push([base + p, base + q, base + n + q], [base + p, base + n + q, base + n + p]);
    }
  }
  return { mesh: { V, T }, text };
}

const dateObject = /(<object id="\d+" type="model" name="VisitDate"[^>]*>)[\s\S]*?(<\/object>)/;
const baseObject = /(<object id="\d+" type="model" name="Base"[^>]*>)([\s\S]*?)(<\/object>)/;
const partObjectTag = /<object id="(\d+)" type="model" name="([^"]+)"([^>]*)>/g;
const dateBandMeta = /<!--FLUSH_DATE_BAND:([0-9,]+)-->/;
const DATE_VERTS_MARKER = "<!--FLUSH_DATE_VERTS-->";
const DATE_TRIS_MARKER = "<!--FLUSH_DATE_TRIS-->";
const INLAY_Z = 0.8;

const xmlEscape = s => String(s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

export function normalizeHex(color) {
  const s = String(color || "").trim();
  return /^#?[0-9a-f]{6}$/i.test(s) ? "#" + s.replace(/^#/, "").toUpperCase() : null;
}

const cross2 = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
const ptInTri = (p, a, b, c) => cross2(a, b, p) >= -1e-11 && cross2(b, c, p) >= -1e-11 && cross2(c, a, p) >= -1e-11;
const signedArea = pts => {
  let s = 0;
  for (let i = 0, n = pts.length; i < n; i++) {
    const a = pts[i], b = pts[(i + 1) % n];
    s += a[0] * b[1] - b[0] * a[1];
  }
  return 0.5 * s;
};

function bridgeHole(outerPts, outerIdx, holePts, holeIdx) {
  let mi = 0;
  for (let i = 1; i < holePts.length; i++)
    if (holePts[i][0] > holePts[mi][0] || (holePts[i][0] === holePts[mi][0] && holePts[i][1] > holePts[mi][1])) mi = i;
  const [mx, my] = holePts[mi];
  let bestX = Infinity, ei = -1, ej = -1, ix = 0;
  const n = outerPts.length;
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n, a = outerPts[i], b = outerPts[j];
    if (a[1] <= my && my <= b[1] && b[1] > a[1]) {
      const x = a[0] + ((my - a[1]) / (b[1] - a[1])) * (b[0] - a[0]);
      if (x >= mx - 1e-11 && x < bestX) { bestX = x; ei = i; ej = j; ix = x; }
    } else if (Math.abs(a[1] - my) <= 1e-11 && a[0] >= mx - 1e-11 && a[0] < bestX) {
      bestX = a[0]; ei = i; ej = i; ix = a[0];
    }
  }
  let qi;
  if (ei === ej || (Math.abs(outerPts[ei][0] - ix) <= 1e-11 && Math.abs(outerPts[ei][1] - my) <= 1e-11)) qi = ei;
  else if (Math.abs(outerPts[ej][0] - ix) <= 1e-11 && Math.abs(outerPts[ej][1] - my) <= 1e-11) qi = ej;
  else {
    const pi = outerPts[ei][0] >= outerPts[ej][0] ? ei : ej;
    const M = [mx, my], I = [ix, my], P = outerPts[pi];
    const [ta, tb, tc] = cross2(M, I, P) >= 0 ? [M, I, P] : [M, P, I];
    qi = pi;
    let bestAng = Infinity, bestD2 = Infinity;
    for (let k = 0; k < n; k++) {
      if (k === pi) continue;
      const pk = outerPts[k];
      if (cross2(outerPts[(k - 1 + n) % n], pk, outerPts[(k + 1) % n]) > 1e-11) continue;
      if (ptInTri(pk, ta, tb, tc)) {
        const dx = pk[0] - mx, dy = pk[1] - my, d2 = dx * dx + dy * dy;
        if (d2 < 1e-18) continue;
        const ang = Math.abs(Math.atan2(dy, dx));
        if (ang < bestAng || (ang === bestAng && d2 < bestD2)) { bestAng = ang; bestD2 = d2; qi = k; }
      }
    }
  }
  const hPts = [...holePts.slice(mi), ...holePts.slice(0, mi), holePts[mi]];
  const hIdx = [...holeIdx.slice(mi), ...holeIdx.slice(0, mi), holeIdx[mi]];
  return [
    [...outerPts.slice(0, qi + 1), ...hPts, outerPts[qi], ...outerPts.slice(qi + 1)],
    [...outerIdx.slice(0, qi + 1), ...hIdx, outerIdx[qi], ...outerIdx.slice(qi + 1)],
  ];
}

function triangulatePolygon(outerPts, outerIdx, holes = []) {
  let pts = outerPts.slice(), idx = outerIdx.slice();
  if (holes.length) {
    const ordered = holes.slice().sort((a, b) => Math.max(...b[0].map(p => p[0])) - Math.max(...a[0].map(p => p[0])));
    for (const [hPts, hIdx] of ordered) [pts, idx] = bridgeHole(pts, idx, hPts, hIdx);
  }
  const n = pts.length, prev = new Int32Array(n), next = new Int32Array(n), tris = [];
  for (let i = 0; i < n; i++) { prev[i] = (i - 1 + n) % n; next[i] = (i + 1) % n; }
  const sameXY = (u, v) => Math.abs(pts[u][0] - pts[v][0]) <= 1e-9 && Math.abs(pts[u][1] - pts[v][1]) <= 1e-9;
  const isEar = (i, strict) => {
    const a = prev[i], c = next[i], pa = pts[a], pb = pts[i], pc = pts[c], cr = cross2(pa, pb, pc);
    if (strict ? cr <= 1e-11 : cr < -1e-11) return false;
    const minx = Math.min(pa[0], pb[0], pc[0]) - 1e-10, maxx = Math.max(pa[0], pb[0], pc[0]) + 1e-10;
    const miny = Math.min(pa[1], pb[1], pc[1]) - 1e-10, maxy = Math.max(pa[1], pb[1], pc[1]) + 1e-10;
    for (let cur = next[c]; cur !== a; cur = next[cur]) {
      const pk = pts[cur];
      if (pk[0] >= minx && pk[0] <= maxx && pk[1] >= miny && pk[1] <= maxy)
        if (!sameXY(cur, a) && !sameXY(cur, i) && !sameXY(cur, c) && ptInTri(pk, pa, pb, pc)) return false;
    }
    return true;
  };
  let remaining = n, cur = 0;
  for (const strict of [true, false]) {
    let stalled = 0;
    while (remaining > 3 && stalled < remaining) {
      if (isEar(cur, strict)) {
        const a = prev[cur], b = cur, c = next[cur], ia = idx[a], ib = idx[b], ic = idx[c];
        if (ia !== ib && ib !== ic && ic !== ia) tris.push([ia, ib, ic]);
        next[a] = c; prev[c] = a; remaining--; cur = c; stalled = 0;
      } else { cur = next[cur]; stalled++; }
    }
    if (remaining <= 3) break;
  }
  if (remaining === 3) {
    const a = prev[cur], b = cur, c = next[cur], ia = idx[a], ib = idx[b], ic = idx[c];
    if (ia !== ib && ib !== ic && ic !== ia) tris.push([ia, ib, ic]);
  }
  return tris;
}

function glyphLoops(g) {
  const pts = [], nxt = new Map(), seen = new Set(), outers = [], holes = [];
  for (let i = 0; i < g.v.length; i += 2) pts.push([g.v[i], g.v[i + 1]]);
  for (let i = 0; i < g.e.length; i += 2) nxt.set(g.e[i], g.e[i + 1]);
  for (const start of nxt.keys()) {
    if (seen.has(start)) continue;
    const loop = [];
    for (let cur = start; !seen.has(cur); cur = nxt.get(cur)) { seen.add(cur); loop.push(cur); }
    (signedArea(loop.map(i => pts[i])) > 0 ? outers : holes).push(loop);
  }
  return { pts, outers, holes };
}

// Returns {mesh, flush, text} for a face-down flush date at z = 0..0.8 (mirrored in X), or {error}.
export function flushDateMesh(glyphs, raw) {
  const text = raw.trim().replace(/['‘]/g, "’").replace(/[“”]/g, '"');
  if (!text) return { error: "Type a date." };
  if ([...text].some(c => !glyphs[c])) return { error: "Use plain letters, numbers and punctuation." };
  const R = 33, w = widthOf(glyphs, text);
  const h = Math.min(5, (55 * R) / (w * R + 55 * 1.05));
  if (h < 2.8) return { error: "That is too long to print legibly. Keep it to about 22 characters." };
  const track = R / (R - 1.05 * h);
  const V = [], T = [], outerLoops = [], counterLoops = [], ceilingTris = [], pocketWallTris = [];
  let s = -w * h * track / 2;
  for (const c of text) {
    const g = glyphs[c], step = g.a * h * track, half = g.a * h / 2, a = 1.5 * Math.PI + (s + step / 2) / R;
    s += step;
    if (!g.v.length) continue;
    const { pts, outers, holes } = glyphLoops(g);
    const cos = Math.cos(a), sin = Math.sin(a), n = pts.length, base = V.length;
    const xy = pts.map(([vx, vy]) => {
      const lx = vx * h - half, ly = vy * h;
      const xo = R * cos - sin * lx - cos * ly, yo = R * sin + cos * lx - sin * ly;
      return [Math.round(-xo * 1e6) / 1e6, Math.round(yo * 1e6) / 1e6];
    });
    for (const z of [0, INLAY_Z]) for (const [x, y] of xy) V.push([x, y, z]);
    for (let i = 0; i < g.t.length; i += 3) {
      const [p, q, r] = [g.t[i], g.t[i + 1], g.t[i + 2]];
      T.push([base + p, base + q, base + r], [base + n + p, base + n + r, base + n + q]);
      ceilingTris.push([base + n + p, base + n + q, base + n + r]);
    }
    for (let i = 0; i < g.e.length; i += 2) {
      const [p, q] = [g.e[i], g.e[i + 1]];
      T.push([base + p, base + n + q, base + q], [base + p, base + n + p, base + n + q]);
      pocketWallTris.push([base + p, base + q, base + n + q], [base + p, base + n + q, base + n + p]);
    }
    for (const lp of outers) outerLoops.push([lp.map(i => xy[i]), lp.map(i => base + i)]);
    for (const lp of holes) counterLoops.push([lp.map(i => xy[i]), lp.map(i => base + i)]);
  }
  return { mesh: { V, T }, flush: { outerLoops, counterLoops, ceilingTris, pocketWallTris }, text };
}

export function withDate(model, mesh) {
  const xml = "<mesh><vertices>" + mesh.V.map(v => `<vertex x="${v[0].toFixed(6)}" y="${v[1].toFixed(6)}" z="${v[2]}"/>`).join("") +
    "</vertices><triangles>" + mesh.T.map(t => `<triangle v1="${t[0]}" v2="${t[1]}" v3="${t[2]}"/>`).join("") + "</triangles></mesh>";
  if (!dateObject.test(model)) throw new Error("this file has no date part");
  return model.replace(dateObject, (_, open, close) => open + xml + close);
}

export function withFlushDate(model, made) {
  const mBand = model.match(dateBandMeta), mBase = model.match(baseObject);
  if (!mBand || !mBase) throw new Error("this file is not a flush template");
  const bandIndices = mBand[1].split(",").map(Number);
  const [, baseOpen, baseBody, baseClose] = mBase;
  const vPrefix = baseBody.split(DATE_VERTS_MARKER)[0];
  const tPrefix = baseBody.split("</vertices>")[1].split(DATE_TRIS_MARKER)[0];
  const staticVerts = [...vPrefix.matchAll(/<vertex x="([^"]+)" y="([^"]+)" z="[^"]+"\/>/g)].map(m => [+m[1], +m[2]]);
  const vOff = staticVerts.length;
  const bandPts = bandIndices.map(i => staticVerts[i]);
  const { mesh, flush } = made;
  const holes = flush.outerLoops.map(([xy, idxs]) => [xy, idxs.map(i => vOff + i)]);
  const extraT = triangulatePolygon(bandPts, bandIndices, holes).map(([a, b, c]) => [a, c, b]);
  for (const [xy, idxs] of flush.counterLoops)
    for (const [a, b, c] of triangulatePolygon(xy, idxs.map(i => vOff + i))) extraT.push([a, c, b]);
  for (const [a, b, c] of flush.ceilingTris) extraT.push([vOff + a, vOff + b, vOff + c]);
  for (const [a, b, c] of flush.pocketWallTris) extraT.push([vOff + a, vOff + b, vOff + c]);

  const extraVXml = mesh.V.map(v => `<vertex x="${v[0].toFixed(6)}" y="${v[1].toFixed(6)}" z="${v[2].toFixed(6)}"/>`).join("");
  const extraTXml = extraT.map(t => `<triangle v1="${t[0]}" v2="${t[1]}" v3="${t[2]}"/>`).join("");
  const newBase = vPrefix + DATE_VERTS_MARKER + extraVXml + "</vertices>" + tPrefix + DATE_TRIS_MARKER + extraTXml + "</triangles></mesh>";
  const newVisit = "<mesh><vertices>" + extraVXml + "</vertices><triangles>" +
    mesh.T.map(t => `<triangle v1="${t[0]}" v2="${t[1]}" v3="${t[2]}"/>`).join("") + "</triangles></mesh>";
  return model
    .replace(baseObject, () => baseOpen + newBase + baseClose)
    .replace(dateObject, (_, open, close) => open + newVisit + close);
}

export function withColors(model, colorMap) {
  const lookup = name => normalizeHex(colorMap instanceof Map ? colorMap.get(name) : colorMap?.[name]);
  const existingMats = [...model.matchAll(/<base name="[^"]*" displaycolor="([^"]+)"/g)].map(m => normalizeHex(m[1]));
  const rawParts = [...model.matchAll(partObjectTag)]
    .filter(([, , name]) => name !== "Ornament")
    .map(([, id, name, attrs]) => {
      const pi = attrs.match(/\bpindex="(\d+)"/);
      const fallback = (pi && existingMats[+pi]) || (name === "Base" ? "#E7E2D8" : "#14233F");
      return { id, name, color: lookup(name) || fallback };
    });
  if (!rawParts.length) throw new Error("this file has no printable parts");

  const palette = [];
  const addColor = c => { if (!palette.includes(c)) palette.push(c); return palette.indexOf(c); };
  for (const preferred of ["Base", "Rim"]) {
    const p = rawParts.find(x => x.name === preferred);
    if (p) addColor(p.color);
  }
  const parts = rawParts.map(p => ({ id: p.id, name: p.name, color: p.color, pindex: addColor(p.color) }));
  const byId = new Map(parts.map(p => [p.id, p]));
  const matsXml = '<basematerials id="100">' +
    palette.map(c => `<base name="${c}" displaycolor="${c}"/>`).join("") +
    "</basematerials>";

  let out = model.replace(partObjectTag, (full, id, name, attrs) => {
    const p = byId.get(id);
    if (!p) return full;
    const clean = attrs.replace(/\s+(?:pid|pindex)="[^"]*"/g, "");
    return `<object id="${id}" type="model" name="${name}"${clean} pid="100" pindex="${p.pindex}">`;
  });
  if (/<basematerials[^>]*>[\s\S]*?<\/basematerials>/.test(out)) {
    out = out.replace(/<basematerials[^>]*>[\s\S]*?<\/basematerials>/, () => matsXml);
  } else {
    out = out.replace(/<resources>/, () => "<resources>\n" + matsXml);
  }
  const asmMatch = out.match(/<object id="(\d+)" type="model" name="Ornament">/);
  const assemblyId = asmMatch ? asmMatch[1] : "1";
  const basePart = parts.find(p => p.name === "Base");
  return { model: out, palette, parts, assemblyId, baseExtruder: basePart ? basePart.pindex + 1 : 1 };
}

export function modelSettingsXml(parts, assemblyId = "1", baseExtruder = 1) {
  return '<?xml version="1.0" encoding="UTF-8"?>\n' +
    `<config><object id="${xmlEscape(assemblyId)}"><metadata key="name" value="Ornament"/><metadata key="extruder" value="${baseExtruder}"/>` +
    parts.map(p => `<part id="${xmlEscape(p.id)}" subtype="normal_part"><metadata key="name" value="${xmlEscape(p.name)}"/><metadata key="extruder" value="${p.pindex + 1}"/></part>`).join("") +
    "</object></config>\n";
}

export function projectSettingsJson(palette) {
  const n = palette.length;
  const flush_volumes_matrix = [];
  for (let r = 0; r < n; r++)
    for (let c = 0; c < n; c++) flush_volumes_matrix.push(r === c ? "0" : "280");
  return JSON.stringify({
    filament_colour: palette,
    filament_type: Array(n).fill("PLA"),
    flush_volumes_matrix,
    flush_volumes_vector: Array(n * 2).fill("140"),
  });
}

export async function makeFile(template, meshOrMade, colorMap = null) {
  const files = await unzip(template), path = "3D/3dmodel.model", model = dec.decode(files.get(path));
  let updated = meshOrMade.flush ? withFlushDate(model, meshOrMade) : withDate(model, meshOrMade.mesh || meshOrMade);
  if (colorMap) {
    const colored = withColors(updated, colorMap);
    updated = colored.model;
    files.set("Metadata/model_settings.config", enc.encode(modelSettingsXml(colored.parts, colored.assemblyId, colored.baseExtruder)));
    files.set("Metadata/project_settings.config", enc.encode(projectSettingsJson(colored.palette)));
  }
  files.set(path, enc.encode(updated));
  files.delete("Metadata/thumbnail.png"); // it would still show the old date
  files.set("_rels/.rels", enc.encode(dec.decode(files.get("_rels/.rels")).replace(/<Relationship [^>]*thumbnail\.png[^>]*\/>/g, "")));
  return zip(files);
}

// Front-view triangles of every part except the date, for the preview. color is set only in full-color files.
export async function topFaces(template, flush = false) {
  const model = dec.decode((await unzip(template)).get("3D/3dmodel.model")), parts = [];
  const colors = [...model.matchAll(/<base name="[^"]*" displaycolor="([^"]+)"/g)].map(m => m[1]);
  for (const [, name, attributes, body] of model.matchAll(/<object id="\d+" type="model" name="([^"]+)"([^>]*)>([\s\S]*?)<\/object>/g)) {
    if (name === "VisitDate" || !body.includes("<mesh")) continue;
    const V = [...body.matchAll(/<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"/g)].map(m => [+m[1], +m[2], +m[3]]);
    const targetZ = flush && name !== "Base" ? 0 : Math.max(...V.map(v => v[2]));
    const tris = [...body.matchAll(/<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"/g)]
      .map(m => [V[m[1]], V[m[2]], V[m[3]]])
      .filter(t => t.every(v => Math.abs(v[2] - targetZ) < 1e-3))
      .map(t => flush && name !== "Base" ? t.map(v => [-v[0], v[1], v[2]]) : t);
    const index = attributes.match(/pindex="(\d+)"/);
    parts.push({ name, tris, color: index && colors[index[1]] });
  }
  return parts;
}
