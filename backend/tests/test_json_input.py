from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app.database import chunks, jobs
from app.json_input import InvalidJSON, inspect, records
from app.worker import claim, process
from test_corrections import DATA, correct, proposal
from test_imports import factory_for, URL
from test_reconciliation import finish, policy
from test_schema_api import save, start
from test_sessions import SESSION, browser, db, isolated, settings

JSON = (Path(__file__).resolve().parents[2] / "data/samples/corrections-demo.json").read_bytes()


def send(c, raw, key=None, name="example.json"):
    return c.post(URL + "/json", params={"filename":name}, content=raw,
                  headers={"Content-Type":"application/json", "Idempotency-Key":str(key or uuid4())})


def queue(c, raw, cfg):
    path = URL + "/" + send(c, raw).raise_for_status().json()["id"]
    schema = c.get(path+"/schema").raise_for_status().json()
    assert [s["name"] for s in schema["suggestions"]] == [col["name"] for col in cfg["columns"]]
    digest = save(c, path, cfg).raise_for_status().json()["config_digest"]
    assert start(c, path, digest).status_code == 202
    return path


def test_programmatic_json_and_csv_equivalence(settings, db):
    with browser(settings, db) as c, browser(settings, db) as other:
        c.post(SESSION)
        other.post(SESSION)
        spec = c.get("/openapi.json").raise_for_status().json()
        assert "examples" in spec["paths"][URL + "/json"]["post"]["requestBody"]["content"]["application/json"]
        path = queue(c, JSON, policy(0))
        assert db.scalar(sa.select(chunks.c.payload)) == JSON
        assert other.get(path).status_code == 404
        factory = factory_for(db)
        process(factory, claim(factory))
        csv = finish(c, db, DATA)
        assert c.get(path).json()["config_digest"] != c.get(csv).json()["config_digest"]
        for which in (path, csv):
            item = c.get(which+"/summary").json()
            assert [item[k] for k in ("accepted","duplicate","conflict","invalid")] == [3,1,1,2]
            correct(c, which, proposal(5, 1, "C"))
        assert c.get(path+"/summary").json() == c.get(csv+"/summary").json()
        for kind in ("accepted", "duplicate", "conflict", "invalid"):
            assert c.get(path+"/export?kind="+kind).content == c.get(csv+"/export?kind="+kind).content
        for r in (1,2):
            left, right = [c.get(p+f"/export?kind=reconciliation&revision={r}").json()["records"]
                           for p in (path, csv)]
            assert left[4]["value_types"][1] == ("null" if r == 1 else "replacement")
            for row in left:
                row.pop("value_types")
            assert left == right
        assert other.get(path+"/export?revision=1").status_code == 404
        assert c.get(path+"/results/5").json()["uploaded"] == ["0003", "", "30"]
        assert c.get(path+"/results/5").json()["uploaded_types"] == ["string", "null", "number"]


def test_single_replay_and_precision(settings, db):
    raw = b'{"id":"001","amount":12345678901234567890.1234500,"flag":true,"note":"\\u00e9\\n}[\\""}'
    with browser(settings, db) as c:
        assert send(c, raw).status_code == 401
        c.post(SESSION)
        key = uuid4()
        item = send(c, raw, key).raise_for_status().json()
        assert send(c, raw, key).json() == item
        assert send(c, b'not json', key).status_code == 409
        assert send(c, raw, key, "new.json").status_code == 409
        assert item["preview"] == [["001","12345678901234567890.1234500","true",'é\n}["']]
        path = URL + "/" + item["id"]
        cfg = dict(columns=[dict(name="id",kind="string"),dict(name="amount",kind="decimal"),
                            dict(name="flag",kind="boolean",format="true/false"),dict(name="note",kind="string")])
        token = save(c,path,cfg).json()["config_digest"]
        start(c,path,token).raise_for_status()
        factory = factory_for(db)
        process(factory, claim(factory))
        row = c.get(path+"/results/1").json()
        assert row["outcome"] == "accepted" and row["fields"] == item["preview"][0]
        assert row["value_types"] == ["string","number","boolean","string"]
        assert send(c, b"a"*4194305).status_code == 413
        assert send(c, raw, name="../abc.json").status_code == 422
        assert c.post(URL+"/json", content=raw, headers={"Idempotency-Key":str(uuid4())}).status_code == 415


def test_json_checkpoint_and_shapes(settings, db):
    first = b'{"order_id":"001","customer":"A","amount":10.00}'
    raw = b'[' + (first+b',')*250 + b'{"amount":10.0,"customer":"A","order_id":"001"},' \
          b'{"order_id":"001","amount":5},{"order_id":"001","customer":null,"amount":5},' \
          b'{"order_id":"001","customer":"","amount":5},{"order_id":"001","customer":"A","amount":11}]'
    with browser(settings, db) as c:
        c.post(SESSION)
        path = queue(c, raw, policy(0))
        factory = factory_for(db)

        def stop(n):
            assert n == 250
            raise InterruptedError

        with pytest.raises(InterruptedError):
            process(factory, claim(factory), after_commit=stop)
        assert c.get(path+"/export").status_code == 409
        db.execute(jobs.update().values(updated_at=sa.func.now()-timedelta(seconds=60)))
        process(factory, claim(factory))
        rows = c.get(path+"/results?offset=250").json()["items"]
        assert rows[0]["outcome"] == "duplicate" and rows[0]["related_ordinal"] == 1
        assert rows[4]["outcome"] == "conflict" and rows[4]["related_ordinal"] == 1
        assert [r["value_types"][1] for r in rows[1:4]] == ["missing","null","string"]
        assert c.get(path+"/summary").json()["finding_count"] == 3
        correct(c, path, proposal(252, 1, "=note"))
        assert b"'=note" in c.get(path+"/export?kind=conflict").content


@pytest.mark.parametrize("bad", [
    b'', b'[]', b'{}', b'[1]', b'false', b'null', b'[{}]', b'{"x":1,}', b'[{"x":1},]',
    b'{"x":2}more', b'{"x":1,"\\u0078":2}', b'{"a":1," A ":2}', b'[{"x":0},{"y":3}]',
    b'{"x":{"y":1}}', b'{"x":[1]}', b'{"x":NaN}', b'{"x":Infinity}', b'{"x":-Infinity}',
    b'{"x":1e6}', b'{"x":"\\u0000"}', b'{"x":"\\ud800"}', b'{"x":"\xff"}', b'{"":1}',
    b'{"x":'+b'0'*39+b'}', b'{"x":'+b'1'*39+b'}',
])
def test_invalid_json(bad):
    with pytest.raises(InvalidJSON):
        list(records(bad))


def test_json_limits_and_safe_errors(db, settings):
    for bad in (b'{"x":"' + b'x'*4097 + b'"}', b'{"x":0' + b' '*32768 + b'}',
                b'[{"x":1}' + b',{}'*10000+b']',
                ("{"+",".join(f'"x{i}":1' for i in range(65))+"}").encode()):
        with pytest.raises(InvalidJSON):
            inspect(bad)
    with browser(settings, db) as c:
        c.post(SESSION)
        response = send(c, b'{"private-field":1,"private-field":2}')
        assert response.status_code == 422 and "private-field" not in response.text
        assert response.json()["error"]["code"] == "INVALID_JSON"
        assert c.get(URL).json()["total"] == 0
