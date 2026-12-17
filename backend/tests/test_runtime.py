"""Exercise the native libraries the API and worker will share, without any services."""

import numpy as np
import polars as pl
import psycopg
from sklearn.utils.validation import check_array
from sqlalchemy import create_engine


def test_polars_numpy_sklearn_interoperate():
    frame = pl.DataFrame({"first": [1, 2], "second": [3, 4]})
    matrix = check_array(frame.to_numpy(), dtype=np.float64)
    np.testing.assert_array_equal(matrix, [[1.0, 3.0], [2.0, 4.0]])


def test_sqlalchemy_loads_psycopg3_without_a_server():
    engine = create_engine("postgresql+psycopg://")
    try:
        assert engine.dialect.dbapi is psycopg
        assert psycopg.pq.version() > 0
    finally:
        engine.dispose()
