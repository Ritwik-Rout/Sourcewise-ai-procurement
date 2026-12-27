"""Open the SQLite database and create its structure from schema.sql."""
import os
import sqlite3

REQUIRED_VIEWS = ["v_rfq_queue", "v_supplier_summary"]


def connect(database_path):
    folder = os.path.dirname(str(database_path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    connection = sqlite3.connect(str(database_path), check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def create_schema(connection, schema_path):
    with open(schema_path, encoding="utf-8") as handle:
        connection.executescript(handle.read())
    connection.commit()
    views = {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'view'")}
    for name in REQUIRED_VIEWS:
        if name not in views:
            raise ValueError(f"schema.sql does not create the view {name}")
    rows = connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    return sorted(row[0] for row in rows)
