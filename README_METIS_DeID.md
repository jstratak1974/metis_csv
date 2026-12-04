# METIS CT Data Explorer — De-ID + Graphs 2.0

An offline Tkinter application for viewing METIS CT CSV exports, creating pseudonymized exports, and exploring **29 chart types** with descriptive statistics. The original viewer, search, pagination, dictionaries, and raw / De-ID export functions are retained.

## Install and run

Use **Python 3.10 or later**. Extract the entire package; keep these files together:

```text
metis_csv_explorer_deid.py     Main app
metis_analytics.py             Numerical calculations and chart engine
metis_graphs.py                Tkinter graph workspace
requirements_deid.txt          NumPy + Matplotlib
```

Windows:

```powershell
py -m pip install -r requirements_deid.txt
py metis_csv_explorer_deid.py
```

Alternatively, run `install_deid_windows.bat` once, followed by `run_deid_windows.bat`.

Ubuntu / Debian:

```bash
sudo apt install python3-tk python3-venv
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements_deid.txt
python metis_csv_explorer_deid.py
```

The viewer and De-ID exports still work without NumPy / Matplotlib; the Graphs setup tab explains how to enable graphs. No pandas, scipy, seaborn or openpyxl is required by the app. It has no network or telemetry functions.

## Start with your METIS CSVs

1. Choose **Open folder** or **Add CSV files**.
2. Select a dataset on the left. The app reads `CTIQ`, `CTSIZE`, `CTRDSREVENTS`, `CTORGANDOSE` (also the legacy `CTORGANSOE` filename), `CTSERIESTAGS`, and `CT_IQ_Dose_Size` exports. De-identified CSVs of these types can also be loaded.
3. Open **Graphs & statistics**. Choose a chart and click **Draw graph**.
4. For relationships between dose, size and image quality, select the existing merged **CT_IQ_Dose_Size** dataset. Separate files are not joined automatically.
5. Each graph uses all matching rows from that file, not just the current table page. Counts are **native CSV rows**, which may be series or irradiation events; they are not automatically unique patients or studies. Export timestamps are never pooled silently.

For a quick workstation check, load `examples/CT_IQ_Dose_Size_SYNTHETIC.csv`. All of its records are artificial. `examples/METIS_Graphs_Preview.png` shows a generated dashboard from that file.

## Graph catalogue

| No. | Chart | Main use / required fields |
| --- | --- | --- |
| 1 | Overview dashboard | CTDIvol and DLP distributions, WED–noise relationship, completeness |
| 2 | Dose & patient size | WED–CTDIvol, WED–DLP, weight–CTDIvol, scan length–DLP |
| 3 | Image quality dashboard | Noise distribution; CTDIvol–noise, WED–noise, CTDIvol–d′ |
| 4 | Acquisition dashboard | kVp, tube current, pitch and slice-thickness distributions |
| 5 | Population dashboard | Age, weight, sex and body-region distributions |
| 6 | Organ-dose summary | Organ-specific box plots, median / IQR and available N |
| 7 | Histogram | Distribution, mean / median and optional user reference |
| 8 | ECDF | Empirical cumulative distribution |
| 9 | Box plot | One or more comparable numeric fields |
| 10 | Violin plot | Distribution shape; constant / singleton groups shown as points |
| 11 | Scatter + regression | Any two numeric fields, optional category colors, OLS and correlation |
| 12 | Hexbin density | Dense paired distributions |
| 13 | 2D histogram | Two-dimensional observation counts |
| 14 | Row trend | Value versus selected row order; no time axis is assumed |
| 15 | Group counts | Sex, body region, model, kernel or another allowlisted category |
| 16 | Grouped box plot | Numeric values by category |
| 17 | Grouped violin plot | Category-specific distributions |
| 18 | Group mean +/- SD | Descriptive mean and sample SD by category |
| 19 | Group median / IQR | Median and Q1–Q3 by category |
| 20 | Category cross-tab | Counts across two different categories |
| 21 | Correlation heatmap | Pearson or Spearman coefficients and pairwise N |
| 22 | Pair plot | Scatter / histogram matrix for the first 2–5 selected numeric fields |
| 23 | Missingness by field | Invalid / unavailable scalar values per field |
| 24 | Missing-data heatmap | Per-row scalar availability, up to 500 evenly spaced rows |
| 25 | Quantile summary | Medians and IQRs for comparable fields |
| 26 | Outlier overview | Fraction outside Tukey 1.5 × IQR fences |
| 27 | Organ-dose heatmap | Existing organ doses, up to 200 evenly spaced rows |
| 28 | Vector profiles | Existing numeric vectors, element index, median / IQR |
| 29 | Bland–Altman agreement | Two paired measurements of the same quantity and units; explicit verification required |

Dashboards automatically recognize the source field names, including prefixed / unprefixed METIS variants. They display an explanation when a required field is unavailable. Equivalent / effective-dose fields are excluded from organ absorbed-dose comparisons. Missing panels are not populated with estimates.

Useful custom comparisons include CTDIvol vs WED, noise vs CTDIvol, noise vs WED, MTF f10 vs noise, d′ vs dose, DLP vs scan length, organ dose vs size, and dose by scanner model / body region / sex / kernel. Choose X, Y and grouping fields from the actual available columns. Source protocol / description strings are excluded by the existing De-ID policy, so they are not offered as graph labels.

## Filters and options

- **Use Data table search results** applies the existing row search to graphs. The actual search text is not copied into graph exports.
- **Category filter** keeps one allowlisted category value. **Numeric range filter** accepts a lower and/or upper bound, in the field's source units.
- **Multi-field selection:** Ctrl / Shift to select; Select all / Clear. Most multi-variable charts show the first 30 fields; pair plots show the first 5. Select comparable units for box / quantile plots. All-missing allowed fields remain selectable for completeness plots and appear in statistics.
- **Vector handling:** excluded from scalar statistics by default. Choose Mean per row or Median per row explicitly; affected field titles identify this transformation. Each vector contributes one row-level value, not one observation per element.
- **Bins / grid:** 5–200. **Maximum categories:** 2–30. Small categories omitted from grouped numeric comparisons are stated in notes. Count charts combine remaining categories under an explicit label.
- **Scatter point limit:** 50–200,000, default 15,000. Deterministic sampling only changes displayed points; full paired data are used for regression and correlation. Grouped scatter sampling is capped across all categories combined.
- **Log axes** require positive values and apply to supported distribution / paired plots. Filter explicitly rather than silently dropping nonpositive measurements.
- **Reference line:** optional user-entered source value for a histogram or paired plot. No clinical limit or DRL is built in.
- Use the Matplotlib toolbar to pan, zoom and reset. Click **Draw graph** after changing settings. Exports refresh a stale chart automatically.

## Statistics and interpretation

**Statistics for selected rows** and **Export statistics** provide, per allowed numeric field:

- Row count, valid N, missing / invalid count, and unique values.
- Mean, **sample SD** (`ddof=1`), minimum, P05, Q1, median, Q3, P95 and maximum.
- IQR, coefficient of variation (%) for positive means, and Tukey outlier count.

Percentiles use NumPy's default linear interpolation. Missing / nonfinite values are excluded per field; zeros are valid. Ages generalized as `90+` are censored labels and excluded from numeric age statistics. Age follows the pre-existing De-ID rules: years are retained; DOB is not used to calculate age.

Correlations use pairwise-complete rows and require at least 3 pairs and nonzero variance. Spearman uses average ranks for ties. N may differ between matrix cells. OLS uses the complete paired data in original units, including when display axes are logarithmic. No p-values or independence assumptions are supplied for repeated series / events within patients.

Group error bars are **SD or IQR, not confidence intervals**. Tukey outliers are distribution flags; they are not automatically errors, clinical alerts or exclusions.

Bland–Altman differences are **Y − X**; limits are mean difference ±1.96 sample SD. Verify that X/Y represent the same quantity, units and paired scope before using this plot. Approximate normality of differences is assumed. The software does not calculate clinical acceptance limits, confidence intervals or repeated-measures corrections.

**Units are not inferred from numerical magnitude or converted.** Verify WED / size, NPS / MTF, organ-dose and RDSR definitions with the exporter. No SSDE, organ-dose model, spectrum reconstruction, physiological range validation or dose normalization is added. Vector profiles use only existing flat numeric vectors with the modal length, plotted against element index; verify alignment before interpreting the median curve. Scalar MTF f10 / NPS summaries cannot reconstruct their underlying curves.

## Save figures and tables

- **Save chart:** PNG (220 dpi), PDF or SVG.
- **Export plot data:** XLSX with interpretation notes / active filter metadata, or CSV containing the corresponding numeric table. Scatter exports use all valid pairs, even when the displayed points are sampled.
- **Export statistics:** XLSX / CSV for every allowed numeric field in the current filtered cohort.
- **Dashboard PDF report:** overview, dose / size, IQ, acquisition, population, organ dose, correlation, completeness and outlier sections. Uses current row filters, default linear axes and no user reference. Unavailable sections are listed. Source filenames, raw identifiers, precise dates and search text are not included.

These are local exports; nothing is sent to Aiping or any other service.

## De-identification workflow and policy

1. Browse source data locally. **Export current view** and **Export all datasets** are raw exports and can retain identifying information.
2. Use **De-ID Excel** for a workbook or **De-ID CSVs** for separate CSVs plus `EXPORT_AUDIT.json`.
3. The latest filename of each loaded CSV type is selected for batch De-ID export, as in the previous edition. Export a single synchronized batch for consistent join identifiers.
4. Patient IDs, accession numbers and Study / Series / SOP / Frame-of-Reference / Irradiation-Event UIDs are replaced consistently **within one batch**. Separate batches deliberately have different pseudonyms. No mapping or secret is exported.
5. Names, DOBs, exact dates / times, source paths, serial numbers, free-text descriptions and error messages are removed. A fail-closed allowlist retains known numerical fields and sanitized acquisition categories. Source CSVs are never changed.
6. The graph workspace uses the **same allowlist and sanitizers**, with identifier fields excluded entirely rather than pseudonymized for labels. It does not expose a raw-label mode or relax the De-ID rules.

Exports are **pseudonymized / de-identified, not certified anonymous**. Age, sex, body size, scanner details and unusual values can remain quasi-identifiers. Follow the established institutional review before external sharing. No new privacy policy or re-identification mapping is introduced by this graph update.

## Windows executable

Run **on Windows**:

```powershell
build_windows_deid.bat
```

This installs the graph requirements and PyInstaller and creates:

```text
dist\METIS_CT_Explorer_DeID.exe
```

The two added Python modules and Matplotlib resources are bundled. Do not expect an older `METIS_CT_Explorer.exe` from the repository to contain these changes. The supplied update is source code with a Windows build script, not a precompiled Windows executable.

## Validation

```bash
python -m unittest discover -s tests -v
```

The 17 tests use artificial records and render all 29 chart types with the Agg backend. They check known summary statistics, correlations with ties / missing pairs, filter behavior, vector treatment, Bland–Altman bias / limits, point sampling, organ-field selection, privacy exclusions, CSV formula protection, XLSX XML structure, multi-page PDF generation and preservation of De-ID behavior. Validation environment: Python 3.12.16, NumPy 2.3.5, Matplotlib 3.10.8.

The repository's 100-row sample workbook was also used for a local compatibility check of field recognition and chart rendering. It is not bundled as example input in this update. Desktop GUI / Windows executable operation should be checked on the target workstation; the development environment does not provide an accessible display server.

## Files to add / replace in GitHub

Replace `metis_csv_explorer_deid.py`, `build_windows_deid.bat`, `README_METIS_DeID.md`, and the repository `README.md`. Add `metis_analytics.py`, `metis_graphs.py`, `requirements_deid.txt`, the install / run batch files, `.gitignore`, `CHANGELOG.md`, `tests/` and `examples/`. The original `metis_csv_explorer.py` is unchanged.
