"""Offline, identifier-free descriptive analytics for METIS CSVs.

This module does not import Tk and can be tested with Matplotlib's Agg backend.
Only columns explicitly supplied by the De-ID policy reach AnalyticsData.
No source CSV is merged, reweighted, deduplicated or modified implicitly.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np
from matplotlib.figure import Figure

VERSION = "2.0"
COLORS = ("#157f91", "#e09938", "#536cb3", "#b65f74", "#6e995c", "#9266a8")
MISSING = {"", "n/a", "na", "null", "none", "nan", "not available", "unknown"}
SUMMARY_HEADERS = ["Field", "N rows", "N valid", "Missing / invalid", "Unique",
                   "Mean", "SD (sample)", "Min", "P05", "Q1", "Median", "Q3",
                   "P95", "Max", "IQR", "CV (%)", "Tukey outliers"]
PLOTS = [
    "Overview dashboard", "Dose & patient size", "Image quality dashboard",
    "Acquisition dashboard", "Population dashboard", "Organ-dose summary",
    "Histogram", "ECDF", "Box plot", "Violin plot", "Scatter + regression",
    "Hexbin density", "2D histogram", "Row trend", "Group counts",
    "Grouped box plot", "Grouped violin plot", "Group mean +/- SD",
    "Group median / IQR", "Category cross-tab", "Correlation heatmap",
    "Pair plot", "Missingness by field", "Missing-data heatmap",
    "Quantile summary", "Outlier overview", "Organ-dose heatmap",
    "Vector profiles", "Bland-Altman agreement",
]


def finite_number(value):
    """Strict finite scalar; vectors, 90+, invalid values are not scalars."""
    try:
        value = float(str(value).strip())
        return value if math.isfinite(value) else math.nan
    except (ValueError, TypeError, OverflowError):
        return math.nan


def numeric_vector(value):
    """Parse bounded, flat numeric lists without eval or silently dropping tokens."""
    text = str(value).strip()
    if not text or len(text) > 3000:
        return None
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1].strip()
    elif text.startswith("(") and text.endswith(")"):
        text = text[1:-1].strip()
    if not re.fullmatch(r"[+\-\d.eE,;\s]+", text or "!"):
        return None
    parts = [p for p in re.split(r"[,;\s]+", text) if p]
    if len(parts) < 2 or len(parts) > 1000:
        return None
    values = np.asarray([finite_number(p) for p in parts], dtype=float)
    return values if np.isfinite(values).all() else None


def family(field):
    s = re.sub(r"[^a-z0-9]", "", field.casefold())
    if "organdose" in s and not any(x in s for x in ("equivalent", "effective")):
        return "organ"
    if field in {"Marrow", "Bones", "Skin", "Brain", "Eyes", "Larynx-pharynx",
                 "Thyroid", "Trachea-bronchi", "Esophagus", "Lungs", "Thymus",
                 "Breasts", "Heart", "Liver", "Stomach", "Spleen", "Large Intestine",
                 "Adrenals", "Pancreas", "Small Intestine", "Kidneys", "Gallbladder",
                 "Bladder", "Prostate", "Testes", "Ovaries", "Uterus", "Vagina"}:
        return "organ"
    for token, name in [("ctdivol", "ctdi"), ("dlp", "dlp"),
                        ("waterequivalent", "wed"), ("effectivesize", "size"),
                        ("globalnoise", "noise"), ("npsfav", "nps_avg"),
                        ("npsfpeak", "nps_peak"), ("npsf10", "nps10"),
                        ("mtff10std", "mtf_sd"), ("mtff10", "mtf10"),
                        ("contrastindex", "contrast"), ("dprime", "dprime"),
                        ("patientweight", "weight"), ("patientheight", "height"),
                        ("patientage", "age"), ("patientsex", "sex"),
                        ("bodypartexamined", "body"),
                        ("targetregion", "body"), ("manufacturermodelname", "model"),
                        ("convolutionkernel", "kernel"), ("kvp", "kvp"),
                        ("xraytubecurrent", "current"), ("pitch", "pitch"),
                        ("slicethickness", "thickness"), ("scanlength", "length"),
                        ("scanninglength", "length"), ("rotationtime", "rotation"),
                        ("numberofimages", "images"), ("imagesnumber", "images")]:
        if token in s:
            return name
    if field in ("Patient_Age", "Patient_AgeAtStudy"):
        return "age"
    if field == "Patient_Sex":
        return "sex"
    if field == "RDSR_Model":
        return "model"
    if field == "RDSR_mA":
        return "current"
    if field == "DICOM_Patient_Size":
        return "height"
    if "noise" in s:
        return "noise"
    return "other"


def ranks(values):
    """Average ranks, including ties (Spearman); no scipy dependency."""
    order = np.argsort(values, kind="mergesort")
    ordered = np.asarray(values)[order]
    result = np.empty(len(order), dtype=float)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and ordered[j] == ordered[i]:
            j += 1
        result[order[i:j]] = (i + j - 1) / 2 + 1
        i = j
    return result


def correlation(x, y, method="Pearson"):
    valid = np.isfinite(x) & np.isfinite(y)
    x, y = np.asarray(x)[valid], np.asarray(y)[valid]
    n = len(x)
    if n < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return math.nan, n
    if method == "Spearman":
        x, y = ranks(x), ranks(y)
    return float(np.corrcoef(x, y)[0, 1]), n


def summary(values, total=None):
    a = np.asarray(values, dtype=float)
    total = len(a) if total is None else total
    a = a[np.isfinite(a)]
    if not len(a):
        return [total, 0, total, 0] + [math.nan] * 11 + [0]
    q05, q1, median, q3, q95 = np.percentile(a, [5, 25, 50, 75, 95])
    iqr = q3 - q1
    mean = float(np.mean(a))
    sd = float(np.std(a, ddof=1)) if len(a) > 1 else math.nan
    out = int(np.sum((a < q1 - 1.5 * iqr) | (a > q3 + 1.5 * iqr)))
    return [total, len(a), total - len(a), len(np.unique(a)), mean, sd,
            float(np.min(a)), q05, q1, median, q3, q95, float(np.max(a)),
            iqr, 100 * sd / mean if mean > 0 else math.nan, out]


def export_value(value):
    if isinstance(value, (float, np.floating)):
        return float(value) if math.isfinite(value) else ""
    if isinstance(value, np.integer):
        return int(value)
    return value


@dataclass
class AnalyticsData:
    """A privacy-filtered snapshot containing no join IDs or free-text metadata."""
    rows: list
    numeric: dict
    categorical: dict
    vectors: dict
    labels: dict
    kind: str
    reducer: str = "Exclude vector cells"

    @classmethod
    def from_dataset(cls, dataset, policy, clean_numeric, clean_text, clean_age,
                     labeler, reducer="Exclude vector cells"):
        numeric, categorical, vectors, labels = {}, {}, {}, {}
        rows = dataset["rows"]
        for field in dataset["headers"]:
            action, _ = policy(field)
            if action not in {"numeric", "age", "text"}:
                continue
            labels[field] = labeler(field)
            if action == "text":
                vals = [clean_text(r.get(field, "")) for r in rows]
                if any(vals):
                    categorical[field] = vals
                continue
            clean = clean_age if action == "age" else clean_numeric
            vals = [clean(r.get(field, "")) for r in rows]
            scalars = np.asarray([finite_number(v) for v in vals], dtype=float)
            vector_values = {}
            if action != "age":
                for i, val in enumerate(vals):
                    if not math.isfinite(scalars[i]):
                        vector = numeric_vector(val)
                        if vector is not None:
                            vector_values[i] = vector
                            if reducer == "Mean per row":
                                scalars[i] = np.mean(vector)
                            elif reducer == "Median per row":
                                scalars[i] = np.median(vector)
            if vector_values:
                vectors[field] = vector_values
            # Keep allowed all-missing fields for completeness/statistics charts.
            numeric[field] = scalars
        # Retain row count and positions only; do not retain raw records here.
        return cls([None] * len(rows), numeric, categorical, vectors, labels,
                   dataset.get("kind", "CSV"), reducer)

    @property
    def fields(self):
        return [f for f, a in self.numeric.items() if np.isfinite(a).any()]

    def title(self, field):
        text = self.labels.get(field, field)
        if self.reducer != "Exclude vector cells" and field in self.vectors:
            text += " [" + self.reducer.lower() + "]"
        return text

    def short(self, field, limit=34):
        title = self.title(field)
        return title if len(title) <= limit else title[:limit - 1] + "…"

    def best(self, name, indices=None):
        fields = [f for f in self.fields if family(f) == name]
        def available(f):
            values = self.numeric[f] if indices is None else self.numeric[f][indices]
            return int(np.isfinite(values).sum())
        fields = [f for f in fields if available(f)]
        return max(fields, key=lambda f: (available(f),
                                          f.startswith("RDSR_")), default="")

    def cat(self, name):
        return next((f for f in self.categorical if family(f) == name), "")

    def filter_indices(self, base=None, category_field="", category_value="",
                       range_field="", lower="", upper=""):
        idx = np.arange(len(self.rows)) if base is None else np.asarray(base, dtype=int)
        if len(idx) and (idx.min() < 0 or idx.max() >= len(self.rows)):
            raise ValueError("Row selection no longer matches the selected dataset.")
        if category_field and category_value:
            vals = self.categorical[category_field]
            idx = idx[[vals[i] == category_value for i in idx]]
        if range_field and (str(lower).strip() or str(upper).strip()):
            lo = -math.inf if not str(lower).strip() else finite_number(lower)
            hi = math.inf if not str(upper).strip() else finite_number(upper)
            if math.isnan(lo) or math.isnan(hi) or lo > hi:
                raise ValueError("Enter valid numeric range limits (minimum <= maximum).")
            vals = self.numeric[range_field][idx]
            idx = idx[np.isfinite(vals) & (vals >= lo) & (vals <= hi)]
        return np.sort(idx)

    def statistics(self, indices):
        return [[f] + [export_value(v) for v in summary(a[indices])]
                for f, a in self.numeric.items()]

    def matrix(self, fields, indices, method):
        size = len(fields)
        result = np.full((size, size), np.nan)
        counts = np.zeros((size, size), dtype=int)
        for i, f in enumerate(fields):
            for j in range(i, size):
                c, n = correlation(self.numeric[f][indices],
                                   self.numeric[fields[j]][indices], method)
                result[i, j] = result[j, i] = c
                counts[i, j] = counts[j, i] = n
        return result, counts


@dataclass
class PlotResult:
    figure: Figure
    headers: list
    rows: list
    notes: list


class ChartBuilder:
    def __init__(self, data, indices, *, bins=30, max_points=15000, groups=12,
                 log_x=False, log_y=False, method="Pearson", reference=None):
        self.data = data
        self.indices = np.asarray(indices, dtype=int)
        self.bins = max(5, min(200, int(bins)))
        self.max_points = max(50, min(200000, int(max_points)))
        self.groups = max(2, min(30, int(groups)))
        self.log_x, self.log_y = log_x, log_y
        self.method, self.reference = method, reference
        self.notes = [f"{len(indices):,} selected rows from {data.kind}; native row unit, not unique patients.",
                      "Source units; no conversion. Missing/nonfinite values excluded per plot; zero is retained.",
                      "Descriptive statistics only; correlations do not establish validation or causality."]
        self.headers, self.rows = [], []

    def values(self, field):
        if field not in self.data.numeric:
            raise ValueError("Choose a numeric field with available values.")
        return self.data.numeric[field][self.indices]

    def finite(self, field):
        values = self.values(field)
        values = values[np.isfinite(values)]
        if not len(values):
            raise ValueError(f"No finite values for {field} in this selection.")
        return values

    def selected_fields(self, fields, limit=30):
        fields = list(dict.fromkeys(fields or self.data.fields))
        return [f for f in fields if f in self.data.numeric and
                np.isfinite(self.values(f)).any()][:limit]

    def points(self, x, y):
        if len(x) <= self.max_points:
            return x, y
        pick = np.random.default_rng(42).choice(len(x), self.max_points, replace=False)
        self.notes.append(f"Displayed {self.max_points:,}/{len(x):,} pairs (deterministic sample); statistics use all valid pairs.")
        return x[pick], y[pick]

    def axis(self, ax):
        ax.set_facecolor("#fbfcfd")
        ax.grid(True, color="#dfe7ed", alpha=.6, linewidth=.6)
        ax.set_axisbelow(True)
        ax.tick_params(labelsize=8)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)

    def empty(self, ax, message):
        ax.text(.5, .5, message, ha="center", va="center", wrap=True,
                transform=ax.transAxes, fontsize=10, color="#637583")
        ax.set_axis_off()

    def scales(self, ax, x, y=None):
        for enabled, vals, setter, axis in [(self.log_x, x, ax.set_xscale, "X"),
                                            (self.log_y and y is not None, y, ax.set_yscale, "Y")]:
            if enabled:
                if np.any(np.asarray(vals) <= 0):
                    raise ValueError(f"Log {axis} requires all plotted values > 0; apply a positive-value range filter.")
                setter("log")

    def hist(self, ax, field, table=True):
        vals = self.finite(field)
        counts, edges, _ = ax.hist(vals, bins=self.bins, color=COLORS[0],
                                   alpha=.82, edgecolor="white", linewidth=.5)
        mean, med = np.mean(vals), np.median(vals)
        ax.axvline(mean, color=COLORS[1], label=f"Mean {mean:.4g}")
        ax.axvline(med, color=COLORS[2], linestyle="--", label=f"Median {med:.4g}")
        ax.set(xlabel=self.data.title(field), ylabel="Rows", title=f"Distribution (n={len(vals):,})")
        ax.legend(fontsize=8)
        self.scales(ax, vals)
        if self.reference is not None:
            if self.log_x and self.reference <= 0:
                raise ValueError("Reference must be positive on a logarithmic X axis.")
            ax.axvline(self.reference, color="#b33e49", linestyle=":", label="User reference")
            ax.legend(fontsize=8)
        if table:
            self.headers = ["Bin lower edge", "Bin upper edge", "Rows"]
            self.rows = [[a, b, int(n)] for a, b, n in zip(edges[:-1], edges[1:], counts)]

    def scatter(self, ax, xfield, yfield, mode="scatter", group="", table=True):
        x, y = self.values(xfield), self.values(yfield)
        mask = np.isfinite(x) & np.isfinite(y)
        valid_idx = self.indices[mask]
        x, y = x[mask], y[mask]
        if not len(x):
            raise ValueError("No paired finite X and Y values in the selected rows.")
        self.scales(ax, x, y)
        if mode == "scatter":
            if group and group in self.data.categorical:
                labels = self.data.categorical[group]
                grouped = [labels[i] or "(missing)" for i in valid_idx]
                keep = [k for k, _ in Counter(grouped).most_common(self.groups)]
                mapped = np.asarray([v if v in keep else "(other groups)" for v in grouped])
                pick = np.arange(len(x))
                if len(x) > self.max_points:
                    pick = np.random.default_rng(42).choice(len(x),self.max_points,replace=False)
                    self.notes.append(f"Displayed {self.max_points:,}/{len(x):,} pairs (deterministic sample across all groups); statistics use all valid pairs.")
                for j, name in enumerate(dict.fromkeys(keep + (["(other groups)"] if any(mapped == "(other groups)") else []))):
                    sub = mapped[pick] == name
                    xx, yy = x[pick][sub], y[pick][sub]
                    ax.scatter(xx, yy, s=12, alpha=.5, color=COLORS[j % len(COLORS)], label=name)
                ax.legend(fontsize=7, loc="best")
            else:
                xx, yy = self.points(x, y)
                ax.scatter(xx, yy, s=13, alpha=.45, color=COLORS[0], edgecolors="none")
        elif mode == "hexbin":
            artist = ax.hexbin(x, y, gridsize=self.bins, mincnt=1, cmap="viridis",
                               xscale="log" if self.log_x else "linear",
                               yscale="log" if self.log_y else "linear")
            ax.figure.colorbar(artist, ax=ax, label="Paired rows")
        else:
            artist = ax.hist2d(x, y, bins=self.bins, cmap="viridis", cmin=1)
            ax.figure.colorbar(artist[3], ax=ax, label="Paired rows")
        coef, count = correlation(x, y, self.method)
        coef_text = f"{coef:.3f}" if math.isfinite(coef) else "undefined"
        ax.set(xlabel=self.data.title(xfield), ylabel=self.data.title(yfield),
               title=f"n={count:,} pairs | {self.method} r={coef_text}")
        self.notes.append(f"{xfield} vs {yfield}: paired n={count:,}, {self.method} r={coef_text}.")
        if len(x) >= 3 and np.ptp(x) > 0 and mode == "scatter":
            # Fit using all complete pairs, not the displayed sample.
            design = np.column_stack((x - np.mean(x), np.ones(len(x))))
            slope, center = np.linalg.lstsq(design, y, rcond=None)[0]
            xx = np.asarray([min(x), max(x)])
            yy = center + slope * (xx - np.mean(x))
            if not self.log_y or np.all(yy > 0):
                ax.plot(xx, yy, color=COLORS[1], linewidth=1.6)
            self.notes.append(f"Linear OLS in original units: slope={slope:.6g}, intercept={center - slope*np.mean(x):.6g}; no confidence interval.")
        if self.reference is not None:
            if self.log_y and self.reference <= 0:
                raise ValueError("Reference must be positive on a logarithmic Y axis.")
            ax.axhline(self.reference, color="#b33e49", linestyle=":")
        if table:
            self.headers = ["Selected row position", xfield, yfield]
            self.rows = [[int(j) + 1, a, b] for j, a, b in zip(np.flatnonzero(mask), x, y)]

    def group_data(self, field, group):
        if group not in self.data.categorical:
            raise ValueError("Choose a categorical grouping field.")
        vals = self.values(field)
        labels = self.data.categorical[group]
        grouped = {}
        for i, val in zip(self.indices, vals):
            if math.isfinite(val):
                key = labels[i] or "(missing)"
                grouped.setdefault(key, []).append(val)
        # Keep distinct groups only; do not pool unlike categories as 'Other'.
        keys = sorted(grouped, key=lambda k: (-len(grouped[k]), k))[:self.groups]
        if not keys:
            raise ValueError("No numeric values available for grouped comparison.")
        omitted = len(grouped) - len(keys)
        if omitted:
            self.notes.append(f"Showing {len(keys)} largest groups; {omitted} smaller groups omitted (not pooled).")
        arrays = [np.asarray(grouped[k]) for k in keys]
        self.headers = [group] + SUMMARY_HEADERS[1:]
        self.rows = [[k] + summary(a) for k, a in zip(keys, arrays)]
        return keys, arrays

    def boxes(self, ax, arrays, names, violin=False):
        if violin:
            # KDE cannot be computed for constant or singleton samples.
            for pos, arr in enumerate(arrays, 1):
                if len(arr) >= 2 and np.ptp(arr) > 0:
                    obj = ax.violinplot([arr], positions=[pos], showmedians=True)
                    obj["bodies"][0].set_facecolor(COLORS[0])
                    obj["bodies"][0].set_alpha(.65)
                else:
                    ax.scatter([pos], [arr[0]], color=COLORS[0], s=40)
        else:
            obj = ax.boxplot(arrays, patch_artist=True, showfliers=True)
            for box in obj["boxes"]:
                box.set_facecolor(COLORS[0]); box.set_alpha(.6)
        ax.set_xticks(range(1, len(names) + 1), names, rotation=40, ha="right", fontsize=8)

    def dashboard(self, fig, kind):
        d = self.data
        axes = fig.subplots(2, 2).flat
        specs = {
            "Overview dashboard": [("hist", "ctdi"), ("hist", "dlp"), ("scatter", "wed", "noise"), ("missing",)],
            "Dose & patient size": [("scatter", "wed", "ctdi"), ("scatter", "wed", "dlp"), ("scatter", "weight", "ctdi"), ("scatter", "length", "dlp")],
            "Image quality dashboard": [("hist", "noise"), ("scatter", "ctdi", "noise"), ("scatter", "wed", "noise"), ("scatter", "ctdi", "dprime")],
            "Acquisition dashboard": [("hist", "kvp"), ("hist", "current"), ("hist", "pitch"), ("hist", "thickness")],
            "Population dashboard": [("hist", "age"), ("hist", "weight"), ("counts", "sex"), ("counts", "body")],
        }[kind]
        for ax, spec in zip(axes, specs):
            self.axis(ax)
            try:
                if spec[0] == "hist":
                    field = d.best(spec[1], self.indices)
                    if not field:
                        raise ValueError("No available " + spec[1] + " field in this dataset / vector mode.")
                    self.hist(ax, field, table=False)
                elif spec[0] == "scatter":
                    xx, yy = d.best(spec[1], self.indices), d.best(spec[2], self.indices)
                    if not xx or not yy:
                        raise ValueError(f"No available {spec[1]} + {spec[2]} fields in this dataset.")
                    self.scatter(ax, xx, yy, table=False)
                elif spec[0] == "counts":
                    self.counts(ax, d.cat(spec[1]))
                else:
                    self.missing(ax, list(d.numeric)[:100])
            except ValueError as e:
                self.empty(ax, str(e))
        self.headers, self.rows = SUMMARY_HEADERS, d.statistics(self.indices)

    def counts(self, ax, field):
        if field not in self.data.categorical:
            raise ValueError("No categorical field available for this plot.")
        vals = self.data.categorical[field]
        counts = Counter(vals[i] or "(missing)" for i in self.indices)
        items = counts.most_common(self.groups)
        if not items:
            raise ValueError("No rows selected.")
        if len(counts) > self.groups:
            # Explicitly label the aggregate so no category is silently lost.
            items.append(("(remaining categories combined)", sum(counts.values()) - sum(v for _, v in items)))
        labels, values = zip(*items)
        ax.barh(range(len(labels)), values, color=COLORS[0])
        ax.set_yticks(range(len(labels)), labels, fontsize=8)
        ax.invert_yaxis()
        ax.set(xlabel="Rows", title=self.data.title(field))
        self.headers, self.rows = [field, "Rows"], [list(item) for item in items]

    def missing(self, ax, fields):
        # Numeric availability includes vector-policy exclusions and invalid scalars.
        if not fields:
            raise ValueError("No allowed numeric fields available.")
        counts = [(f, int(np.isfinite(self.values(f)).sum())) for f in fields]
        counts.sort(key=lambda t: t[1])
        visible = counts[:30]
        denom = max(1, len(self.indices))
        rates = [100 * (len(self.indices) - n) / denom for _, n in visible]
        ax.barh(range(len(visible)), rates, color=COLORS[1])
        ax.set_yticks(range(len(visible)), [self.data.short(f) for f, _ in visible], fontsize=7)
        ax.invert_yaxis(); ax.set_xlim(0, 100)
        ax.set(xlabel="Missing / invalid scalar (%)", title="Numeric completeness: up to 30 least-complete fields")
        self.headers = ["Field", "Valid scalars", "Missing / invalid", "Missing / invalid (%)"]
        self.rows = [[f, n, len(self.indices) - n, 100 * (len(self.indices) - n) / denom] for f, n in counts]

    def build(self, kind, x="", y="", group="", category_y="", fields=None,
              same_units=False):
        if kind not in PLOTS:
            raise ValueError("Unknown chart type.")
        if not len(self.indices):
            raise ValueError("No rows match the active filters.")
        fig = Figure(figsize=(10.5, 6.8), dpi=100, layout="constrained", facecolor="white")
        fig.suptitle(kind, fontsize=14, fontweight="bold", color="#1c455a")
        multi = self.selected_fields(fields)
        if kind in {"Missingness by field", "Missing-data heatmap"}:
            # Completeness must include all-missing columns as well as usable ones.
            multi = [f for f in (fields or list(self.data.numeric)) if f in self.data.numeric][:30]
        if kind.endswith("dashboard") or kind == "Dose & patient size":
            self.dashboard(fig, kind)
        elif kind == "Pair plot":
            self.pair_plot(fig, multi[:5])
        elif kind == "Organ-dose summary":
            self.organ_summary(fig, fields)
        else:
            ax = fig.subplots()
            self.axis(ax)
            self.single(ax, kind, x, y, group, category_y, multi, same_units)
        fig.supxlabel(f"{self.data.kind} | {len(self.indices):,} selected rows | Source units; descriptive analysis",
                      fontsize=8, color="#617583")
        return PlotResult(fig, self.headers,
                          [[export_value(v) for v in row] for row in self.rows],
                          list(dict.fromkeys(self.notes)))

    def single(self, ax, kind, x, y, group, category_y, fields, same_units):
        d = self.data
        if kind == "Histogram":
            self.hist(ax, x)
        elif kind == "ECDF":
            vals = np.sort(self.finite(x))
            fraction = np.arange(1, len(vals) + 1) / len(vals)
            ax.step(vals, fraction, where="post", color=COLORS[0])
            ax.set(xlabel=d.title(x), ylabel="Cumulative fraction", ylim=(0, 1.01))
            self.scales(ax, vals)
            self.headers, self.rows = [x, "Cumulative fraction"], list(map(list, zip(vals, fraction)))
        elif kind in {"Box plot", "Violin plot"}:
            fields = fields or ([x] if x else [])
            arrays = [self.finite(f) for f in fields]
            if not arrays:
                raise ValueError("Select one or more numeric fields.")
            self.boxes(ax, arrays, [d.short(f) for f in fields], kind == "Violin plot")
            ax.set_ylabel("Source values (select fields with comparable units)")
            self.headers, self.rows = SUMMARY_HEADERS, [[f] + summary(a) for f, a in zip(fields, arrays)]
            self.notes.append("Box whiskers: 1.5 x IQR; violin shapes require >=2 nonconstant observations. Do not compare unlike units on one axis.")
        elif kind in {"Scatter + regression", "Hexbin density", "2D histogram"}:
            mode = {"Scatter + regression": "scatter", "Hexbin density": "hexbin", "2D histogram": "hist2d"}[kind]
            self.scatter(ax, x, y, mode, group)
        elif kind == "Row trend":
            vals = self.values(x)
            axis = np.arange(1, len(vals) + 1)
            # Preserve missing values as gaps, preserve every observation.
            ax.plot(axis, vals, color=COLORS[0], linewidth=.8, marker=".", markersize=2)
            ax.set(xlabel="Selected row order (not time)", ylabel=d.title(x))
            self.headers, self.rows = ["Selected row position", x], list(map(list, zip(axis, vals)))
        elif kind == "Group counts":
            self.counts(ax, group)
        elif kind in {"Grouped box plot", "Grouped violin plot", "Group mean +/- SD", "Group median / IQR"}:
            names, arrays = self.group_data(x, group)
            shown = [f"{name} (n={len(a)})" for name, a in zip(names, arrays)]
            if kind.startswith("Grouped"):
                self.boxes(ax, arrays, shown, kind == "Grouped violin plot")
            else:
                pos = np.arange(len(names))
                if kind == "Group mean +/- SD":
                    centers = [np.mean(a) for a in arrays]
                    errors = [np.std(a, ddof=1) if len(a) > 1 else 0 for a in arrays]
                    self.notes.append("Bars show sample SD, not standard error or confidence intervals; singleton SD is unavailable (no error bar).")
                else:
                    centers = np.asarray([np.median(a) for a in arrays])
                    errors = np.asarray([[c - np.percentile(a, 25), np.percentile(a, 75) - c]
                                         for c, a in zip(centers, arrays)]).T
                    self.notes.append("Error bars show Q1 to Q3, not confidence intervals.")
                ax.errorbar(pos, centers, yerr=errors, fmt="o", capsize=4, color=COLORS[0])
                ax.set_xticks(pos, shown, rotation=40, ha="right", fontsize=8)
            ax.set(xlabel=d.title(group), ylabel=d.title(x))
        elif kind == "Category cross-tab":
            self.cross_tab(ax, group, category_y)
        elif kind == "Correlation heatmap":
            self.heatmap(ax, fields)
        elif kind == "Missingness by field":
            # Include all-missing allowed fields unless an explicit selection was made.
            self.missing(ax, fields or list(d.numeric))
        elif kind == "Missing-data heatmap":
            self.missing_map(ax, fields or list(d.numeric)[:30])
        elif kind in {"Quantile summary", "Outlier overview"}:
            if not fields:
                raise ValueError("Select available numeric fields.")
            stats = [summary(self.values(f)) for f in fields]
            if kind == "Outlier overview":
                rates = [100 * s[-1] / max(1, s[1]) for s in stats]
                ax.barh(range(len(fields)), rates, color=COLORS[1])
                ax.set(xlabel="Values outside Q1 - 1.5 IQR or Q3 + 1.5 IQR (%)")
                self.notes.append("Tukey outliers are distribution flags, not automatically errors or clinical alerts; no values are removed.")
            else:
                medians = np.asarray([s[9] for s in stats])
                q1, q3 = np.asarray([s[8] for s in stats]), np.asarray([s[10] for s in stats])
                ax.errorbar(medians, np.arange(len(fields)), xerr=[medians-q1, q3-medians],
                            fmt="o", color=COLORS[0], capsize=3)
                ax.set_xlabel("Median and IQR (choose comparable source units)")
            ax.set_yticks(range(len(fields)), [d.short(f) for f in fields], fontsize=8)
            ax.invert_yaxis()
            self.headers, self.rows = SUMMARY_HEADERS, [[f] + s for f, s in zip(fields, stats)]
        elif kind == "Organ-dose heatmap":
            organs = self.organs(fields)
            matrix = np.column_stack([self.values(f) for f in organs])
            # Evenly spaced rows for visual review; raw IDs are never labels.
            pick = np.unique(np.linspace(0, len(matrix)-1, min(200, len(matrix))).astype(int))
            artist = ax.imshow(np.ma.masked_invalid(matrix[pick]), aspect="auto", cmap="viridis", interpolation="nearest")
            ax.figure.colorbar(artist, ax=ax, label="Organ dose (source units; verify)")
            ax.set_xticks(range(len(organs)), [d.short(f) for f in organs], rotation=65, ha="right", fontsize=8)
            ax.set_ylabel("Selected row position (up to 200 evenly spaced rows)")
            ticks = np.unique(np.linspace(0, len(pick)-1, min(6, len(pick))).astype(int))
            ax.set_yticks(ticks, [str(pick[t]+1) for t in ticks])
            self.headers, self.rows = ["Selected row position"] + organs, [[i+1] + list(matrix[i]) for i in pick]
            self.notes.append("Equivalent/effective-dose fields excluded from organ comparisons. Organ quantities/units must match; no tissue weighting is applied.")
        elif kind == "Vector profiles":
            self.profiles(ax, x)
        elif kind == "Bland-Altman agreement":
            self.agreement(ax, x, y, same_units)

    def heatmap(self, ax, fields):
        if len(fields) < 2:
            raise ValueError("Select at least two numeric fields for correlation.")
        matrix, counts = self.data.matrix(fields, self.indices, self.method)
        artist = ax.imshow(np.ma.masked_invalid(matrix), vmin=-1, vmax=1, cmap="RdBu_r")
        ax.grid(False)
        ax.figure.colorbar(artist, ax=ax, label=self.method + " correlation")
        labels = [self.data.short(f, 28) for f in fields]
        ax.set_xticks(range(len(fields)), labels, rotation=65, ha="right", fontsize=7)
        ax.set_yticks(range(len(fields)), labels, fontsize=7)
        if len(fields) <= 10:
            for i in range(len(fields)):
                for j in range(len(fields)):
                    val = matrix[i, j]
                    txt = f"{val:.2f}\nn={counts[i,j]}" if np.isfinite(val) else f"—\nn={counts[i,j]}"
                    ax.text(j, i, txt, ha="center", va="center", fontsize=7,
                            color="white" if np.isfinite(val) and abs(val) > .6 else "#22313b")
        self.headers = ["Field X", "Field Y", self.method + " r", "Paired N"]
        self.rows = [[a, b, matrix[i, j], counts[i, j]] for i, a in enumerate(fields) for j, b in enumerate(fields)]
        self.notes.append("Pairwise-complete rows; each correlation may use a different N. Undefined for <3 pairs or zero variance; not a positive-semidefinite guarantee.")

    def missing_map(self, ax, fields):
        if not fields:
            raise ValueError("No numeric fields to assess.")
        matrix = np.column_stack([np.isfinite(self.values(f)) for f in fields])
        pick = np.unique(np.linspace(0, len(matrix)-1, min(500, len(matrix))).astype(int))
        artist = ax.imshow(matrix[pick], aspect="auto", interpolation="nearest", cmap="Blues", vmin=0, vmax=1)
        cb = ax.figure.colorbar(artist, ax=ax, ticks=[0, 1]); cb.ax.set_yticklabels(["Missing / invalid", "Present"])
        ax.grid(False)
        ax.set_xticks(range(len(fields)), [self.data.short(f, 28) for f in fields], rotation=65, ha="right", fontsize=7)
        ticks = np.unique(np.linspace(0, len(pick)-1, min(6, len(pick))).astype(int))
        ax.set_yticks(ticks, [str(pick[t]+1) for t in ticks])
        ax.set_ylabel("Selected row position (up to 500 evenly spaced rows)")
        self.headers, self.rows = ["Field", "Valid scalars", "Missing / invalid"], [[f, int(matrix[:, j].sum()), len(matrix)-int(matrix[:, j].sum())] for j, f in enumerate(fields)]

    def cross_tab(self, ax, first, second):
        d = self.data
        if first not in d.categorical or second not in d.categorical or first == second:
            raise ValueError("Choose two different categorical fields.")
        a = [d.categorical[first][i] or "(missing)" for i in self.indices]
        b = [d.categorical[second][i] or "(missing)" for i in self.indices]
        aa, bb = [k for k, _ in Counter(a).most_common(self.groups)], [k for k, _ in Counter(b).most_common(self.groups)]
        counts = Counter(zip(a, b))
        matrix = np.asarray([[counts[(x, y)] for y in bb] for x in aa])
        artist = ax.imshow(matrix, aspect="auto", cmap="Blues"); ax.grid(False)
        ax.figure.colorbar(artist, ax=ax, label="Rows")
        ax.set_xticks(range(len(bb)), bb, rotation=45, ha="right", fontsize=8)
        ax.set_yticks(range(len(aa)), aa, fontsize=8)
        ax.set(xlabel=d.title(second), ylabel=d.title(first))
        if max(len(aa), len(bb)) <= 12:
            for i in range(len(aa)):
                for j in range(len(bb)):
                    ax.text(j, i, str(matrix[i,j]), ha="center", va="center", fontsize=8,
                            color="white" if matrix[i,j] > matrix.max()*.6 else "#22313b")
        self.headers, self.rows = [first, second, "Rows"], [[x, y, counts[x,y]] for x in aa for y in bb]
        self.notes.append(f"Cross-tab displays the largest {self.groups} categories per axis; {len(a)-int(matrix.sum())} rows outside shown categories.")

    def pair_plot(self, fig, fields):
        if len(fields) < 2:
            raise ValueError("Select 2–5 numeric fields for a pair plot.")
        axes = fig.subplots(len(fields), len(fields), squeeze=False)
        for i, y in enumerate(fields):
            for j, x in enumerate(fields):
                ax = axes[i, j]; self.axis(ax)
                if i == j:
                    vals = self.finite(x); ax.hist(vals, bins=min(25, self.bins), color=COLORS[0])
                else:
                    xx, yy = self.values(x), self.values(y)
                    mask = np.isfinite(xx) & np.isfinite(yy)
                    xx, yy = self.points(xx[mask], yy[mask])
                    ax.scatter(xx, yy, s=4, alpha=.35, color=COLORS[0])
                    c, n = correlation(self.values(x), self.values(y), self.method)
                    text = f"r={c:.2f}" if np.isfinite(c) else "r=undefined"
                    ax.set_title(f"{text}; n={n}", fontsize=7)
                if i == len(fields)-1: ax.set_xlabel(self.data.short(x, 24), fontsize=7)
                if j == 0: ax.set_ylabel(self.data.short(y, 24), fontsize=7)
                ax.tick_params(labelsize=6)
        matrix, counts = self.data.matrix(fields, self.indices, self.method)
        self.headers = ["Field X", "Field Y", self.method + " r", "Paired N"]
        self.rows = [[x, y, matrix[i,j], counts[i,j]] for i,x in enumerate(fields) for j,y in enumerate(fields)]

    def organs(self, fields=None):
        chosen = [f for f in (fields or self.data.fields) if family(f) == "organ" and
                  f in self.data.numeric and np.isfinite(self.values(f)).any()]
        if not chosen:
            chosen = [f for f in self.data.fields if family(f) == "organ" and np.isfinite(self.values(f)).any()]
        if not chosen:
            raise ValueError("No organ absorbed-dose fields available in this dataset / selection.")
        return chosen[:30]

    def organ_summary(self, fig, fields):
        fields = self.organs(fields)
        arrays = [self.finite(f) for f in fields]
        order = np.argsort([np.median(a) for a in arrays])[::-1]
        fields, arrays = [fields[i] for i in order], [arrays[i] for i in order]
        ax, bx = fig.subplots(2, 1); self.axis(ax); self.axis(bx)
        names = [self.data.short(f, 28).replace("Organ dose: ", "") for f in fields]
        self.boxes(ax, arrays, names)
        ax.set_ylabel("Organ dose (source units; verify)")
        med = np.asarray([np.median(a) for a in arrays])
        q1, q3 = np.asarray([np.percentile(a,25) for a in arrays]), np.asarray([np.percentile(a,75) for a in arrays])
        bx.errorbar(range(len(fields)), med, yerr=[med-q1,q3-med], fmt="o", capsize=3, color=COLORS[1])
        bx.set_xticks(range(len(fields)), [f"{name} (n={len(a)})" for name,a in zip(names,arrays)], rotation=45, ha="right", fontsize=7)
        bx.set_ylabel("Median and IQR")
        self.headers, self.rows = SUMMARY_HEADERS, [[f] + summary(a) for f,a in zip(fields,arrays)]
        self.notes.append("Equivalent/effective-dose fields excluded. Organ quantities/units must match; no tissue weighting applied. Each organ uses its own available N.")

    def profiles(self, ax, field):
        if field not in self.data.vectors:
            raise ValueError("Choose a vector field. Scalar summaries cannot reconstruct an NPS/MTF spectrum or WED profile.")
        vectors = self.data.vectors[field]
        pairs = [(i, vectors[i]) for i in self.indices if i in vectors]
        if not pairs:
            raise ValueError("No valid numeric vector profiles in this selection.")
        # Do not silently align unlike lengths, interpolate, or invent physical coordinates.
        lengths = Counter(len(a) for _, a in pairs)
        chosen_len = lengths.most_common(1)[0][0]
        chosen = [(i,a) for i,a in pairs if len(a) == chosen_len]
        for _, vector in chosen[:50]:
            ax.plot(np.arange(1, chosen_len+1), vector, color=COLORS[0], alpha=.16, linewidth=.6)
        matrix = np.asarray([a for _,a in chosen])
        q1, med, q3 = np.percentile(matrix,[25,50,75],axis=0)
        axis = np.arange(1, chosen_len+1)
        ax.fill_between(axis,q1,q3,color=COLORS[1],alpha=.3,label="IQR")
        ax.plot(axis,med,color=COLORS[1],linewidth=2,label="Median")
        ax.legend(fontsize=8)
        ax.set(xlabel="Element index (no spatial/frequency axis assumed)",ylabel=self.data.title(field),
               title=f"Modal vector length={chosen_len}; {len(chosen)} profiles")
        self.headers, self.rows = ["Element index", "N profiles", "Q1", "Median", "Q3"], [[i,len(chosen),a,b,c] for i,a,b,c in zip(axis,q1,med,q3)]
        self.notes.append(f"Profiles: {len(chosen)} of {len(pairs)} valid vectors at modal length {chosen_len}; other lengths excluded. Up to 50 individual curves; summary uses all matching profiles. Element alignment must be verified.")

    def agreement(self, ax, xfield, yfield, same_units):
        if not same_units:
            raise ValueError("Bland–Altman requires paired measurements of the same quantity and units. Tick the verification box after checking the source definitions.")
        if xfield == yfield:
            raise ValueError("Choose two different measurement fields.")
        x,y = self.values(xfield),self.values(yfield)
        mask=np.isfinite(x)&np.isfinite(y);x,y=x[mask],y[mask]
        if len(x)<3:
            raise ValueError("At least 3 complete pairs are needed for descriptive limits of agreement.")
        mean, diff=(x+y)/2,y-x
        bias, sd=float(np.mean(diff)),float(np.std(diff,ddof=1))
        lo,hi=bias-1.96*sd,bias+1.96*sd
        xx,yy=self.points(mean,diff);ax.scatter(xx,yy,s=14,alpha=.5,color=COLORS[0])
        for val,name,color in [(bias,"Mean difference",COLORS[1]),(lo,"Lower 95% LoA",COLORS[2]),(hi,"Upper 95% LoA",COLORS[2])]:
            ax.axhline(val,color=color,linestyle="--",label=f"{name}: {val:.5g}")
        ax.legend(fontsize=8)
        ax.set(xlabel="Mean of X and Y (source units)",ylabel="Y − X (source units)",title=f"Paired n={len(x)} | {xfield}\nvs {yfield}")
        self.headers,self.rows=["Selected pair",xfield,yfield,"Pair mean","Y - X"],[[i+1,a,b,m,di] for i,(a,b,m,di) in enumerate(zip(x,y,mean,diff))]
        self.notes.append(f"Difference Y − X; n={len(x)}, bias={bias:.6g}, sample SD={sd:.6g}, descriptive LoA=[{lo:.6g}, {hi:.6g}]. Assumes approximately normal differences; repeated rows are not independent subjects; no clinical acceptance criterion or CI computed.")
