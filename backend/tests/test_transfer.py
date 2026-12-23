"""Network-free evaluation invariants and scoped public-demo repair integration."""
from types import SimpleNamespace
import json

import numpy as np
import pytest

from app import bean_demo as demo, varieties
from app.validation import Schema, Validator
from app.recommendations import proposal
from experiments import anomaly, baseline, repair, sources
from test_reconciliation import finish
from test_repairs import approve, picks, preview, undo
from test_schema_api import SAMPLES, parsed
from test_sessions import SESSION, browser, db, isolated, settings


def test_bad_archive_is_refused_without_download(tmp_path):
    path = tmp_path/"beans.zip"
    path.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="digest"):
        sources.beans(tmp_path)
    assert demo.initialize(path) is None
    assert path.read_bytes() == b"wrong"


def test_aggregate_snapshot_matches_release_gates_and_domains():
    report = json.loads((SAMPLES.parents[1]/"frontend/src/benchmark.json").read_bytes())
    assert report["seed"] == varieties.SEED
    assert report["sources"]["beans"]["sha256"] == varieties.SHA
    assert report["missing"]["eligible"] and not report["anomaly"]["eligible"]
    for split in ("validation", "test"):
        row = report["missing"][split]["methods"]["trees"]
        assert row["cutoff"] == demo.CUTOFF and row["qualifies"]
        assert row["n"] == row["abstain"] + row["calls"]
        assert sum(v[2] for v in row["classes"].values()) == row["correct"]
        for d in report["anomaly"][split]["domains"].values():
            assert len({m["k"] for m in d.values()}) == 1
            assert all(sum(s[1] for s in m["scenarios"].values()) == m["hits"] for m in d.values())


def test_time_and_group_separation():
    days = np.repeat(np.arange(60), 5)
    a, b, c = sources.time_split(days)
    assert days[b.min()] == days[a.max()]+2 and days[c.min()] == days[b.max()]+2
    with pytest.raises(ValueError):
        sources.time_split(days[::-1])
    x = np.repeat(np.arange(300.)[:, None], 6, axis=1)
    sets = [set(np.floor(x[idx, 2]/5)) for idx in varieties.shape_split(x)]
    assert all(sets) and sum(map(len, sets)) == len(set.union(*sets)) == 60


def test_corruptions_cover_different_units_and_valid_substitution():
    x = np.ones((110, 6))
    y = np.resize(varieties.CLASSES, 110)
    cases = list(baseline.scenarios(x, y, 8))
    assert cases == list(baseline.scenarios(x, y, 8))
    report = baseline.measure(baseline.contract(), cases)
    assert report["total"]["harmful"] == 0
    assert report["by_type"]["valid_other"]["detected_rows"] == 0
    assert report["by_type"]["two_cells"]["correct_cells"] == 10
    assert report["by_type"]["two_cells"]["restored_rows"] == 0
    assert baseline.controls()["total"]["proposed"] == 0


def test_features_do_not_include_label_or_derived_class():
    assert varieties.SHAPE == (0, 1, 2, 3, 8, 9)
    x = np.random.default_rng(12).uniform(1, 5, (280, 6))
    y = np.repeat(varieties.CLASSES, 40)
    for bad, target in [(x[:, :5], y), (np.c_[x, np.arange(len(x))], y),
                        (np.ones_like(x), y), (x[:-20], y[:-20]), (x, np.full(len(x), "UNKNOWN"))]:
        with pytest.raises(ValueError):
            repair.fit((bad, target))
    state = repair.fit((x, y))
    prior = repair.probabilities(state, x[:1])
    extra = repair.probabilities(state, np.vstack((x[:1], np.full(6, np.nan), np.full(6, 1e20))))
    for method in prior:
        np.testing.assert_array_equal(prior[method][0], extra[method][0])
        assert not extra[method][1:].any()
    assert state[3][0].n_features_in_ == 6


def test_rank_abstention_and_calibration():
    p = np.zeros((4, 7))
    p[:, :2] = [[.85,.15], [.849,.151], [.5,.5], [0,0]]
    assert varieties.ranking(p).tolist() == [0, 0, -1, -1]
    fields = (("", "7", "2", "4", "3", "1", "1"),)*4
    model = demo.build(fields, p, [40]*7)
    assert model.proposals[0]["value"] == "SEKER"
    assert all("value" not in r for r in model.proposals[1:])
    truth = np.zeros(4, dtype=int)
    assert repair.calibration(p, truth)["n"] == 3
    assert repair.calibration(p[:1], truth[:1])["brier"] == .045
    assert not repair.metrics(p, varieties.ranking(p), truth, .85)["qualifies"]
    assert repair.wilson(10, 10) < .98


def test_context_fallback_and_degenerate_inputs():
    x = np.column_stack([np.arange(100.) % 15, np.ones(100)])
    group = np.array(["bulk"]*98+["rare"]*2)
    test = np.array([[100., 1.], [np.nan, 1.]])
    for method in anomaly.GRID:
        scores = anomaly.scores(method, x, group, test, np.array(["unknown", "rare"]))
        assert np.isfinite(scores).all() and scores[1] == 0
    with pytest.raises(ValueError):
        anomaly.scores("iqr", np.ones_like(x), group, test, group[:2])
    a = anomaly.residuals(x, test, group, group[-2:])
    assert a[0, 1] == 0 and np.isfinite(a[0, 0])


def test_anomaly_copy_budget_and_replay():
    x, groups, peaks = sources.parcels()[1]
    changed, context, labels = anomaly.inject("parcels", x, groups, 123)
    again = anomaly.inject("parcels", x, groups, 123)
    for a, b in zip((changed, context, labels), again, strict=True):
        np.testing.assert_array_equal(a, b)
    assert np.array_equal(groups != context, labels == 3)
    np.testing.assert_array_equal(x[labels == 0], changed[labels == 0])
    scores = (labels > 0).astype(float)
    r = anomaly.metrics(labels, scores, .5, scores*0, peaks)
    assert r["p_at_k"] == r["ap"] == r["f1"] == 1
    assert r["k"] == 23 and r["injections"] == 33 and not r["clean_fpr"]


def fixture():
    raw = (SAMPLES/"bean-demo.csv").read_bytes()
    header, *rows = parsed(raw)
    assert header == ["variety", *demo.FEATURES]
    assert len(rows) == 24 and all(not r[0] for r in rows)
    assert json.loads((SAMPLES/"bean-rules.json").read_bytes())["config"] == demo.CONFIG
    fields = tuple(tuple(r) for r in rows)
    # Synthetic scores, independent of the offline archive or fitted model.
    p = np.zeros((len(rows), 7))
    p[:2, :2] = [.9, .1]
    return raw, demo.build(fields, p, [40]*7)


def test_mismatched_domain_and_changed_values_abstain():
    _, model = fixture()
    item = SimpleNamespace(fingerprint=next(iter(model.fingerprints)), parser="csv-v1",
                           id="test", config_digest="cfg", revision=1)
    row = SimpleNamespace(fields=list(model.rows[0]), ordinal=1, valid_from=1, workspace_id="x", outcome="invalid")
    check = Validator(demo.SCHEMA)
    assert proposal(item, row, check, model)["method"] == demo.VERSION
    for config in (demo.CONFIG | {"business_key": [0]}, demo.CONFIG | {"columns": [
            demo.CONFIG["columns"][0] | {"name": "amount"}, *demo.CONFIG["columns"][1:]]}):
        assert "token" not in proposal(item, row, Validator(Schema.model_validate(config)), model)
    row.fields[1] = "100"
    assert "token" not in proposal(item, row, check, model)
    row.fields = list(model.rows[0])
    item.fingerprint = "other"
    assert "token" not in proposal(item, row, check, model)


def test_model_repair_isolation_staleness_and_reversal(settings, db):
    raw, model = fixture()
    with browser(settings, db) as c, browser(settings, db) as other:
        c.post(SESSION)
        other.post(SESSION)
        path = finish(c, db, raw, demo.CONFIG)
        assert picks(c, path, 1)["edits"] == []
        c.app.state.bean_demo = model
        data = picks(c, path, 1)
        assert len(data["edits"]) == 2
        original = c.get(path+"/export?kind=reconciliation").json()
        req, view = preview(c, path, data)
        assert view["after"]["accepted"] == 2
        assert c.get(path+"/summary").json()["accepted"] == 0
        assert other.post(path+"/repairs/approve", **req).status_code == 404
        c.app.state.bean_demo = None
        assert c.post(path+"/repairs/approve", **req).status_code == 409
        c.app.state.bean_demo = model
        assert approve(c, path, req) == approve(c, path, req)
        assert c.post(path+"/repairs/preview", json=data).status_code == 409
        assert c.get(path+"/corrections").json()[0]["method"] == demo.VERSION
        assert c.get(path+"/export?kind=reconciliation&revision=1").json() == original
        c.app.state.bean_demo = None
        assert undo(c, path, 2, 2)["count"] == 2
        assert c.get(path+"/summary").json()["invalid"] == 24
