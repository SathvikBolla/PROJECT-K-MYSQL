import {api} from "./dataset.js";

let configuration;

export function routingConfig() {
  configuration ??= api("/routing/config").catch(() => ({online: false, place_search: false, tile_url: null}));
  return configuration;
}

// Both the existing accident canvases and Leaflet use the same Web Mercator
// camera. Keep the data canvases interactive even when the tile server fails.
export async function attachBasemap(camera, target, attribution, onAvailability = () => {}) {
  const config = await routingConfig();
  if (!config.tile_url || !window.L) return false;
  const map = window.L.map(target, {
    zoomControl: false, attributionControl: false, zoomSnap: 0, zoomAnimation: false, fadeAnimation: false,
    markerZoomAnimation: false, dragging: false, scrollWheelZoom: false, doubleClickZoom: false,
    boxZoom: false, keyboard: false, touchZoom: false, trackResize: false,
  });
  const layer = window.L.tileLayer(config.tile_url, {maxZoom: 19, updateWhenIdle: true, keepBuffer: 1, noWrap: true});
  let loaded = false;
  const parent = target.parentElement;
  const credit = attribution.cloneNode(false);
  credit.removeAttribute("id");
  credit.textContent = config.tile_credit;
  credit.href = config.tile_credit_url;
  credit.hidden = true;
  attribution.after(credit);
  const setCredit = available => {
    const changed = parent.classList.contains("tiles-drawn") !== available;
    parent.classList.toggle("tiles-drawn", available);
    if (changed || !available) onAvailability(available);
    attribution.hidden = available;
    credit.hidden = !available;
  };
  layer.on("loading", () => { loaded = false; setCredit(false); });
  layer.on("tileload", () => { loaded = true; setCredit(true); });
  layer.on("load", () => { if (!loaded) setCredit(false); });
  let size = "", frame;
  camera.onCamera = (lon, lat, scale, width, height) => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      const dimensions = `${width}:${height}`;
      if (size !== dimensions) {
        size = dimensions;
        map.invalidateSize({pan: false, animate: false});
      }
      map.setView([lat, lon], Math.log2(scale / 256), {animate: false});
      if (!map.hasLayer(layer)) layer.addTo(map);
    });
  };
  camera.minScale = 2700;
  if (camera.center.every(value => value === 0)) camera.fit([[-125, 24], [-66, 50]]);
  else camera.changed();
  return true;
}
