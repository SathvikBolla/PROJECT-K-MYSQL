"""Deterministic Chromium checks of the real navigation module and speech boundary."""
import pytest

from test_browser import browser_run

CONTROLS = """
<!doctype html><meta charset="utf-8">
<button id="start"></button><button id="pause"></button><button id="resume"></button>
<button id="stop"></button><button id="reset-sim"></button>
<label id="voice-label"><input id="voice" type="checkbox"></label>
<progress id="progress" max="100"></progress><p id="simulation-status"></p>
<p id="instruction"></p><div id="advisories"></div><details id="directions"><ol></ol></details>
"""

# A road polyline turns twice. Segment times are 12, 24, 12 seconds and
# distances are 120, 240, 120 metres. The browser clock runs at 12x.
ROUTE = {
    "geometry": {"coordinates": [[-87.0, 41.0], [-86.98, 41.0], [-86.96, 41.02], [-86.96, 41.04]]},
    "distance_m": 480.0, "cumulative_m": [0, 120, 360, 480], "cumulative_s": [0, 12, 36, 48],
    "maneuvers": [{"kind": "depart", "at_m": 0}, {"kind": "left", "at_m": 120},
                  {"kind": "right", "at_m": 360}, {"kind": "arrive", "at_m": 480}],
    "historical": {"advisories": [{"at_m": 300, "counts": {"S2": 2}}]},
}


@pytest.fixture
def navigation_page(browser_run):
    browser, root = browser_run
    context = browser.new_context()
    page = context.new_page()
    page.route(root + "/navigation-test", lambda route: route.fulfill(status=200, content_type="text/html", body=CONTROLS))
    page.goto(root + "/navigation-test")
    page.evaluate("""
      async route => {
        const {Navigation} = await import("/js/navigation.js");
        let now = 0, frame;
        Object.defineProperty(performance, "now", {value: () => now});
        window.requestAnimationFrame = callback => { frame = callback; return 1; };
        window.cancelAnimationFrame = () => { frame = undefined; };
        let point, verifier = async () => true;
        const history = document.getElementById("advisories");
        window.scenario = {
          route, Navigation, controls: id => document.getElementById(id),
          make() { return new Navigation(value => point = value, item => verifier(item)); },
          check(fn) { verifier = fn; },
          click(id) { this.controls(id).click(); },
          snap() {
            return {point, progress: this.controls("progress").value,
                    status: this.controls("simulation-status").textContent,
                    warnings: Array.from(history.children, item => item.textContent)};
          },
          async advance(ms) {
            now += ms;
            const tick = frame;
            frame = undefined;
            tick?.(now);
            await Promise.resolve();
            return this.snap();
          }
        };
      }
    """, ROUTE)
    try:
        yield page
    finally:
        context.close()


def test_segment_interpolation_pause_resume_and_arrival(navigation_page):
    points = navigation_page.evaluate("""
      async () => {
        const t = scenario, nav = t.make();
        nav.setRoute(t.route);
        t.click("start");
        const snapshots = [t.snap()];
        for (const ms of [500, 500, 1000]) snapshots.push(await t.advance(ms));
        t.click("pause");
        snapshots.push(await t.advance(5000));
        t.click("resume");
        snapshots.push(t.snap());
        for (const ms of [1000, 500, 500, 100]) snapshots.push(await t.advance(ms));
        return snapshots;
      }
    """)
    expected = [
        ((-87.0, 41.0), 0),
        ((-86.99, 41.0), 60),
        ((-86.98, 41.0), 120),
        ((-86.97, 41.01), 240),
        ((-86.97, 41.01), 240),
        ((-86.97, 41.01), 240),
        ((-86.96, 41.02), 360),
        ((-86.96, 41.03), 420),
        ((-86.96, 41.04), 480),
        ((-86.96, 41.04), 480),
    ]
    for sample, (coordinate, travelled) in zip(points, expected, strict=True):
        assert sample["point"] == pytest.approx(coordinate, abs=1e-12)
        assert sample["progress"] == pytest.approx(100 * travelled / 480)
        assert f"{480 - travelled} m remaining" in sample["status"]
    assert points[4]["status"].startswith("Paused")
    assert points[5]["status"].startswith("Playing")
    assert points[-2]["status"] == "Destination reached · 0 m remaining · 0 s estimated"
    assert points[-1] == points[-2]


def test_advisory_boundary_duplicate_suppression_and_speech(navigation_page):
    result = navigation_page.evaluate("""
      async () => {
        const t = scenario;
        const requests = [], cancellations = [], verifiedAt = [];
        const native = Boolean(window.speechSynthesis && window.SpeechSynthesisUtterance);
        if (!native) throw new Error("Chromium has no native speech interfaces for this check");
        window.speechSynthesis.speak = utterance => requests.push({
          nativeUtterance: utterance instanceof SpeechSynthesisUtterance, text: utterance.text
        });
        window.speechSynthesis.cancel = () => cancellations.push(requests.length);
        t.check(async () => { verifiedAt.push(t.snap().progress); return true; });
        const nav = t.make();
        nav.setRoute(t.route);
        t.controls("voice").checked = true;
        t.click("start");
        const outside = await t.advance(999);
        const boundary = await t.advance(1);
        const afterNextFrame = await t.advance(20);
        t.click("stop");
        t.click("start");
        await t.advance(1000);
        t.click("reset-sim");
        t.controls("voice").checked = false;
        t.click("start");
        const silent = await t.advance(1000);
        return {outside, boundary, afterNextFrame, silent, requests, cancellations, verifiedAt};
      }
    """)
    assert result["outside"]["warnings"] == []
    assert result["outside"]["progress"] == pytest.approx(100 * 119.88 / 480)
    assert result["boundary"]["progress"] == 25
    assert result["boundary"]["point"] == pytest.approx((-86.98, 41.0))
    alert = "Historical observations nearby · 2 moderate."
    assert result["boundary"]["warnings"] == result["afterNextFrame"]["warnings"] == result["silent"]["warnings"] == [alert]
    assert result["verifiedAt"] == [25, 25, 25]
    assert result["requests"] == [{"nativeUtterance": True, "text": alert}] * 2
    assert result["cancellations"] == [1, 2]


def test_stale_inflight_and_unsupported_speech_keep_visual_playback_safe(navigation_page):
    result = navigation_page.evaluate("""
      async () => {
        const t = scenario;
        Object.defineProperty(window, "speechSynthesis", {value: undefined});
        const nav = t.make();
        nav.setRoute(t.route);
        const checks = [];
        t.check(() => new Promise(resolve => checks.push(resolve)));
        t.controls("voice").checked = true;
        t.click("start");
        await t.advance(1000);
        t.click("pause");
        t.click("resume");
        await t.advance(20);
        checks[0](true);
        const pausedRequest = await t.advance(20);
        checks[1](false);
        await Promise.resolve();
        const stale = t.snap();
        await t.advance(20);
        checks[2](true);
        await Promise.resolve();
        const verified = t.snap();
        t.click("reset-sim");
        return {pausedRequest, stale, verified, reset: t.snap(),
                voiceHidden: t.controls("voice-label").hidden};
      }
    """)
    assert result["pausedRequest"]["warnings"] == result["stale"]["warnings"] == []
    assert result["verified"]["warnings"] == ["Historical observations nearby · 2 moderate."]
    assert result["reset"]["warnings"] == []
    assert result["reset"]["progress"] == 0
    assert result["voiceHidden"] is True
