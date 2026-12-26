"""Only fixed labels are retained, including for unknown paths."""

from collections import Counter

from mcp_crypto.interfaces.rest import INPUTS


class Metrics:
    def __init__(self) -> None:
        self.counts: Counter[tuple[str, str, int]] = Counter()

    def observe(self, method: str, path: str, status: int) -> None:
        route = (
            path
            if path == "/mcp" or (path.startswith("/api/v2/") and path[8:] in INPUTS)
            else "unknown"
        )
        self.counts[method if method in {"POST", "GET", "DELETE"} else "other", route, status] += 1
