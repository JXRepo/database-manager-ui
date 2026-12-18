"""
Summarize accessible simulations without retaining their raw curves
"""

import math
from bisect import bisect_left, bisect_right
from collections import Counter
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, localcontext
from heapq import nsmallest
from itertools import accumulate

from apps.dyn_api.metadata_compat import field_name, field_value, metadata_view, unwrap_single_value
from apps.pages.advanced_search import _temperature_in_kelvin
from apps.pages.study_map import MAX_NUMERIC_CHARACTERS

CATEGORY_TITLES = {
    "phase": "Phase", "software": "Software", "plastic_model": "Plastic model",
    "elastic_model": "Elastic model", "loading_type": "Loading type",
    "loading_mode": "Loading mode", "texture": "Texture",
}
MEASURES = {
    "temperature": ("Temperature", "K", "objects"),
    "grain_count": ("Grain number", "", "phases"),
    "discretization_count": ("Discretization count", "", "objects"),
}
RESULT_TITLES = {
    "stress": "Stress", "total_strain": "Total strain", "plastic_strain": "Plastic strain",
    "supplied_equivalent": "Supplied equivalent results",
    "calculated_equivalent": "Calculated equivalent results",
    "paired": "Stress and total strain",
    "matching_response": "Matching stress–strain components",
    "supplied_pair": "Both equivalent series supplied",
    "derived_pair": "At least one equivalent series requires calculation",
}
COVERAGE_TITLES = {
    "matching": "With matching stress–strain components",
    "without_matching": "Without matching stress–strain components",
}
NOTE_DETAILS = {
    "unrecognized_series": ("Unrecognized arrays", "A mechanical results group contains arrays outside the supported component names. Check the original fields before interpreting them."),
    "unequal_lengths": ("Different curve lengths", "The available series contain different numbers of points. Check the selected series on the detail page before comparing results."),
    "result_units": ("Result units not supplied", "At least one available stress or strain group has no usable unit declaration. Its arrays are still available on the detail page."),
    "temperature_excluded": ("Temperature not charted", "Temperature is missing, nonnumeric, below absolute zero, or has an unknown or missing unit. Other metadata remains available."),
    "invalid_curves": ("Unreadable curve values", "At least one supplied mechanical array contains nonnumeric, non-finite or boolean values. Empty arrays are treated as not supplied."),
    "conflicting_metadata": ("Conflicting metadata names", "Alternative names supply conflicting functional values. This object's metadata is excluded from statistics until the conflict is resolved; the original object remains accessible."),
    "grain_conflicts": ("Conflicting grain counts", "A phase supplies different values under alternative grain-count names. That phase is excluded from the grain distribution; its other metadata remains available."),
}
COMPONENTS = ("11", "22", "33", "12", "13", "23")
PAIR_TITLES = {**{key: key for key in COMPONENTS}, "equivalent": "Equivalent"}
GAP_TITLES = {
    "different": "Different components",
    "stress": "Only stress recognized",
    "strain": "Only total strain recognized",
    "unmapped": "Unrecognized arrays",
    "bad": "Unreadable series",
    "conflict": "Conflicting metadata",
    "empty": "No stress or total strain series",
}
SERIES_GROUPS = (
    ("stress", "stress", "equivalent_stress", "Stress"),
    ("total_strain", "strain", "equivalent_strain", "Strain"),
    ("plastic_strain", "plastic_strain", "equivalent_plastic_strain", "Strain"),
)


def text_values(value):
    """
    Collect distinct nonempty text without choosing between descriptions

    Parameters
    ----------
    value : object
        A recognized description or list of descriptions.

    Returns
    -------
    list of str
        Labels deduplicated by case and surrounding whitespace.
    """
    pending = [value]
    labels = {}
    while pending:
        item = pending.pop()
        if isinstance(item, list):
            pending.extend(reversed(item))
        elif isinstance(item, str) and item.strip():
            label = item.strip()
            labels.setdefault(label.casefold(), label)
    return list(labels.values())


def dictionaries(value):
    """
    Read dictionaries at a known schema collection location

    Parameters
    ----------
    value : object
        A single object or an object collection.

    Returns
    -------
    list of dict
        Supplied dictionaries without searching other parents.
    """
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def software_name(label):
    """
    Group explicit Abaqus naming variants for statistics and saved filters

    Parameters
    ----------
    label : str
        Supplied software name with surrounding whitespace already removed.

    Returns
    -------
    str
        Canonical name for a known alias, otherwise the supplied name.
    """
    return "Abaqus" if field_name(label) in {"abaqus", "abaquscae"} else label


def phase_name(label):
    """
    Group phase names without the synthetic reference suffix

    The test data marker does not create a separate phase category. Other
    qualifiers and the original object metadata remain unchanged.

    Parameters
    ----------
    label : str
        Supplied phase name with surrounding whitespace already removed.

    Returns
    -------
    str
        Phase category name, retaining any meaningful qualifiers.
    """
    suffix = "(synthetic reference)"
    if label.casefold().endswith(suffix):
        return label[:-len(suffix)].rstrip() or label
    return label


def plastic_model_names(labels):
    """
    Exclude the explicit absence marker from plastic model statistics

    The reference fixtures use this sentence to describe no plasticity. Raw
    category labels remain available for saved filters and original data views.

    Parameters
    ----------
    labels : list of str
        Distinct reported labels with surrounding whitespace removed.

    Returns
    -------
    list of str
        Original names without the known absence description.
    """
    return [label for label in labels if label.casefold() != "no plasticity in this elastic reference"]


def number(value, integer=False, *, boundary=False):
    """
    Read a finite scalar while excluding booleans and invalid counts

    Parameters
    ----------
    value : object
        Numeric metadata or a numeric string.
    integer : bool, optional
        Require a nonnegative integer count.
    boundary : bool, optional
        A subdivision into at most eight intervals can add one decimal place.

    Returns
    -------
    Decimal or None
        A value suitable for descriptive statistics.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        return None
    try:
        result = Decimal(str(value).strip())
        if not result.is_finite():
            return None
        if result.is_zero():
            return Decimal(0)
        # Bound the precision needed for arithmetic on widely separated observations.
        # A nonzero Decimal can round to zero when converted to a binary float.
        if not math.isfinite(float(result)) or result.adjusted() < -MAX_NUMERIC_CHARACTERS - int(boundary):
            return None
        if not boundary and len(result.as_tuple().digits) > MAX_NUMERIC_CHARACTERS:
            return None
        if integer and (result < 0 or result != result.to_integral_value()):
            return None
        return result
    except (ValueError, InvalidOperation, OverflowError):
        return None


def format_number(value, precision=6):
    """
    Format a statistical value compactly without changing its numeric source

    Parameters
    ----------
    value : Decimal or None
        Value for display.
    precision : int, optional
        Significant digits used when a compact number is needed.

    Returns
    -------
    str
        Readable number or an unavailable marker.
    """
    if value is None:
        return "Not available"
    if value == value.to_integral_value() and abs(value) < Decimal("1e12"):
        return f"{int(value):,}"
    with localcontext() as context:
        context.prec = max(context.prec, len(value.as_tuple().digits))
        return format(value.normalize(), f".{precision}g")


def share_label(count, total):
    """Reserve zero and full coverage for genuinely empty and complete groups"""
    if 0 < count < total:
        if count * 1000 < total:
            return "<0.1"
        if (total - count) * 1000 < total:
            return ">99.9"
    return f"{count * 100 / total:.1f}" if total else "0.0"


def compact_values(values, *, temperatures):
    """Shorten repeating temperatures without merging nearby labels or rounding counts"""
    unique = set(values)
    exact = {value: format_number(value, len(value.as_tuple().digits)) for value in unique}
    if not temperatures:
        return exact
    precision = 9
    while len({Decimal(format_number(value, precision).replace(",", "")) for value in unique}) < len(unique):
        precision += 3
    labels = {}
    for value in unique:
        shorter = format_number(value, precision)
        labels[value] = exact[value] if value == value.to_integral_value() or exact[value] == shorter else f"≈{shorter}"
    return labels


def interval_label(measure, low, high, inclusive, *, labels=None):
    """Show the integers in a count interval without changing its mathematical bounds"""
    if measure != "temperature":
        first = math.ceil(low)
        last = math.floor(high) if inclusive else math.ceil(high) - 1
        if first <= last:
            start = format_number(Decimal(first), len(str(first)))
            end = format_number(Decimal(last), len(str(last)))
            return start if first == last else f"{start}–{end}"
    if labels is None:
        labels = compact_values((low, high), temperatures=measure == "temperature")
    if low == high and inclusive:
        return labels[low]
    return labels[low] + (" to " if inclusive else " to <") + labels[high]


def curve_summary(data):
    """
    Describe available mechanical series using the detail page's field rules

    No curve values are copied into the summary. A calculated equivalent is
    available only when its field is absent and all six components exist.

    Parameters
    ----------
    data : dict
        Recognized metadata for one object.

    Returns
    -------
    tuple
        Availability flags, distinct series lengths, note keys and paired components.
    """
    available = set()
    lengths = set()
    notes = set()
    components = {}
    units = data.get("units")
    units = units if isinstance(units, dict) else {}
    for group_name, prefix, equivalent, unit_name in SERIES_GROUPS:
        group = data.get(group_name)
        if not isinstance(group, dict):
            continue
        valid = set()
        for key in [f"{prefix}_{component}" for component in COMPONENTS] + [equivalent]:
            values = group.get(key)
            if values is None or values == []:
                continue
            try:
                valid_values = isinstance(values, list) and bool(values) and all(
                    isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
                    for value in values
                )
            except OverflowError:
                valid_values = False
            if not valid_values:
                notes.add("invalid_curves")
                continue
            valid.add(key)
            lengths.add(len(values))
        if not valid:
            continue
        components[group_name] = {suffix for suffix in COMPONENTS if f"{prefix}_{suffix}" in valid}
        available.add(group_name)
        if equivalent in valid:
            available.add("supplied_equivalent")
            components[group_name].add("equivalent")
        if equivalent not in group and all(f"{prefix}_{component}" in valid for component in COMPONENTS):
            available.add("calculated_equivalent")
            components[group_name].add("equivalent")
        unit = units.get(unit_name)
        has_unit = isinstance(unit, str) and bool(unit.strip())
        if unit_name == "Strain" and not isinstance(unit, bool) and unit == 1:
            has_unit = True
        if not has_unit:
            notes.add("result_units")
    if "stress" in available and "total_strain" in available:
        available.add("paired")
    if len(lengths) > 1:
        notes.add("unequal_lengths")
    paired_components = components.get("stress", set()) & components.get("total_strain", set())
    if paired_components:
        available.add("matching_response")
    return available, lengths, notes, paired_components


def _series_lengths(data, components):
    """Compare only like components, using the shortest input for a calculated series"""
    lengths = {}
    unrecognized = set()
    for name, prefix, equivalent, _unit in SERIES_GROUPS:
        group = data.get(name)
        if not isinstance(group, dict):
            continue
        keys = {f"{prefix}_{part}" for part in COMPONENTS}
        if any(isinstance(value, list) and value for key, value in group.items()
               if key not in keys and key != equivalent):
            unrecognized.add(name)
        if name == "plastic_strain":
            continue
        lengths[name] = {part: len(group[f"{prefix}_{part}"]) for part in components if part != "equivalent"}
        if "equivalent" in components:
            lengths[name]["equivalent"] = (len(group[equivalent]) if equivalent in group
                                           else min(len(group[key]) for key in keys))
    unequal = sorted(part for part in components if lengths["stress"][part] != lengths["total_strain"][part])
    return unequal, unrecognized


def _gap_reason(data, results, notes, unrecognized):
    """Assign one explanation to each object without a common supported component"""
    if "matching_response" in results:
        return ""
    if "conflicting_metadata" in notes:
        return "conflict"
    if "paired" in results:
        return "different"
    if "stress" in results:
        return "stress"
    if "total_strain" in results:
        return "strain"
    if unrecognized.intersection({"stress", "total_strain"}):
        return "unmapped"
    if "invalid_curves" in notes:
        # A note about plastic strain alone does not explain a missing total strain pair.
        for name, prefix, equivalent, _unit in SERIES_GROUPS[:2]:
            group = data.get(name)
            keys = [equivalent, *(f"{prefix}_{part}" for part in COMPONENTS)]
            if isinstance(group, dict) and any(group.get(key) not in (None, []) for key in keys):
                return "bad"
    return "empty"


def summarize_data(data, conflicts=(), curves=None, *, original=None):
    """
    Build a compact statistical record through the shared compatibility view

    Conflicting functional aliases cannot choose a statistical value. The
    object remains in the accessible total with an explanatory data note.

    Parameters
    ----------
    data : dict
        Shared metadata view without changes to the source object.
    conflicts : sequence
        Conflicting field paths from the compatibility view.
    curves : tuple or None
        Reuse the sample checks made for the study workspace on writes.
    original : dict or None
        Read scalar numeric text before the compatibility view converts it to float.

    Returns
    -------
    dict
        Labels, loading pairs, numeric observations and result availability.
    """
    if conflicts:
        data = {}
        curves = None
        original = None
    source = data if original is None else original
    categories = {key: [] for key in CATEGORY_TITLES}
    software_labels = text_values(data.get("software"))
    categories["software"] = [software_name(label) for label in software_labels]
    numeric = {key: [] for key in MEASURES}
    grain_conflicts = False
    phases = dictionaries(data.get("phase"))
    supplied = field_value(source, "phase")
    supplied = supplied if isinstance(supplied, list) else [supplied]
    original_phases = dictionaries([unwrap_single_value(item) for item in supplied])
    if len(original_phases) != len(phases):
        original_phases = phases
    for phase, original_phase in zip(phases, original_phases):
        phase_labels = []
        for key in ("phase_name", "phase_identifier", "material", "name", "title"):
            phase_labels = text_values(field_value(phase, key))
            if phase_labels:
                break
        categories["phase"].extend(phase_labels)
        model = phase.get("constitutive_model")
        if isinstance(model, dict):
            for kind in ("plastic", "elastic"):
                categories[f"{kind}_model"].extend(text_values(model.get(f"{kind}_model_name")))
        orientation = phase.get("orientation")
        if isinstance(orientation, dict):
            categories["texture"].extend(text_values(orientation.get("texture_type")))
            raw_orientation = unwrap_single_value(field_value(original_phase, "orientation"))
            if isinstance(raw_orientation, dict):
                orientation = raw_orientation
            counts = {number(unwrap_single_value(value), integer=True)
                      for key, value in orientation.items() if field_name(key) in {"graincount", "grainnumber"}}
            if len(counts) > 1:
                grain_conflicts = True
            elif counts and None not in counts:
                numeric["grain_count"].append(counts.pop())
    if not phases:
        categories["phase"] = text_values(data.get("phase"))
    phase_labels = text_values(categories["phase"])
    categories["phase"] = [phase_name(label) for label in phase_labels]
    loading_pairs = {}
    for condition in dictionaries(data.get("mechanical_BC")):
        for key in ("loading_type", "loading_mode"):
            categories[key].extend(text_values(condition.get(key)))
        loading_type = condition.get("loading_type")
        loading_mode = condition.get("loading_mode")
        if not isinstance(loading_type, str) or not isinstance(loading_mode, str):
            continue
        loading_type, loading_mode = loading_type.strip(), loading_mode.strip()
        if loading_type and loading_mode:
            loading_pairs.setdefault((loading_type.casefold(), loading_mode.casefold()), (loading_type, loading_mode))
    categories = {key: text_values(values) for key, values in categories.items()}
    units = data.get("units")
    units = units if isinstance(units, dict) else {}
    temperature = _temperature_in_kelvin(field_value(source, "global_temperature"), units.get("Temperature"))
    temperature = number(temperature)
    if temperature is not None:
        numeric["temperature"].append(temperature)
    cells = number(field_value(source, "discretization_count"), integer=True)
    if cells is not None:
        numeric["discretization_count"].append(cells)
    available, lengths, notes, paired_components = curves or curve_summary(data)
    # Keep chart-specific distinctions out of the shared Study projection.
    available, notes = available.copy(), notes.copy()
    unequal, unrecognized = _series_lengths(data, paired_components)
    if unrecognized:
        notes.add("unrecognized_series")
    if "equivalent" in paired_components:
        supplied = "equivalent_stress" in data["stress"] and "equivalent_strain" in data["total_strain"]
        available.add("supplied_pair" if supplied else "derived_pair")
    if conflicts:
        notes = {"conflicting_metadata"}
    elif temperature is None:
        notes.add("temperature_excluded")
    if grain_conflicts:
        notes.add("grain_conflicts")
    return {
        "categories": categories, "loading_pairs": list(loading_pairs.values()),
        "numeric": numeric, "results": available, "notes": notes,
        "curve_components": paired_components,
        "unequal_pairs": unequal, "gap": _gap_reason(data, available, notes, unrecognized),
        "ambiguous_identity": any(field_name(path) == "identifier" for pair in conflicts for path in pair),
        "lengths": [min(lengths), max(lengths)] if lengths else [],
        "phase_label": " / ".join(phase_labels) or "Not supplied",
        "software_label": " / ".join(software_labels) or "Not supplied",
    }


def describe_object(summary, pk, labels, access_type):
    """Attach current record identity and permissions only to the requested list page"""
    data = metadata_view(labels)
    title = " / ".join(text_values(data.get("title"))) or "Untitled object"
    identifier = data.get("identifier")
    if summary["ambiguous_identity"] or not isinstance(identifier, str):
        identifier = ""
    available = summary["results"]
    points = "No numeric series"
    if summary["lengths"]:
        low, high = summary["lengths"]
        points = f"{low:,} points" if low == high else f"{low:,}–{high:,} points"
    result_label = GAP_TITLES.get(summary["gap"], "Stress + total strain")
    if summary["gap"] == "empty" and not {"invalid_curves", "unrecognized_series"}.intersection(summary["notes"]):
        result_label = "Plastic strain only" if "plastic_strain" in available else "No mechanical results"
    if summary["gap"] == "unmapped":
        points = "Inspect original fields"
    return {
        **summary, "id": pk, "title": title, "identifier": identifier or f"Object {pk}",
        "pair_labels": [title for key, title in PAIR_TITLES.items() if key in summary["curve_components"]],
        "unequal_labels": [title for key, title in PAIR_TITLES.items() if key in summary["unequal_pairs"]],
        "result_label": result_label, "points": points,
        "access": "Public" if access_type == "all" else "Private",
    }


def summarize_object(obj):
    """Read an unindexed object through the same metadata rules used on write"""
    conflicts = []
    data = metadata_view(obj.data, conflicts)
    return describe_object(summarize_data(data, conflicts, original=obj.data), obj.pk, data, obj.access_type)


class CategoryCounts:
    """Count each distinct label on a single axis, keeping its newest spelling"""

    def __init__(self):
        self.labels = {}
        self.counts = Counter()
        self.matched = Counter()
        self.present = 0

    def add(self, labels, weight, *, matched=False):
        if labels:
            self.present += weight
        for label in labels:
            key = label.casefold()
            self.labels.setdefault(key, label)
            self.counts[key] += weight
            if matched:
                self.matched[key] += weight

    def rows(self, field, total):
        rows = []
        for key, count in sorted(self.counts.items(), key=lambda item: (-item[1], item[0])):
            row = {"label": self.labels[key], "count": count, "percent": round(count * 100 / total, 1),
                   "percent_label": share_label(count, total)}
            if field == "phase":
                row.update(matched=self.matched[key], unmatched=count - self.matched[key],
                           match_label=share_label(self.matched[key], count),
                           matched_percent=round(100 * self.matched[key] / count, 1))
            rows.append(row)
        return {"key": field, "title": CATEGORY_TITLES[field], "rows": rows,
                "available": self.present, "missing": total - self.present, "total": total}


class NumericCounts:
    """Keep distinct numeric values and just enough information to deduplicate phases"""

    def __init__(self):
        self.frequencies = Counter()
        self.multiple = Counter()
        self.present = 0

    def add(self, values, weight):
        if not values:
            return
        self.present += weight
        for value in values:
            self.frequencies[value] += weight
        if len(values) > 1:
            self.multiple[tuple(values)] += weight

    def frequent(self, *, temperatures):
        """Return at most three repeated settings ranked by distinct objects"""
        if len(self.frequencies) < 2:
            return []
        extra = Counter()
        for values, weight in self.multiple.items():
            for value, occurrences in Counter(values).items():
                extra[value] += weight * (occurrences - 1)
        candidates = ((value, count - extra[value]) for value, count in self.frequencies.items()
                      if count > 1 and count - extra[value] > 1)
        frequent = nsmallest(3, candidates, key=lambda row: (-row[1], row[0]))
        labels = compact_values((value for value, _ in frequent), temperatures=temperatures)
        return [{"label": format_number(value, len(value.as_tuple().digits)), "visible_label": labels[value],
                 "low": str(value), "high": str(value), "inclusive": True,
                 "count": self.frequencies[value], "object_count": objects}
                for value, objects in frequent]


class ChartTotals:
    """Reduce runs in one pass so a unique temperature need not retain a whole object"""

    def __init__(self):
        self.total = self.with_models = self.noted = 0
        self.categories = {key: CategoryCounts() for key in CATEGORY_TITLES}
        self.numeric = {key: NumericCounts() for key in MEASURES}
        self.results = Counter()
        self.notes = Counter()
        self.components = Counter()
        self.unequal = Counter()
        self.gaps = Counter()
        self.types, self.modes = CategoryCounts(), CategoryCounts()
        self.loading = Counter()

    def add(self, summary, weight):
        self.total += weight
        pairs = summary["curve_components"]
        categories = summary["categories"]
        plastic = plastic_model_names(categories["plastic_model"])
        if plastic or categories["elastic_model"]:
            self.with_models += weight
        for key, axis in self.categories.items():
            labels = plastic if key == "plastic_model" else categories[key]
            if labels:
                axis.add(labels, weight, matched=key == "phase" and pairs)
        for key, values in summary["numeric"].items():
            if values:
                self.numeric[key].add(values, weight)
        for counts, keys in ((self.results, summary["results"]), (self.notes, summary["notes"]),
                             (self.components, pairs), (self.unequal, summary["unequal_pairs"])):
            for key in keys:
                counts[key] += weight
        if summary["notes"]:
            self.noted += weight
        if summary["gap"]:
            self.gaps[summary["gap"]] += weight
        conditions = summary["loading_pairs"]
        if conditions:
            # One object may report the same type with several modes, or vice versa.
            self.types.add(text_values([kind for kind, _ in conditions]), weight)
            self.modes.add(text_values([mode for _, mode in conditions]), weight)
            for kind, mode in conditions:
                self.loading[kind.casefold(), mode.casefold()] += weight

    def loading_matrix(self):
        """Use only the complete pairs for the heatmap axes"""
        present = self.types.present
        pairs = [{"type": self.types.labels[kind], "mode": self.modes.labels[mode], "count": count,
                  "percent_label": share_label(count, self.total),
                  "percent": round(count * 100 / self.total, 1)}
                 for (kind, mode), count in self.loading.items()]
        pairs.sort(key=lambda row: (-row["count"], row["type"].casefold(), row["mode"].casefold()))
        return {"types": self.types.rows("loading_type", present)["rows"],
                "modes": self.modes.rows("loading_mode", present)["rows"],
                "pairs": pairs, "available": present, "missing": self.total - present}


def in_bin(value, low, high, inclusive):
    """
    Apply the same interval definition to chart bars and their object lists

    Parameters
    ----------
    value : Decimal
        Observation to compare.
    low : Decimal
        Inclusive lower bound.
    high : Decimal
        Upper bound.
    inclusive : bool
        Whether to include the upper bound.

    Returns
    -------
    bool
        Whether the observation belongs to the interval.
    """
    return low <= value and (value <= high if inclusive else value < high)


def distribution(totals, measure):
    """
    Describe numeric coverage with exact bins and explicit observation units

    Grain observations belong to supplied phase entries. Bin links deduplicate
    objects even when multiple phases contribute to the same interval. Quartiles
    interpolate linearly at positions (n - 1) times the requested fraction.

    Parameters
    ----------
    totals : ChartTotals
        Frequencies in the active scope.
    measure : str
        Supported numeric measure.

    Returns
    -------
    dict
        Counts, quartiles, range and at most eight inclusive or half-open bins.
    """
    title, unit, observation_unit = MEASURES[measure]
    counts = totals.numeric[measure]
    frequencies = counts.frequencies
    total, object_count = totals.total, counts.present
    values = sorted(frequencies)
    sample_count = frequencies.total()
    result = {
        "key": measure, "title": title, "unit": unit, "observation_unit": observation_unit,
        "frequent": counts.frequent(temperatures=measure == "temperature"),
        "observation_count": sample_count, "object_count": object_count,
        "excluded_objects": total - object_count, "bins": [], "constant": False, "offset": "",
        "minimum": "Not available", "maximum": "Not available", "median": "Not available",
    }
    if not values:
        return result
    # Locate ranks in the original sample, including repeated runs and repeated phases.
    cumulative = list(accumulate(frequencies[value] for value in values))

    def at_rank(index):
        return values[bisect_right(cumulative, index)]

    def count_range(low, high, inclusive):
        start = bisect_left(values, low)
        stop = (bisect_right if inclusive else bisect_left)(values, high)
        count = (cumulative[stop - 1] if stop else 0) - (cumulative[start - 1] if start else 0)
        # An interval with several observations from one object has only one link target.
        objects = count
        for numbers, weight in counts.multiple.items():
            hits = sum(in_bin(value, low, high, inclusive) for value in numbers)
            if hits > 1:
                objects -= (hits - 1) * weight
        return count, objects

    middle = sample_count // 2
    calculation_precision = max(28, max(len(value.as_tuple().digits) for value in values) + 12,
                                values[-1].adjusted() - min(value.as_tuple().exponent for value in values) + 12)
    with localcontext() as context:
        context.prec = calculation_precision
        median = at_rank(middle) if sample_count % 2 else (at_rank(middle - 1) + at_rank(middle)) / 2
        quartiles = []
        for fraction in (Decimal("0.25"), Decimal("0.75")):
            position = (sample_count - 1) * fraction
            index = int(position)
            weight = position - index
            current = at_rank(index)
            quartiles.append(current + weight * (at_rank(min(index + 1, sample_count - 1)) - current))
    q1, q3 = quartiles
    intervals = []
    if len(values) == 1:
        result["constant"] = True
        intervals = [(values[0], values[0], True)]
    else:
        bin_count = min(8, len(values))
        with localcontext() as context:
            context.prec = calculation_precision
            width = (values[-1] - values[0]) / bin_count
            boundaries = [values[0], *(values[0] + width * index for index in range(1, bin_count)), values[-1]]
        intervals = [(boundaries[index], boundaries[index + 1], index == bin_count - 1)
                     for index in range(bin_count)]
    endpoints = {value for low, high, _inclusive in intervals for value in (low, high)}
    precision = calculation_precision
    visible = compact_values([values[0], median, values[-1]], temperatures=measure == "temperature")
    result.update(visible_minimum=visible[values[0]], visible_maximum=visible[values[-1]],
                  visible_median=visible[median])
    visible = compact_values(endpoints, temperatures=measure == "temperature")
    offset = Decimal(0)
    with localcontext() as context:
        context.prec = calculation_precision
        span = values[-1] - values[0]
        if span and abs(values[0]) > span * 10000:
            offset_step = Decimal(10) ** (span.adjusted() + 1)
            offset = (values[0] / offset_step).to_integral_value(rounding=ROUND_FLOOR) * offset_step
        if offset:
            result["offset"] = f"{'+' if offset > 0 else ''}{format_number(offset, calculation_precision)}"
        display_endpoints = {value - offset for value in endpoints}
    display_precision = 6
    while len({format_number(value, display_precision) for value in display_endpoints}) < len(display_endpoints):
        display_precision += 3
    result.update(minimum=format_number(values[0], precision), maximum=format_number(values[-1], precision),
                  median=format_number(median, precision))
    middle_count, middle_objects = count_range(q1, q3, True)
    result["box"] = {
        "values": [values[0], q1, median, q3, values[-1]],
        "q1": format_number(q1, precision), "q3": format_number(q3, precision),
        "low": str(q1), "high": str(q3), "inclusive": True,
        "count": middle_count, "object_count": middle_objects,
    }
    for low, high, inclusive in intervals:
        count, distinct = count_range(low, high, inclusive)
        if low == high:
            label = format_number(low, precision)
        else:
            separator = " – " if inclusive else " – < "
            label = format_number(low, precision) + separator + format_number(high, precision)
        visible_label = interval_label(measure, low, high, inclusive, labels=visible)
        with localcontext() as context:
            context.prec = calculation_precision
            display_low = format_number(low - offset, display_precision)
            display_high = format_number(high - offset, display_precision)
        result["bins"].append({
            "label": label, "visible_label": visible_label, "count": count, "object_count": distinct,
            "low": str(low), "high": str(high), "inclusive": inclusive,
            "display_low": display_low, "display_high": display_high,
        })
    maximum_count = max(item["count"] for item in result["bins"])
    for item in result["bins"]:
        item["height"] = round(item["count"] * 100 / maximum_count, 2) if maximum_count else 0
    return result
