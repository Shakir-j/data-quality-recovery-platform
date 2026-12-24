"""Local-only Phase 4 probe. Reuse synthetic integration scenarios and disposable schemas."""
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

import sqlalchemy as sa

sys.path.insert(0, str(Path(__file__).parent / "tests"))
from app.config import Settings
from test_repairs import DATA, RULES, SESSION, approve, browser, create, lab, monitored, picks, preview, send


def measure():
    with lab() as (engine, _), browser(Settings.load(), engine) as client:
        statements = []

        @sa.event.listens_for(engine, "before_cursor_execute")
        def count(*args):
            statements.append(1)

        def read(name, url):
            durations = []
            for _ in range(7):
                statements.clear()
                t = perf_counter()
                response = client.get(url).raise_for_status()
                durations.append(round(1000*(perf_counter()-t), 2))
            print(name, min(durations), median(durations), max(durations),
                  "ms", len(statements), "statements", len(response.content), "bytes")

        client.post(SESSION).raise_for_status()
        dataset = create(client)
        for _ in range(4):
            ident = send(client, dataset, DATA).raise_for_status().json()["id"]
            path = monitored(client, engine, ident, RULES)
        read("dashboard", "/api/v1/imports?limit=20")
        read("dashboard + worker", "/api/v1/imports?limit=20&service=true")
        read("history", "/api/v1/datasets/"+dataset)
        read("suggestions", path+"/repairs?revision=1&offset=0")
        selected = picks(client, path, 1, *range(14, 134))
        start = perf_counter()
        req, view = preview(client, path, selected)
        split = perf_counter()
        assert approve(client, path, req)["count"] == 120
        assert view["after"]["accepted"] == 121
        print("preview, approval ms", round(1000*(split-start), 2), round(1000*(perf_counter()-split), 2))


if __name__ == "__main__":
    measure()
