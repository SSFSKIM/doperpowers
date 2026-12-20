import copy
import unittest

import contract


class Contract(unittest.TestCase):
    def test_incompatible_export_or_barrier_never_arms(self):
        catalog = copy.deepcopy(contract.catalog())
        catalog["roster"].reverse()
        with self.assertRaises(ValueError):
            contract.validate(catalog)
        valid = "b" * 32 + ":A/cold-small:macos/relay/quick#39"
        row, ordinal = contract.trial(valid)
        self.assertEqual((row["host"], ordinal), (["receive", "snapshot"], 39))
        for invalid in (valid + "\n", valid[:-2] + "40", valid[:-2] + "01", valid[1:],
                        valid.replace("relay", "wifi"), valid.upper()):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                contract.trial(invalid)

    def test_marker_is_logical_x1_payload_not_serialized_bytes(self):
        self.assertEqual(contract.record(17, 31).encode(),
                         b"0000001700000031" + b"ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 9 + b"ABCDE\n")


if __name__ == "__main__":
    unittest.main()
