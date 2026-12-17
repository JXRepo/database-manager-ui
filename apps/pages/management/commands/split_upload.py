"""Prepare large local files without sending or storing anything in the database"""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.pages.upload_services import (
    UploadResourceLimitError, sharing_entries, unique_json_object, validate_json_depth,
)
from apps.pages.upload_unwrap import object_paths, objects_at_paths


# JSON has already been validated. Ignore quoted strings when locating braces
# so each record can be copied byte for byte, including its original numbers.
TOKENS = re.compile(rb'"[^"\\]*(?:\\.[^"\\]*)*"|[{}]')


def _record_spans(raw):
    """Match the decoder's object completion order to original UTF8 byte ranges"""
    sequence = {}

    def remember(pairs):
        record = unique_json_object(pairs)
        sequence[id(record)] = len(sequence)
        return record

    payload = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=remember)
    validate_json_depth(payload)
    records = objects_at_paths(payload, object_paths(payload, enforce_limit=False))
    if not records or any(not isinstance(obj, dict) or not obj for obj in records):
        raise CommandError("Expected complete data objects. Check the file structure.")
    targets = {sequence[id(record)] for record in records}
    spans = []
    stack = []
    completed = 0
    for token in TOKENS.finditer(raw):
        if raw[token.start()] == ord("{"):
            stack.append(token.start())
        elif raw[token.start()] == ord("}"):
            start = stack.pop()
            if completed in targets:
                spans.append((start, token.end()))
            completed += 1
    if len(spans) != len(records):
        raise CommandError("Could not verify the object boundaries.")
    for number, (record, (start, end)) in enumerate(zip(records, spans, strict=True), 1):
        if json.loads(raw[start:end]) != record:
            raise CommandError("The original object order could not be verified.")
        _, permissions = sharing_entries(record)
        if {"all", "c"} <= permissions:
            raise CommandError(f"Object {number} combines public and private entries. Review shared_with first.")
    return spans


class Command(BaseCommand):
    """Copy complete records into a new private directory using the upload limits"""

    help = "Split one UTF8 JSON file into smaller arrays of complete data objects. No database or network is used."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("source", type=Path)
        parser.add_argument("--output-dir", type=Path, required=True)
        parser.add_argument("--max-mib", type=int, help="Optional smaller target size in whole MiB.")

    def handle(self, *args, **options):
        destination = Path(options["output_dir"])
        if destination.exists() or destination.is_symlink():
            raise CommandError("Choose a new output directory. Existing files are never replaced.")
        limit = min(settings.PILOT_MAX_UPLOAD_FILE_BYTES, 24 * 1024**2)
        if options["max_mib"] is not None:
            limit = options["max_mib"] * 1024**2
        if not 0 < limit <= settings.PILOT_MAX_UPLOAD_FILE_BYTES:
            raise CommandError("Choose a positive size within the upload file limit.")
        try:
            raw = Path(options["source"]).read_bytes()
            spans = _record_spans(raw)
            with TemporaryDirectory(dir=destination.parent) as temp:
                staging = Path(temp) / "parts"
                staging.mkdir(mode=0o700)
                part = 0
                start = 0
                while start < len(spans):
                    part += 1
                    count = 0
                    with (staging / f"part-{part:04d}.json").open("xb") as target:
                        target.write(b"[")
                        for index in range(start, min(start + settings.PILOT_MAX_UPLOAD_OBJECTS, len(spans))):
                            left, right = spans[index]
                            if target.tell() + (1 if count else 0) + right - left + 1 > limit:
                                break
                            if count:
                                target.write(b",")
                            target.write(memoryview(raw)[left:right])
                            count += 1
                        target.write(b"]")
                    if not count:
                        raise CommandError(f"Object {start + 1} exceeds the selected size. It cannot be split safely.")
                    start += count
                staging.rename(destination)
        except (OSError, ValueError, RecursionError, UploadResourceLimitError) as error:
            raise CommandError("Cannot prepare the parts. Check JSON keys, encoding, depth and local storage.") from error
        self.stdout.write(f"Prepared {len(spans)} objects in {part} files. Check visibility before uploading each batch.")
