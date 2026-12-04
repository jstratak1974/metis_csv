# Changes

## 2.0 — De-ID graphs and descriptive statistics

- Add a Graphs & statistics notebook tab, with 29 plot types and source-field detection.
- Add dose / size / image-quality / acquisition / population dashboards and organ-dose summaries.
- Add numeric / categorical / table-search cohort filters, paired analyses, correlation matrices, vector rules and numeric summary exports.
- Add PNG / PDF / SVG figure output, XLSX / CSV plot tables and summaries, and an automatic dashboard PDF report.
- Preserve the existing De-ID allowlist, random-batch pseudonyms, local CSV viewer and original export behavior. All graph labels exclude identifiers / free text.
- Keep original viewer / De-ID operation available without the optional graph packages.
- Split the graph UI and numerical engine into sibling modules, add requirements and Windows install / run / build scripts, and include deterministic regression tests.
- Original non-De-ID app is unchanged. No source datasets or old executable are packaged in the update ZIP.
