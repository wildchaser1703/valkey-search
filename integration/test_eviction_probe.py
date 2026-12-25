"""Fork-only measurements for valkey-io/valkey-search#1817."""
import json
from pathlib import Path

import pytest
from test_eviction import TestEviction as _Eviction
from valkeytestframework.conftest import resource_port_tracker


class TestEvictionProbe(_Eviction):
    @pytest.mark.parametrize("reduction_kib", [0] * 25 + [160, 240, 320, 400, 480] * 3)
    def test_eviction_with_search_index(self, reduction_kib):
        self.reduction_kib = reduction_kib
        super().test_eviction_with_search_index("volatile-ttl")

    def _configure_eviction(self, client, policy):
        super()._configure_eviction(client, policy)
        if self.reduction_kib:
            cap = int(client.config_get("maxmemory")["maxmemory"])
            client.config_set("maxmemory", cap - self.reduction_kib * 1024)

    def _test_eviction_behavior(self, client, index, policy, initial_docs):
        super()._test_eviction_behavior(client, index, policy, initial_docs)

        dbsize = client.dbsize()
        docs = index.info(client).num_docs
        evicted = client.info("stats")["evicted_keys"]
        keys = set(client.scan_iter())
        hits = client.execute_command("FT.SEARCH", index.name, "*", "NOCONTENT",
                                      "LIMIT", "0", str(initial_docs * 4))
        row = dict(revision="fix", kib=self.reduction_kib, keys=dbsize,
                   indexed=docs, hits=hits[0], evicted=evicted,
                   missing=len(keys - set(hits[1:])), extra=len(set(hits[1:]) - keys))
        with (Path(__file__).parent / "eviction-probe.jsonl").open("a") as out:
            print(json.dumps(row), file=out)
        assert len(keys) == dbsize == docs == hits[0] == len(hits) - 1
        assert keys == set(hits[1:])
        assert dbsize + evicted == initial_docs * 4

class TestEvictionMismatch(_Eviction):
    def test_eviction_with_search_index(self):
        super().test_eviction_with_search_index("volatile-ttl")

    def _test_eviction_behavior(self, client, index, policy, initial_docs):
        from types import SimpleNamespace

        read_info = index.info
        sample = []

        def one_missing(connection):
            actual = read_info(connection).num_docs
            sample.append(actual)
            return SimpleNamespace(num_docs=actual - 1)

        index.info = one_missing
        with pytest.raises(AssertionError):
            super()._test_eviction_behavior(client, index, policy, initial_docs)
        assert sample == [client.dbsize()]
        assert 0 < sample[0] < initial_docs * 4
