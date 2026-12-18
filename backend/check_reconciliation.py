"""Optional local measurements. Each synthetic import runs in a rolled-back schema."""
from math import ceil
from time import perf_counter, process_time
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.csv_input import GROUP
from app.database import make_engine
from app.main import create_app
from app.worker import claim, process


def workload(n, shape):
    rows = ["id,name,amount"]
    for i in range(n):
        if shape == "unique":
            row = f"{i % (n-1)},A,1"
        elif shape == "mixed":
            row = f"{i//4}," + ("A,1", "A,1.0", "B,2", "A,-1")[i % 4]
        elif shape == "duplicates":
            row = f"{i%10},A,1"
        else:
            row = f"{i%10},A,{i+1}"
        rows.append(row)
    expected = {"unique": [n-1,1,0,0], "mixed": [n//4]*4,
                "duplicates": [10,n-10,0,0], "conflicts": [10,0,n-10,0]}
    return ("\n".join(rows)+"\n").encode(), expected[shape]


def size(conn):
    return conn.scalar(sa.text("""SELECT sum(pg_total_relation_size(oid)) FROM pg_class
        WHERE relnamespace=current_schema()::regnamespace AND relkind='r'"""))


def trial(conn, settings, n, shape):
    schema = "measure_" + uuid4().hex
    conn.execute(sa.schema.CreateSchema(schema))
    conn.exec_driver_sql(f"SET LOCAL search_path TO {schema}")
    cfg = Config("alembic.ini")
    cfg.attributes["connection"] = conn
    command.upgrade(cfg, "head")
    raw, expected = workload(n, shape)
    policy = dict(business_key=[0], columns=[
        dict(name="id", kind="string"), dict(name="name", kind="string"),
        dict(name="amount", kind="decimal", minimum="0", exclude_min=True)])
    factory = sessionmaker(bind=conn, join_transaction_mode="create_savepoint")
    headers = {"Origin": settings.origin, "X-DQP-Request": "1"}
    with TestClient(create_app(settings, test_connection=conn), base_url=settings.origin, headers=headers) as c:
        c.post("/api/v1/session").raise_for_status()
        before = size(conn)
        lookups = 0

        @sa.event.listens_for(conn, "before_cursor_execute")
        def observe(db, cursor, stmt, args, context, many):
            nonlocal lookups
            if "record_versions.match_hash IN" in stmt:
                lookups += 1

        start = perf_counter()
        item = c.post("/api/v1/imports?filename=synthetic.csv", content=raw,
                      headers={"Content-Type":"text/csv", "Idempotency-Key":str(uuid4())}).raise_for_status().json()
        path = "/api/v1/imports/" + item["id"]
        saved = c.put(path + "/schema", json={"config_digest": None, "config": policy}).raise_for_status().json()
        c.post(path + "/start", params={"config_digest": saved["config_digest"]}).raise_for_status()
        split, cpu = perf_counter(), process_time()
        process(factory, claim(factory))
        elapsed, used = perf_counter()-split, process_time()-cpu
        summary = c.get(path + "/summary").raise_for_status().json()
        counts = [summary[k] for k in ("accepted","duplicate","conflict","invalid")]
        assert counts == expected and lookups == ceil(n/GROUP)-1, (counts, expected, lookups)
        print(n, shape, counts, "setup/worker/cpu", round(split-start,3), round(elapsed,3),
              round(used,3), "growth", size(conn)-before, "queries", lookups, flush=True)
        if n == 10000 and shape == "unique":
            conn.exec_driver_sql("ANALYZE record_versions")
            params = conn.exec_driver_sql(
                "SELECT import_id, workspace_id, match_hash FROM record_versions WHERE ordinal=1").one()
            plan = conn.exec_driver_sql("""EXPLAIN (ANALYZE, BUFFERS) SELECT ordinal, valid_from, fields
                FROM record_versions WHERE import_id=%s AND workspace_id=%s AND outcome='accepted'
                AND valid_from=1 AND ordinal<=9750 AND match_hash IN (%s) ORDER BY ordinal""",
                tuple(params))
            print("\n".join(plan.scalars()), flush=True)


def main():
    settings = Settings.load()
    if (settings.production or settings.database.host != "127.0.0.1"
            or settings.database.port != 55432 or settings.database.database != "dataquality"):
        raise RuntimeError("Requires local project database.")
    engine = make_engine(settings)
    try:
        for n in (100,1000,10000):
            for shape in ("unique","duplicates","conflicts","mixed"):
                with engine.connect() as conn:
                    tx = conn.begin()
                    try:
                        trial(conn, settings, n, shape)
                    finally:
                        tx.rollback()
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
