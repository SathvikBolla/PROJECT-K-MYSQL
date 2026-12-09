import {NativeMap} from "./native-map.js";
import {CLASSES} from "./severity.js";

const gradient = [[48, 200, 230], [242, 227, 91], [249, 151, 54], [209, 58, 55]];
const tint = Array.from({length: 256}, (_, index) => {
  const position = index / 255 * (gradient.length - 1);
  const start = Math.min(gradient.length - 2, Math.floor(position));
  const fraction = position - start;
  return gradient[start].map((value, channel) => value + fraction * (gradient[start + 1][channel] - value));
});
const styles = {
  boundaries: ["#82968d", 1.15], lakes: ["#5791aa", 1.8], coast: ["#5791aa", 1.8], roads: ["#a09b87", 1.0],
};

export class GovernmentMap extends NativeMap {
  constructor(base, overlay, handlers) {
    super(base, overlay, {...handlers, minScale: 2700});
    this.heat = document.createElement("canvas");
    this.cells = [];
    this.layers = new Set(CLASSES.map(([id]) => id));
    this.mode = "density";
    this.onCell = handlers.onCell;
  }

  setContext(data) {
    this.context = Object.fromEntries(Object.entries(data.layers).map(([key, lines]) => [key, lines.map(line => {
      let west = 180, east = -180, south = 90, north = -90;
      for (const [x, y] of line) {
        west = Math.min(west, x); east = Math.max(east, x);
        south = Math.min(south, y); north = Math.max(north, y);
      }
      return {line, west, east, south, north};
    })]));
    this.drawBase();
  }

  drawBase() {
    if (!this.width) return;
    const ctx = this.base.getContext("2d");
    ctx.clearRect(0, 0, this.width, this.height);
    const [west, north] = this.unproject([0, 0]);
    const [east, south] = this.unproject([this.width, this.height]);
    if (this.context) {
      for (const [key, layer] of Object.entries(this.context)) {
        if (key === "roads" && this.scale < 5500) continue;
        ctx.beginPath();
        for (const entry of layer) {
          if (entry.west <= east && entry.east >= west && entry.south <= north && entry.north >= south) {
            this.line(ctx, entry.line);
          }
        }
        [ctx.strokeStyle, ctx.lineWidth] = styles[key];
        ctx.stroke();
      }
    }
  }

  setCells(data) {
    this.cells = data?.cells ?? [];
    this.gridLevel = data?.grid_level ?? 12;
    this.draw();
  }

  cellRadius() {
    return Math.min(49, Math.max(12, this.scale / (2 ** this.gridLevel)));
  }

  drawDensity(ctx, opacity) {
    if (!this.cells.length) return;
    const width = Math.ceil(this.width / 2), height = Math.ceil(this.height / 2);
    this.heat.width = width;
    this.heat.height = height;
    const heat = this.heat.getContext("2d", {willReadFrequently: true});
    heat.globalCompositeOperation = "lighter";
    const max = Math.max(...this.cells.map(cell => Math.log1p(cell.density_per_km2)));
    const radius = this.cellRadius() * .78;
    for (const cell of this.cells) {
      const [sx, sy] = this.project([cell.longitude, cell.latitude]);
      const x = sx / 2, y = sy / 2;
      if (x < -radius || y < -radius || x > width + radius || y > height + radius) continue;
      const intensity = Math.log1p(cell.density_per_km2) / (max || 1);
      const fade = heat.createRadialGradient(x, y, 0, x, y, radius);
      fade.addColorStop(0, `rgba(0,0,0,${.13 + intensity * .65})`);
      fade.addColorStop(1, "rgba(0,0,0,0)");
      heat.fillStyle = fade;
      heat.fillRect(x - radius, y - radius, radius * 2, radius * 2);
    }
    const image = heat.getImageData(0, 0, width, height);
    for (let i = 0; i < image.data.length; i += 4) {
      const alpha = image.data[i+3];
      if (!alpha) continue;
      const color = tint[Math.min(255, Math.round(alpha * 1.3))];
      image.data[i] = color[0]; image.data[i+1] = color[1]; image.data[i+2] = color[2];
      image.data[i+3] = Math.round(opacity * alpha);
    }
    heat.putImageData(image, 0, 0);
    ctx.drawImage(this.heat, 0, 0, this.width, this.height);
  }

  drawClasses(ctx, opacity) {
    const radius = Math.min(13, Math.max(3.6, this.cellRadius() * .32));
    ctx.globalAlpha = opacity;
    for (const cell of this.cells) {
      const visible = CLASSES.filter(([id]) => this.layers.has(id) && cell.counts[id]);
      if (!visible.length) continue;
      const total = visible.reduce((sum, [id]) => sum + cell.counts[id], 0);
      const [x, y] = this.project([cell.longitude, cell.latitude]);
      let angle = -Math.PI / 2;
      for (const [id, , color] of visible) {
        const width = 2 * Math.PI * (.1 + (1 - .1 * visible.length) * cell.counts[id] / total);
        ctx.beginPath(); ctx.moveTo(x, y); ctx.arc(x, y, radius, angle, angle + width); ctx.closePath();
        ctx.fillStyle = color; ctx.fill();
        ctx.strokeStyle = "#fff"; ctx.lineWidth = 1; ctx.stroke();
        angle += width;
      }
    }
    ctx.globalAlpha = 1;
  }

  draw() {
    if (!this.width) return;
    const ctx = this.canvas.getContext("2d");
    ctx.clearRect(0, 0, this.width, this.height);
    const zoom = Math.log2(this.scale / 256);
    const blend = Math.max(0, Math.min(1, (zoom - 10) / 4));
    if (this.mode !== "severity") this.drawDensity(ctx, this.mode === "density" ? .92 : .86 - .58 * blend);
    if (this.mode !== "density") this.drawClasses(ctx, this.mode === "severity" ? .98 : .29 + .66 * blend);
  }

  pick(point) {
    let chosen, closest = Math.max(11, this.cellRadius());
    for (const cell of this.cells) {
      const [x, y] = this.project([cell.longitude, cell.latitude]);
      const distance = Math.hypot(x - point[0], y - point[1]);
      if (distance < closest) {
        chosen = cell;
        closest = distance;
      }
    }
    if (chosen) this.onCell(chosen);
  }
}
