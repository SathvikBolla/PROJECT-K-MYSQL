import {severityColor} from "./severity.js";

const rad = Math.PI / 180;
const ROAD_NAME_SCALE = 7500000;
const world = ([lon, lat]) => [lon / 360,
  -Math.log(Math.tan(Math.PI / 4 + Math.max(-85.05112878, Math.min(85.05112878, lat)) * rad / 2)) / (2 * Math.PI)];
const geographical = ([x, y]) => [x * 360, (2 * Math.atan(Math.exp(-2 * Math.PI * y)) - Math.PI / 2) / rad];

function segmentDistance(point, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1];
  const t = Math.min(1, Math.max(0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(point[0] - a[0] - t * dx, point[1] - a[1] - t * dy);
}

export class NativeMap {
  constructor(base, canvas, {onRoute, onMarker, onViewport, onMapPick, minScale = 1400000}) {
    Object.assign(this, {base, canvas, onRoute, onMarker, onViewport, onMapPick, minScale});
    this.center = [0, 0];
    this.scale = 7500000;
    this.roads = [];
    this.routes = [];
    this.markers = [];
    this.pointers = new Map();
    this.vehicle = null;
    new ResizeObserver(() => this.resize()).observe(canvas);
    canvas.addEventListener("wheel", event => {
      event.preventDefault();
      this.zoom(event.deltaY < 0 ? 1.21 : 1 / 1.21, this.point(event));
    }, {passive: false});
    canvas.addEventListener("pointerdown", event => {
      canvas.setPointerCapture(event.pointerId);
      this.pointers.set(event.pointerId, this.point(event));
      this.dragged = this.pointers.size > 1;
    });
    canvas.addEventListener("pointermove", event => {
      const previous = this.pointers.get(event.pointerId);
      if (!previous) return;
      const next = this.point(event);
      const other = [...this.pointers].find(([id]) => id !== event.pointerId)?.[1];
      if (other) {
        const factor = Math.hypot(next[0] - other[0], next[1] - other[1]) /
          (Math.hypot(previous[0] - other[0], previous[1] - other[1]) || 1);
        this.zoom(factor, other);
      } else {
        this.pan(next[0] - previous[0], next[1] - previous[1]);
      }
      if (Math.hypot(next[0] - previous[0], next[1] - previous[1]) > 1 || other) this.dragged = true;
      this.pointers.set(event.pointerId, next);
    });
    canvas.addEventListener("pointerup", event => {
      this.pointers.delete(event.pointerId);
      if (!this.dragged) this.pick(this.point(event));
    });
    canvas.addEventListener("pointercancel", event => this.pointers.delete(event.pointerId));
    canvas.addEventListener("keydown", event => {
      const offsets = {ArrowLeft: [48, 0], ArrowRight: [-48, 0], ArrowUp: [0, 48], ArrowDown: [0, -48]};
      if (offsets[event.key]) this.pan(...offsets[event.key]);
      else if (event.key === "+" || event.key === "=") this.zoom(1.4);
      else if (event.key === "-") this.zoom(1 / 1.4);
      else return;
      event.preventDefault();
    });
  }

  point(event) {
    const rect = this.canvas.getBoundingClientRect();
    return [event.clientX - rect.left, event.clientY - rect.top];
  }

  resize() {
    this.width = this.canvas.clientWidth;
    this.height = this.canvas.clientHeight;
    if (!this.width || !this.height) return;
    const dpr = Math.min(devicePixelRatio || 1, 2);
    for (const layer of [this.base, this.canvas]) {
      layer.width = this.width * dpr;
      layer.height = this.height * dpr;
      layer.getContext("2d").setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    this.changed();
  }

  project(coordinates) {
    const [x, y] = world(coordinates);
    return [(x - this.center[0]) * this.scale + this.width / 2,
      (y - this.center[1]) * this.scale + this.height / 2];
  }

  unproject([x, y]) {
    return geographical([(x - this.width / 2) / this.scale + this.center[0],
      (y - this.height / 2) / this.scale + this.center[1]]);
  }

  fit(points) {
    if (!points.length || !this.width) return;
    let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
    for (const coordinates of points) {
      const [x, y] = world(coordinates);
      left = Math.min(left, x);
      right = Math.max(right, x);
      top = Math.min(top, y);
      bottom = Math.max(bottom, y);
    }
    this.center = [(left + right) / 2, (top + bottom) / 2];
    this.scale = Math.max(this.minScale, Math.min(16000000, (this.width - 56) / (right - left || .00001),
      (this.height - 105) / (bottom - top || .00001)));
    this.center[1] -= 13 / this.scale;
    this.changed();
  }

  zoom(factor, point = [this.width / 2, this.height / 2]) {
    if (!this.width) return;
    const anchor = world(this.unproject(point));
    this.scale = Math.max(this.minScale, Math.min(33000000, this.scale * factor));
    this.center = [anchor[0] - (point[0] - this.width / 2) / this.scale,
      anchor[1] - (point[1] - this.height / 2) / this.scale];
    this.changed();
  }

  pan(x, y) {
    this.center = [this.center[0] - x / this.scale, this.center[1] - y / this.scale];
    this.changed();
  }

  changed() {
    if (!this.width) return;
    const [longitude, latitude] = geographical(this.center);
    this.onCamera?.(longitude, latitude, this.scale, this.width, this.height);
    this.drawBase();
    this.draw();
    const [west, north] = this.unproject([0, 0]);
    const [east, south] = this.unproject([this.width, this.height]);
    this.onViewport({west, south, east, north, detail: this.scale >= ROAD_NAME_SCALE ? 2 : this.scale > 3300000 ? 1 : 0});
  }

  setRoads(roads) {
    this.roads = roads;
    this.drawBase();
  }

  line(context, points) {
    points.forEach((coords, index) => {
      const point = this.project(coords);
      if (index) context.lineTo(...point);
      else context.moveTo(...point);
    });
  }

  drawBase() {
    if (!this.width) return;
    const ctx = this.base.getContext("2d");
    ctx.clearRect(0, 0, this.width, this.height);
    for (const [minor, color, size] of [[true, "#bec9c3", 1.0], [false, "#899c93", 3.1], [false, "#fffdf4", 1.9]]) {
      ctx.beginPath();
      for (const [category, line] of this.roads) if (category === minor) this.line(ctx, line);
      ctx.strokeStyle = color;
      ctx.lineWidth = size;
      ctx.stroke();
    }
    if (this.scale < ROAD_NAME_SCALE) return;
    const names = new Set();
    const labels = [];
    ctx.font = "11px sans-serif";
    ctx.textAlign = "center";
    ctx.fillStyle = "#324a45";
    ctx.strokeStyle = "#fffdf4";
    ctx.lineWidth = 2.8;
    ctx.lineJoin = "round";
    for (const [minor, line, name] of this.roads) {
      if (minor || !name || names.has(name)) continue;
      const [x, y] = this.project(line[Math.floor(line.length / 2)]);
      const half = ctx.measureText(name).width / 2 + 4;
      const left = x - half, right = x + half;
      if (left < 8 || right > this.width - 8 || y < 59 || y > this.height - 22 ||
          labels.some(label => Math.abs(y - label.y) < 17 && left < label.right && right > label.left)) continue;
      names.add(name);
      labels.push({left, right, y});
      ctx.strokeText(name, x, y - 4);
      ctx.fillText(name, x, y - 4);
      if (names.size === 32) break;
    }
  }

  dot(ctx, point, color, size, square = false) {
    const [x, y] = this.project(point);
    ctx.beginPath();
    if (square) ctx.rect(x - size, y - size, size * 2, size * 2);
    else ctx.arc(x, y, size, 0, 2 * Math.PI);
    ctx.fillStyle = color;
    ctx.fill();
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = 1.4;
    ctx.stroke();
  }

  draw() {
    if (!this.width) return;
    const ctx = this.canvas.getContext("2d");
    ctx.clearRect(0, 0, this.width, this.height);
    const selected = this.routes.find(route => route.id === this.selected);
    const order = this.routes.filter(route => route !== selected);
    if (selected) order.push(selected);
    ctx.lineJoin = ctx.lineCap = "round";
    for (const route of order) {
      const active = route === selected;
      ctx.beginPath();
      this.line(ctx, route.geometry.coordinates);
      ctx.globalAlpha = active ? 1 : .64;
      ctx.strokeStyle = "white";
      ctx.lineWidth = active ? 8 : 5.5;
      ctx.stroke();
      ctx.strokeStyle = route.color;
      ctx.lineWidth = active ? 5 : 3;
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    this.markers.forEach(item => this.dot(ctx, [item.longitude, item.latitude], severityColor[item.severity], 4.6));
    for (const end of [this.origin, this.destination]) {
      if (end?.snap_distance_m > 5) {
        const p = this.project([end.road_longitude, end.road_latitude]);
        ctx.beginPath();
        ctx.arc(...p, 4, 0, 2 * Math.PI);
        ctx.strokeStyle = "#18364b";
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }
    }
    if (this.origin) this.dot(ctx, [this.origin.longitude, this.origin.latitude], "#076050", 7);
    if (this.destination) this.dot(ctx, [this.destination.longitude, this.destination.latitude], "#18364b", 6, true);
    if (this.vehicle) this.dot(ctx, this.vehicle, "#132e47", 8);
  }

  pick(point) {
    if (this.onMapPick?.(this.unproject(point))) return;
    const matching = this.markers.map(item => ({item, distance: segmentDistance(point,
      this.project([item.longitude, item.latitude]), this.project([item.longitude, item.latitude]))}))
      .filter(hit => hit.distance < 10).sort((a, b) => a.distance - b.distance);
    if (matching.length) return this.onMarker(matching[0].item);
    let nearest = 9, selected;
    for (const route of this.routes) {
      const coords = route.geometry.coordinates.map(c => this.project(c));
      for (let i = 1; i < coords.length; i++) {
        const d = segmentDistance(point, coords[i - 1], coords[i]);
        if (d < nearest) {
          nearest = d;
          selected = route;
        }
      }
    }
    if (selected) this.onRoute(selected.id);
  }
}
