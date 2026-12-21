"""Regression coverage for evaluation session selection."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.evaluate import parse_session_map


class TestSessionMap(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.mapping = Path(tmp.name) / "map.json"

    def test_merge_and_repeat(self):
        self.mapping.write_text('{" a ": " one ", "b": "two"}', encoding="utf-8")
        self.assertEqual(
            parse_session_map(["a=one", str(self.mapping), "c=three=3"]),
            {"a": "one", "b": "two", "c": "three=3"},
        )
        self.assertEqual(parse_session_map([]), {})

    def test_conflicting_sources(self):
        self.mapping.write_text('{"a":"two"}', encoding="utf-8")
        for args in (["a=one", "a=two"], ["a=one", str(self.mapping)], [str(self.mapping), "a=one"]):
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, "conflicting"):
                parse_session_map(args)

    def test_invalid_json_maps(self):
        for data in ('{"a":"one","a":"two"}', '{" ":"dir"}', '{"a":" "}', '{"a":2}', '[]', '[["a","b"]]'):
            self.mapping.write_text(data, encoding="utf-8")
            with self.subTest(data=data), self.assertRaises(ValueError):
                parse_session_map([str(self.mapping)])

    def test_empty_cli_fields(self):
        for value in (" =one", "a= "):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_session_map([value])
