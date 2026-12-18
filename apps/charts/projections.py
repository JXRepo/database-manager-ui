"""Store the statistical facts shared by identical runs separately from their identity"""

import json
import zlib
from decimal import Decimal

from apps.dyn_api.metadata_compat import metadata_view

from .analytics import summarize_data


def pack_summary(summary):
    """Keep exact numeric text, stable flag ordering and no individual curve samples"""
    content = {
        **summary,
        "numeric": {name: [str(value) for value in values] for name, values in summary["numeric"].items()},
        "curve_components": sorted(summary["curve_components"]),
        "notes": sorted(summary["notes"]),
        "results": sorted(summary["results"]),
    }
    encoded = json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return zlib.compress(encoded, level=1)


def build_chart_summary(raw_data):
    """Summarize a direct edit or an old row without persisting its original JSON"""
    conflicts = []
    data = metadata_view(raw_data, conflicts)
    return pack_summary(summarize_data(data, conflicts, original=raw_data))


def unpack_summary(payload):
    """Recover statistical values without a binary floating point conversion"""
    summary = json.loads(zlib.decompress(payload))
    summary["numeric"] = {name: list(map(Decimal, values)) for name, values in summary["numeric"].items()}
    return summary
