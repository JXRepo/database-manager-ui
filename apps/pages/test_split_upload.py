"""Verify local preparation without an account or database connection"""

import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from .upload_test_data import valid_upload_object


class SplitUploadTests(SimpleTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "source.json"
        self.dest = self.root / "prepared"

    def run_split(self, *args):
        messages = StringIO()
        call_command("split_upload", str(self.source), "--output-dir", str(self.dest), *args, stdout=messages)
        return messages.getvalue()

    @override_settings(PILOT_MAX_UPLOAD_OBJECTS=2)
    def test_wrappers_order_precision_strings_and_count_survive_in_complete_parts(self):
        samples = [valid_upload_object(identifier=f"unit-{i}", title='測試 { "quoted" \\} tail',
                                       extra=[{"value": "a}b"}, [1, 2, 3]]) for i in range(5)]
        raw = json.dumps({"data": [{"wrapper": samples[:3]}, samples[3:]]}, ensure_ascii=False)
        raw = raw.replace("[1, 2, 3]", "[1.1234567890123456789012345, -0.0, 3e-18]")
        self.source.write_bytes(raw.encode("utf-8-sig"))
        output = self.run_split()
        paths = sorted(self.dest.glob("*.json"))
        self.assertEqual(len(paths), 3)
        contents = [part.read_text(encoding="utf-8") for part in paths]
        self.assertEqual([len(json.loads(data)) for data in contents], [2, 2, 1])
        self.assertEqual(sum(payload.count("1.1234567890123456789012345") for payload in contents), 5)
        self.assertEqual(sum(payload.count("3e-18") for payload in contents), 5)
        expected = json.loads(raw)["data"]
        result = [record for text in contents for record in json.loads(text)]
        self.assertEqual(result, expected[0]["wrapper"] + expected[1])
        self.assertEqual(self.source.read_bytes(), raw.encode("utf-8-sig"))
        self.assertIn("5 objects", output)
        self.assertNotIn("unit-0", output)

    def test_byte_budget_includes_utf8_and_array_delimiters(self):
        samples = [valid_upload_object(identifier=f"sample-{i}", text="測" * 188000) for i in range(3)]
        self.source.write_text(json.dumps(samples, ensure_ascii=False), encoding="utf-8")
        self.run_split("--max-mib", "1")
        parts = sorted(self.dest.glob("*.json"))
        self.assertEqual(len(parts), 3)
        for part in parts:
            self.assertLessEqual(part.stat().st_size, 1024**2)
        self.assertEqual([json.loads(p.read_bytes())[0] for p in parts], samples)

    def test_rejects_malformed_ambiguous_or_oversized_input_without_partial_output(self):
        for raw in ('[{"data":', '[{"x":0,"x":1}]', '[null]', '[]', '{}',
                    json.dumps(valid_upload_object(shared_with=["all", "c"])),
                    json.dumps([valid_upload_object(), valid_upload_object(text="a" * 1048576)])):
            self.source.write_text(raw, encoding="utf-8")
            with self.assertRaises(CommandError):
                self.run_split("--max-mib", "1")
            self.assertFalse(self.dest.exists())

    def test_never_overwrites_an_existing_destination(self):
        self.source.write_text(json.dumps(valid_upload_object()), encoding="utf-8")
        self.dest.mkdir()
        old = self.dest / "part-0001.json"
        old.write_text("unchanged", encoding="utf-8")
        with self.assertRaises(CommandError):
            self.run_split()
        self.assertEqual(old.read_text(), "unchanged")
