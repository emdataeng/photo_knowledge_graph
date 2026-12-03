"""
Connection to the project's Neo4j databases, shared by scan_photos.py and tools/tag_photos.py.

Not a program: imported by them. Credentials come from NEO4J_AUTH in .env and are never printed.
Python driver: https://neo4j.com/docs/python-manual/current/
"""

from pathlib import Path

from neo4j import GraphDatabase
from neo4j.exceptions import AuthError, ServiceUnavailable

PROJECT_ROOT = Path(__file__).resolve().parent
DATABASES = {  # compose.yaml: neo4j-real publishes 7687, neo4j-test publishes 7688; container_name as there
    "real": {"uri": "bolt://localhost:7687", "start": "docker compose up -d neo4j-real",
             "container": "photo_project_graph_real"},
    "test": {"uri": "bolt://localhost:7688", "start": "docker compose --profile test up -d neo4j-test",
             "container": "photo_project_graph_test"},
}
DATABASE_NAME = "neo4j"  # the default database of Neo4j Community


def read_neo4j_auth(env_path):
    """(user, password) from NEO4J_AUTH=user/password in .env. The values are never printed."""
    if not env_path.exists():
        raise ValueError(".env not found in the project root")
    for line in env_path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == "NEO4J_AUTH":
            user, sep, password = value.strip().strip('"').strip("'").partition("/")
            if sep and user and password:
                return user, password
            raise ValueError("NEO4J_AUTH in .env is not in the form user/password")
    raise ValueError("NEO4J_AUTH not found in .env")


def connect(db):
    """An open driver for the chosen database ('test' or 'real'), or a ConnectionError with what to do.
    https://neo4j.com/docs/python-manual/current/connect/"""
    auth = read_neo4j_auth(PROJECT_ROOT / ".env")
    # UNRECOGNIZED notifications ("property key / relationship type / label does not exist") are switched off:
    # they appear on the first scan into a database where e.g. File.modified or REPLACES was never written yet,
    # and Neo4j says of them "If you plan to create that property key in the future, no change is needed"
    # (https://neo4j.com/docs/status-codes/current/notifications/all-notifications/).
    # Other notifications (deprecation, performance) still come through. Filter option:
    # https://neo4j.com/docs/python-manual/current/result-summary/ ("Filter notifications").
    driver = GraphDatabase.driver(DATABASES[db]["uri"], auth=auth,
                                  notifications_disabled_classifications=["UNRECOGNIZED"])
    try:
        driver.verify_connectivity()
    except (ServiceUnavailable, OSError):
        driver.close()
        raise ConnectionError(f"cannot reach the {db} database. Is it running? "
                              f"Start it with: {DATABASES[db]['start']}") from None
    except AuthError:
        driver.close()
        raise ConnectionError(f"the {db} database refused the user/password from NEO4J_AUTH in .env") from None
    return driver


def run_read(driver, query, **params):
    """Run one read query; returns the records as dicts.
    https://neo4j.com/docs/python-manual/current/query-simple/"""
    records, _summary, _keys = driver.execute_query(query, params, database_=DATABASE_NAME,
                                                    routing_="r")
    return [r.data() for r in records]
