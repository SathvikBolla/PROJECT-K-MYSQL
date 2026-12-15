# Project K on ngrok Free

The MacBook serves the existing FastAPI application and local MySQL data. ngrok forwards the public HTTPS endpoint exclusively to the protected editor listener on loopback port 8018. Both portals remain open for public viewing. Government changes and ML prediction require an editor session. Citizen and Government use the same isolated demo schema on this listener; the original operational schema remains separate. The unrestricted localhost demonstration may run on loopback port 8019, and MySQL stays on loopback port 33306. Neither 8019 nor MySQL is tunneled.

| Public page | URL |
| --- | --- |
| Landing page | [Project K](https://uniformly-bakeshop-handbag.ngrok-free.dev/) |
| Citizen Portal | [Citizen Portal](https://uniformly-bakeshop-handbag.ngrok-free.dev/citizen) |
| Government Portal | [Government Portal](https://uniformly-bakeshop-handbag.ngrok-free.dev/government) |

The endpoint is available while the Mac is awake, connected, and running the public session. The ngrok dashboard assigns the development domain. The editor launcher requires that domain to exactly match the private configured HTTPS origin; update the private setup before using a different account or assigned domain. [Assigned development domains](https://ngrok.com/docs/gateway/domains/index)

## Installation and account

The deployment used ngrok 3.39.14 on macOS. Install it only if needed, sign in to an existing ngrok Free account, and configure the agent privately using the command shown on the official dashboard. Keep the generated agent configuration and token outside Git. [macOS installation](https://ngrok.com/download/mac-os) · [Authtoken dashboard](https://dashboard.ngrok.com/get-started/your-authtoken)

```sh
brew install ngrok
ngrok version
ngrok config check
```

## One-time private editor setup

The isolated demo schema and its separate least-privilege reader and writer must already exist. Apply `database/migrations/011_authenticated_editor.sql` to **that schema only** with the existing migration runner before the first editor launch. It adds the `authenticated_editor` audit actor value and does not reset historical data. On a new installation with the existing ignored `.env.phase3-demo`, use:

```sh
.venv-phase4/bin/python - <<'PY'
from dataclasses import replace
from os import environ
from backend.config import Settings
from scripts.migrate import migrate
settings = replace(Settings.from_env(), database="project_k_mysql_demo",
                   username="root", password=environ["MYSQL_ROOT_PASSWORD"])
assert settings.database == "project_k_mysql_demo"
migrate(settings)
PY
```

The model artifact directory must be the existing verified release. On a new Mac, generate the private editor password once:

```sh
.venv-phase4/bin/python -m scripts.init_editor_secret \
  --origin https://uniformly-bakeshop-handbag.ngrok-free.dev \
  --artifacts "$HOME/Downloads/PROJECT-K-FINAL-V12/data/artifacts"
```

This writes a random password and its scrypt hash to user-owned mode-0600 files under `~/Library/Application Support/ProjectK/`, outside Git. The command refuses to overwrite existing secrets. Read the password privately from `~/Library/Application Support/ProjectK/editor-password.txt` when signing in; do not paste it into chat, logs, Git or screenshots. This Mac has already been provisioned. An editor password is distinct from ngrok and MySQL credentials.

## Start, stop, and restart

From the repository root, use the managed macOS commands:

```sh
./start_project.sh
./status_project.sh
./stop_project.sh
```

`start_project.sh` opens Docker Desktop if necessary, starts or reuses the existing MySQL container, checks a read-only SQL query, activates `.venv-phase4`, starts the authenticated editor FastAPI profile on loopback port 8018, and runs a security preflight before opening exactly one ngrok Free tunnel. The preflight checks the demo reader and writer grants, anonymous write denial, password login, authorized editing capability, model readiness and logout. Startup then verifies local readiness and public HTTPS pages before printing the actual URL. It starts `caffeinate -dimsu` to prevent sleep while the session is active and refuses duplicate processes.

The startup command returns to the shell. `status_project.sh` reports MySQL, FastAPI, ngrok, sleep prevention and public HTTPS availability, clearly identifying an unmanaged listener if another launcher owns it. It prints the private runtime directory containing separate FastAPI, ngrok and caffeinate log and PID files. `stop_project.sh` sends SIGTERM only to processes whose PID, start time and command match its own records. It stops MySQL only if startup started that exact container and protected port 8019 is inactive. It leaves Docker Desktop, pre-existing MySQL containers, protected demo and unrelated listeners alone. If startup fails, it rolls back only what it started. Use `./start_project.sh` again to restart after shutdown.

Do not put the ngrok authtoken, MySQL passwords or model artifacts in these scripts or logs. The existing `.env` and private ngrok configuration remain in their current locations. Never tunnel 8019 or 33306. The Mac and its network must remain available for visitors.

The original foreground launcher remains available when a supervised terminal session is preferred. Stop that launcher before using the managed commands; they cannot both own ports 8018 and 4040. Run the following from the repository root with Docker Desktop available and the existing local Python environment and database configuration in place:

```sh
.venv-phase4/bin/python -m scripts.serve_ngrok
```

The launcher reuses the existing MySQL service and volume, checks the demo reader's SELECT-only grants and the demo writer's scoped SELECT/INSERT/UPDATE grants, verifies the editor migration and protected API boundary, then starts `ngrok http 8018 --inspect=false`. It expects one HTTPS endpoint on the assigned free domain. An occupied port or existing agent stops startup before another endpoint is created.

Press **Ctrl+C** in the launcher terminal to stop its public FastAPI process and tunnel. Run the same command again to restart. For a detached session, identify the `scripts.serve_ngrok` supervisor in Activity Monitor or with `pgrep -fl scripts.serve_ngrok`, then send that PID a TERM signal. The launcher leaves the other services running.

Start the protected demo separately when needed.

```sh
.venv-phase4/bin/python -m scripts.serve_local demo \
  --artifacts "$HOME/Downloads/PROJECT-K-FINAL-V12/data/artifacts"
```

Open the [local Government demo](http://127.0.0.1:8019/government) on the Mac. Never add a public tunnel for port 8019, MySQL, or the local ngrok inspector API.

## Government editing procedure

Open the public [Government Portal](https://uniformly-bakeshop-handbag.ngrok-free.dev/government). Public visitors can inspect heatmaps and records without signing in. For changes, enter the private editor password in **Government editor access** and choose **Enable editing**. The existing Add, Edit, Delete and location controls then appear. The accident dialog's **Optional severity prediction** calls the existing frozen model. Choose **Log out of editor mode** when finished. A session expires after one hour or when the app restarts; reload and sign in again. Eight failed sign-in attempts within five minutes pause new sign-ins for five minutes.

## Security and compatibility

- The port 8018 editor profile uses `project_k_demo_reader` for public SELECT queries and `project_k_demo_writer` for permitted transaction writes. The isolated `project_k_mysql_demo` schema serves both portals and the frozen model's read-only lookup. The operational `project_k_mysql` schema remains separate. Swagger, ReDoc and OpenAPI are hidden on the tunnel.
- The editor password is verified server-side. A `Secure`, `HttpOnly`, `SameSite=Strict`, host-only cookie identifies a one-hour in-memory session. Every Government mutation and protected prediction also requires the exact configured HTTPS Origin and an in-memory CSRF token. Loopback source addresses and forwarded IP headers confer no privilege. Anonymous writes and predictions return HTTP 403. The actor kind is `authenticated_editor`, with no claim that this is a verified government identity. Audit and revision writes remain transactional.
- HTTPS terminates at ngrok. The app and the agent forward to a loopback listener. The app serves its existing HTML, JavaScript, CSS, and API from one browser origin. One FastAPI worker keeps place selections and route evidence together. The browser continues to load configured USGS Leaflet tiles directly.
- On a first browser visit, select **Visit Site** on ngrok's free-plan warning. The frontend sends ngrok's documented skip-warning header on its own API calls to the free development domain. The initial visitor warning stays enabled. [Browser warning behavior](https://ngrok.com/docs/faq/browser-warning)
- The public profile compresses suitable responses, disables its access log and ngrok HTTP request inspection, and bounds Uvicorn concurrency at 32. Visible ngrok tabs check the dataset revision every 60 seconds, with immediate checks when opened or focused again. The local demo retains its existing polling behavior.

## Live verification

On **15 December 2026**, the managed launcher stopped the prior read-only tunnel without stopping its pre-existing MySQL container, then started the editor profile and the same assigned ngrok domain. The preflight passed anonymous denial, password sign-in, authorized capability, model readiness and logout before opening the tunnel. An independent HTTPS client received HTTP 200 for readiness and both portals, HTTP 403 for anonymous accident/location writes and prediction, and HTTP 403 for cross-origin sign-in and mutation attempts. It received the required secure cookie flags and an actual frozen-model prediction after authorization.

A controlled HTTPS test created and edited one accident and one saved location in the isolated demo schema. Government severity and spatial totals rose after creation; Citizen route evidence rose on a genuine Los Angeles OSRM route. Severity and coordinate edits appeared in the Government data. The accident was soft-deleted and the location deactivated; active Government and Citizen totals returned to baseline. Six linked revision and audit events record the actions as `authenticated_editor`. MySQL auto-increment IDs had existing gaps, so the revision IDs are not consecutive from the prior revision. The original 200,000 historical observations remain active, and no Government test accident remains active. The automatic approval reviewer declined a redundant second mutation run after the successful cleanup because it would add another persistent audit trail. [Live HTTPS and SQL receipt](browser-verification/ngrok-editor/live-api.json)

Fresh desktop (1440×900) and mobile (390×844) Chromium sessions used the actual HTTPS endpoint. Both selected genuine Los Angeles pickup and destination options and displayed an OSRM road route with historical evidence. Both loaded Oregon/Portland Government Density, Severity and Combined heatmaps. Public viewing kept mutation controls hidden; password sign-in revealed View, Add, Edit, Delete, Add Location and Deactivate controls. The browser opened and closed the existing forms without creating more test records, then logout hid write controls again. There were no JavaScript page errors or horizontal page overflow. Session expiry was checked with a controlled clock in automated tests, not by waiting an hour on the public site. [Browser receipt](browser-verification/ngrok-editor/browser.json) · [Desktop Citizen](browser-verification/ngrok-editor/citizen-route-desktop.png) · [Mobile Citizen](browser-verification/ngrok-editor/citizen-route-mobile.png) · [Desktop editor](browser-verification/ngrok-editor/government-editor-desktop.png) · [Mobile editor](browser-verification/ngrok-editor/government-editor-mobile.png)

The earlier read-only deployment passed 131 tests and verified the two schemas' 200,000 historical rows, 183,488 localities, 3,226,995 distinct automatic location coordinates, three road graphs, 699,918 frozen lookup rows per schema, 127 model artifact hashes and 30,000 parity cases. New read-only SQL checks reconfirmed 200,000 original observations with unchanged S1/S2/S3 counts, 183,488 localities, 3,152,405 materialized road points, three road graphs and 699,918 frozen lookup rows in each schema. The nationwide distinct-coordinate union was not rerun during this authentication change. No geography or model artifacts were modified. [Earlier integrity receipt](browser-verification/ngrok/integrity.json) · [Post-change SQL counts](browser-verification/ngrok-editor/integrity.json)

The complete updated regression suite passed **135/135** with the verified model artifacts and cached Chromium configured; there were no skips or failures. The sole warning concerns Starlette TestClient's deprecated AnyIO portal alias. This includes the original browser, CRUD, routing, model and database tests plus editor-session and writer-grant checks. [Regression receipt](browser-verification/ngrok-editor/regression.json)

## Free usage and troubleshooting

The plan includes one assigned development domain, 1 GB of outbound transfer and 20,000 HTTP requests per month. The documented HTTP rate limit is 4,000 per minute. These are account-wide limits. Government map downloads, catalogue responses, and open sessions consume quota. Check usage in the dashboard when sharing the demonstration. [ngrok Free plan limits](https://ngrok.com/docs/pricing-limits/free-plan-limits)

Public OSRM and Nominatim each have a one-request-per-second ceiling and prohibit heavy use. Project K retains its public-provider spacing and shared local budget. Location lists come from MySQL, and geocoding runs only on explicit search. Public provider outages or throttles may limit live routing or search. [FOSSGIS OSRM policy](https://routing.openstreetmap.de/about.html) · [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/)

- For an offline endpoint, check that the Mac is awake and that the launcher still owns port 8018. Restart the public session if it ended.
- For a failed ngrok agent authorization check, use `ngrok config check` and the Free account dashboard. Enter or replace the token privately. For an editor sign-in failure, check that the private HTTPS origin matches the assigned URL and that the password file belongs to this user with mode 0600. Wait five minutes after eight failed password attempts.
- For a failed preflight, fix the reported listener, MySQL, migration, or grant condition before starting a tunnel. Leave port 8019 private.
- When quota runs out, pause the demonstration and check the next reset date. Keep the account on Free.

[Historical dataset attribution and research-use terms](DATA_IMPORT_REPORT.md) · [Road and geographic source provenance](CITIZEN_ROAD_GAPS.md)
