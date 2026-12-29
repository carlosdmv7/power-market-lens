// geo/zones.geojson → lib/map.json: SVG paths in Mercator, cropped to the zones
// we show. Run by hand when the shapes change: node scripts/build-map.mjs
import { readFileSync, writeFileSync } from "node:fs";

const [W, S, E, N] = [-11, 34.6, 21.5, 59.8];
const width = 1000;
const my = (lat) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)) * (180 / Math.PI);
const k = width / (E - W);
const height = Math.round((my(N) - my(S)) * k);
const project = ([lon, lat]) => [(lon - W) * k, (my(N) - my(lat)) * k];

const shapes = [];
for (const { properties: p, geometry: g } of JSON.parse(readFileSync("geo/zones.geojson")).features) {
  const polygons = g.type === "Polygon" ? [g.coordinates] : g.coordinates;
  let d = "";
  for (const ring of polygons.flat()) {
    const points = ring.map(project);
    const inside = points.some(([x, y]) => x > -60 && x < width + 60 && y > -60 && y < height + 60);
    if (!inside) continue;
    let last = null;
    const kept = points.filter((q) => {
      if (last && Math.hypot(q[0] - last[0], q[1] - last[1]) < 1.2) return false;
      last = q;
      return true;
    });
    if (kept.length > 2) d += "M" + kept.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join("L") + "Z";
  }
  const at = p.anchor_lon == null ? null : project([p.anchor_lon, p.anchor_lat]).map(Math.round);
  if (d || at) shapes.push({ code: p.zone_code, role: p.role, d, at });
}
writeFileSync("lib/map.json", JSON.stringify({ width, height, shapes }));
console.log(width, height, shapes.length);
