"""
Prepare labelled SVG charts from statistical counts and distributions
"""

import math
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, localcontext

from .analytics import format_number


def axis_scale(values, counts=False):
    """
    Produce readable tick marks without changing the plotted source values

    Parameters
    ----------
    values : iterable
        Finite numeric observations.
    counts : bool, optional
        Start at zero and use integer ticks for object counts.

    Returns
    -------
    dict
        Decimal bounds, display offset and ticks with normalized positions.
    """
    values = [Decimal(str(value)) for value in values]
    low, high = min(values, default=Decimal(0)), max(values, default=Decimal(1))
    with localcontext() as context:
        context.prec = max(40, high.adjusted() - min(low.as_tuple().exponent, high.as_tuple().exponent) + 12,
                           len(low.as_tuple().digits) + 12, len(high.as_tuple().digits) + 12)
        if counts:
            low, high = Decimal(0), max(high, Decimal(1))
        elif low == high:
            padding = abs(low) / 10 or Decimal(1)
            low, high = low - padding, high + padding
        raw_step = (high - low) / 5
        magnitude = Decimal(10) ** raw_step.adjusted()
        step = next(Decimal(factor) * magnitude for factor in (1, 2, 5, 10)
                    if Decimal(factor) * magnitude >= raw_step)
        if counts:
            step = max(step, Decimal(1))
        start = (low / step).to_integral_value(rounding=ROUND_FLOOR) * step
        end = (high / step).to_integral_value(rounding=ROUND_CEILING) * step
        offset = Decimal(0)
        if not counts and abs(start) > (end - start) * 10000:
            offset_step = Decimal(10) ** ((end - start).adjusted() + 1)
            offset = (start / offset_step).to_integral_value(rounding=ROUND_FLOOR) * offset_step
        offset_label = f"{'+' if offset > 0 else ''}{format_number(offset, context.prec)}" if offset else ""
        ticks = []
        for index in range(int((end - start) / step) + 1):
            value = start + index * step
            label = format_number(value - offset, 10)
            if counts and value >= 10000:
                # Only the axis is abbreviated. Marks and their labels keep exact counts.
                for divisor, suffix in ((10**9, "B"), (10**6, "M"), (1000, "k")):
                    if value >= divisor:
                        label = format_number(value / divisor, 6) + suffix
                        break
            ticks.append({"label": label, "position": float((value - start) / (end - start))})
    return {"minimum": start, "maximum": end, "ticks": ticks, "offset": offset_label,
            "precision": context.prec}


def category_label_lines(label, width=122):
    """
    Wrap full category names within the SVG label column

    Conservative character widths match the 12 pixel Arial labels. Explicit
    lines give the server enough information to reserve space without JavaScript.

    Parameters
    ----------
    label : str
        Complete category name.
    width : int, optional
        Available label width in SVG coordinates.

    Returns
    -------
    list of str
        Complete text split at spaces or within an oversized word.
    """
    lines = []
    line = ""
    widths = []
    for character in " ".join(label.split()):
        if character == " ":
            advance = 4
        elif character in "ft":
            advance = 4
        elif character in "iljIr.,:;!'|()[]":
            advance = 4.5
        elif character == "w":
            advance = 10
        elif character == "m":
            advance = 11
        elif character in "MW@%" or not character.isascii():
            advance = 13
        elif character.isupper():
            advance = 9
        else:
            advance = 7
        while widths and sum(widths) + advance > width:
            space = line.rfind(" ")
            if space >= 0:
                lines.append(line[:space + 1])
                line, widths = line[space + 1:], widths[space + 1:]
            else:
                lines.append(line)
                line, widths = "", []
        if character == " " and not line:
            if lines:
                lines[-1] += character
            continue
        line += character
        widths.append(advance)
    if line:
        lines.append(line.rstrip())
    return lines or [""]


def bar_plot(rows, limit=6, wrap_labels=False):
    """
    Position category counts on one labelled count axis

    Parameters
    ----------
    rows : list of dict
        Labels, counts and links for the current object selection.
    limit : int, optional
        Maximum rows drawn in the initial or expanded category chart.
    wrap_labels : bool, optional
        Show full labels on multiple lines with enough room for each row.

    Returns
    -------
    dict
        SVG geometry and all rows for accessible category navigation.
    """
    shown = rows[:limit]
    scale = axis_scale([row["count"] for row in shown], counts=True)
    phase = bool(shown and "matched" in shown[0])
    digits = max((len(str(row["count"])) for row in shown), default=1)
    count_space = max(62, 16 * digits + 28) if phase else max(34, 8 * digits + 12)
    # Reserve room for the visible numerator and denominator, even with many runs.
    label_width = max(118, 234 - count_space) if wrap_labels else 122
    bar_x = label_width + 12
    plot_width = 418 if wrap_labels else 340
    span = plot_width - bar_x - count_space
    top = 14
    bars = []
    for row in shown:
        label = row.get("display_label", row["label"])
        lines = category_label_lines(label, label_width) if wrap_labels else [label]
        label_height = len(lines) * 16 if wrap_labels else 22
        row_height = max(32, label_height)
        y = top + (row_height - 22) / 2
        width = float(Decimal(row["count"]) / scale["maximum"]) * span
        matched_width = float(Decimal(row.get("matched", 0)) / scale["maximum"]) * span
        bars.append({**row, "width": round(width, 2), "y": y,
                     "matched_width": round(matched_width, 2),
                     "label_y": y + 15, "value_x": round(bar_x + width + 7, 2),
                     "label_lines": lines, "label_top": top + (row_height - label_height) / 2,
                     "label_height": label_height, "row_top": top, "row_height": row_height})
        top += row_height + 10
    baseline = top + 12 if bars else 68
    ticks = scale["ticks"]
    if len(ticks) > 2 and span / (len(ticks) - 1) < max(len(t["label"]) for t in ticks) * 7 + 7:
        ticks = [ticks[0], ticks[len(ticks) // 2], ticks[-1]]
    return {"rows": bars, "all_rows": rows, "height": baseline + 43, "baseline": baseline,
            "wrap_labels": wrap_labels, "width": plot_width, "bar_x": bar_x,
            "label_width": label_width, "axis_title_x": bar_x + span / 2,
            "ticks": [{**tick, "x": round(bar_x + tick["position"] * span, 2)} for tick in ticks]}


def histogram_plot(distribution):
    """
    Draw every numeric bin including a real column for singleton data

    Parameters
    ----------
    distribution : dict
        Exact bins and observation units from the statistical summary.

    Returns
    -------
    dict
        SVG columns, boundary labels, count ticks and unchanged interval links.
    """
    bins = distribution["bins"]
    scale = axis_scale([bucket["count"] for bucket in bins], counts=True)
    slot = 322 / max(len(bins), 1)
    columns = []
    for index, bucket in enumerate(bins):
        height = float(Decimal(bucket["count"]) / scale["maximum"]) * 126
        width = min(slot * .66, 72) if distribution["constant"] else slot - 1
        center = 74 + slot * (index + .5)
        columns.append({**bucket, "x": round(center - width / 2, 2), "center": round(center, 2),
                        "y": round(174 - height, 2), "width": round(width, 2),
                        "plot_height": round(height, 2), "count_y": round(167 - height, 2),
                        "low_label": bucket["display_low"], "high_label": bucket["display_high"]})
    x_ticks = []
    if bins:
        if distribution["constant"]:
            x_ticks.append({"label": bins[0]["display_low"], "x": columns[0]["center"], "anchor": "middle"})
        else:
            longest = max(len(bucket[key]) for bucket in bins for key in ("display_low", "display_high"))
            divisions = 2 if longest > 8 else 4
            indices = sorted({round(index * len(bins) / divisions) for index in range(divisions + 1)})
            for index in indices:
                label = bins[index]["display_low"] if index < len(bins) else bins[-1]["display_high"]
                anchor = "start" if index == 0 else "end" if index == len(bins) else "middle"
                x_ticks.append({"label": label, "x": round(74 + slot * index, 2), "anchor": anchor})
    return {"columns": columns, "x_ticks": x_ticks,
            "ticks": [{**tick, "y": round(174 - tick["position"] * 126, 2)} for tick in scale["ticks"]]}


def pie_plot(rows, inner_radius=0):
    """
    Draw disjoint object coverage slices without altering their counts

    Parameters
    ----------
    rows : list of dict
        Exhaustive coverage categories with counts, colors and filter links.
    inner_radius : int, optional
        Hole radius for a donut, or zero for a filled pie.

    Returns
    -------
    dict
        SVG sector paths and full-circle metadata for the current selection.
    """
    total = sum(row["count"] for row in rows)
    center_x, center_y, radius = 130, 130, 96
    slices = []
    start = -math.pi / 2
    for row in rows:
        if not row["count"] or not total:
            continue
        angle = math.tau * row["count"] / total
        end = start + angle
        x_start, y_start = center_x + radius * math.cos(start), center_y + radius * math.sin(start)
        x_end, y_end = center_x + radius * math.cos(end), center_y + radius * math.sin(end)
        full_circle = row["count"] == total
        if full_circle:
            path = (f"M{center_x},{center_y - radius} "
                    f"A{radius},{radius} 0 1 1 {center_x},{center_y + radius} "
                    f"A{radius},{radius} 0 1 1 {center_x},{center_y - radius} Z")
            if inner_radius:
                path += (f" M{center_x},{center_y - inner_radius} "
                         f"A{inner_radius},{inner_radius} 0 1 0 {center_x},{center_y + inner_radius} "
                         f"A{inner_radius},{inner_radius} 0 1 0 {center_x},{center_y - inner_radius} Z")
        elif inner_radius:
            inner_start_x = center_x + inner_radius * math.cos(start)
            inner_start_y = center_y + inner_radius * math.sin(start)
            inner_end_x = center_x + inner_radius * math.cos(end)
            inner_end_y = center_y + inner_radius * math.sin(end)
            path = (f"M{x_start:.3f},{y_start:.3f} "
                    f"A{radius},{radius} 0 {int(angle > math.pi)} 1 {x_end:.3f},{y_end:.3f} "
                    f"L{inner_end_x:.3f},{inner_end_y:.3f} "
                    f"A{inner_radius},{inner_radius} 0 {int(angle > math.pi)} 0 {inner_start_x:.3f},{inner_start_y:.3f} Z")
        else:
            path = (f"M{center_x},{center_y} L{x_start:.3f},{y_start:.3f} "
                    f"A{radius},{radius} 0 {int(angle > math.pi)} 1 {x_end:.3f},{y_end:.3f} Z")
        slices.append({**row, "path": path, "full_circle": full_circle})
        start = end
    return {"slices": slices, "total": total, "center_x": center_x, "center_y": center_y,
            "radius": radius, "inner_radius": inner_radius}


def bubble_plot(rows, limit=6):
    """
    Show independent category counts with proportional circle areas

    A fixed grid keeps labels legible without suggesting disjoint proportions.

    Parameters
    ----------
    rows : list of dict
        Category counts and filter links.
    limit : int, optional
        Categories shown initially, with all others in the expanded chart.

    Returns
    -------
    dict
        Circle geometry with an exact count for each category.
    """
    shown = rows[:limit]
    maximum = max((row["count"] for row in shown), default=1)
    circles = []
    y = 56
    row_height = 0
    for index, row in enumerate(shown):
        radius = 43 * math.sqrt(row["count"] / maximum)
        if index and index % 3 == 0:
            y += 108 + row_height
            row_height = 0
        lines = category_label_lines(row["label"], 108)
        label_height = len(lines) * 16
        row_height = max(row_height, label_height)
        row_length = min(3, len(shown) - (index // 3) * 3)
        inside = radius >= max(15, 5 * len(str(row["count"])) + 3)
        circles.append({**row, "x": 180 + ((index % 3) - (row_length - 1) / 2) * 118, "y": y, "radius": radius,
                        "color": "#2b6da4", "count_y": y + 4 if inside else y + min(42, radius + 16),
                        "inside": inside, "label_y": y + 46,
                        "label_lines": lines, "label_height": label_height,
                        "label_x": 126 + ((index % 3) - (row_length - 1) / 2) * 118})
    return {"rows": circles, "maximum": maximum, "height": y + 46 + row_height + 12}


def column_plot(rows, limit=6):
    """
    Draw software counts on a common vertical axis starting at zero

    Full category names wrap beneath their columns without truncation.

    Parameters
    ----------
    rows : list of dict
        Category counts and filter links.
    limit : int, optional
        Maximum visible columns.

    Returns
    -------
    dict
        Columns and integer count ticks for an SVG chart.
    """
    shown = rows[:limit]
    scale = axis_scale([row["count"] for row in shown], counts=True)
    slot = 340 / max(len(shown), 1)
    columns = []
    for index, row in enumerate(shown):
        height = float(Decimal(row["count"]) / scale["maximum"]) * 150
        center = 48 + slot * (index + .5)
        lines = category_label_lines(row["label"], slot - 4)
        columns.append({**row, "x": round(center - min(slot * .6, 64) / 2, 2), "center": round(center, 2),
                        "width": round(min(slot * .6, 64), 2), "height": round(height, 2),
                        "y": round(192 - height, 2), "count_y": round(184 - height, 2),
                        "label_x": round(48 + index * slot + 2, 2), "label_width": round(slot - 4, 2),
                        "label_lines": lines, "label_height": len(lines) * 16})
    axis_y = 228 + max((row["label_height"] for row in columns), default=16)
    return {"rows": columns, "height": axis_y + 15, "axis_y": axis_y,
            "ticks": [{**tick, "y": round(192 - tick["position"] * 150, 2)}
                                        for tick in scale["ticks"]]}


def heatmap_plot(matrix, limit=6):
    """
    Color observed loading combinations by their distinct object counts

    Empty cells remain visible with zero counts. Remaining reported combinations
    can be shown in an expanded chart when the visible axes are limited.

    Parameters
    ----------
    matrix : dict
        Distinct object counts for type and mode pairs from one boundary entry.
    limit : int, optional
        Maximum categories on each visible axis.

    Returns
    -------
    dict
        Bounded cells with exact counts and loading axis labels.
    """
    types, modes = matrix["types"][:limit], matrix["modes"][:min(limit, 4)]
    counts = {(row["type"].casefold(), row["mode"].casefold()): row for row in matrix["pairs"]}
    maximum = max((row["count"] for row in matrix["pairs"]), default=1)
    grid_height = min(168, max(64, len(types) * 40))
    width, height = 252 / max(len(modes), 1), grid_height / max(len(types), 1)
    cells = []
    for y_index, type_row in enumerate(types):
        for x_index, mode_row in enumerate(modes):
            row = counts.get((type_row["label"].casefold(), mode_row["label"].casefold()), {})
            count = row.get("count", 0)
            strength = count / maximum
            rgb = (241, 245, 248) if not count else (
                round(226 - strength * 204), round(237 - strength * 149), round(246 - strength * 117))
            # Switch between black and white where their contrast ratios cross.
            luminance = sum(
                weight * (((value / 255 + .055) / 1.055) ** 2.4 if value > 10 else value / 3294.6)
                for value, weight in zip(rgb, (.2126, .7152, .0722))
            )
            cells.append({**row, "type": type_row["label"], "mode": mode_row["label"], "count": count,
                          "percent": row.get("percent", 0), "percent_label": row.get("percent_label", "0.0"),
                          "x": round(116 + x_index * width, 2), "y": round(16 + y_index * height, 2),
                          "width": round(width - 3, 2), "height": round(height - 3, 2), "color": "#%02x%02x%02x" % rgb,
                          "center_x": round(116 + (x_index + .5) * width - 1.5, 2),
                          "center_y": round(16 + (y_index + .5) * height - 1.5, 2), "dark": luminance < .179})
    return {
        "cells": cells, "maximum": maximum,
        "height": grid_height + 76, "grid_height": grid_height - 3, "mode_y": grid_height + 24,
        "types": [{"label": row["label"], "y": round(6 + (index + .5) * height - 1.5, 2)}
                  for index, row in enumerate(types)],
        "modes": [{"label": row["label"], "x": round(116 + index * width, 2), "width": round(width - 3, 2)}
                  for index, row in enumerate(modes)],
    }


def box_plot(distribution):
    """
    Plot exact quartiles with whiskers at the supplied minimum and maximum

    Decimal normalization preserves nearby large grain counts. Quartiles use
    linear interpolation at fractions of the ordered observation positions.

    Parameters
    ----------
    distribution : dict
        Numeric summary containing a five value box and its interval link.

    Returns
    -------
    dict
        Box geometry, readable ticks and an unchanged numeric selection.
    """
    box = distribution.get("box")
    if not box:
        return {}
    values = box["values"]
    scale = axis_scale(values)
    with localcontext() as context:
        context.prec = scale["precision"]
        positions = [float((value - scale["minimum"]) / (scale["maximum"] - scale["minimum"]))
                     for value in values]
        # A long whisker can compress both quartiles to the same display pixel.
        # Keep the full scale and compute a separate linear detail before conversion to float.
        detail_fraction = None
        if positions[3] - positions[1] < .05 and values[1] < values[3]:
            detail_fraction = float((values[2] - values[1]) / (values[3] - values[1]))
    low, q1, median, q3, high = (40 + 300 * position for position in positions)
    ticks = scale["ticks"]
    if max(len(tick["label"]) for tick in ticks) > 5 and len(ticks) > 3:
        ticks = [ticks[index] for index in sorted({0, (len(ticks) - 1) // 2, len(ticks) - 1})]
    return {**box, "positions": positions, "minimum_x": low, "q1_x": q1, "median_x": median, "q3_x": q3, "maximum_x": high,
            "detail_fraction": detail_fraction,
            "detail_x": 180 + detail_fraction * 150 if detail_fraction is not None else None,
            "width": q3 - q1, "constant": values[0] == values[-1], "offset": scale["offset"],
            "ticks": [{**tick, "x": round(40 + tick["position"] * 300, 2),
                       "anchor": "start" if index == 0 else "end" if index == len(ticks) - 1 else "middle"}
                      for index, tick in enumerate(ticks)]}
