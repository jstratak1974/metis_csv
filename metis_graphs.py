"""Tkinter graph workspace. Imported lazily; viewer/De-ID work without plotting deps."""
from __future__ import annotations

import csv
import math
from pathlib import Path
import textwrap
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

from metis_analytics import (AnalyticsData, ChartBuilder, PLOTS, SUMMARY_HEADERS,
                             export_value, family)


class GraphPanel(ttk.Frame):
    def __init__(self, master, app, policy, clean_numeric, clean_text, clean_age,
                 labeler, xlsx_writer):
        super().__init__(master)
        self.app = app
        self._helpers = (policy, clean_numeric, clean_text, clean_age, labeler)
        self.xlsx_writer = xlsx_writer
        self.model = None
        self.dataset_key = None
        self.result = None
        self.canvas = self.toolbar = None
        self.dirty = True
        self._syncing = False
        self._cache = {}
        self._display_to_field = {}
        self._field_to_display = {}
        self.plot_kind = tk.StringVar(value=PLOTS[0])
        self.x = tk.StringVar(); self.y = tk.StringVar()
        self.group = tk.StringVar(value="(none)")
        self.category_y = tk.StringVar(value="(none)")
        self.use_search = tk.BooleanVar(value=True)
        self.filter_field = tk.StringVar(value="(none)")
        self.filter_value = tk.StringVar(value="(all)")
        self.range_field = tk.StringVar(value="(none)")
        self.range_min = tk.StringVar(); self.range_max = tk.StringVar()
        self.reducer = tk.StringVar(value="Exclude vector cells")
        self.method = tk.StringVar(value="Pearson")
        self.bins = tk.StringVar(value="30")
        self.top_groups = tk.StringVar(value="12")
        self.max_points = tk.StringVar(value="15000")
        self.reference = tk.StringVar()
        self.log_x = tk.BooleanVar(value=False); self.log_y = tk.BooleanVar(value=False)
        self.same_units = tk.BooleanVar(value=False)
        self.info = tk.StringVar(value="Load a CSV, select a chart, then click Draw graph.")
        self.notes = tk.StringVar(value="Graphs use only allowlisted scientific fields and sanitized acquisition categories. IDs, paths, exact dates and free text are excluded.")
        self._make_ui()
        for var in (self.plot_kind, self.x, self.y, self.group, self.category_y,
                    self.use_search, self.filter_value, self.range_field,
                    self.range_min, self.range_max, self.bins, self.top_groups,
                    self.max_points, self.reference, self.method, self.log_x,
                    self.log_y, self.same_units):
            var.trace_add("write", self.invalidate)
        self.reducer.trace_add("write", self._reducer_changed)
        self.filter_field.trace_add("write", self._filter_changed)
        self.plot_kind.trace_add("write", self._kind_changed)

    def _make_ui(self):
        bar = ttk.Frame(self, padding=(7, 6)); bar.pack(fill="x")
        ttk.Button(bar, text="Draw graph", command=self.draw).pack(side="left", padx=3)
        ttk.Button(bar, text="Save chart", command=self.save_chart).pack(side="left", padx=3)
        ttk.Button(bar, text="Export plot data", command=self.save_plot_data).pack(side="left", padx=3)
        ttk.Button(bar, text="Export statistics", command=self.save_statistics).pack(side="left", padx=3)
        ttk.Button(bar, text="Dashboard PDF report", command=self.save_report).pack(side="left", padx=3)
        ttk.Button(bar, text="Help", command=self.help).pack(side="right", padx=3)
        split = ttk.PanedWindow(self, orient="horizontal"); split.pack(fill="both", expand=True)
        left = ttk.Frame(split, width=285); split.add(left, weight=0)
        # Scroll all controls, including filters, on short laptop displays.
        scroller = tk.Canvas(left, width=275, highlightthickness=0, background="#f2f5f7")
        scroll = ttk.Scrollbar(left, orient="vertical", command=scroller.yview)
        scroller.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y"); scroller.pack(side="left", fill="both", expand=True)
        controls = ttk.Frame(scroller, padding=8)
        control_window = scroller.create_window((0, 0), window=controls, anchor="nw")
        controls.bind("<Configure>", lambda e: scroller.configure(scrollregion=scroller.bbox("all")))
        scroller.bind("<Configure>", lambda e: scroller.itemconfigure(control_window, width=e.width))
        # Bind only the control surface; never capture the Matplotlib canvas globally.
        def wheel(event):
            if getattr(event, "num", None) in (4, 5):
                step = -1 if event.num == 4 else 1
            else:
                step = -1 if event.delta > 0 else 1
            scroller.yview_scroll(step * 3, "units")
            return "break"
        scroller.bind("<MouseWheel>", wheel)
        scroller.bind("<Button-4>", wheel); scroller.bind("<Button-5>", wheel)
        ttk.Label(controls, text="CHART", font=("DejaVu Sans", 10, "bold")).pack(anchor="w")
        self._combo(controls, "Chart type", self.plot_kind, PLOTS)
        self.x_combo = self._combo(controls, "X / value / vector field", self.x)
        self.y_combo = self._combo(controls, "Y field (paired plots)", self.y)
        self.group_combo = self._combo(controls, "Group / category X (optional)", self.group)
        self.category_y_combo = self._combo(controls, "Category Y (cross-tab)", self.category_y)
        ttk.Label(controls, text="Fields for multi-variable plots (Ctrl / Shift)").pack(anchor="w", pady=(8, 2))
        fields_frame = ttk.Frame(controls); fields_frame.pack(fill="x")
        self.field_list = tk.Listbox(fields_frame, selectmode="extended", exportselection=False,
                                     height=7, width=28, font=("DejaVu Sans", 9))
        self.field_list.pack(side="left", fill="x", expand=True)
        sb = ttk.Scrollbar(fields_frame, orient="vertical", command=self.field_list.yview)
        sb.pack(side="right", fill="y"); self.field_list.configure(yscrollcommand=sb.set)
        self.field_list.bind("<<ListboxSelect>>", self.invalidate)
        buttons = ttk.Frame(controls); buttons.pack(fill="x", pady=3)
        ttk.Button(buttons, text="Select all", command=self.select_all).pack(side="left")
        ttk.Button(buttons, text="Clear", command=self.clear_fields).pack(side="left", padx=3)
        ttk.Label(controls, text="FILTERS", font=("DejaVu Sans", 10, "bold")).pack(anchor="w", pady=(10, 2))
        ttk.Checkbutton(controls, text="Use Data table search results", variable=self.use_search).pack(anchor="w")
        self.filter_combo = self._combo(controls, "Category filter", self.filter_field)
        self.value_combo = self._combo(controls, "Keep category value", self.filter_value)
        self.range_combo = self._combo(controls, "Numeric range filter", self.range_field)
        limits = ttk.Frame(controls); limits.pack(fill="x", pady=3)
        ttk.Entry(limits, textvariable=self.range_min, width=11).pack(side="left")
        ttk.Label(limits, text=" to ").pack(side="left")
        ttk.Entry(limits, textvariable=self.range_max, width=11).pack(side="left")
        ttk.Button(controls, text="Reset graph filters", command=self.reset_filters).pack(anchor="w", pady=4)
        ttk.Label(controls, text="OPTIONS", font=("DejaVu Sans", 10, "bold")).pack(anchor="w", pady=(10, 2))
        self._combo(controls, "Numeric-vector handling", self.reducer,
                    ["Exclude vector cells", "Mean per row", "Median per row"])
        self._combo(controls, "Correlation method", self.method, ["Pearson", "Spearman"])
        for title, variable in [("Bins / hexbin grid", self.bins), ("Maximum categories", self.top_groups),
                                ("Scatter point limit", self.max_points), ("User reference line (optional)", self.reference)]:
            row = ttk.Frame(controls); row.pack(fill="x", pady=3)
            ttk.Label(row, text=title).pack(side="left")
            ttk.Entry(row, textvariable=variable, width=9).pack(side="right")
        ttk.Checkbutton(controls, text="Log X (histograms / paired plots)", variable=self.log_x).pack(anchor="w")
        ttk.Checkbutton(controls, text="Log Y (paired plots)", variable=self.log_y).pack(anchor="w")
        ttk.Checkbutton(controls, text="Bland–Altman: same quantity / units\nverified for X and Y", variable=self.same_units).pack(anchor="w", pady=5)
        ttk.Label(controls, text="Click Draw graph after changing settings.\nNo data is joined across CSV files.",
                  foreground="#5f7380", justify="left").pack(anchor="w", pady=8)
        right = ttk.Frame(split); split.add(right, weight=1)
        self.view_tabs = ttk.Notebook(right); self.view_tabs.pack(fill="both", expand=True)
        self.plot_frame = ttk.Frame(self.view_tabs)
        self.stats_frame = ttk.Frame(self.view_tabs)
        self.view_tabs.add(self.plot_frame, text="Chart")
        self.view_tabs.add(self.stats_frame, text="Statistics for selected rows")
        self.stats_tree = ttk.Treeview(self.stats_frame, columns=SUMMARY_HEADERS, show="headings")
        for field in SUMMARY_HEADERS:
            self.stats_tree.heading(field, text=field)
            self.stats_tree.column(field, width=120 if field != "Field" else 300, stretch=False)
        sy = ttk.Scrollbar(self.stats_frame, orient="vertical", command=self.stats_tree.yview)
        sx = ttk.Scrollbar(self.stats_frame, orient="horizontal", command=self.stats_tree.xview)
        self.stats_tree.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        self.stats_tree.grid(row=0, column=0, sticky="nsew"); sy.grid(row=0,column=1,sticky="ns")
        sx.grid(row=1,column=0,sticky="ew")
        self.stats_frame.rowconfigure(0,weight=1); self.stats_frame.columnconfigure(0,weight=1)
        ttk.Label(right, textvariable=self.info, foreground="#1c576d", wraplength=800,
                  padding=(8, 4), justify="left").pack(fill="x")
        self.note_label = ttk.Label(right, textvariable=self.notes, wraplength=800,
                                    foreground="#526675", padding=(8, 4), justify="left")
        self.note_label.pack(fill="x")
        right.bind("<Configure>", lambda e: self.note_label.configure(wraplength=max(200,e.width-20)))
        self._empty_canvas()

    def _combo(self, parent, title, var, values=()):
        ttk.Label(parent, text=title).pack(anchor="w", pady=(6, 2))
        combo = ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=29)
        combo.pack(fill="x")
        return combo

    def _empty_canvas(self):
        fig = Figure(figsize=(9, 6), facecolor="white", layout="constrained")
        ax = fig.subplots(); ax.set_axis_off()
        ax.text(.5,.57,"METIS • Graphs & statistics",ha="center",va="center",fontsize=20,color="#1c576d")
        ax.text(.5,.43,"Select a dataset and click Draw graph.\n29 chart types • dose • size • image quality • organ dose",ha="center",va="center",fontsize=12,color="#657985")
        self._show_figure(fig)

    def _show_figure(self, figure):
        if self.toolbar:
            self.toolbar.destroy()
        if self.canvas:
            old = self.canvas.figure
            self.canvas.get_tk_widget().destroy()
            old.clear()
        self.canvas = FigureCanvasTkAgg(figure, master=self.plot_frame)
        self.toolbar = NavigationToolbar2Tk(self.canvas, self.plot_frame, pack_toolbar=False)
        # Use the controlled Save chart button so filters/staleness are checked.
        for button in self.toolbar.winfo_children():
            if isinstance(button, tk.Button) and button.cget("text") == "Save":
                button.destroy()
        self.toolbar.pack(side="bottom", fill="x")
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.canvas.draw_idle()

    def invalidate(self, *_):
        if self._syncing:
            return
        self.dirty = True
        self.info.set("Settings or row selection changed — click Draw graph to update; exports refresh automatically.")

    def _name(self, variable):
        return self._display_to_field.get(variable.get(), "")

    def selected_fields(self):
        return [self._list_fields[i] for i in self.field_list.curselection()]

    def sync_dataset(self, force=False):
        key = self.app.current
        if key is None:
            return
        cache_key = (key, self.reducer.get())
        if not force and self.dataset_key == cache_key:
            return
        previous = None
        if self.dataset_key and self.dataset_key[0] == key:
            previous = {
                "x": self._name(self.x), "y": self._name(self.y),
                "group": self._name(self.group), "category_y": self._name(self.category_y),
                "filter_field": self._name(self.filter_field), "filter_value": self.filter_value.get(),
                "range_field": self._name(self.range_field), "range_min": self.range_min.get(),
                "range_max": self.range_max.get(), "fields": self.selected_fields(),
                "same_units": self.same_units.get(),
            }
        self._syncing = True
        try:
            d = self.app.datasets[key]
            if cache_key not in self._cache:
                self._cache[cache_key] = AnalyticsData.from_dataset(d, *self._helpers, reducer=self.reducer.get())
                # Bound extra copies when exploring many CSVs / reducer modes.
                if len(self._cache) > 3:
                    del self._cache[next(iter(self._cache))]
            self.model = self._cache[cache_key]
            self.dataset_key = cache_key
            m = self.model
            self._field_to_display = {f: f"{m.short(f,36)} | {f}" for f in m.labels}
            self._display_to_field = {v:k for k,v in self._field_to_display.items()}
            usable = list(dict.fromkeys(m.fields + list(m.vectors)))
            options = [self._field_to_display[f] for f in usable]
            for combo in (self.x_combo, self.y_combo):
                combo["values"] = options
            cats = ["(none)"] + [self._field_to_display[f] for f in m.categorical]
            for combo in (self.group_combo, self.category_y_combo, self.filter_combo):
                combo["values"] = cats
            self.range_combo["values"] = ["(none)"] + [self._field_to_display[f] for f in m.fields]
            self._list_fields = list(m.numeric)
            self.field_list.delete(0, "end")
            for f in self._list_fields:
                n = int(np.isfinite(m.numeric[f]).sum())
                self.field_list.insert("end", f"{m.short(f,32)} | {f} (n={n})")
            x = m.best("wed") or m.best("ctdi") or next(iter(m.fields), "")
            y = m.best("ctdi") or m.best("noise") or next(iter(m.fields[1:]), x)
            if y == x:
                y = next((f for f in m.fields if f != x), y)
            self.x.set(self._field_to_display.get(x, "")); self.y.set(self._field_to_display.get(y,""))
            self.group.set("(none)"); self.category_y.set("(none)")
            self.filter_field.set("(none)"); self.filter_value.set("(all)")
            self.value_combo["values"] = ["(all)"]
            self.range_field.set("(none)"); self.range_min.set(""); self.range_max.set("")
            self.same_units.set(False)
            default = [m.best(t) for t in ("ctdi","dlp","wed","weight","noise","mtf10","dprime","kvp")]
            chosen = [f for f in dict.fromkeys(default) if f]
            for f in chosen or m.fields[:8]:
                self.field_list.selection_set(self._list_fields.index(f))
            if previous:
                for name in ("x", "y", "group", "category_y", "range_field", "filter_field"):
                    f = previous[name]
                    if f in self._field_to_display:
                        getattr(self,name).set(self._field_to_display[f])
                f = self._name(self.filter_field)
                values = sorted(set(m.categorical.get(f, [])) - {""})
                self.value_combo["values"] = ["(all)"] + values
                self.filter_value.set(previous["filter_value"] if previous["filter_value"] in values else "(all)")
                self.range_min.set(previous["range_min"]); self.range_max.set(previous["range_max"])
                self.same_units.set(previous["same_units"])
                self.field_list.selection_clear(0,"end")
                for f in previous["fields"]:
                    if f in self._list_fields:
                        self.field_list.selection_set(self._list_fields.index(f))
            self.result = None
            self._empty_canvas()
            self.stats_tree.delete(*self.stats_tree.get_children())
            self.notes.set(f"{m.kind}: {len(m.rows):,} rows; {len(m.fields)} usable numeric fields, {len(m.categorical)} categories, {len(m.vectors)} vector fields. Units follow source definitions. No source identifiers are plotted.")
            self.dirty = True
            self.info.set("Dataset ready. Choose a chart and click Draw graph.")
        finally:
            self._syncing = False

    def _reducer_changed(self, *_):
        if not self._syncing:
            self.sync_dataset(force=True)

    def _filter_changed(self, *_):
        if self._syncing or self.model is None:
            return
        field = self._name(self.filter_field)
        values = sorted(set(self.model.categorical.get(field, [])) - {""})
        self.value_combo["values"] = ["(all)"] + values
        self.filter_value.set("(all)")
        self.invalidate()

    def _kind_changed(self, *_):
        if self._syncing or self.model is None:
            return
        kind = self.plot_kind.get()
        # Scope logarithms/reference lines to supported charts; do not silently
        # carry those settings into an unrelated dashboard or comparison.
        if kind not in {"Histogram", "ECDF", "Scatter + regression", "Hexbin density", "2D histogram"}:
            self.log_x.set(False); self.log_y.set(False); self.reference.set("")
        if kind in {"Organ-dose summary", "Organ-dose heatmap"}:
            self.field_list.selection_clear(0, "end")
            for i, f in enumerate(self._list_fields):
                if family(f) == "organ": self.field_list.selection_set(i)
        if kind == "Vector profiles" and self.model.vectors:
            self.x.set(self._field_to_display[next(iter(self.model.vectors))])
        if kind in {"Group counts", "Grouped box plot", "Grouped violin plot", "Group mean +/- SD", "Group median / IQR", "Category cross-tab"}:
            if not self._name(self.group) and self.model.categorical:
                f = self.model.cat("body") or self.model.cat("model") or next(iter(self.model.categorical))
                self.group.set(self._field_to_display[f])
        if kind == "Category cross-tab":
            second = next((f for f in self.model.categorical if f != self._name(self.group)), "")
            self.category_y.set(self._field_to_display.get(second,"(none)"))
        self.invalidate()

    def select_all(self):
        self.field_list.selection_set(0, "end"); self.invalidate()

    def clear_fields(self):
        self.field_list.selection_clear(0, "end"); self.invalidate()

    def reset_filters(self):
        self.filter_field.set("(none)"); self.filter_value.set("(all)")
        self.range_field.set("(none)"); self.range_min.set(""); self.range_max.set("")
        self.use_search.set(True); self.invalidate()

    def cohort(self):
        self.sync_dataset()
        if self.model is None:
            raise ValueError("Load a METIS CSV first.")
        base = self.app.filtered if self.use_search.get() else None
        return self.model.filter_indices(base, self._name(self.filter_field),
                   "" if self.filter_value.get() == "(all)" else self.filter_value.get(),
                   self._name(self.range_field), self.range_min.get(), self.range_max.get())

    def _builder(self, indices, default_options=False):
        if default_options:
            return ChartBuilder(self.model, indices)
        try:
            bins, groups, points = int(self.bins.get()), int(self.top_groups.get()), int(self.max_points.get())
        except ValueError:
            raise ValueError("Bins, category limit and scatter limit must be integers.") from None
        if not (5 <= bins <= 200 and 2 <= groups <= 30 and 50 <= points <= 200000):
            raise ValueError("Use 5–200 bins, 2–30 categories and 50–200,000 scatter points.")
        ref = None
        if self.reference.get().strip():
            try: ref = float(self.reference.get())
            except ValueError: raise ValueError("Reference must be a finite number.") from None
            if not math.isfinite(ref): raise ValueError("Reference must be a finite number.")
        return ChartBuilder(self.model, indices, bins=bins, groups=groups, max_points=points,
                            log_x=self.log_x.get(), log_y=self.log_y.get(),
                            method=self.method.get(), reference=ref)

    def draw(self):
        try:
            indices = self.cohort()
            builder = self._builder(indices)
            result = builder.build(self.plot_kind.get(), x=self._name(self.x), y=self._name(self.y),
                       group=self._name(self.group), category_y=self._name(self.category_y),
                       fields=self.selected_fields(), same_units=self.same_units.get())
            self._show_figure(result.figure)
            self.result = result
            self.dirty = False
            self.stats_tree.delete(*self.stats_tree.get_children())
            for row in self.model.statistics(indices):
                values = [f"{v:.6g}" if isinstance(v,float) else str(v) for v in row]
                self.stats_tree.insert("", "end", values=values)
            self.info.set(f"{len(indices):,} / {len(self.model.rows):,} rows | {self.model.kind} | {self.reducer.get()} | Native CSV row unit; not patient counts")
            self.notes.set("\n".join(result.notes))
            return True
        except Exception as e:
            self.dirty = True
            self.info.set("Chart not updated — check settings. The previous chart is retained.")
            messagebox.showwarning("Cannot draw this chart", str(e), parent=self)
            return False

    def _ready(self):
        return self.draw() if self.dirty or self.result is None else True

    def save_chart(self):
        if not self._ready(): return
        filename = filedialog.asksaveasfilename(parent=self, title="Save graph (allowlisted fields only)",
                    initialfile="METIS_graph.png", defaultextension=".png",
                    filetypes=[("PNG image","*.png"),("PDF figure","*.pdf"),("SVG figure","*.svg")])
        if not filename: return
        try:
            self.result.figure.savefig(filename, dpi=220, bbox_inches="tight")
            self.app.status.set("Chart saved: " + filename)
        except Exception as e: messagebox.showerror("Graph export failed",str(e),parent=self)

    def _write_csv(self, filename, headers, rows):
        with open(filename,"w",newline="",encoding="utf-8-sig") as f:
            writer=csv.writer(f); writer.writerow(headers)
            for row in rows:
                # Spreadsheet formula injection is avoided for text labels.
                writer.writerow([("'"+v if v.lstrip().startswith(("=","+","-","@")) else v)
                                 if isinstance(v,str) else export_value(v) for v in row])

    def _metadata(self, indices):
        return [["Application", "METIS De-ID Graphs 2.0"], ["Dataset type",self.model.kind],
                ["Selected rows", len(indices)], ["Total dataset rows", len(self.model.rows)],
                ["Vector handling",self.reducer.get()],
                ["Table search applied",str(self.use_search.get())],
                ["Category filter field",self._name(self.filter_field)],
                ["Category filter value",self.filter_value.get()],
                ["Range field",self._name(self.range_field)],
                ["Range lower",self.range_min.get()], ["Range upper",self.range_max.get()],
                ["Units","Source units; no conversion or automatic physiological interpretation"],
                ["Scope","Native rows in one CSV; no cross-file joins or automatic patient deduplication"],
                ["Privacy","Only allowlisted scientific fields; no raw identifiers, dates, paths or query text"],
                ["Statistics","Descriptive; finite scalars per field / complete pairs per relationship; sample SD (ddof=1)"]]

    def save_plot_data(self):
        if not self._ready(): return
        filename = filedialog.asksaveasfilename(parent=self, initialfile="METIS_plot_data.xlsx",
                    defaultextension=".xlsx",filetypes=[("Excel workbook","*.xlsx"),("CSV table","*.csv")])
        if not filename: return
        try:
            if Path(filename).suffix.lower() == ".csv":
                self._write_csv(filename,self.result.headers,self.result.rows)
            else:
                meta = self._metadata(self.cohort()) + [["Plot",self.plot_kind.get()]] + [["Note",n] for n in self.result.notes]
                self.xlsx_writer(filename,[("README",["Item","Value"],meta),
                                          ("Plot data",self.result.headers,self.result.rows)])
            self.app.status.set("Plot data saved: " + filename)
        except Exception as e: messagebox.showerror("Plot data export failed",str(e),parent=self)

    def save_statistics(self):
        try:
            indices=self.cohort()
            if not len(indices): raise ValueError("No rows match the active filters.")
            rows=self.model.statistics(indices)
        except Exception as e:
            messagebox.showwarning("Cannot calculate statistics",str(e),parent=self); return
        filename=filedialog.asksaveasfilename(parent=self,initialfile="METIS_statistics.xlsx",
                    defaultextension=".xlsx",filetypes=[("Excel workbook","*.xlsx"),("CSV table","*.csv")])
        if not filename:return
        try:
            if Path(filename).suffix.lower()==".csv":
                self._write_csv(filename,SUMMARY_HEADERS,rows)
            else:
                self.xlsx_writer(filename,[("README",["Item","Value"],self._metadata(indices)),
                                           ("Statistics",SUMMARY_HEADERS,rows)])
            self.app.status.set("Statistics saved: "+filename)
        except Exception as e:messagebox.showerror("Statistics export failed",str(e),parent=self)

    def save_report(self):
        try:
            indices=self.cohort()
            if not len(indices):raise ValueError("No rows match the active filters.")
        except Exception as e:
            messagebox.showwarning("Cannot generate report",str(e),parent=self);return
        filename=filedialog.asksaveasfilename(parent=self,initialfile="METIS_dashboard_report.pdf",
                    defaultextension=".pdf",filetypes=[("PDF report","*.pdf")])
        if not filename:return
        self.app.config(cursor="watch");self.app.update_idletasks()
        try:
            completed, skipped = [], []
            with PdfPages(filename,metadata={"Title":"METIS descriptive analytics", "Author":"METIS CT Data Explorer"}) as pdf:
                cover=Figure(figsize=(8.27,11.69),layout="constrained")
                ax=cover.subplots();ax.set_axis_off()
                lines=["METIS • DESCRIPTIVE ANALYTICS", ""]
                for key,value in self._metadata(indices):
                    lines.extend(textwrap.wrap(f"{key}: {value}",width=88));lines.append("")
                lines.extend(textwrap.wrap("This report does not include raw IDs, paths, exact dates or free-text protocol labels. Aggregate and row-level values may still be sensitive; use the existing institutional review process.",width=88))
                ax.text(0,1,"\n".join(lines),va="top",fontsize=10,color="#244859",transform=ax.transAxes)
                pdf.savefig(cover);cover.clear()
                presets=PLOTS[:6]+["Correlation heatmap","Missingness by field","Organ-dose heatmap","Outlier overview"]
                selected=self.selected_fields()
                for kind in presets:
                    try:
                        builder=self._builder(indices,default_options=True)
                        # Reports use default linear axes and no user reference.
                        result=builder.build(kind,fields=selected)
                        pdf.savefig(result.figure);result.figure.clear();completed.append(kind)
                    except ValueError as e:
                        skipped.append(kind+": "+str(e))
                end=Figure(figsize=(8.27,11.69),layout="constrained")
                ax=end.subplots();ax.set_axis_off()
                text="Report sections\n\n"+"\n".join(completed)
                if skipped:text+="\n\nUnavailable sections\n\n"+"\n".join(skipped)
                text+="\n\nReport plots use default linear axes and the current row filters.\nExport statistics separately for field-specific sample sizes and quantiles.\nNo inferential tests, patient-level weighting, dose modeling or unit conversion is performed."
                ax.text(0,1,text,va="top",fontsize=10,wrap=True,transform=ax.transAxes)
                pdf.savefig(end);end.clear()
            self.app.status.set(f"Report saved ({len(completed)} graph sections): {filename}")
        except Exception as e:messagebox.showerror("Report export failed",str(e),parent=self)
        finally:self.app.config(cursor="")

    def help(self):
        win=tk.Toplevel(self);win.title("METIS graphs — interpretation");win.geometry("820x680")
        text=tk.Text(win,wrap="word",font=("DejaVu Sans",10),padx=15,pady=15)
        scroll=ttk.Scrollbar(win,orient="vertical",command=text.yview)
        text.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");text.pack(fill="both",expand=True)
        text.insert("1.0",HELP);text.configure(state="disabled")


HELP = """METIS graphs & statistics

1. Select one CSV in Loaded datasets. Every chart uses that file only, with the native row unit (series, irradiation event, or exporter record). Counts are rows, not unique patients. Use the merged CT_IQ_Dose_Size file for relationships across dose, size and image quality. CSV types / timestamps are never pooled or joined automatically.

2. Select a chart. Dashboards automatically recognize known CTDIvol, DLP, WED, size, noise, MTF, d′, acquisition, age/sex and organ-dose fields. An unavailable panel says which fields are missing; it does not invent data. For other plots select X, Y, grouping or multiple fields. Multi-variable plots use up to 30 fields (pair plots: first 5). Ctrl / Shift selects fields. Clear fields lets the plot use its default field set.

3. Use filters. By default all rows matched by Data table search are included (not only the current page). Add a category filter or a numeric lower / upper limit. Range limits use the source units. Click Draw graph after changing settings. Exports refresh stale charts automatically.

4. Read values in their source units. The app does not infer a physical unit from numerical magnitude, convert WED mm/cm, infer age from DOB, normalize dose, calculate SSDE, reconstruct spectra, or assess clinical image quality. Verify definitions with the METIS exporter. No physiological range is applied; zeros are retained. User reference lines are descriptive, not built-in DRLs or acceptance limits.

5. Numeric vectors are excluded from scalar statistics by default. Choose Mean per row or Median per row explicitly to summarize them. The title marks affected fields. Vector profiles plot existing numeric vectors against element index; only the modal vector length is summarized. Verify element alignment; no spatial/frequency axis is invented. Scalar NPSfav / MTFf10 values cannot reconstruct NPS / MTF curves. Ages 90+ are censored labels and are excluded from numeric statistics; valid age-in-years values follow the existing De-ID rules.

6. Statistics use finite scalars, independently per field. SD is the sample SD (n-1). Percentiles use NumPy's default linear interpolation. CV is reported only for positive means and is meaningful for ratio-scale quantities. Tukey outliers are outside Q1-1.5 IQR or Q3+1.5 IQR; they are flags, not automatic exclusions. Group mean error bars are SD, not confidence intervals. Median bars are Q1–Q3. Singleton / constant groups are shown without estimating a violin density.

7. Pearson / Spearman correlations use complete pairs for each variable pair; N can differ across the matrix. Fewer than 3 pairs or zero variance gives an undefined correlation. Spearman uses average ranks for ties. Scatter OLS uses all complete pairs, in original units even on log axes. A deterministic point sample can make large scatters responsive; the statistics are not sampled. Repeated series / events within patients are not independent; no p-values or causal conclusions are supplied.

8. Bland–Altman requires paired values of the same quantity and units. Confirm that checkbox only after checking definitions and matching scope, e.g. the same series / event for DICOM and RDSR CTDIvol. Difference is Y-X. Limits are mean difference ±1.96 sample SD, assume approximately normal differences, and are descriptive. No confidence intervals, clinical acceptance threshold or repeated-measures correction is calculated.

9. Organ comparisons exclude effective/equivalent-dose fields, whose quantities may differ from organ absorbed dose. Confirm common source units. Organ-specific N is shown; missing entries are not zeros. Missingness charts assess valid scalar availability under the selected vector rule; all-missing fields can be selected in the multi-field list. Heatmap row displays can be subsampled and state that limit.

10. Privacy: graphs use the existing De-ID allowlist and sanitizers. Patient IDs, UIDs, names, dates, accession numbers, paths, protocol / description free text, error messages and the raw table-search text are not plotted or exported by this workspace. Grouping by sex, body region, scanner model, kernel and other allowlisted categories is available when present. Derived figures / scientific data may still be sensitive; the existing De-ID protections do not certify anonymity.

Save chart: PNG, PDF or SVG. Export plot data: the plotted numerical table as XLSX or CSV. Export statistics: summary of every allowed numeric field for the active row selection. XLSX includes metadata / interpretation notes. CSV contains just the table. Dashboard PDF report: several automatic dashboards plus quality and correlation sections, using current row filters and default linear axes. Sections without required fields are recorded as unavailable. Analysis stays entirely local.
"""
