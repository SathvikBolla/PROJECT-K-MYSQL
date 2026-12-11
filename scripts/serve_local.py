"""Serve the read-only local portal or the protected, isolated demonstration."""
from argparse import ArgumentParser
from dataclasses import replace

from dotenv import dotenv_values
import uvicorn

from backend.config import ROOT, Settings
from backend.database.connection import transaction
from backend.main import create_app
from backend.routing.provider_config import (PUBLIC_OSRM, PUBLIC_SEARCH, USGS_CREDIT, USGS_MAP, USGS_TILES,
                                            ProviderConfig)
from backend.security.write_policy import WritePolicy
from scripts.setup_government_demo import DEMO_DB, DEMO_READER, DEMO_WRITER


def local_profile(profile, offline, artifacts):
    settings = Settings.from_env()
    if settings.production or settings.host not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit("This launcher requires a local development configuration and MySQL on loopback.")
    if profile == "demo":
        env = dotenv_values(ROOT / ".env.phase3-demo")
        if (env.get("PK_DB_NAME"), env.get("PK_DB_USER"), env.get("PK_WRITER_USER")) != (DEMO_DB, DEMO_READER, DEMO_WRITER):
            raise SystemExit("Provision the isolated demo with python -m scripts.setup_government_demo first.")
        settings = replace(
            settings, database=DEMO_DB, username=DEMO_READER, password=env.get("PK_DB_PASSWORD", ""),
            writer_username=DEMO_WRITER, writer_password=env.get("PK_WRITER_PASSWORD", ""),
            write_policy=WritePolicy.configure("local-demo", "http://127.0.0.1:8019", "", production=False),
        )
    else:
        if (settings.database, settings.username) != ("project_k_mysql", "project_k_app"):
            raise SystemExit("Port 8018 requires the operational read-only Project K database account.")
        settings = replace(settings, write_policy=WritePolicy())
    if artifacts:
        settings = replace(settings, ml_enabled=True, ml_artifacts=artifacts)
    tiles = settings.providers.tile_url
    providers = (ProviderConfig() if offline else replace(
        settings.providers,
        osrm_url=settings.providers.osrm_url or PUBLIC_OSRM,
        search_url=settings.providers.search_url or PUBLIC_SEARCH,
        tile_url=tiles or USGS_TILES,
        tile_credit=settings.providers.tile_credit if tiles else USGS_CREDIT,
        tile_credit_url=settings.providers.tile_credit_url if tiles else USGS_MAP,
    ))
    return replace(settings, providers=providers)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("public", "demo"))
    parser.add_argument("--offline", action="store_true", help="Disable outbound map, search and routing services")
    parser.add_argument("--artifacts", help="Enable the verified model from this local artifact directory")
    args = parser.parse_args()
    settings = local_profile(args.profile, args.offline, args.artifacts)
    with transaction(settings) as db:
        db.execute("SELECT COUNT(*) AS count FROM citizen_geography_states")
        if db.fetchone()["count"] != 51:
            raise SystemExit("Import the US geography first with python -m scripts.import_us_geography --demo.")
    uvicorn.run(create_app(settings), host="127.0.0.1", port=8019 if args.profile == "demo" else 8018,
                proxy_headers=False)


if __name__ == "__main__":
    main()
