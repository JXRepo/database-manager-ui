"""Index explicit scalar evidence for record-local graph nodes"""

import json
import math
import re
from hashlib import sha256

from apps.dyn_api.metadata_compat import field_name, field_value, unwrap_single_value

from .collection_summary import _reference_key


INDEX_VERSION = 1
MAX_LABEL = 512
NAME_RULE = "Recorded labels match after trimming spaces and ignoring case."
RULES = {
    "software": ("Software name", NAME_RULE),
    "version": ("Software and version", "The software label matches ignoring case and its single version matches exactly."),
    "phase": ("Phase name", NAME_RULE + " A shared name does not establish material identity."),
    "model": ("Model family and name", "Same model family and name ignoring case. Parameters may differ."),
    "loading": ("Loading type and mode", "Both labels match in one loading entry, ignoring case. Targets and histories may differ."),
    "reference": ("Reference", "Explicit DOI forms are normalized. Other references match case-sensitive text after trimming."),
    "creator": ("Creator name", NAME_RULE + " Names alone do not identify a person."),
    "orcid": ("Creator ORCID", "Same valid ORCID iD recorded for a single creator."),
    "state": ("Undeformed state ID", "Same recorded ID on undeformed grids. No content hash or transfer was verified."),
}


def _entries(value, path):
    """Use the same zero-based positions as the object graph"""
    if isinstance(value, list):
        for index, item in enumerate(value):
            yield index, item, f"{path}[{index}]"
    elif value is not None:
        yield 0, value, path


def _text(value):
    return isinstance(value, str) and 0 < len(value) <= MAX_LABEL and bool(value.strip())


def _path_key(path):
    # The validation layer reports one-based positions. Keep unrelated entries usable.
    return tuple(field_name(part) for part in path.split("."))


def extract_facets(data, conflicts, original):
    """Yield matching keys and bounded, untruncated evidence from the compatibility view"""
    from .orcid_auth import ORCIDFlowError, normalize_orcid

    ambiguous = {_path_key(path) for pair in conflicts for path in pair}

    def safe(*paths):
        if not ambiguous:
            return True
        for path in paths:
            reported = re.sub(r"\[(\d+)\]", lambda m: f"[{int(m[1]) + 1}]", path)
            key = _path_key(reported)
            for index in range(len(key)):
                prefix = key[:index + 1]
                if prefix in ambiguous or prefix[:-1] + (prefix[-1].rstrip("0123456789"),) in ambiguous:
                    return False
        return True

    def facet(node, kind, key, *pairs):
        encoded = json.dumps(key, ensure_ascii=True, separators=(",", ":")).encode("ascii")
        return {"node": "relationship-" + node, "kind": kind, "digest": sha256(encoded).hexdigest(),
                "evidence": [{"path": path, "value": value} for path, value in pairs]}

    for field in ("software", "creator"):
        entries = list(_entries(data.get(field), field))
        first = True
        for index, value, path in entries:
            if not isinstance(value, str) or not value.strip():
                continue
            node = field if first else f"{field}-{index}"
            first = False
            if not _text(value) or not safe(path):
                continue
            name = value.strip().casefold()
            yield facet(node, field, name, (path, value))
            if len(entries) != 1:
                continue
            if field == "software":
                version = data.get("software_version")
                numeric = (type(version) is int and len(str(version)) <= MAX_LABEL
                           or type(version) is float and math.isfinite(version))
                if safe("software_version") and (_text(version) or numeric):
                    yield facet(node, "version", [name, version], (path, value), ("software_version", version))
            else:
                ids = list(_entries(data.get("creator_ORCID"), "creator_ORCID"))
                if len(ids) == 1 and _text(ids[0][1]) and safe(ids[0][2]):
                    _, recorded, id_path = ids[0]
                    candidate = re.sub(r"^https?://orcid\.org/", "", recorded.strip(), flags=re.IGNORECASE)
                    try:
                        orcid = normalize_orcid(candidate)
                    except ORCIDFlowError:
                        continue
                    yield facet(node, "orcid", orcid, (id_path, recorded))

    for index, phase, path in _entries(data.get("phase"), "phase"):
        node = f"phase-{index}"
        label_path = f"{path}.phase_name" if isinstance(phase, dict) else path
        label = phase.get("phase_name") if isinstance(phase, dict) else phase
        if _text(label) and safe(label_path):
            yield facet(node, "phase", label.strip().casefold(), (label_path, label))
        if not isinstance(phase, dict):
            continue
        for pos, model, base in _entries(phase.get("constitutive_model"), f"{path}.constitutive_model"):
            if not isinstance(model, dict):
                continue
            for family in ("elastic", "plastic", "damage"):
                field = f"{family}_model_name"
                label = model.get(field)
                model_path = f"{base}.{field}"
                if not _text(label) or not safe(model_path):
                    continue
                name = label.strip().casefold()
                if family == "plastic" and name == "no plasticity in this elastic reference":
                    continue
                yield facet(f"{node}-model-{pos}-{family}", "model", [family, name], (model_path, label))

    raw_loads = field_value(original, "mechanical_BC")
    raw_loads = raw_loads if isinstance(raw_loads, list) else [raw_loads]
    for index, entry, path in _entries(data.get("mechanical_BC"), "mechanical_BC"):
        if not isinstance(entry, dict):
            continue
        fields = ("loading_type", "loading_mode")
        evidence = []
        raw = raw_loads[index] if index < len(raw_loads) else None
        for field in fields:
            value = unwrap_single_value(field_value(raw, field))
            if _text(value) and _text(entry.get(field)) and safe(f"{path}.{field}"):
                evidence.append((f"{path}.{field}", value))
        if len(evidence) == 2:
            yield facet(f"loading-{index}", "loading", [v.strip().casefold() for _, v in evidence], *evidence)

    for index, label, path in _entries(data.get("relation"), "relation"):
        if _text(label) and safe(path):
            yield facet(f"reference-{index}", "reference", _reference_key(label.strip()), (path, label))

    snapshots = data.get("microstructure")
    if not isinstance(snapshots, list):
        return
    for index, entry, path in _entries(snapshots, "microstructure"):
        if not isinstance(entry, dict):
            continue
        state = entry.get("microstructure_state_id")
        grid = entry.get("grid")
        state_path, status_path = f"{path}.microstructure_state_id", f"{path}.grid.status"
        if (_text(state) and re.fullmatch(r"S_[0-9a-f]{8}", state) and isinstance(grid, dict)
                and grid.get("status") == "undeformed" and safe(state_path, status_path)):
            yield facet(f"snapshot-{index}", "state", state, (state_path, state), (status_path, grid["status"]))
