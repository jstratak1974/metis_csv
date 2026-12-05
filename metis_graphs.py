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
                             STATISTICS_HEADERS, QUALITY_HEADERS,
                             XY_STYLES, XY_LAYOUTS,
                             export_value, family)


class GraphNavigationToolbar(NavigationToolbar2Tk):
    # Omit Save before creating widgets; do not destroy buttons that the
    # Matplotlib toolbar may still reference internally.
    toolitems = tuple(item for item in NavigationToolbar2Tk.toolitems
                      if item[0] != "Save")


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
        self.graph_category = tk.StringVar(value="Dashboards")
        self.xy_x = tk.StringVar()
        self.xy_style = tk.StringVar(value=XY_STYLES[0])
        self.xy_layout = tk.StringVar(value=XY_LAYOUTS[0])
        self.xy_per_page = tk.StringVar(value="6")
        self.xy_search = tk.StringVar()
        self.xy_status = tk.StringVar(value="Choose X, then select one or more Y fields.")
        self.xy_page_status = tk.StringVar(value="")
        self.xy_page = 0
        self._xy_selected = set()
        self._xy_visible_fields = []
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
        self.exclude_outliers = tk.BooleanVar(value=False)
        self.exclude_missing = tk.BooleanVar(value=False)
        self.iqr_factor = tk.StringVar(value="1.5")
        self.info = tk.StringVar(value="Load a CSV, select a chart, then click Draw graph.")
        self.notes = tk.StringVar(value="Graphs use only allowlisted scientific fields and sanitized acquisition categories. IDs, paths, exact dates and free text are excluded.")
        self._make_ui()
        for var in (self.plot_kind, self.x, self.y, self.group, self.category_y,
                    self.use_search, self.filter_value, self.range_field,
                    self.range_min, self.range_max, self.bins, self.top_groups,
                    self.max_points, self.reference, self.method, self.log_x,
                    self.log_y, self.same_units, self.exclude_outliers,
                    self.exclude_missing, self.iqr_factor, self.graph_category):
            var.trace_add("write", self.invalidate)
        self.reducer.trace_add("write", self._reducer_changed)
        self.filter_field.trace_add("write", self._filter_changed)
        self.plot_kind.trace_add("write", self._kind_changed)
        self.xy_x.trace_add("write",self._xy_x_changed)
        self.xy_search.trace_add("write",self._xy_search_changed)
        for variable in (self.xy_style,self.xy_layout,self.xy_per_page):
            variable.trace_add("write",self._xy_options_changed)

    def _make_ui(self):
        bar = ttk.Frame(self, padding=(7, 6)); bar.pack(fill="x")
        ttk.Button(bar, text="Draw graph", command=self.draw).pack(side="left", padx=3)
        ttk.Button(bar, text="Save chart", command=self.save_chart).pack(side="left", padx=3)
        ttk.Button(bar, text="Export plot data", command=self.save_plot_data).pack(side="left", padx=3)
        ttk.Button(bar, text="Export statistics", command=self.save_statistics).pack(side="left", padx=3)
        self.pdf_button=ttk.Button(bar, text="Dashboard PDF report", command=self.save_report)
        self.pdf_button.pack(side="left", padx=3)
        ttk.Button(bar, text="Help", command=self.help).pack(side="right", padx=3)
        quality = ttk.Frame(self,padding=(10,2,10,5)); quality.pack(fill="x")
        ttk.Checkbutton(quality,text="Exclude outliers",variable=self.exclude_outliers,
                        command=self._quality_changed).pack(side="left",padx=(0,8))
        ttk.Label(quality,text="IQR ×").pack(side="left")
        factor = ttk.Combobox(quality,textvariable=self.iqr_factor,values=["1.5","2.0","3.0"],
                              state="readonly",width=5)
        factor.pack(side="left",padx=(3,14)); factor.bind("<<ComboboxSelected>>",self._quality_changed)
        ttk.Checkbutton(quality,text="Exclude missing categories / empty rows",variable=self.exclude_missing,
                        command=self._quality_changed).pack(side="left")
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
        ttk.Label(controls, text="GRAPH CATEGORY", font=("DejaVu Sans", 10, "bold")).pack(anchor="w")
        category=self._combo(controls,"Workspace",self.graph_category,
                            ["Dashboards","X–Y graphs","Other statistics"])
        category.bind("<<ComboboxSelected>>",self._category_changed)
        self.mode_holder=ttk.Frame(controls);self.mode_holder.pack(fill="x")
        self.standard_controls=ttk.Frame(self.mode_holder);self.standard_controls.pack(fill="x")
        standard=self.standard_controls
        self.chart_combo=self._combo(standard, "Chart type", self.plot_kind, PLOTS[:6])
        self.x_combo = self._combo(standard, "X / value / vector field", self.x)
        self.y_combo = self._combo(standard, "Y field (paired plots)", self.y)
        self.category_y_combo = self._combo(standard, "Category Y (cross-tab)", self.category_y)
        ttk.Label(standard, text="Fields for multi-variable plots (Ctrl / Shift)").pack(anchor="w", pady=(8, 2))
        fields_frame = ttk.Frame(standard); fields_frame.pack(fill="x")
        self.field_list = tk.Listbox(fields_frame, selectmode="extended", exportselection=False,
                                     height=7, width=28, font=("DejaVu Sans", 9))
        self.field_list.pack(side="left", fill="x", expand=True)
        sb = ttk.Scrollbar(fields_frame, orient="vertical", command=self.field_list.yview)
        sb.pack(side="right", fill="y"); self.field_list.configure(yscrollcommand=sb.set)
        self.field_list.bind("<<ListboxSelect>>", self.invalidate)
        buttons = ttk.Frame(standard); buttons.pack(fill="x", pady=3)
        ttk.Button(buttons, text="Select all", command=self.select_all).pack(side="left")
        ttk.Button(buttons, text="Clear", command=self.clear_fields).pack(side="left", padx=3)
        self.xy_controls=ttk.Frame(self.mode_holder)
        xy=self.xy_controls
        self.xy_x_combo=self._combo(xy,"X field (all available numeric fields)",self.xy_x)
        ttk.Label(xy,text="Find Y fields").pack(anchor="w",pady=(6,2))
        ttk.Entry(xy,textvariable=self.xy_search).pack(fill="x")
        ttk.Label(xy,text="Y fields — Ctrl / Shift for multiple").pack(anchor="w",pady=(6,2))
        yf=ttk.Frame(xy);yf.pack(fill="x")
        self.xy_y_list=tk.Listbox(yf,selectmode="extended",exportselection=False,
                                  height=10,width=25,font=("DejaVu Sans",9))
        yscroll=ttk.Scrollbar(yf,orient="vertical",command=self.xy_y_list.yview)
        xscroll=ttk.Scrollbar(yf,orient="horizontal",command=self.xy_y_list.xview)
        self.xy_y_list.configure(yscrollcommand=yscroll.set,xscrollcommand=xscroll.set)
        self.xy_y_list.grid(row=0,column=0,sticky="nsew");yscroll.grid(row=0,column=1,sticky="ns")
        xscroll.grid(row=1,column=0,sticky="ew");yf.columnconfigure(0,weight=1)
        self.xy_y_list.bind("<<ListboxSelect>>",self._xy_selection_changed)
        ybuttons=ttk.Frame(xy);ybuttons.pack(fill="x",pady=3)
        ttk.Button(ybuttons,text="Select all shown",command=self.select_all_y).pack(side="left")
        ttk.Button(ybuttons,text="Clear all Y",command=self.clear_y).pack(side="left",padx=3)
        ttk.Label(xy,textvariable=self.xy_status,wraplength=255,foreground="#526675").pack(fill="x",pady=3)
        self._combo(xy,"X–Y style",self.xy_style,XY_STYLES)
        self._combo(xy,"Multiple Y layout",self.xy_layout,XY_LAYOUTS)
        self._combo(xy,"Y plots / curves per page",self.xy_per_page,["1","2","4","6","9","12"])
        pagebar=ttk.Frame(xy);pagebar.pack(fill="x",pady=5)
        ttk.Button(pagebar,text="◀",width=5,command=lambda:self.move_xy_page(-1)).pack(side="left")
        ttk.Button(pagebar,text="▶",width=5,command=lambda:self.move_xy_page(1)).pack(side="left",padx=3)
        ttk.Label(pagebar,textvariable=self.xy_page_status).pack(side="left",padx=4)
        ttk.Label(xy,text="All selected Y fields are exported.\nUse separate panels for different units.",
                  foreground="#526675").pack(anchor="w",pady=4)
        self.group_combo = self._combo(controls, "Color by category (optional)", self.group)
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
        self.stats_tree = ttk.Treeview(self.stats_frame, columns=STATISTICS_HEADERS, show="headings")
        for field in STATISTICS_HEADERS:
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
        ax.text(.5,.43,"Select a dataset and click Draw graph.\nDashboards • X–Y explorer • statistics",ha="center",va="center",fontsize=12,color="#657985")
        self._show_figure(fig)

    def _dispose_plot(self):
        """Release an embedded plot without calling deleted Tk commands."""
        canvas, toolbar = self.canvas, self.toolbar
        self.canvas = self.toolbar = None
        widget = canvas.get_tk_widget() if canvas is not None else None
        if canvas is not None:
            # A queued draw must not run after its Tk canvas is destroyed.
            for name in ("_idle_draw_id", "_event_loop_id"):
                pending = getattr(canvas, name, None)
                if pending is not None:
                    try:
                        widget.after_cancel(pending)
                    except tk.TclError:
                        pass  # The root/widget may already be closing.
                    setattr(canvas, name, None)
            if toolbar is not None:
                for name in ("_id_press", "_id_release", "_id_drag"):
                    callback = getattr(toolbar, name, None)
                    if callback is not None:
                        canvas.mpl_disconnect(callback)
                for name in ("_pan_info", "_zoom_info"):
                    callback = getattr(getattr(toolbar, name, None), "cid", None)
                    if callback is not None:
                        canvas.mpl_disconnect(callback)
            # Figure.clear() calls figure.canvas.toolbar.update(). Detach the
            # toolbar before clearing, while the Tk objects are still alive.
            canvas.toolbar = None
            canvas.figure.clear()
        if toolbar is not None:
            toolbar.destroy()
        if widget is not None:
            widget.destroy()

    def _show_figure(self, figure):
        self._dispose_plot()
        self.canvas = FigureCanvasTkAgg(figure, master=self.plot_frame)
        self.toolbar = GraphNavigationToolbar(self.canvas, self.plot_frame, pack_toolbar=False)
        self.toolbar.pack(side="bottom", fill="x")
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.canvas.draw_idle()

    def invalidate(self, *_):
        if self._syncing:
            return
        self.dirty = True
        self.info.set("Settings or row selection changed — click Draw graph to update; exports refresh automatically.")

    def _quality_changed(self, *_):
        self.invalidate()
        if self.model is not None and self.result is not None:
            self.draw()

    def _selected_field(self, variable):
        # Tk's BaseWidget._setup stores a string in self._name; do not use
        # that reserved widget attribute as a helper method name.
        return self._display_to_field.get(variable.get(), "")

    def selected_fields(self):
        return [self._list_fields[i] for i in self.field_list.curselection()]

    def is_xy(self):
        return self.graph_category.get()=="X–Y graphs"

    def _category_changed(self, *_):
        if self.is_xy():
            self.standard_controls.pack_forget();self.xy_controls.pack(fill="x")
            self.pdf_button.configure(text="All X–Y pages PDF")
            self.refresh_xy_fields(choose_default=True)
        else:
            self.xy_controls.pack_forget();self.standard_controls.pack(fill="x")
            kinds=PLOTS[:6] if self.graph_category.get()=="Dashboards" else PLOTS[6:]
            self.chart_combo["values"]=kinds
            if self.plot_kind.get() not in kinds:self.plot_kind.set(kinds[0])
            self.pdf_button.configure(text="Dashboard PDF report")
        self.invalidate()

    def selected_y_fields(self):
        return [f for f in self.model.fields if f in self._xy_selected] if self.model else []

    def refresh_xy_fields(self, choose_default=False):
        if self.model is None:return
        was_syncing=self._syncing;self._syncing=True
        try:
            fields=list(self.model.fields)
            self.xy_x_combo["values"]=[self._field_to_display[f] for f in fields]
            x=self._selected_field(self.xy_x)
            if x not in fields:
                x=self.model.best("wed") or self.model.best("ctdi") or next(iter(fields),"")
                self.xy_x.set(self._field_to_display.get(x,""))
            allowed=[f for f in fields if f!=x]
            self._xy_selected.intersection_update(allowed)
            pairs={}
            try:
                indices=self.cohort()
                pairs=dict(self._builder(indices).available_xy_pairs(x,self._selected_field(self.group),fields))
            except ValueError:
                pass  # The Draw action reports invalid filters/options explicitly.
            if choose_default and not self._xy_selected and allowed:
                preferred=self.model.best("ctdi")
                selected=preferred if preferred in allowed and pairs.get(preferred,0)>0 else max(allowed,key=lambda f:pairs.get(f,0))
                self._xy_selected.add(selected)
            query=self.xy_search.get().casefold().strip()
            self._xy_visible_fields=[f for f in allowed if not query or
                         query in (f+" "+self.model.title(f)).casefold()]
            self.xy_y_list.delete(0,"end")
            for i,f in enumerate(self._xy_visible_fields):
                self.xy_y_list.insert("end",f"{self.model.short(f,36)} | {f} (pairs={pairs.get(f,0):,})")
                if not pairs.get(f,0):self.xy_y_list.itemconfigure(i,foreground="#89959d")
                if f in self._xy_selected:self.xy_y_list.selection_set(i)
            self.xy_status.set(f"{len(allowed)} Y fields available for this X; {len(self._xy_selected)} selected. Grey fields have no complete pairs in the current cohort.")
        finally:self._syncing=was_syncing

    def _xy_x_changed(self, *_):
        if self._syncing:return
        self.xy_page=0;self.refresh_xy_fields(choose_default=True);self.invalidate()

    def _xy_search_changed(self, *_):
        if not self._syncing:self.refresh_xy_fields()

    def _xy_options_changed(self, *_):
        if self._syncing:return
        self.xy_page=0
        if self.xy_style.get() in {"Hexbin density","2D histogram"} and self.xy_layout.get()!=XY_LAYOUTS[0]:
            self.xy_layout.set(XY_LAYOUTS[0])
        self.invalidate()

    def _xy_selection_changed(self, *_):
        if self._syncing:return
        self._xy_selected.difference_update(self._xy_visible_fields)
        self._xy_selected.update(self._xy_visible_fields[i] for i in self.xy_y_list.curselection())
        self.xy_page=0
        self.xy_status.set(f"{len(self._xy_selected)} Y fields selected (including any hidden by the search).")
        self.invalidate()

    def select_all_y(self):
        self._xy_selected.update(self._xy_visible_fields)
        self.xy_page=0;self.refresh_xy_fields();self.invalidate()

    def clear_y(self):
        self._xy_selected.clear();self.xy_page=0;self.refresh_xy_fields();self.invalidate()

    def move_xy_page(self, step):
        if not self.is_xy():return
        if self.dirty or self.result is None:
            if not self.draw():return
        self.xy_page=max(0,min(self.result.page_count-1,self.xy_page+step))
        self.dirty=True;self.draw()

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
                "x": self._selected_field(self.x), "y": self._selected_field(self.y),
                "group": self._selected_field(self.group), "category_y": self._selected_field(self.category_y),
                "filter_field": self._selected_field(self.filter_field), "filter_value": self.filter_value.get(),
                "range_field": self._selected_field(self.range_field), "range_min": self.range_min.get(),
                "range_max": self.range_max.get(), "fields": self.selected_fields(),
                "same_units": self.same_units.get(),
                "xy_x":self._selected_field(self.xy_x),"xy_y":set(self._xy_selected),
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
            self.xy_x.set(self._field_to_display.get(x,""));self._xy_selected={y} if y else set()
            self.xy_page=0;self.xy_search.set("")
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
                f = self._selected_field(self.filter_field)
                values = sorted(set(m.categorical.get(f, [])) - {""})
                self.value_combo["values"] = ["(all)"] + values
                self.filter_value.set(previous["filter_value"] if previous["filter_value"] in values else "(all)")
                self.range_min.set(previous["range_min"]); self.range_max.set(previous["range_max"])
                self.same_units.set(previous["same_units"])
                self.field_list.selection_clear(0,"end")
                for f in previous["fields"]:
                    if f in self._list_fields:
                        self.field_list.selection_set(self._list_fields.index(f))
                if previous["xy_x"] in self._field_to_display:
                    self.xy_x.set(self._field_to_display[previous["xy_x"]])
                self._xy_selected=previous["xy_y"]
            self.refresh_xy_fields(choose_default=previous is None)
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
        field = self._selected_field(self.filter_field)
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
        if not self.is_xy() and kind not in {"Histogram", "ECDF", "Scatter + regression", "Hexbin density", "2D histogram"}:
            self.log_x.set(False); self.log_y.set(False); self.reference.set("")
        if kind in {"Organ-dose summary", "Organ-dose heatmap"}:
            self.field_list.selection_clear(0, "end")
            for i, f in enumerate(self._list_fields):
                if family(f) == "organ": self.field_list.selection_set(i)
        if kind == "Vector profiles" and self.model.vectors:
            self.x.set(self._field_to_display[next(iter(self.model.vectors))])
        if kind in {"Group counts", "Grouped box plot", "Grouped violin plot", "Group mean +/- SD", "Group median / IQR", "Category cross-tab"}:
            if not self._selected_field(self.group) and self.model.categorical:
                f = self.model.cat("body") or self.model.cat("model") or next(iter(self.model.categorical))
                self.group.set(self._field_to_display[f])
        if kind == "Category cross-tab":
            second = next((f for f in self.model.categorical if f != self._selected_field(self.group)), "")
            self.category_y.set(self._field_to_display.get(second,"(none)"))
        self.invalidate()

    def select_all(self):
        self.field_list.selection_set(0, "end"); self.invalidate()

    def clear_fields(self):
        self.field_list.selection_clear(0, "end"); self.invalidate()

    def reset_filters(self):
        self.filter_field.set("(none)"); self.filter_value.set("(all)")
        self.range_field.set("(none)"); self.range_min.set(""); self.range_max.set("")
        self.use_search.set(True)
        self.exclude_outliers.set(False); self.exclude_missing.set(False); self.iqr_factor.set("1.5")
        self.invalidate()

    def cohort(self):
        self.sync_dataset()
        if self.model is None:
            raise ValueError("Load a METIS CSV first.")
        base = self.app.filtered if self.use_search.get() else None
        return self.model.filter_indices(base, self._selected_field(self.filter_field),
                   "" if self.filter_value.get() == "(all)" else self.filter_value.get(),
                   self._selected_field(self.range_field), self.range_min.get(), self.range_max.get())

    def _quality_options(self):
        try:
            factor = float(self.iqr_factor.get())
        except ValueError:
            raise ValueError("IQR multiplier must be a positive number.") from None
        if not math.isfinite(factor) or not 0 < factor <= 10:
            raise ValueError("IQR multiplier must be greater than 0 and at most 10.")
        return {"exclude_outliers":self.exclude_outliers.get(),
                "exclude_missing":self.exclude_missing.get(), "iqr_factor":factor}

    def _quality_model(self, indices):
        return self.model.quality_filtered(indices, **self._quality_options())

    def _builder(self, indices, default_options=False):
        quality = self._quality_options()
        if default_options:
            return ChartBuilder(self.model, indices, **quality)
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
                            method=self.method.get(), reference=ref, **quality)

    def draw(self):
        try:
            indices = self.cohort()
            builder = self._builder(indices)
            if self.is_xy():
                self.refresh_xy_fields()
                result=builder.build_xy(self._selected_field(self.xy_x),self.selected_y_fields(),
                       style=self.xy_style.get(),layout=self.xy_layout.get(),group=self._selected_field(self.group),
                       page=self.xy_page,per_page=int(self.xy_per_page.get()))
                self.xy_page=result.page
                self.xy_page_status.set(f"Page {result.page+1}/{result.page_count}")
            else:
                result = builder.build(self.plot_kind.get(), x=self._selected_field(self.x), y=self._selected_field(self.y),
                           group=self._selected_field(self.group), category_y=self._selected_field(self.category_y),
                           fields=self.selected_fields(), same_units=self.same_units.get())
            self._show_figure(result.figure)
            self.result = result
            self.dirty = False
            self.stats_tree.delete(*self.stats_tree.get_children())
            for row in builder.data.statistics(indices,include_quality=True):
                values = [f"{v:.6g}" if isinstance(v,float) else str(v) for v in row]
                self.stats_tree.insert("", "end", values=values)
            self.info.set(f"{len(indices):,} input / {len(self.model.rows):,} dataset rows | Outliers {'excluded' if self.exclude_outliers.get() else 'included'} | Missing categories {'hidden' if self.exclude_missing.get() else 'shown'} | Per-field counts in Statistics")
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
        return [["Application", "METIS De-ID Graphs 2.2"], ["Graph category",self.graph_category.get()],
                ["X–Y X field",self._selected_field(self.xy_x) if self.is_xy() else ""],
                ["X–Y Y fields",", ".join(self.selected_y_fields()) if self.is_xy() else ""],
                ["X–Y layout",self.xy_layout.get() if self.is_xy() else ""],
                ["Dataset type",self.model.kind],
                ["Selected rows", len(indices)], ["Total dataset rows", len(self.model.rows)],
                ["Vector handling",self.reducer.get()],
                ["Table search applied",str(self.use_search.get())],
                ["Category filter field",self._selected_field(self.filter_field)],
                ["Category filter value",self.filter_value.get()],
                ["Range field",self._selected_field(self.range_field)],
                ["Range lower",self.range_min.get()], ["Range upper",self.range_max.get()],
                ["Exclude outliers",str(self.exclude_outliers.get())],
                ["IQR rule",f"Q1 - {self.iqr_factor.get()} x IQR; Q3 + {self.iqr_factor.get()} x IQR; one pass per parameter, N >= 4"],
                ["Exclude missing categories / empty rows",str(self.exclude_missing.get())],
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
                meta = self._metadata(self.cohort()) + [["Plot",self.xy_style.get() if self.is_xy() else self.plot_kind.get()]] + [["Note",n] for n in self.result.notes]
                sheets=[("README",["Item","Value"],meta),
                                          ("Plot data",self.result.headers,self.result.rows),
                                          ("Exclusions",QUALITY_HEADERS,self._quality_model(self.cohort()).quality_table(self.cohort()))]
                if self.result.series_headers:
                    sheets.append(("XY pair summaries",self.result.series_headers,self.result.series_rows))
                self.xlsx_writer(filename,sheets)
            self.app.status.set("Plot data saved: " + filename)
        except Exception as e: messagebox.showerror("Plot data export failed",str(e),parent=self)

    def save_statistics(self):
        try:
            indices=self.cohort()
            if not len(indices): raise ValueError("No rows match the active filters.")
            rows=self._quality_model(indices).statistics(indices,include_quality=True)
        except Exception as e:
            messagebox.showwarning("Cannot calculate statistics",str(e),parent=self); return
        filename=filedialog.asksaveasfilename(parent=self,initialfile="METIS_statistics.xlsx",
                    defaultextension=".xlsx",filetypes=[("Excel workbook","*.xlsx"),("CSV table","*.csv")])
        if not filename:return
        try:
            if Path(filename).suffix.lower()==".csv":
                self._write_csv(filename,STATISTICS_HEADERS,rows)
            else:
                self.xlsx_writer(filename,[("README",["Item","Value"],self._metadata(indices)),
                                           ("Statistics",STATISTICS_HEADERS,rows)])
            self.app.status.set("Statistics saved: "+filename)
        except Exception as e:messagebox.showerror("Statistics export failed",str(e),parent=self)

    def save_report(self):
        if self.is_xy():return self.save_xy_report()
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
                ax.text(0,1,"\n".join(lines),va="top",fontsize=9,color="#244859",transform=ax.transAxes)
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
                text+="\n\nReport plots use default linear axes, current row filters and quality toggles.\nQuality diagnostics show detections before exclusion.\nExport statistics for per-field exclusions, fences and quantiles.\nNo inferential tests, patient-level weighting, dose modeling or unit conversion is performed."
                ax.text(0,1,text,va="top",fontsize=10,wrap=True,transform=ax.transAxes)
                pdf.savefig(end);end.clear()
            self.app.status.set(f"Report saved ({len(completed)} graph sections): {filename}")
        except Exception as e:messagebox.showerror("Report export failed",str(e),parent=self)
        finally:self.app.config(cursor="")

    def save_xy_report(self):
        if not self._ready():return
        filename=filedialog.asksaveasfilename(parent=self,initialfile="METIS_XY_all_pages.pdf",
                     defaultextension=".pdf",filetypes=[("PDF report","*.pdf")])
        if not filename:return
        self.app.config(cursor="watch");self.app.update_idletasks()
        try:
            indices=self.cohort();ys=self.selected_y_fields()
            with PdfPages(filename,metadata={"Title":"METIS X–Y explorer — all selected pairs"}) as pdf:
                for page in range(self.result.page_count):
                    result=self._builder(indices).build_xy(self._selected_field(self.xy_x),ys,
                        style=self.xy_style.get(),layout=self.xy_layout.get(),group=self._selected_field(self.group),
                        page=page,per_page=int(self.xy_per_page.get()))
                    pdf.savefig(result.figure);result.figure.clear()
            self.app.status.set(f"X–Y report saved: {len(ys)} Y fields across {self.result.page_count} pages: {filename}")
        except Exception as e:messagebox.showerror("X–Y PDF export failed",str(e),parent=self)
        finally:self.app.config(cursor="")

    def help(self):
        win=tk.Toplevel(self);win.title("METIS graphs — interpretation");win.geometry("820x680")
        text=tk.Text(win,wrap="word",font=("DejaVu Sans",10),padx=15,pady=15)
        scroll=ttk.Scrollbar(win,orient="vertical",command=text.yview)
        text.configure(yscrollcommand=scroll.set);scroll.pack(side="right",fill="y");text.pack(fill="both",expand=True)
        text.insert("1.0",HELP);text.configure(state="disabled")


HELP = """METIS graphs & statistics

GRAPH CATEGORIES

Dashboards retains the automatic overview, dose/size, image-quality, acquisition, population and organ-dose views. Other statistics contains the existing distributions, comparisons and quality diagnostics.

X–Y graphs is an independent explorer: select any available numeric X field, then Ctrl/Shift-select one or more numeric Y fields. Every numeric X/Y combination is available. The list shows complete-pair N for each Y under the current quality and row filters. Grey fields have zero complete pairs and produce an unavailable panel rather than invented observations. Search filters the list without losing hidden selections; Clear all Y clears every selection. Vector fields become scalar choices only after an explicit Mean/Median per row selection.

Separate panels gives each Y its own axis and units. Overlay uses a shared Y axis and colors for Y fields; use compatible units. Category colors are used in separate scatter/line panels; missing-category exclusion applies in either layout. Styles include scatter with/without regression, lines sorted by X, hexbin and 2D density. Density styles use separate panels. Lines connect sorted observations, not acquisition time. All calculations use each Y's independent paired data, so a missing value in another Y does not remove a record from this pair.

Choose 1–12 Y plots/curves per page and use the arrow buttons to see every selection; no selected Y is silently dropped. Save chart saves the displayed page. Export plot data includes ALL selected pairs across pages; XLSX also has XY pair summaries with N, correlations, OLS coefficients and quality counts. The PDF button in X–Y mode exports every page. All existing row, vector, log-axis and quality settings continue to apply. Same-X/Y diagonal self-comparisons are omitted.

1. Select one CSV in Loaded datasets. Every chart uses that file only, with the native row unit (series, irradiation event, or exporter record). Counts are rows, not unique patients. Use the merged CT_IQ_Dose_Size file for relationships across dose, size and image quality. CSV types / timestamps are never pooled or joined automatically.

2. Select a chart. Dashboards automatically recognize known CTDIvol, DLP, WED, size, noise, MTF, d′, acquisition, age/sex and organ-dose fields. An unavailable panel says which fields are missing; it does not invent data. For other plots select X, Y, grouping or multiple fields. Multi-variable plots use up to 30 fields (pair plots: first 5). Ctrl / Shift selects fields. Clear fields lets the plot use its default field set.

3. Use filters. By default all rows matched by Data table search are included (not only the current page). Add a category filter or a numeric lower / upper limit. Range limits use the source units. Click Draw graph after changing settings. Exports refresh stale charts automatically.

4. Read values in their source units. The app does not infer a physical unit from numerical magnitude, convert WED mm/cm, infer age from DOB, normalize dose, calculate SSDE, reconstruct spectra, or assess clinical image quality. Verify definitions with the METIS exporter. No physiological range is applied. Zero is a measurement, not a missing marker, and follows the selected IQR rule. User reference lines are descriptive, not built-in DRLs or acceptance limits.

5. Numeric vectors are excluded from scalar statistics by default. Choose Mean per row or Median per row explicitly to summarize them. The title marks affected fields. Vector profiles plot existing numeric vectors against element index; only the modal vector length is summarized. Verify element alignment; no spatial/frequency axis is invented. Scalar NPSfav / MTFf10 values cannot reconstruct NPS / MTF curves. Ages 90+ are censored labels and are excluded from numeric statistics; valid age-in-years values follow the existing De-ID rules.

6. Statistics use finite scalars, independently per field. SD is the sample SD (n-1). Percentiles use NumPy's default linear interpolation. CV is reported only for positive means and is meaningful for ratio-scale quantities. Tukey outliers are outside Q1-1.5 IQR or Q3+1.5 IQR; they are flags, not automatic exclusions. Group mean error bars are SD, not confidence intervals. Median bars are Q1–Q3. Singleton / constant groups are shown without estimating a violin density.

7. Pearson / Spearman correlations use complete pairs for each variable pair; N can differ across the matrix. Fewer than 3 pairs or zero variance gives an undefined correlation. Spearman uses average ranks for ties. Scatter OLS uses all complete pairs, in original units even on log axes. A deterministic point sample can make large scatters responsive; the statistics are not sampled. Repeated series / events within patients are not independent; no p-values or causal conclusions are supplied.

8. Bland–Altman requires paired values of the same quantity and units. Confirm that checkbox only after checking definitions and matching scope, e.g. the same series / event for DICOM and RDSR CTDIvol. Difference is Y-X. Limits are mean difference ±1.96 sample SD, assume approximately normal differences, and are descriptive. No confidence intervals, clinical acceptance threshold or repeated-measures correction is calculated.

9. Organ comparisons exclude effective/equivalent-dose fields, whose quantities may differ from organ absorbed dose. Confirm common source units. Organ-specific N is shown; missing entries are not zeros. Missingness charts assess valid scalar availability under the selected vector rule; all-missing fields can be selected in the multi-field list. Heatmap row displays can be subsampled and state that limit.

QUALITY TOGGLES (top of the graph workspace)

Exclude outliers: values below Q1 - k × IQR or above Q3 + k × IQR are omitted from plots, means, quantiles, regressions, correlations and exports. k defaults to 1.5; 2.0 and 3.0 are also available. Fences use the active search/category/range cohort, independently per parameter, with at least four finite values. Detection is performed once; it is not iteratively refitted after deletion. Source data are unchanged, and turning the toggle off restores the measurements.

Exclusion is per measurement, not an all-column deletion of a record. Paired plots require both retained values. Organs and correlations retain their own available N so sex-specific missing organs or an empty d′ column do not remove an entire dataset. Mixed protocols may have different distributions; use the category/range filters to choose the reference cohort. A statistical outlier can still be a valid observation.

Exclude missing categories / empty rows: omits the (missing) category from frequency charts, grouped comparisons and grouped scatter plots; cross-tabs require both category values. Row trends omit empty values, and heatmaps hide rows empty in all plotted fields. Numeric missing/nonfinite values never enter numerical calculations with either setting and are never replaced with zero. Partially available multi-variable rows can contribute to fields with valid measurements. Pure category frequencies have no numeric IQR outlier definition.

Statistics adds original missing counts, detected/excluded outlier counts and the fitted IQR fences. Unavailable / excluded counts both missing and masked measurements. The separate Tukey-outlier (1.5 IQR) column is recomputed on the retained distribution, so its flags can differ from the original fitted flags; it does not trigger a second deletion. Filtered box-plot whiskers span retained values. Existing vector profiles apply the selected IQR rule at matching element positions, with valid N exported for each position.

Missingness and Outlier overview are diagnostic plots: they continue showing the original detections so excluded measurements remain auditable. This does not put those measurements back into dose/IQ/size calculations. XLSX plot exports include an Exclusions worksheet. Statistics CSV/XLSX and the dashboard PDF follow the current toggles. The figure footer records their state. The original viewer and raw/De-ID data exports are not altered by these analysis filters.

10. Privacy: graphs use the existing De-ID allowlist and sanitizers. Patient IDs, UIDs, names, dates, accession numbers, paths, protocol / description free text, error messages and the raw table-search text are not plotted or exported by this workspace. Grouping by sex, body region, scanner model, kernel and other allowlisted categories is available when present. Derived figures / scientific data may still be sensitive; the existing De-ID protections do not certify anonymity.

Save chart: PNG, PDF or SVG. Export plot data: the plotted numerical table as XLSX or CSV. Export statistics: summary of every allowed numeric field for the active row selection. XLSX includes metadata / interpretation notes. CSV contains just the table. Dashboard PDF report: several automatic dashboards plus quality and correlation sections, using current row filters and default linear axes. Sections without required fields are recorded as unavailable. Analysis stays entirely local.
"""
