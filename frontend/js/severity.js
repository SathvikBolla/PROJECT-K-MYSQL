export const CLASSES = [
  ["S1", "Low", "#27a879"], ["S2", "Moderate", "#e5aa35"],
  ["S3", "High", "#e26069"], ["Unknown", "Unknown", "#74869a"],
];

export const severityColor = Object.fromEntries(CLASSES.map(([id, , shade]) => [id, shade]));

export function html(tag, text = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}

function svg(tag, attrs) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}

export function swatch(color) {
  const node = svg("svg", {viewBox: "0 0 10 10", class: "dot", "aria-hidden": "true"});
  node.append(svg("circle", {cx: 5, cy: 5, r: 4, fill: color}));
  return node;
}

export function donut(evidence) {
  const chart = svg("svg", {viewBox: "0 0 100 100", role: "img",
    "aria-label": `Severity distribution, ${evidence.total} observations`});
  const circle = {cx: 50, cy: 50, r: 38, fill: "none", "stroke-width": 10};
  chart.append(svg("circle", {...circle, stroke: "#dce9e5"}));
  let offset = 0;
  for (const [id, , color] of CLASSES) {
    const length = evidence.total ? evidence.counts[id] / evidence.total * 100 : 0;
    if (length > 0) chart.append(svg("circle", {...circle, stroke: color, pathLength: 100,
      "stroke-dasharray": `${length} ${100 - length}`, "stroke-dashoffset": -offset,
      transform: "rotate(-90 50 50)"}));
    offset += length;
  }
  const center = svg("text", {x: 50, y: 54, "text-anchor": "middle", "font-size": 21, fill: "#153245"});
  center.textContent = evidence.total;
  chart.append(center);
  const list = html("ul");
  for (const [id, label, color] of CLASSES) {
    const item = html("li", `${id === "Unknown" ? label : `${id} ${label}`} · ${evidence.counts[id]} (${evidence.percentages[id]}%)`);
    item.prepend(swatch(color));
    list.append(item);
  }
  return [chart, list];
}
