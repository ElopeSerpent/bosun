# SPDX-License-Identifier: CC-BY-SA-4.0
"""No database, model, hooks or network needed by make check."""
import json
import os
from unittest.mock import MagicMock

import pytest

from conftest import FIXTURES, THREAD, TURN_1, cli
from bosun.log import vector


def test_index_raw_messages_only(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_SESSIONS_DIR", str(FIXTURES))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(vector, "upsert_turn", lambda lines, **kw: list(lines))
    rows = vector.index_turn(THREAD, TURN_1, test=True)
    assert [r["role"] for r in rows] == ["user"] + ["assistant"] * 6
    assert len({r["source_id"] for r in rows}) == 7
    assert rows[-1]["ordinal"] == 229
    assert rows[-1]["body"] == "Now writing the behavior test suite."
    assert not vector.index_turn(THREAD, "other-turn", test=True)


def test_validation_before_network():
    assert vector.upsert_turn([]) == []
    with pytest.raises(ValueError):
        vector.upsert_turn([dict(role="reasoning", source_id="x", body="irrelevant")])
    with pytest.raises(ValueError):
        vector.search("hi", 0)
    with pytest.raises(ValueError):
        vector.search(" ", 1)


def test_probe_needs_test_flag():
    p = cli("log", "vector", "probe", "/missing")
    assert p.returncode == 1 and "requires --test" in p.stderr


def test_embedding_request_is_raw_and_response_uses_indices(monkeypatch):
    http = MagicMock()
    monkeypatch.setattr(vector.http.client, "HTTPConnection", http)
    response = http.return_value.getresponse.return_value
    response.status = 200
    a = [0.1] * 1024
    b = [-0.5] * 1024
    response.read.return_value = json.dumps(dict(data=[dict(index=1, embedding=b),
                                                      dict(index=0, embedding=a)])).encode()
    texts = ["  the first ä\n", "the second"]
    assert vector._embed(texts) == [a, b]
    request = http.return_value.request.call_args
    assert request.args[:2] == ("POST", "/v1/embeddings")
    assert json.loads(request.kwargs["body"])["input"] == texts
    for invalid in [[], [dict(index=0, embedding=[1, 2])], [dict(index=0, embedding=[0] * 1024)],
                    [dict(index=1, embedding=a)], [dict(index=0, embedding=[float("nan")] * 1024)]]:
        response.read.return_value = json.dumps(dict(data=invalid)).encode()
        with pytest.raises(ValueError):
            vector._embed(["no"])
    response.status = 302
    with pytest.raises(RuntimeError):
        vector._embed(["sensitive"])


def test_probe_uses_test_only_and_checks_identity(tmp_path, monkeypatch):
    path = tmp_path / "logbook.md"
    path.write_text("# logbook\n  real raw text  \n")
    calls = []

    def save(rows, *, test):
        assert test
        calls.extend(rows)
        return rows
    monkeypatch.setattr(vector, "upsert_turn", save)

    def lookup(query, k, *, test):
        assert test and query == "  real raw text  "
        return calls
    monkeypatch.setattr(vector, "search", lookup)
    result = vector.probe(path, 2)
    assert result["upserted"]["body"] == result["found"]["body"] == "  real raw text  "
    monkeypatch.setattr(vector, "search", lambda *args, **kw: [])
    with pytest.raises(RuntimeError):
        vector.probe(path, 2)


def test_connect_uses_bosun_pg_test_db_env(monkeypatch):
    """The test db comes from BOSUN_PG_TEST_DB, read at connect time -- and PGDATABASE
    (the psql convention) cannot redirect it: dbname is passed explicitly."""
    import sys
    db = MagicMock()
    monkeypatch.setitem(sys.modules, "psycopg", db)
    monkeypatch.setenv("BOSUN_PG_TEST_DB", "custom_test_db")
    monkeypatch.setenv("PGDATABASE", "codex_room_memory")
    with vector._connect(test=True):
        pass
    assert db.connect.call_args.kwargs["dbname"] == "custom_test_db"


def test_connect_test_db_default_is_neutral(monkeypatch):
    """No env -> the neutral default; still not redirectable by PGDATABASE."""
    import sys
    db = MagicMock()
    monkeypatch.setitem(sys.modules, "psycopg", db)
    monkeypatch.delenv("BOSUN_PG_TEST_DB", raising=False)
    monkeypatch.setenv("PGDATABASE", "codex_room_memory")
    with vector._connect(test=True):
        pass
    assert db.connect.call_args.kwargs["dbname"] == "bosun_memory_test"


@pytest.mark.skipif(os.environ.get("BOSUN_TEST_PGVECTOR") != "1",
                    reason="opt-in pgvector test with a connection-local temporary table")
def test_real_pgvector(monkeypatch):
    from contextlib import contextmanager

    with vector._connect(test=True) as db:
        db.execute("SET search_path = pg_temp, public")
        db.execute("CREATE TEMP TABLE memory_items (id bigserial primary key, source text, "
                   "source_id text, meta jsonb, body text, embedding vector(1024), created_at timestamptz)")
        db.commit()

        @contextmanager
        def temporary(*, test):
            assert test
            with db.transaction():
                yield db

        monkeypatch.setattr(vector, "_connect", temporary)
        monkeypatch.setattr(vector, "_embed", lambda texts: [
            [1, int(text == "other")] + [0] * 1022 for text in texts])
        rows = [dict(source_id=key, role="user", body="other") for key in ("b", "a", "c")]
        vector.upsert_turn(rows, test=True)
        rows[0]["body"] = "raw ' text\n"
        vector.upsert_turn(rows, test=True)
        hits = vector.search("raw", 5, test=True)
        assert [r["source_id"] for r in hits] == ["b", "a", "c"]
        assert hits[0]["body"] == rows[0]["body"]
        assert hits[0]["distance"] == 0 < hits[1]["distance"]
