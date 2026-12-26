"""A12. Verify the complete generation before exposing a journal."""

import json
import re
from hashlib import sha256
from pathlib import Path
from typing import Any

from mcp_crypto.domain.replay import CandleRow, Entry, Journal, MappingRow, QuoteRow
from mcp_crypto.runtime.config import MANIFEST_SHA256, MAX_BYTES, ROOT


class FixtureError(ValueError):
    pass


def reject_constant(value: str) -> None:
    raise ValueError("nonfinite_number")


def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def read(path: Path, digest: str, budget: int) -> tuple[Any, int]:
    if path.is_symlink() or path.is_junction() or not path.is_file():
        raise ValueError("invalid_path")
    with path.open("rb") as stream:
        raw = stream.read(budget + 1)
    if len(raw) > budget or sha256(raw).hexdigest() != digest:
        raise ValueError("invalid_digest")
    return json.loads(
        raw.decode("utf8"), object_pairs_hook=unique, parse_constant=reject_constant
    ), budget - len(raw)


def number(raw: object) -> int:
    if not isinstance(raw, str) or not re.fullmatch(r"[1-9][0-9]{0,4}", raw):
        raise ValueError("invalid_offset")
    return int(raw)


def row(raw: dict[str, Any], generation: str) -> Entry:
    if raw.pop("dataset") != generation:
        raise ValueError("dataset_mismatch")
    kind = raw.pop("kind")
    if "deleted" in raw:
        raise ValueError("unexpected_deletion")
    if kind == "tombstone":
        kind = raw.pop("target_family")
        raw["deleted"] = True

    value = raw["value"]
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    if sha256(payload).hexdigest() != raw.pop("payload_digest"):
        raise ValueError("payload_digest")
    effective = {"mapping": "effective_from", "observation": "event_at", "candle": "open_at"}[kind]
    if raw.pop("effective_at") != value[effective]:
        raise ValueError("effective_time")
    raw["offset"] = number(raw["offset"])
    if raw["supersedes"] is not None:
        raw["supersedes"] = number(raw["supersedes"])
    if kind == "mapping":
        return MappingRow.model_validate(raw)
    if kind == "candle":
        return CandleRow.model_validate(raw)
    return QuoteRow.model_validate(raw)


def load() -> Journal:
    return verify(ROOT, MANIFEST_SHA256)


def verify(root: Path, trusted_digest: str) -> Journal:
    try:
        manifest, budget = read(root / "manifest.json", trusted_digest, MAX_BYTES)
        if (
            set(manifest)
            != {"schema", "generation", "default", "mapping_versions", "segments", "checkpoints"}
            or type(manifest["schema"]) is not int
            or manifest["schema"] != 1
            or manifest["generation"] != "synthetic-1"
        ):
            raise ValueError("schema")
        rows: list[Entry] = []
        for i, segment in enumerate(manifest["segments"], 1):
            name = f"segment-{i}.json"
            if set(segment) != {"name", "sha256", "first", "last"} or segment["name"] != name:
                raise ValueError("segment_name")
            if number(segment["first"]) != len(rows) + 1:
                raise ValueError("segment_start")
            items, budget = read(root / name, segment["sha256"], budget)
            if not isinstance(items, list) or not items or len(items) + len(rows) > 50000:
                raise ValueError("segment_size")
            rows.extend(row(item, manifest["generation"]) for item in items)
            if number(segment["last"]) != len(rows):
                raise ValueError("segment_end")
        if manifest["mapping_versions"] != [
            r.logical_id for r in rows if isinstance(r, MappingRow)
        ]:
            raise ValueError("mappings")
        for cp in manifest["checkpoints"]:
            cp["frontier_offset"] = number(cp["frontier_offset"])
        return Journal.model_validate(
            dict(
                rows=tuple(rows),
                checkpoints=tuple(manifest["checkpoints"]),
                default=manifest["default"],
                digest=trusted_digest,
            )
        )
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        AttributeError,
        RecursionError,
        OverflowError,
    ):
        raise FixtureError("fixture_invalid") from None
