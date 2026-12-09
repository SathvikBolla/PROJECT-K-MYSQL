"""Verify a fresh isolated Linux Docker installation from exact approved input files."""
import argparse
from contextlib import ExitStack
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from dotenv import dotenv_values
import pymysql

from backend.config import ROOT, Settings
from backend.database.connection import connect, transaction
from backend.ml.assets import pinned_manifest, verify_files
from scripts.verify_catalogue import BASELINES

PUBLIC_IMAGE = "project-k-mysql:phase5-public"
DEMO_IMAGE = "project-k-mysql:phase5-protected"
API = "/api/v1"
BOOT = """import json,sys
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
method,path,origin,body=sys.argv[1:]
payload=json.loads(body)
try:
 r=urlopen(Request('http://127.0.0.1:8000'+path,data=None if payload is None else json.dumps(payload).encode(),
     method=method,headers={'Origin':origin,'Content-Type':'application/json'}),timeout=20)
except HTTPError as e:
 r=e
except URLError:
 print(json.dumps([503,{"status":"connecting"}]))
 sys.exit(0)
text=r.read().decode()
print(json.dumps([r.code,json.loads(text) if r.headers.get('Content-Type','').startswith('application/json') else text]))
"""


def command(*parts, **options):
    return subprocess.run(parts, text=True, check=True, **options)


def capture(*parts):
    return subprocess.check_output(parts, text=True).strip()


def await_ready(check, description, timeout=45):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        try:
            if check():
                return
        except (OSError, pymysql.MySQLError, subprocess.CalledProcessError):
            pass
        sleep(.5)
    raise RuntimeError(f"Timeout waiting for {description}")


def environment_file(path, values):
    with path.open("x") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.writelines(f"{key}={value}\n" for key, value in values.items())


def certificates(directory):
    directory.mkdir()
    config = directory / "ca.cnf"
    config.write_text("""[req]
distinguished_name = dn
[dn]
[v3_ca]
basicConstraints = critical,CA:TRUE,pathlen:0
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always
""")
    with open(os.devnull, "w") as quiet:
        command("openssl", "req", "-x509", "-nodes", "-newkey", "rsa:2048", "-days", "2", "-subj",
                "/CN=Project K ephemeral QA CA", "-config", str(config), "-extensions", "v3_ca",
                "-keyout", "ca.key", "-out", "ca.pem", cwd=directory, stderr=quiet)
        for name, san in (("mysql", "DNS:mysql,IP:127.0.0.1"), ("web", "IP:127.0.0.1")):
            service = directory / name
            service.mkdir()
            (service / "extensions").write_text(
                "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
                "authorityKeyIdentifier=keyid:always\nsubjectKeyIdentifier=hash\n"
                "subjectAltName=" + san + "\nextendedKeyUsage=serverAuth\n")
            command("openssl", "req", "-nodes", "-newkey", "rsa:2048", "-subj", f"/CN={name}",
                    "-keyout", str(service / "key.pem"), "-out", str(service / "request.csr"), cwd=directory, stderr=quiet)
            command("openssl", "x509", "-req", "-in", str(service / "request.csr"), "-CA", "ca.pem", "-CAkey", "ca.key",
                    "-CAcreateserial", "-days", "2", "-extfile", str(service / "extensions"), "-out",
                    str(service / "cert.pem"), cwd=directory, stderr=quiet)
            command("openssl", "verify", "-x509_strict", "-verify_ip", "127.0.0.1",
                    "-CAfile", str(directory / "ca.pem"), str(service / "cert.pem"), stdout=quiet)
            shutil.copy2(directory / "ca.pem", service / "ca.pem")
            # The temp parent is private. The container's non-root UID needs read access inside its private mount.
            (service / "key.pem").chmod(0o644)


def run(args, log):
    report = {"steps_seconds": {}}
    prefix = "pk-phase5-" + uuid4().hex[:10]
    steps = report["steps_seconds"]

    def timed(name, function, *params):
        start = monotonic()
        result = function(*params)
        steps[name] = round(monotonic() - start, 3)
        print(name, steps[name], flush=True)
        return result

    with TemporaryDirectory(prefix="phase5-install-", dir=args.report.parent) as work, ExitStack() as stack:
        work = Path(work)
        fresh = work / "checkout"
        fresh.mkdir()
        for directory in ("backend", "frontend", "database", "docs", "scripts"):
            shutil.copytree(ROOT / directory, fresh / directory, ignore=shutil.ignore_patterns("__pycache__"))
        for name in (".env.example", ".dockerignore", "Dockerfile", "requirements.txt", "requirements-dev.txt", "requirements-ml.txt"):
            shutil.copy2(ROOT / name, fresh / name)
        (fresh / "data").mkdir()
        shutil.copy2(ROOT / "data/road-scopes.json", fresh / "data/road-scopes.json")
        tls = work / "tls"
        certificates(tls)
        clean = {key: value for key, value in os.environ.items() if not key.startswith(("PK_", "MYSQL_"))}
        venv = fresh / ".venv"
        timed("independent_venv", command, sys.executable, "-m", "venv", str(venv))
        py = str(venv / "bin/python")
        timed("provisioning_dependencies", lambda: command(py, "-m", "pip", "install", "--disable-pip-version-check",
                                                           "-r", "requirements-dev.txt", cwd=fresh, env=clean, stdout=log, stderr=log))

        def python(module, *values):
            return command(py, "-m", module, *map(str, values), cwd=fresh, env=clean, stdout=log, stderr=log)

        python("scripts.init_local_env")
        credentials = dotenv_values(fresh / ".env")
        root_file = work / "mysql.env"
        environment_file(root_file, {"MYSQL_ROOT_PASSWORD": credentials["MYSQL_ROOT_PASSWORD"], "MYSQL_ROOT_HOST": "%"})

        def docker(*parts):
            return capture("docker", *parts)

        def mount(src, dst):
            return ["--mount", f"type=bind,source={src},target={dst},readonly"]

        def cleanup(*parts):
            subprocess.run(("docker", *parts), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

        network, volume, mysql = [prefix + suffix for suffix in ("-net", "-data", "-mysql")]
        docker("network", "create", network)
        stack.callback(cleanup, "network", "rm", network)
        docker("volume", "create", volume)
        stack.callback(cleanup, "volume", "rm", volume)
        docker("run", "-d", "--name", mysql, "--network", network, "--network-alias", "mysql", "--env-file",
               str(root_file), "-p", "127.0.0.1::3306", "-v", volume + ":/var/lib/mysql",
               *mount(tls / "mysql", "/qa-tls"), "mysql:8.4", "--ssl-ca=/qa-tls/ca.pem",
               "--ssl-cert=/qa-tls/cert.pem", "--ssl-key=/qa-tls/key.pem", "--require-secure-transport=ON")
        stack.callback(cleanup, "rm", "-f", mysql)
        stack.callback(subprocess.run, ("docker", "logs", "--tail", "30", mysql), stdout=log, stderr=log)
        port = int(docker("port", mysql, "3306/tcp").rsplit(":", 1)[1])
        ca = str(tls / "ca.pem")
        clean.update(PK_DB_PORT=str(port), PK_DB_TLS_CA=ca)
        settings = replace(Settings.from_env(), host="127.0.0.1", port=port, tls_ca=ca, production=False,
                           database="project_k_mysql", username="project_k_app", password=credentials["PK_DB_PASSWORD"])
        root = replace(settings, username="root", password=credentials["MYSQL_ROOT_PASSWORD"])
        def mysql_ready():
            connect(root, database=False).close()
            return True

        timed("mysql_startup", await_ready, mysql_ready, "fresh TLS MySQL")
        python("scripts.bootstrap_database")
        timed("schema_migration", python, "scripts.migrate")
        timed("schema_migration_rerun", python, "scripts.migrate")
        python("scripts.bootstrap_database", "--runtime-grants")
        timed("history_import", python, "scripts.import_history", "--csv", args.historical_csv,
              "--snapshot", args.historical_snapshot, "--report", fresh / "data/history.json")
        scopes = json.loads((fresh / "data/road-scopes.json").read_text())
        road_counts = []
        for scope, info in scopes.items():
            path = fresh / f"data/{scope}.json"
            timed(scope + "_pbf_import", python, "scripts.import_roads", scope,
                  args.road_pbfs / (info["bbbike"] + ".osm.pbf"), "--sha256", BASELINES[scope][0], "--report", path)
            road_counts.append(json.loads(path.read_text()))
        assert sum(entry["nodes"] for entry in road_counts) == 1195739
        assert sum(entry["directed_edges"] for entry in road_counts) == 2380156
        timed("road_barrier_import", python, "scripts.import_barriers", args.road_pbfs)
        timed("location_validation", python, "scripts.validate_route_locations", "--save", "--report", fresh / "data/locations.json")
        with transaction(settings) as db:
            db.execute("SELECT COUNT(*) AS n FROM routing_location_checks")
            assert db.fetchone()["n"] == 112
            db.execute("SELECT VERSION() AS version")
            report["mysql_version"] = db.fetchone()["version"]
            db.execute("SHOW SESSION STATUS LIKE 'Ssl_cipher'")
            report["mysql_tls_cipher"] = db.fetchone()["Value"]
            assert report["mysql_tls_cipher"]
        try:
            connect(replace(settings, tls_ca=str(tls / "web/cert.pem"))).close()
        except (pymysql.MySQLError, ssl.SSLError):
            report["mysql_rejects_untrusted_certificate"] = True
        else:
            raise RuntimeError("MySQL trusted a mismatched CA")
        timed("operational_frozen_import", python, "scripts.import_fitted_history", args.artifacts)
        timed("demo_initialization", python, "scripts.setup_government_demo")
        timed("demo_frozen_import", python, "scripts.import_fitted_history", args.artifacts, "--demo")

        for target, image in (("public", PUBLIC_IMAGE), ("protected", DEMO_IMAGE)):
            timed(target + "_image_build", lambda: command("docker", "build", "--target", target, "-t", image, str(fresh),
                                                           stdout=log, stderr=log))
        shared = {"PK_DB_HOST": "mysql", "PK_DB_PORT": "3306", "PK_DB_TLS_CA": "/qa-ca/ca.pem"}
        public_file, demo_file = work / "public.env", work / "demo.env"
        environment_file(public_file, {**shared, "PK_DB_PASSWORD": settings.password})
        demo_values = dict(dotenv_values(fresh / ".env.phase3-demo"))
        demo_values["PK_WRITE_ORIGIN"] = "http://127.0.0.1:8000"
        environment_file(demo_file, {**shared, **demo_values, "PK_ENV": "development",
                                     "PK_ML_ENABLED": "1", "PK_ML_ARTIFACTS": "/frozen"})

        def start(suffix, mode, file, *options):
            name = prefix + suffix
            docker("run", "-d", "--name", name, "--network", network, "--env-file", str(file),
                   *mount(tls / "web", "/qa-ca"), *options)
            stack.callback(cleanup, "rm", "-f", name)
            stack.callback(subprocess.run, ("docker", "logs", "--tail", "40", name), stdout=log, stderr=log)
            uid = docker("exec", name, "id", "-u")
            assert uid == "10001"
            report[mode + "_non_root_uid"] = int(uid)
            report[mode + "_python_version"] = docker("exec", name, "python", "-VV")
            return name

        cli = ["uvicorn", "backend.main:app", "--no-proxy-headers", "--port", "8000"]
        public = start("-public", "public", public_file, "-p", "127.0.0.1::8000", PUBLIC_IMAGE, *cli,
                       "--host", "0.0.0.0", "--ssl-keyfile=/qa-ca/key.pem", "--ssl-certfile=/qa-ca/cert.pem")
        public_url = "https://127.0.0.1:" + docker("port", public, "8000/tcp").rsplit(":", 1)[1]
        https = ssl.create_default_context(cafile=ca)
        def call(path, method="GET", data=None, context=https):
            encoded = None if data is None else json.dumps(data).encode()
            request = Request(public_url + path, method=method, data=encoded,
                              headers={"Content-Type": "application/json"})
            try:
                response = urlopen(request, timeout=10, context=context)
            except HTTPError as error:
                response = error
            with response:
                result = response.read().decode()
                return response.code, json.loads(result) if path.startswith(API) else result

        await_ready(lambda: call(API + "/ready")[0] == 200, "public HTTPS")
        assert all(call(path)[0] == 200 for path in ("/", "/citizen", "/government", "/css/site.css"))
        assert call(API + "/government/severity")[1]["total"] == 200000
        assert call(API + "/government/accidents", "POST", {})[0] == 403
        assert call(API + "/ml/predict", "POST", {})[0] == 403
        assert call(API + "/ml/model")[1]["verification_status"] == "disabled"
        try:
            call(API + "/ready", context=ssl.create_default_context())
        except OSError:
            report["https_rejects_untrusted_certificate"] = True
        else:
            raise RuntimeError("HTTPS did not require the expected CA")
        report["https_verified"] = True

        frozen = work / "runtime-artifacts"
        frozen.mkdir()
        manifest = pinned_manifest(args.artifacts)
        approved = verify_files(args.artifacts, manifest, offline=False)
        for name in ("optimized-model.manifest.json", *approved):
            destination = frozen / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(args.artifacts / name, destination)
        demo = start("-demo", "protected", demo_file, *mount(frozen, "/frozen"), DEMO_IMAGE, *cli, "--host", "127.0.0.1")

        def inside(container, path, method="GET", content=None, origin="http://127.0.0.1:8000"):
            return json.loads(docker("exec", container, "python", "-c", BOOT, method, path, origin, json.dumps(content)))

        await_ready(lambda: inside(demo, API + "/ready")[0] == 200, "protected container")
        assert docker("port", demo) == ""
        model = json.loads((fresh / "backend/ml/parity-acceptance.json").read_text())
        fixture = {"features": model["startup"]["features"]}
        status, result = inside(demo, API + "/ml/predict", "POST", fixture)
        assert status == 200 and result["cluster"] == 5 and result["predicted_original_severity"] == 4
        delta = max(abs(left-right) for left, right in zip(result["raw_class_probabilities"],
                    model["startup"]["expected"]["raw_probabilities"], strict=True))
        assert delta <= 1e-12
        report["container_startup_probability_delta"] = delta
        assert inside(demo, API + "/ml/predict", "POST", fixture, "https://wrong.local")[0] == 403
        with transaction(settings) as db:
            db.execute("SELECT id FROM cities WHERE state_code='IL' AND name='Chicago'")
            chicago = db.fetchone()["id"]
        locations = inside(demo, API + f"/catalog/locations?city_id={chicago}")[1]
        places = {entry["name"]: entry["id"] for entry in locations["items"]}
        route = {"city_id": chicago, "origin_id": places["North/Clybourn"], "destination_id": places["Quincy"],
                 "departure": "2026-12-09T12:00"}
        status, routes = inside(demo, API + "/routes/compare", "POST", route)
        assert status == 200 and len(routes["routes"]) == 2
        point = routes["routes"][0]["geometry"]["coordinates"]
        lon, lat = point[len(point)//2]
        accident = {"state": "IL", "city_id": chicago, "longitude": lon, "latitude": lat,
                    "severity": "S3", "description": "Isolated fresh deployment verification", "request_key": str(uuid4())}
        created, result = inside(demo, API + "/government/accidents", "POST", accident)
        assert created == 201
        accident_id = result["item"]["id"]
        docker("restart", demo)
        await_ready(lambda: inside(demo, API + "/ready")[0] == 200, "demo restart")
        assert inside(demo, API + f"/government/accidents/{accident_id}")[1]["severity"] == "S3"
        unavailable = start("-missing", "missing_artifacts", demo_file, DEMO_IMAGE, *cli, "--host", "127.0.0.1")
        await_ready(lambda: inside(unavailable, API + "/ready")[0] == 200, "model-unavailable container")
        assert inside(unavailable, API + "/ml/predict", "POST", fixture)[0] == 503
        assert inside(unavailable, "/government")[0] == 200
        docker("stop", "-t", "5", mysql)
        assert call(API + "/health")[0] == 200 and call(API + "/ready")[0] == 503
        docker("start", mysql)
        await_ready(lambda: call(API + "/ready")[0] == 200, "MySQL recovery after restart")
        assert call(API + "/government/severity")[1]["total"] == 200000
        assert inside(demo, API + f"/government/accidents/{accident_id}")[0] == 200
        report["container_stats"] = [json.loads(line) for line in docker(
            "stats", "--no-stream", "--format", "{{json .}}", public, demo, mysql).splitlines()]
        report.update(passed=True, phase5_check_id=prefix, fresh_historical_rows=200000,
                      road_nodes=1195739, directed_edges=2380156, selectable_locations=112,
                      demo_record_persisted_with_mysql_and_app_restart=True,
                      public_mode="read-only", demo_mode="unpublished container loopback",
                      missing_model_does_not_block_portals=True,
                      db_unavailable_returns_503_and_recovers=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("historical-csv", "historical-snapshot", "road-pbfs", "artifacts", "report"):
        parser.add_argument("--" + name, type=lambda path: Path(path).resolve(), required=True)
    args = parser.parse_args()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.with_suffix(".log").open("w") as log:
        report = run(args, log)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
