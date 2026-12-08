import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import paipu_store


class PairArchiveTests(unittest.TestCase):
    def test_two_pairs_saved_in_one_second_reopen_their_own_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            dirs = {key: path / subdir.name for key, subdir in paipu_store.SUBDIRS.items()}
            with patch.multiple(paipu_store, REPLAYS_DIR=path, SUBDIRS=dirs, INDEX_PATH=path / "index.json"), \
                    patch.object(paipu_store, "datetime", wraps=datetime) as clock:
                clock.now.return_value = datetime(2026, 12, 8, 12, 0)
                base = {"mode": "pair", "stage": "牌河双题", "round": {"label": "东1局", "turn": 1}}
                for pair_id in ("first", "second"):
                    paipu_store.save_dojo_snapshot(dict(base, pair_id=pair_id), "puzzle")
                entries = paipu_store.list_entries("puzzle")
                self.assertEqual(len(entries), 2)
                for entry, pair_id in zip(entries, ("second", "first")):
                    meta, raw = paipu_store.load_entry_bytes(entry["id"])
                    self.assertEqual(meta["puzzle_mode"], "pair")
                    self.assertEqual(json.loads(raw)["pair_id"], pair_id)
