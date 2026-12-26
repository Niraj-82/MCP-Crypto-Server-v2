import json
import shutil
import socket
from hashlib import sha256
from pathlib import Path

import pytest

from mcp_crypto.adapters.fixture import FixtureError, load, verify
from mcp_crypto.runtime.config import MANIFEST_SHA256, ROOT


def test_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(*args: object, **kwargs: object) -> None:
        pytest.fail("network attempt")

    for name in ("getaddrinfo", "create_connection", "socket"):
        monkeypatch.setattr(socket, name, denied)
    from mcp_crypto.application.queries import CompareQuotes, compare_quotes
    from mcp_crypto.domain.identity import Market

    journal = load()
    assert journal == load()
    query = CompareQuotes(
        venues=("A", "B"), market=Market(base_id="BTC", quote_id="USD"), metric="bid"
    )
    assert compare_quotes(journal, query).status == "ok"


@pytest.mark.parametrize(
    "fault",
    [
        "bad_start",
        "bad_end",
        "mapping_ids",
        "empty",
        "bad_offset",
        "deleted",
        "effective",
        "tombstone",
        "digest",
        "valid_digest_truncation",
        "valid_digest_oversize",
        "nonfinite",
        "missing",
        "truncated",
        "duplicate",
        "schema",
        "path",
        "offset",
        "revision",
        "payload",
        "frontier",
        "dataset",
        "unknown",
        "oversize",
    ],
)
def test_corruption(tmp_path: Path, fault: str) -> None:
    root = tmp_path / "fixture"
    shutil.copytree(ROOT, root)
    m = root / "manifest.json"
    s = root / "segment-1.json"
    manifest = json.loads(m.read_bytes())
    rows = json.loads(s.read_bytes())
    digest = MANIFEST_SHA256
    if fault == "missing":
        s.unlink()
    elif fault == "truncated":
        s.write_bytes(s.read_bytes()[:-2])
    elif fault == "digest":
        m.write_bytes(m.read_bytes() + b" ")
    elif fault == "oversize":
        s.write_bytes(b" " * (16 * 1024 * 1024))
    else:
        if fault == "bad_start":
            manifest["segments"][0]["first"] = "2"
        if fault == "bad_end":
            manifest["segments"][0]["last"] = "5"
        if fault == "mapping_ids":
            manifest["mapping_versions"] = []
        if fault == "empty":
            rows = []
        if fault == "bad_offset":
            rows[0]["offset"] = "0"
        if fault == "deleted":
            rows[0]["deleted"] = True
        if fault == "effective":
            rows[0]["effective_at"] = "bad"
        if fault == "tombstone":
            rows[0].update(kind="tombstone", target_family="mapping")
        if fault == "schema":
            manifest["schema"] = 2
        if fault == "path":
            manifest["segments"][0]["name"] = "../segment-1.json"
        if fault == "offset":
            rows[4]["offset"] = "4"
        if fault == "revision":
            rows[5]["supersedes"] = "3"
        if fault == "payload":
            rows[2]["value"]["price"] = "1"
        if fault == "frontier":
            manifest["checkpoints"][0]["frontier_offset"] = "7"
        if fault == "dataset":
            rows[1]["dataset"] = "different"
        if fault == "unknown":
            rows[0]["other"] = True
        s.write_bytes(json.dumps(rows).encode())
        manifest["segments"][0]["sha256"] = sha256(s.read_bytes()).hexdigest()
        m.write_bytes(json.dumps(manifest).encode())
        if fault == "duplicate":
            m.write_bytes(b'{"schema":1,' + m.read_bytes()[1:])
        digest = sha256(m.read_bytes()).hexdigest()
    if fault.startswith("valid_digest") or fault == "nonfinite":
        if fault == "valid_digest_truncation":
            s.write_bytes(s.read_bytes()[:-2])
        elif fault == "valid_digest_oversize":
            s.write_bytes(s.read_bytes() + b" " * (16 * 1024 * 1024))
        else:
            s.write_bytes(b"[NaN]")
        manifest["segments"][0]["sha256"] = sha256(s.read_bytes()).hexdigest()
        m.write_bytes(json.dumps(manifest).encode())
        digest = sha256(m.read_bytes()).hexdigest()
    with pytest.raises(FixtureError, match="^fixture_invalid$"):
        verify(root, digest)
