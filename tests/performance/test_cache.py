from mcp_crypto.adapters.fixture import load
from mcp_crypto.application.market_data import Key
from mcp_crypto.domain.replay import MappingRow, QuoteRow
from mcp_crypto.runtime.cache import Cache


def test_cache_churn() -> None:
    journal = load()
    mapping, row = journal.rows[0], journal.rows[2]
    assert isinstance(mapping, MappingRow) and isinstance(row, QuoteRow)
    value = row.value.model_copy(update={"sequence": "1"})
    cache = Cache(10000)
    for index in range(10001):
        key = Key(
            venue=value.venue,
            native_id=value.native_id,
            market=mapping.value.market,
            mapping_id="A",
            partition=str(index),
            epoch=1,
            generation=value.source_generation,
            metric="bid",
        )
        cache.put(key, value, 0)
    assert len(cache.entries) == 10000
    assert next(iter(cache.entries)).partition == "1"
    assert cache.bytes == sum(entry.size for entry in cache.entries.values()) <= cache.limit
    assert cache.lookup(key, 1, journal.checkpoint(), 5000) == value
