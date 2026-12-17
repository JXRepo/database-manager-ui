"""Lossless HDF5 images for individual JSON objects created by the server"""

import io
import json
from collections import defaultdict

import h5py
import numpy as np


FORMAT = "mimedat.object/1"
MIN_SERIES = 32
CHUNK_SAMPLES = 8192
GROUP_BYTES = 128 * 1024
MAX_PATH_CHARS = 1024


class ObjectStorageError(Exception):
    """Report a failed object encoding or an unreadable stored image"""


def _array_type(items):
    """Choose a reversible type without coercing booleans, strings or mixed values"""
    if len(items) >= MIN_SERIES:
        if all(type(item) is float for item in items):
            return "<f8"
        if all(type(item) is int and -(2**63) <= item < 2**63 for item in items):
            return "<i8"
    return None


def _split_value(value, path, key_chars, groups):
    """Separate numeric series without retaining them in a recursive closure"""
    # Keep subtrees with very long keys in the manifest instead of copying each key per array.
    if key_chars > MAX_PATH_CHARS:
        return value
    if isinstance(value, dict):
        return {
            key: _split_value(child, path + [key], key_chars + len(key), groups)
            for key, child in value.items()
        }
    if isinstance(value, list):
        dtype = _array_type(value)
        if dtype:
            groups[(dtype, len(value))].append((path, value))
            return None
        if any(isinstance(child, (dict, list)) for child in value):
            return [
                _split_value(child, path + [index], key_chars, groups)
                for index, child in enumerate(value)
            ]
    return value


def _split(data):
    """Keep ordered keys in JSON and address arrays by path, never by HDF5 user names"""
    groups = defaultdict(list)
    metadata = _split_value(data, [], 0, groups)
    paths = [[path for path, _ in rows] for rows in groups.values()]
    manifest = json.dumps(
        {"format": FORMAT, "metadata": metadata, "paths": paths},
        ensure_ascii=False, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return manifest, groups


def encode_object(data):
    """Build one self-contained image with no temporary files or application paths"""
    try:
        if not isinstance(data, dict):
            raise TypeError("Expected a JSON object.")
        manifest, groups = _split(data)
        stream = io.BytesIO()
        with h5py.File(stream, "w", libver=("v110", "v110")) as archive:
            archive.create_dataset(
                "manifest", data=np.frombuffer(manifest, dtype="u1"),
                compression="gzip", compression_opts=9, fletcher32=True,
            )
            for index, ((dtype, length), rows) in enumerate(groups.items()):
                shape = (len(rows), length)
                small = len(rows) * length * 8 <= GROUP_BYTES
                table = archive.create_dataset(
                    str(index), shape=shape, dtype=dtype,
                    chunks=shape if small else (1, min(length, CHUNK_SAMPLES)),
                    shuffle=True, compression="gzip", compression_opts=9 if small else 6,
                    fletcher32=True,
                )
                if small:
                    table[:] = np.asarray([values for _, values in rows], dtype=dtype)
                else:
                    for row, (_, values) in enumerate(rows):
                        table[row] = np.asarray(values, dtype=dtype)
        return stream.getvalue()
    except (ValueError, TypeError, RuntimeError, OverflowError, OSError, RecursionError) as error:
        raise ObjectStorageError("Could not encode the data object.") from error


def decode_object(image):
    """Read an internal HDF5 image and reconstruct the original JSON structure"""
    try:
        with h5py.File(io.BytesIO(image), "r") as archive:
            manifest = json.loads(archive["manifest"][:].tobytes())
            if (manifest["format"] != FORMAT or not isinstance(manifest["metadata"], dict)
                    or not isinstance(manifest["paths"], list) or len(archive) != len(manifest["paths"]) + 1):
                raise ValueError("Invalid object manifest.")
            data = manifest["metadata"]
            for index, paths in enumerate(manifest["paths"]):
                table = archive[str(index)]
                if (not isinstance(table, h5py.Dataset) or not isinstance(paths, list) or not paths
                        or table.ndim != 2 or table.shape[0] != len(paths) or table.shape[1] < MIN_SERIES
                        or table.dtype.str not in ("<f8", "<i8")):
                    raise ValueError("Invalid object array.")
                for row, path in enumerate(paths):
                    if not isinstance(path, list) or not path:
                        raise ValueError("Invalid object path.")
                    parent = data
                    for part in path[:-1]:
                        parent = parent[part]
                    if parent[path[-1]] is not None:
                        raise ValueError("Invalid object path.")
                    parent[path[-1]] = table[row].tolist()
            return data
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, RuntimeError, OverflowError, OSError) as error:
        raise ObjectStorageError("Could not read the stored data object.") from error
