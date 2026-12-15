# Project K on ngrok Free

The MacBook serves the existing FastAPI application and local MySQL data. ngrok forwards the public HTTPS endpoint exclusively to the read-only listener on loopback port 8018. The writable Government and ML demonstration stays on loopback port 8019, and MySQL stays on loopback port 33306.

| Public page | URL |
| --- | --- |
| Landing page | [Project K](https://uniformly-bakeshop-handbag.ngrok-free.dev/) |
| Citizen Portal | [Citizen Portal](https://uniformly-bakeshop-handbag.ngrok-free.dev/citizen) |
| Government Portal | [Government Portal](https://uniformly-bakeshop-handbag.ngrok-free.dev/government) |

The endpoint is available while the Mac is awake, connected, and running the public session. The ngrok dashboard assigns the development domain. Use the URL printed by the launcher if using a different account. [Assigned development domains](https://ngrok.com/docs/gateway/domains/index)

## Installation and account

The deployment used ngrok 3.39.14 on macOS. Install it only if needed, sign in to an existing ngrok Free account, and configure the agent privately using the command shown on the official dashboard. Keep the generated agent configuration and token outside Git. [macOS installation](https://ngrok.com/download/mac-os) · [Authtoken dashboard](https://dashboard.ngrok.com/get-started/your-authtoken)

```sh
brew install ngrok
ngrok version
ngrok config check
```

## Start, stop, and restart

From the repository root, use the managed macOS commands:

```sh
./start_project.sh
./status_project.sh
./stop_project.sh
```

`start_project.sh` opens Docker Desktop if necessary, starts or reuses the existing MySQL container, checks a read-only SQL query, activates `.venv-phase4`, starts the hardened public FastAPI profile on loopback port 8018, runs its existing security preflight, and then starts exactly one ngrok Free tunnel to port 8018. It verifies the local readiness endpoint and the public HTTPS landing page, both portals and readiness endpoint before printing the **actual** assigned URL. It starts `caffeinate -dimsu` to prevent sleep while the public session is active. It refuses occupied ports or another ngrok agent instead of replacing an existing deployment.

The startup command returns to the shell. `status_project.sh` reports MySQL, FastAPI, ngrok, sleep prevention and public HTTPS availability, clearly identifying an unmanaged listener if another launcher owns it. It prints the private runtime directory containing separate FastAPI, ngrok and caffeinate log and PID files. `stop_project.sh` sends SIGTERM only to processes whose PID, start time and command match its own records. It stops MySQL only if startup started that exact container and protected port 8019 is inactive. It leaves Docker Desktop, pre-existing MySQL containers, protected demo and unrelated listeners alone. If startup fails, it rolls back only what it started. Use `./start_project.sh` again to restart after shutdown.

Do not put the ngrok authtoken, MySQL passwords or model artifacts in these scripts or logs. The existing `.env` and private ngrok configuration remain in their current locations. Never tunnel 8019 or 33306. The Mac and its network must remain available for visitors.

The original foreground launcher remains available when a supervised terminal session is preferred. Stop that launcher before using the managed commands; they cannot both own ports 8018 and 4040. Run the following from the repository root with Docker Desktop available and the existing local Python environment and database configuration in place:

```sh
.venv-phase4/bin/python -m scripts.serve_ngrok
```

The launcher reuses the existing MySQL service and volume, checks the public account's actual table grants and active roles, checks the current road provenance migration, and verifies that sensitive routes and write operations are disabled. It starts the agent as `ngrok http 8018 --inspect=false` after those checks. It expects one HTTPS endpoint on the assigned free domain. An occupied port or an existing agent stops startup before another endpoint is created.

Press **Ctrl+C** in the launcher terminal to stop its public FastAPI process and tunnel. Run the same command again to restart. For a detached session, identify the `scripts.serve_ngrok` supervisor in Activity Monitor or with `pgrep -fl scripts.serve_ngrok`, then send that PID a TERM signal. The launcher leaves the other services running.

Start the protected demo separately when needed.

```sh
.venv-phase4/bin/python -m scripts.serve_local demo \
  --artifacts "$HOME/Downloads/PROJECT-K-FINAL-V12/data/artifacts"
```

Open the [local Government demo](http://127.0.0.1:8019/government) on the Mac. Never add a public tunnel for port 8019, MySQL, or the local ngrok inspector API.

## Security and compatibility

- The public profile uses `project_k_app` with table-scoped SELECT grants. It clears writer credentials, disables model inference, keeps forwarded headers untrusted, and hides Swagger, ReDoc, and the OpenAPI schema. The public Government browser displays read-only controls.
- HTTPS terminates at ngrok. The app and the agent forward to a loopback listener. The app serves its existing HTML, JavaScript, CSS, and API from one browser origin. One FastAPI worker keeps place selections and route evidence together. The browser continues to load configured USGS Leaflet tiles directly.
- On a first browser visit, select **Visit Site** on ngrok's free-plan warning. The frontend sends ngrok's documented skip-warning header on its own API calls to the free development domain. The initial visitor warning stays enabled. [Browser warning behavior](https://ngrok.com/docs/faq/browser-warning)
- The public profile compresses suitable responses, disables its access log and ngrok HTTP request inspection, and bounds Uvicorn concurrency at 32. Visible ngrok tabs check the dataset revision every 60 seconds, with immediate checks when opened or focused again. The local demo retains its existing polling behavior.

## Live verification

On **15 December 2026**, the managed commands were exercised on this Mac: startup completed the database and security preflight, printed the assigned HTTPS URL, and status confirmed MySQL, FastAPI, ngrok, `caffeinate`, and the public site. A second start was refused without interrupting the running processes. Shutdown stopped only its recorded FastAPI, ngrok, and `caffeinate` PIDs and left the pre-existing MySQL container running. A restart restored the public site. Public HTTPS readiness and both portal pages returned HTTP 200; an anonymous Government accident POST returned HTTP 403. `tests/test_ngrok_deployment.py` passed **2/2** after these script changes. The full regression suite was not rerun for this launcher-only update.

An independent HTTPS client verified the public TLS connection, landing and portal responses, Government record reads, and the public write boundary. Accident and location writes and ML predictions returned HTTP 403. Swagger, OpenAPI, and requests for environment, Git, and model files returned HTTP 404. The local demo independently reported writable Government access and verified inference readiness. The launcher also refused a second start while the existing Project K session held its lock. [HTTPS receipt](browser-verification/ngrok/https.json)

Fresh desktop and mobile Chromium sessions completed the visitor warning and used the actual public endpoint. The Portland example returned two OSRM alternatives at 23,537.3 m and 26,988.7 m. The test selected the second route. The Washington, DC example returned a 1,622.3 m route. Both tests used automatically populated dropdowns, loaded Leaflet and historical markers, opened an accident popup, displayed severity distributions, and started navigation. Both Government sessions exercised Density, Severity, and Combined heatmaps for Miami and verified that mutation controls were unavailable. [Browser receipt](browser-verification/ngrok/browser.json) · [Landing](browser-verification/ngrok/landing-desktop.jpg) · [Desktop Citizen](browser-verification/ngrok/citizen-desktop.jpg) · [Mobile Citizen](browser-verification/ngrok/citizen-mobile.jpg) · [Desktop Government](browser-verification/ngrok/government-desktop.jpg) · [Mobile Government](browser-verification/ngrok/government-mobile.jpg)

All 131 automated tests passed, including the original 129 and two tunnel checks. The two schemas each retained 200,000 historical observations, 183,488 selectable localities, 3,226,995 distinct location coordinates, three installed road graphs, and 699,918 frozen lookup rows. The 127 artifact hashes matched, and the 30,000-case replay matched frozen model probabilities. [Regression and data integrity](browser-verification/ngrok/integrity.json)

## Free usage and troubleshooting

The plan includes one assigned development domain, 1 GB of outbound transfer and 20,000 HTTP requests per month. The documented HTTP rate limit is 4,000 per minute. These are account-wide limits. Government map downloads, catalogue responses, and open sessions consume quota. Check usage in the dashboard when sharing the demonstration. [ngrok Free plan limits](https://ngrok.com/docs/pricing-limits/free-plan-limits)

Public OSRM and Nominatim each have a one-request-per-second ceiling and prohibit heavy use. Project K retains its public-provider spacing and shared local budget. Location lists come from MySQL, and geocoding runs only on explicit search. Public provider outages or throttles may limit live routing or search. [FOSSGIS OSRM policy](https://routing.openstreetmap.de/about.html) · [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/)

- For an offline endpoint, check that the Mac is awake and that the launcher still owns port 8018. Restart the public session if it ended.
- For a failed authorization check, use `ngrok config check` and the Free account dashboard. Enter or replace the token privately.
- For a failed preflight, fix the reported listener, MySQL, migration, or grant condition before starting a tunnel. Leave port 8019 private.
- When quota runs out, pause the demonstration and check the next reset date. Keep the account on Free.

[Historical dataset attribution and research-use terms](DATA_IMPORT_REPORT.md) · [Road and geographic source provenance](CITIZEN_ROAD_GAPS.md)
