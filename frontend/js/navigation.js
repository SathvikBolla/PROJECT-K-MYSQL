import {html, CLASSES} from "./severity.js";

export const metres = value => value >= 1000 ? `${(value / 1000).toFixed(2)} km` : `${Math.round(value)} m`;
export const duration = value => value >= 60 ? `${(value / 60).toFixed(1)} min` : `${Math.round(value)} s`;
export const instructionText = step => `${step.kind[0].toUpperCase()}${step.kind.slice(1)}${step.road ? ` · ${step.road}` : ""}`;
const byId = id => document.getElementById(id);
const LOOKAHEAD = 180;

export class Navigation {
  constructor(onMove, verifyEvidence = async () => true) {
    this.onMove = onMove;
    this.verifyEvidence = verifyEvidence;
    this.voice = byId("voice");
    this.voiceAvailable = Boolean(window.speechSynthesis && window.SpeechSynthesisUtterance);
    byId("voice-label").hidden = !this.voiceAvailable;
    for (const control of ["start", "pause", "resume", "stop"]) byId(control).onclick = () => this[control]();
    byId("reset-sim").onclick = () => this.setRoute(this.route);
    this.setRoute(null);
  }

  setRoute(route) {
    this.cancel();
    this.route = route;
    this.elapsed = 0;
    this.state = "ready";
    this.warned = new Set();
    byId("advisories").replaceChildren();
    const steps = (route?.maneuvers ?? []).map(step => html("li", `${metres(step.at_m)} · ${instructionText(step)}`));
    byId("directions").querySelector("ol").replaceChildren(...steps);
    this.render(false);
  }

  start() {
    this.setRoute(this.route);
    this.resume();
  }

  resume() {
    if (!this.route) return;
    this.state = "playing";
    this.last = performance.now();
    this.render(true);
    this.frame = requestAnimationFrame(time => this.tick(time));
  }

  tick(time) {
    if (this.state !== "playing") return;
    const end = this.route.cumulative_s.at(-1);
    this.elapsed = Math.min(end, this.elapsed + Math.max(0, time - this.last) * .012);
    this.last = time;
    if (this.elapsed >= end) this.state = "complete";
    this.render(true);
    if (this.state === "playing") this.frame = requestAnimationFrame(next => this.tick(next));
  }

  cancel() {
    cancelAnimationFrame(this.frame);
    this.pending = new Set();
    if (this.spoke) window.speechSynthesis?.cancel();
    this.spoke = false;
  }

  pause() {
    this.cancel();
    this.state = "paused";
    this.render(false);
  }

  stop() {
    this.cancel();
    this.state = "stopped";
    this.render(false);
  }

  render(warn) {
    const active = Boolean(this.route);
    const labels = {ready: "Ready", playing: "Playing", paused: "Paused", stopped: "Stopped", complete: "Destination reached"};
    for (const [id, enabled] of Object.entries({
      start: active && ["ready", "stopped", "complete"].includes(this.state),
      pause: this.state === "playing", resume: this.state === "paused",
      stop: ["playing", "paused"].includes(this.state), "reset-sim": active,
    })) byId(id).disabled = !enabled;
    if (!active) {
      this.onMove(null);
      byId("simulation-status").textContent = "";
      byId("instruction").textContent = "";
      return;
    }
    const {coordinates} = this.route.geometry;
    const seconds = this.route.cumulative_s, distances = this.route.cumulative_m;
    let index = seconds.findIndex(value => value > this.elapsed);
    if (index < 1) index = seconds.length - 1;
    const fraction = this.state === "complete" ? 1 : Math.min(1, Math.max(0, (this.elapsed - seconds[index - 1]) /
      (seconds[index] - seconds[index - 1] || .001)));
    const travelled = distances[index - 1] + (distances[index] - distances[index - 1]) * fraction;
    this.onMove(coordinates[index - 1].map((value, i) => value + (coordinates[index][i] - value) * fraction));
    const totalMetres = distances.at(-1);
    byId("progress").value = 100 * travelled / totalMetres;
    const status = `${labels[this.state]} · ${metres(totalMetres - travelled)} remaining · ${duration(seconds.at(-1) - this.elapsed)} estimated`;
    if (byId("simulation-status").textContent !== status) byId("simulation-status").textContent = status;
    const next = this.route.maneuvers.find(step => step.at_m > travelled + 1) ?? this.route.maneuvers.at(-1);
    byId("instruction").textContent = instructionText(next);
    if (warn) this.warn(travelled);
  }

  warn(travelled) {
    if (this.state !== "playing") return;
    const route = this.route;
    const pending = this.pending;
    const eligible = [];
    route.historical.advisories.forEach((cluster, index) => {
      if (this.warned.has(index) || pending.has(index) ||
          cluster.at_m < travelled - 30 || cluster.at_m > travelled + LOOKAHEAD) return;
      pending.add(index);
      eligible.push([index, cluster]);
    });
    if (!eligible.length) return;
    this.verifyEvidence(route).then(current => {
      if (this.pending !== pending) return;
      for (const [index] of eligible) pending.delete(index);
      if (!current || this.state !== "playing") return;
      for (const [index, cluster] of eligible) {
        this.warned.add(index);
        const classes = CLASSES.filter(([id]) => cluster.counts[id]).map(([id, label]) => `${cluster.counts[id]} ${label.toLowerCase()}`);
        const message = `Historical observations nearby · ${classes.join(", ")}.`;
        const list = byId("advisories");
        list.prepend(html("p", message));
        while (list.children.length > 4) list.lastChild.remove();
        if (this.voice.checked && this.voiceAvailable) {
          this.spoke = true;
          window.speechSynthesis.speak(new window.SpeechSynthesisUtterance(message));
        }
      }
    });
  }
}
