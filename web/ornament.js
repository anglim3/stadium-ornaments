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

export function withDate(model, mesh) {
  const xml = "<mesh><vertices>" + mesh.V.map(v => `<vertex x="${v[0].toFixed(6)}" y="${v[1].toFixed(6)}" z="${v[2]}"/>`).join("") +
    "</vertices><triangles>" + mesh.T.map(t => `<triangle v1="${t[0]}" v2="${t[1]}" v3="${t[2]}"/>`).join("") + "</triangles></mesh>";
  if (!dateObject.test(model)) throw new Error("this file has no date part");
  return model.replace(dateObject, (_, open, close) => open + xml + close);
}

export async function makeFile(template, mesh) {
  const files = await unzip(template), path = "3D/3dmodel.model";
  files.set(path, enc.encode(withDate(dec.decode(files.get(path)), mesh)));
  files.delete("Metadata/thumbnail.png"); // it would still show the old date
  files.set("_rels/.rels", enc.encode(dec.decode(files.get("_rels/.rels")).replace(/<Relationship [^>]*thumbnail\.png[^>]*\/>/g, "")));
  return zip(files);
}

// Top-view triangles of every part except the date, for the preview. color is set only in full-color files.
export async function topFaces(template) {
  const model = dec.decode((await unzip(template)).get("3D/3dmodel.model")), parts = [];
  const colors = [...model.matchAll(/<base name="[^"]*" displaycolor="([^"]+)"/g)].map(m => m[1]);
  for (const [, name, attributes, body] of model.matchAll(/<object id="\d+" type="model" name="([^"]+)"([^>]*)>([\s\S]*?)<\/object>/g)) {
    if (name === "VisitDate" || !body.includes("<mesh")) continue;
    const V = [...body.matchAll(/<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"/g)].map(m => [+m[1], +m[2], +m[3]]);
    const top = Math.max(...V.map(v => v[2]));
    const tris = [...body.matchAll(/<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"/g)].map(m => [V[m[1]], V[m[2]], V[m[3]]])
      .filter(t => t.every(v => Math.abs(v[2] - top) < 1e-3));
    const index = attributes.match(/pindex="(\d+)"/);
    parts.push({ name, tris, color: index && colors[index[1]] });
  }
  return parts;
}
