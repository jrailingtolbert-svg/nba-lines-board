import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from market_history import read_history, write_history

class MarketHistoryTests(unittest.TestCase):
    def test_lossless_legacy_migration_and_append(self):
        with TemporaryDirectory() as td:
            state = Path(td)
            old = {"2026-12-05:BOS@DET": [{"quote":"one", "side":"BOS"}, {"quote":"one", "side":"BOS"}],
                   "2026-12-06:PHX@HOU": [{"quote":"two", "side":"PHX"}]}
            raw = json.dumps(old, indent=2).encode()
            (state/"market_history.json").write_bytes(raw)
            self.assertEqual(read_history(state), old)
            write_history(state, old)
            self.assertEqual(read_history(state), old)
            self.assertEqual(json.loads((state/"market_history.json").read_bytes()), {})
            manifest = json.loads((state/"market_history_manifest.json").read_bytes())
            self.assertEqual(manifest["legacy_migration"]["sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(manifest["legacy_migration"]["rows"], 3)
            new = {**old, "2026-12-07:TOR@NYK": [{"quote":"three"}]}
            new["2026-12-05:BOS@DET"] = [{"quote":"new"}] + old["2026-12-05:BOS@DET"]
            write_history(state, new)
            self.assertEqual(read_history(state), new)
            self.assertEqual(json.loads((state/"market_history_manifest.json").read_bytes())["legacy_migration"],
                             manifest["legacy_migration"])
            with self.assertRaises(ValueError):
                write_history(state, old)
            self.assertEqual(read_history(state), new)

    def test_size_guard_before_mutation(self):
        with TemporaryDirectory() as td:
            state = Path(td)
            old = {"2026-12-05:BOS@DET": [{"quote":"one"}]}
            (state/"market_history.json").write_text(json.dumps(old))
            with patch("market_history.MAX_BYTES", 10):
                with self.assertRaisesRegex(ValueError, "safe GitHub size"):
                    write_history(state, old)
            self.assertEqual(read_history(state), old)
            self.assertFalse((state/"market_history_manifest.json").exists())

    def test_corrupt_shard_is_rejected(self):
        with TemporaryDirectory() as td:
            state = Path(td)
            write_history(state, {"2026-12-05:BOS@DET": [{"quote":"one"}]})
            (state/"market_history/2026-12-05.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "integrity"):
                read_history(state)
