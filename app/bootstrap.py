"""Build everything the service needs: database, demo data, models, policy index."""
import shutil

from app import config, seed_data
from app.db import repository as repo
from app.db.connection import connect, create_schema
from app.knowledge import index_manual
from app.ml import Models, train_all
from app.rfq_store import auto_award
from app.security import hash_password


def setup_database(connection):
    tables = create_schema(connection, config.SCHEMA_PATH)
    suppliers, items, contracts, rfqs, invitations, quotes = seed_data.as_rows()
    ref = repo.load_reference_data(connection, suppliers, items, contracts)
    for username, full_name, role, password, supplier_id in config.SEED_USERS:
        repo.insert_user(connection, username, full_name, role, hash_password(password), supplier_id)
    loaded = repo.load_rfqs(connection, rfqs, invitations, quotes)
    awarded = auto_award(connection, repo.now_iso())
    return {"tables": tables, **ref, **loaded, **awarded}


def build(reset=False):
    if reset and config.DATABASE_PATH.exists():
        config.DATABASE_PATH.unlink()
    fresh = not config.DATABASE_PATH.exists()
    connection = connect(config.DATABASE_PATH)
    summary = setup_database(connection) if fresh else {"tables": create_schema(connection, config.SCHEMA_PATH)}
    if not (config.MODEL_DIRECTORY / "model_metrics.json").exists():
        summary["model_metrics"] = train_all(config.MODEL_DIRECTORY)
    index = index_manual(connection)
    return connection, Models(config.MODEL_DIRECTORY), index, summary


def reset_models():
    shutil.rmtree(config.MODEL_DIRECTORY, ignore_errors=True)


if __name__ == "__main__":
    _, _, _, info = build(reset=True)
    for key, value in info.items():
        print(f"{key}: {value}")
