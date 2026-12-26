from dataclasses import dataclass
from pathlib import Path

from mcp_crypto.application.ports import Grant

ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"
MANIFEST_SHA256 = "7754f447e0e32cf25372873a45587d861cc136966697102bd604deaae2360188"
MAX_BYTES = 16 * 1024 * 1024


FIXTURE_VENUES = frozenset({"A", "B"})


@dataclass(frozen=True)
class LocalGrants:
    def current(self) -> Grant:
        return Grant("local-fixture", 1, FIXTURE_VENUES)
