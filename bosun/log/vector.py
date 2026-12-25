# SPDX-License-Identifier: CC-BY-SA-4.0
"""Optional local index of raw message text. No import-time dependencies or writes."""
from contextlib import contextmanager
import http.client
import json
import math
import os

from . import home, store
from .search import records

_DIM = int(os.environ.get("BOSUN_EMBED_DIM", "1024"))
_SOURCE = os.environ.get("BOSUN_SOURCE", "bosun")


def _embed(texts):
    # A direct loopback connection avoids HTTP proxies and never follows redirects.
    from urllib.parse import urlparse as _up
    _eu = _up(os.environ.get("BOSUN_EMBED_URL", "http://127.0.0.1:8081"))
    conn = http.client.HTTPConnection(_eu.hostname or "127.0.0.1", _eu.port or 8081, timeout=60)
    model = os.environ.get("BOSUN_EMBED_MODEL", "bge-m3")
    try:
        conn.request("POST", "/v1/embeddings", body=json.dumps(dict(model=model, input=texts)),
                     headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"local embeddings: HTTP {response.status}")
        payload = json.loads(response.read())
    except http.client.HTTPException as e:
        raise RuntimeError("local embedding request failed") from e
    finally:
        conn.close()
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list) or len(data) != len(texts):
        raise ValueError("unexpected embedding count")
    vectors = [None] * len(texts)
    for entry in data:
        if not isinstance(entry, dict):
            raise ValueError("invalid embedding response")
        i, v = entry.get("index"), entry.get("embedding")
        if type(i) is not int or not 0 <= i < len(texts) or vectors[i] is not None:
            raise ValueError("invalid embedding index")
        if (not isinstance(v, list) or len(v) != _DIM or not any(v)
                or not all(type(x) in (float, int) and math.isfinite(x) for x in v)):
            raise ValueError(f"expected a finite nonzero {_DIM}-dimensional embedding")
        vectors[i] = v
    return vectors


def _test_db():
    """Read at connect time, like the prod path: env set before a call takes effect."""
    return os.environ.get("BOSUN_PG_TEST_DB", "bosun_memory_test")


@contextmanager
def _connect(*, test):
    try:
        import psycopg
    except ImportError as e:
        raise RuntimeError("install bosun[vector] to use pgvector") from e
    database = _test_db() if test else os.environ.get("BOSUN_PG_DB", "bosun_memory")
    try:
        with psycopg.connect(dbname=database, connect_timeout=5) as conn:
            yield conn
    except psycopg.Error as e:
        # A server error's DETAIL can contain the entire failed row.
        raise RuntimeError(f"{database}: {type(e).__name__} (SQLSTATE {e.sqlstate or 'unknown'})") from None


def upsert_turn(lines, *, test=False):
    """Index raw dicts with source_id, role and body. Other fields are address metadata."""
    rows = {}
    for line in lines:
        if not isinstance(line, dict) or line.get("role") not in ("user", "assistant", "logbook"):
            raise ValueError("expected raw user, assistant or logbook records")
        key, body = line.get("source_id"), line.get("body")
        if not isinstance(key, str) or not key or not isinstance(body, str) or not body.strip():
            raise ValueError("each entry needs a stable source_id and raw body")
        rows[key] = line
    if not rows:
        return []
    texts = [row["body"] for row in rows.values()]
    vectors = []
    for i in range(0, len(texts), 8):
        vectors.extend(_embed(texts[i:i + 8]))
    with _connect(test=test) as conn:
        # The existing table has no unique source_id constraint. Serialize only Bosun
        # writers, after embedding, and take a fresh READ COMMITTED snapshot after the lock.
        conn.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('bosun.memory_items'))")
        for (key, row), vec in zip(rows.items(), vectors):
            meta = {k: v for k, v in row.items() if k not in ("body", "source_id")}
            args = (row["body"], json.dumps(meta), json.dumps(vec), _SOURCE, key)
            updated = conn.execute(
                "UPDATE memory_items SET body=%s, meta=%s::jsonb, embedding=%s::vector "
                "WHERE source=%s AND source_id=%s", args)
            if not updated.rowcount:
                conn.execute(
                    "INSERT INTO memory_items (body, meta, embedding, source, source_id, created_at) "
                    "VALUES (%s, %s::jsonb, %s::vector, %s, %s, now())", args)
    return list(rows)


def search(query, k=5, *, test=False):
    """Exact cosine order with a stable tie break. Return only Bosun's own rows."""
    if not query.strip() or type(k) is not int or k < 1:
        raise ValueError("a query and positive k are required")
    vector = json.dumps(_embed([query])[0])
    with _connect(test=test) as conn:
        # Ordering by an expression keeps an approximate HNSW scan from
        # silently discarding candidates before the deterministic tie break.
        rows = conn.execute(
            "SELECT source_id, body, meta, (embedding <=> %s::vector) + 0 AS distance "
            "FROM memory_items WHERE source=%s AND embedding IS NOT NULL "
            "ORDER BY distance, source_id COLLATE \"C\", id LIMIT %s",
            (vector, _SOURCE, k)).fetchall()
    return [dict(source_id=key, body=body, meta=meta, distance=dist)
            for key, body, meta, dist in rows]


def index_turn(thread, turn, *, note=None, test=False):
    lines = list(records(thread=thread, turn=turn))
    if not lines:
        return []
    if note:
        root = home() / "bosun"
        with store.locked(root):
            row = next((r for r in store.notes(root) if r["key"] == note), None)
        if not row:
            raise ValueError(f"no note named {note}")
        lines.append(dict(role="logbook", source_id=f"note/{note}", body=row["text"], ref=row["ref"]))
    return upsert_turn(lines, test=test)


def probe(path, line):
    """Test database only. Verify a separate read after the write commits."""
    with path.open(encoding="utf-8") as f:
        text = next((s.rstrip("\n") for i, s in enumerate(f, 1) if i == line), None)
    if not text or not text.strip():
        raise ValueError("choose a nonempty logbook line")
    ref = f"{path.resolve()}:{line}"
    raw = dict(source_id=f"logbook/{ref}", body=text, role="logbook", ref=ref)
    upsert_turn([raw], test=True)
    for row in search(text, 10, test=True):
        if row["source_id"] == raw["source_id"] and row["body"] == text:
            return dict(database=_test_db(), upserted=raw, found=row)
    raise RuntimeError("test row not found in the first ten matches after upsert")
