"""Verify the stored object image, legacy reads and transactional writes"""

import gc
import io
import json
import weakref
from unittest.mock import patch

import h5py
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.models import F
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .models import DataNotification, JSONData
from .object_hdf5 import ObjectStorageError, decode_object, encode_object
from .object_storage import source_bytes, source_digest
from .upload_services import canonical_json_size
from .upload_test_data import valid_upload_object


class ObjectCodecTests(SimpleTestCase):
    def test_encoded_series_are_released_without_waiting_for_a_cyclic_collection(self):
        class Measurements(list):
            pass

        enabled = gc.isenabled()
        try:
            gc.disable()
            values = Measurements(float(i) for i in range(5000))
            submitted = weakref.ref(values)
            image = encode_object({"measurements": {"series": values}})
            del values
            self.assertTrue(submitted() is None, "A completed HDF5 write retained the original series")
        finally:
            if enabled:
                gc.enable()
        self.assertEqual(len(decode_object(image)["measurements"]["series"]), 5000)

    def test_numeric_types_nested_paths_order_and_unequal_lengths(self):
        values = [0.0, -0.0, 5e-324, -2.0000000000000004, 1.7976931348623157e308] * 25
        data = {
            "paths": [{"../0": values, "": values[:-1], "manifest": list(reversed(values))}],
            "nested": [[-2**63, 2**63 - 1] * 25, [2**90] * 40, [" 1.0 ", [0.0], None, False] * 10],
            "0": [False] * 40, "a/b": [0, 1.0] * 35, "metadata": {"δ": "µm", "format": []},
        }
        original = json.dumps(data, ensure_ascii=False)
        image = encode_object(data)
        self.assertEqual(json.dumps(data, ensure_ascii=False), original)
        self.assertEqual(json.dumps(decode_object(image), ensure_ascii=False), original)
        with h5py.File(io.BytesIO(image), "r") as archive:
            self.assertEqual(set(archive.keys()), {"manifest", "0", "1", "2"})
            self.assertEqual(archive["0"].shape, (2, 125))
            self.assertEqual(archive["1"].shape, (1, 124))
            self.assertEqual(archive["2"].dtype.str, "<i8")
            self.assertTrue(archive["0"].shuffle)
            self.assertEqual(archive["0"].dtype.str, "<f8")
            for dataset in archive.values():
                self.assertEqual(dataset.compression, "gzip")
                self.assertTrue(dataset.fletcher32)

    def test_long_curves_are_chunked_by_row_and_restored_without_truncation(self):
        data = {"stress": {"x": [i / 100 for i in range(10000)], "y": [-1.25] * 10000}}
        image = encode_object(data)
        with h5py.File(io.BytesIO(image), "r") as archive:
            self.assertEqual(archive["0"].chunks, (1, 8192))
        self.assertEqual(decode_object(image), data)

    def test_long_user_keys_are_not_repeated_for_every_descendant_array(self):
        data = {"key" * 1000: [list(range(32)) for _ in range(50)]}
        image = encode_object(data)
        with h5py.File(io.BytesIO(image), "r") as archive:
            self.assertEqual(list(archive), ["manifest"])
        self.assertEqual(decode_object(image), data)

    def test_invalid_images_and_unrecognized_versions_never_return_partial_objects(self):
        with self.assertRaises(ObjectStorageError):
            decode_object(b'{"title": "not an archive"}')
        image = io.BytesIO(encode_object({"title": "test"}))
        with h5py.File(image, "r+") as archive:
            manifest = archive["manifest"]
            version = manifest[:].tobytes().index(b"object/1") + len(b"object/")
            manifest[version] = ord("9")
        with self.assertRaises(ObjectStorageError):
            decode_object(image.getvalue())

    def test_damaged_sample_chunk_fails_its_checksum(self):
        image = bytearray(encode_object({"title": "Damaged", "samples": list(range(512))}))
        with h5py.File(io.BytesIO(image), "r") as archive:
            chunk = archive["0"].id.get_chunk_info(0)
        image[chunk.byte_offset + chunk.size - 1] ^= 1
        with self.assertRaises(ObjectStorageError):
            decode_object(image)


class StoredObjectTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user("hdf-owner")
        cls.viewer = User.objects.create_user("hdf-viewer")

    def upload(self, *files):
        self.client.force_login(self.owner)
        return self.client.post(reverse("upload_json"), {"file": [
            SimpleUploadedFile(f"objects{index}.json", json.dumps(data).encode()) for index, data in enumerate(files)
        ]}, follow=True)

    def test_multi_object_upload_has_one_image_per_object_and_no_full_json_copy(self):
        first = valid_upload_object(identifier="hdf-a", stress={"equivalent_stress": [i / 100 for i in range(200)]})
        second = valid_upload_object(identifier="hdf-b", extra={"units": [["µm"]], "nested": [None, ""]})
        self.upload({"runs": [first, second]})
        records = JSONData.objects.order_by("pk")
        self.assertEqual(list(records.values_list("data", flat=True)), [first, second])
        with connection.cursor() as cursor:
            cursor.execute("SELECT data, hdf5_payload FROM pages_jsondata ORDER BY id")
            rows = cursor.fetchall()
        self.assertEqual(len(rows), 2)
        for obj, (index, image), expected in zip(records, rows, [first, second], strict=True):
            self.assertEqual(json.loads(index), {key: expected[key] for key in ("identifier", "title")})
            self.assertEqual(decode_object(image), expected)
            self.assertEqual(obj.size_bytes, canonical_json_size(expected))
            self.assertEqual(obj.data, expected)
            self.assertEqual(self.client.get(reverse("json_data_export", args=[obj.pk])).json(), expected)
        records.first().delete()
        self.assertEqual(records.get().data, second)

    def test_unreadable_private_image_gives_safe_feedback_only_to_an_authorized_reader(self):
        record = JSONData.objects.create(owner=self.owner, data={"title": "Private record"})
        other = JSONData.objects.create(owner=self.owner, data={"title": "Intact"})
        JSONData._base_manager.filter(pk=record.pk).update(hdf5_payload=b"private diagnostics")
        for route in ("json_data_detail", "json_data_export"):
            path = reverse(route, args=[record.pk])
            self.client.force_login(self.viewer)
            self.assertEqual(self.client.get(path).status_code, 404)
            self.client.force_login(self.owner)
            result = self.client.get(path)
            self.assertContains(result, "temporarily unavailable", status_code=503)
            self.assertNotContains(result, "private diagnostics", status_code=503)
            self.assertNotContains(result, "Private record", status_code=503)
            self.assertIn("no-store", result.headers["Cache-Control"])
            self.assertNotIn("Content-Disposition", result.headers)
            api = self.client.get(path, HTTP_ACCEPT="application/json")
            self.assertEqual(api.status_code, 503)
            self.assertIn("temporarily unavailable", api.json()["error"])
        self.assertEqual(self.client.get(reverse("json_data_export", args=[other.pk])).json(), other.data)

    def test_encoding_failure_rolls_back_notifications_and_only_the_current_file(self):
        ok = valid_upload_object(identifier="notify", shared_with=[{"access_type": "c", "username": self.viewer.username}])
        bad = valid_upload_object(identifier="bad")
        later = valid_upload_object(identifier="later")

        def storage(data):
            if data["identifier"] == "bad":
                raise ObjectStorageError("internal detail")
            return encode_object(data)

        with patch("apps.pages.object_storage.encode_object", side_effect=storage):
            response = self.upload([ok, bad], later)
        self.assertEqual(JSONData.objects.get().data, later)
        self.assertFalse(DataNotification.objects.exists())
        self.assertContains(response, "The service could not save this file.")
        self.assertNotContains(response, "internal detail")

    def test_access_denial_precedes_decoding_and_revocation_takes_effect(self):
        record = JSONData.objects.create(owner=self.owner, data={"title": "Private record"})
        self.client.force_login(self.viewer)
        url = reverse("json_data_export", args=[record.pk])
        record.shared_users.add(self.viewer)
        self.assertEqual(self.client.get(url).json(), record.data)
        record.shared_users.clear()
        with patch("apps.pages.object_storage.decode_object", side_effect=AssertionError("Unauthorized read")):
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.get(reverse("json_data_detail", args=[record.pk])).status_code, 404)
            self.assertEqual(self.client.get(reverse("search"), {"keyword": "private"}).context["result_count"], 0)

    def test_feed_and_notifications_do_not_load_arrays_for_labels(self):
        labels = {"Identifier": [["access-test"]], "Title": ["Wrapped title"], "samples": list(range(4000))}
        public = JSONData.objects.create(owner=self.owner, access_type="all", data=labels)
        shared = JSONData.objects.create(owner=self.owner, data={**labels, "Identifier": "private-access"})
        shared.shared_users.add(self.viewer)
        DataNotification.objects.create(actor=self.owner, recipient=self.viewer, data_object=shared, message="Shared")
        self.client.force_login(self.viewer)
        with patch("apps.pages.object_storage.decode_object", side_effect=AssertionError("Unneeded arrays")):
            response = self.client.get(reverse("search_live_data_objects"))
            self.assertEqual(response.json()["total_count"], 1)
            label = response.json()["objects"][0]
            self.assertEqual((label["id"], label["display_name"], label["identifier"]),
                             (public.pk, "Wrapped title", "access-test"))
            self.assertContains(self.client.get(reverse("notification_list")), "private-access")
            self.client.force_login(self.owner)
            self.assertContains(self.client.get(reverse("share")), "Wrapped title")

    def test_owner_and_shared_lists_release_samples_after_preparing_labels(self):
        original = {"identifier": "long-curve", "samples": list(range(4000)), "software": "LAMMPS"}
        obj = JSONData.objects.create(owner=self.owner, data=original)
        obj.shared_users.add(self.viewer)
        for user, page, key in [(self.owner, "json_data_list", "data_objects"),
                                (self.viewer, "share", "shared_with_me_objects")]:
            self.client.force_login(user)
            response = self.client.get(reverse(page))
            self.assertContains(response, "long-curve")
            row, = response.context[key]
            self.assertTrue({"data", "hdf5_payload", "collection_summary"} <= row.get_deferred_fields())
            self.assertEqual(row.data, original)

    def test_ordinary_deferred_and_bulk_writes_keep_index_and_payload_in_sync(self):
        obj = JSONData.objects.create(owner=self.owner, data={"identifier": "old", "extra": 0})
        qs = JSONData.objects.filter(pk=obj.pk)
        qs.update(data={"identifier": "changed", "extra": 21})
        with CaptureQueriesContext(connection) as queries:
            fresh = qs.only("pk", "data").get()
            self.assertEqual(fresh.data["extra"], 21)
        self.assertEqual(len(queries), 1)
        self.assertEqual(queries[0]["sql"].count('"hdf5_payload"'), 1)
        stale = qs.defer("data").get()
        fresh.data.update(identifier="bulk", extra=[i / 3 for i in range(100)])
        JSONData.objects.bulk_update([fresh], ["data"])
        stale.access_type = "all"
        stale.save()
        stored = qs.get(data__identifier="bulk")
        self.assertEqual(stored.data, fresh.data)
        self.assertEqual(decode_object(stored.hdf5_payload), fresh.data)
        self.assertEqual(stale.data, fresh.data)
        self.assertEqual(stored.access_type, "all")
        self.assertFalse(qs.filter(data__identifier="changed").exists())
        self.assertEqual(stored.source_json_bytes, len(json.dumps(fresh.data).encode()))
        with self.assertRaises(ValueError):
            qs.update(data=F("data"))
        with self.assertRaises(ValueError):
            qs.update(hdf5_payload=None)
        with self.assertRaises(ValueError):
            stored.save(update_fields=["source_json_bytes"])
        self.assertEqual(qs.get().data, fresh.data)

    def legacy(self, data):
        record = JSONData.objects.create(owner=self.owner, data=data, size_bytes=canonical_json_size(data))
        JSONData._base_manager.filter(pk=record.pk).update(
            data=data, hdf5_payload=None, source_json_digest=None, source_json_bytes=None,
        )
        return record

    def test_legacy_conversion_is_restartable_and_keeps_study_checks_and_quota(self):
        obj = self.legacy({"identifier": "old", "title": "微", "extra": [0.0, 1.5] * 65})
        other = self.legacy({"title": "Another", "value": "stored"})
        obj.shared_users.add(self.viewer)
        qs = JSONData.objects.filter(pk=obj.pk).annotate(length=source_bytes("default"), digest=source_digest())
        before = qs.values_list("length", "digest").get()
        self.assertEqual(qs.get().data, obj.data)
        out = io.StringIO()
        call_command("backfill_hdf5", limit=1, stdout=out)
        self.assertEqual(qs.values_list("length", "digest").get(), before)
        self.assertEqual(qs.get().data, obj.data)
        self.assertEqual(qs.get().size_bytes, obj.size_bytes)
        self.assertEqual(qs.get().collection_summary, obj.collection_summary)
        self.assertTrue(qs.get().shared_users.filter(pk=self.viewer.pk).exists())
        self.assertIsNone(JSONData.objects.get(pk=other.pk).hdf5_payload)
        call_command("backfill_hdf5", all=True, stdout=out)
        call_command("backfill_hdf5", all=True, stdout=out)
        self.assertIn("Converted 0 objects. Remaining: 0.", out.getvalue())
        self.assertEqual(decode_object(JSONData.objects.get(pk=other.pk).hdf5_payload), other.data)

    def test_failed_conversion_keeps_legacy_data(self):
        obj = self.legacy({"title": "Original", "unknown": [1.01, False]})
        with patch("apps.pages.management.commands.backfill_hdf5.decode_object", return_value={"wrong": True}):
            with self.assertRaises(CommandError):
                call_command("backfill_hdf5", all=True)
        self.assertTrue(JSONData.objects.filter(pk=obj.pk, hdf5_payload__isnull=True).exists())
        self.assertEqual(JSONData.objects.get(pk=obj.pk).data, obj.data)


class StorageMigrationTests(TransactionTestCase):
    def test_reversal_restores_legacy_converted_and_new_records(self):
        previous = [("pages", "0022_collection_relationship_evidence")]
        latest = MigrationExecutor(connection).loader.graph.leaf_nodes("pages")
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        old = MigrationExecutor(connection).migrate(previous).apps
        owner = old.get_model("auth", "User").objects.create(username="migration-owner")
        original = {"identifier": "legacy", "unknown": [0.0, False, None], "stress": list(range(256))}
        old_objects = old.get_model("pages", "JSONData").objects
        first = old_objects.create(owner_id=owner.pk, data=original, size_bytes=123)
        with CaptureQueriesContext(connection) as upgrade:
            MigrationExecutor(connection).migrate([("pages", "0023_object_hdf5")])
        self.assertFalse(any('DROP TABLE "pages_jsondata"' in query["sql"] for query in upgrade))
        # An older worker can still finish writing legacy rows after the schema upgrade.
        second = old_objects.create(owner_id=owner.pk, data={"title": "During release", "values": [42]})
        self.assertEqual(JSONData.objects.filter(hdf5_payload__isnull=True).count(), 2)
        # Current writers also need the nullable columns added after the HDF5 upgrade.
        MigrationExecutor(connection).migrate(latest)
        call_command("backfill_hdf5", limit=1, stdout=io.StringIO())
        self.assertEqual(JSONData.objects.get(pk=first.pk).data, original)
        self.assertTrue(JSONData.objects.filter(pk=first.pk, hdf5_payload__isnull=False).exists())
        third = JSONData.objects.create(owner_id=owner.pk, data={"title": "New", "curve": [1.01] * 100})
        restored = MigrationExecutor(connection).migrate(previous).apps.get_model("pages", "JSONData")
        self.assertEqual(dict(restored.objects.values_list("pk", "data")), {
            first.pk: original, second.pk: second.data, third.pk: third.data,
        })
        self.assertEqual(restored.objects.get(pk=first.pk).size_bytes, 123)
