# Lucide × Topology — gallery

`topology/gallery.html` is a browsable gallery of all **2,410** Lucide
outline icons, each shown side by side with its topological
representation: the original SVG next to the surface map (one color
per surface, holes hatched with a dashed outline, loops outlined in a
darker shade of the surface color), plus name, surface count, holes
per surface (the signature), total control-point nodes, and Euler
characteristic χ = surfaces − holes. Island and dot surfaces are
flagged.

Open `gallery.html` directly — it is a single self-contained file
(2.6 MB, data inlined) and works from `file://`. Search by icon name;
filter by signature (All, Single surface, Donut, Multi-surface, Has
holes, Multi-hole surface, Has island, Dot-only); sort by name,
surfaces, holes, or nodes. Cards render lazily in pages of 60 as you
scroll. Filter state lives in the URL hash, e.g.
`gallery.html#f=donut&q=heart`.

Files: `gallery.html` (the gallery), `gallery-data.json` (the same
per-icon data, compact JSON, kept for reuse), `gallery_template.html`
(the page template), `build_gallery.py` (rebuilds both from
`dist/topology.json` + the Lucide SVGs; ~2.5 min on this VM).
The gallery decomposition was verified against `dist/topology.json`:
2,410 records, 0 errors, 0 mismatches; filter counts match the
TOPOLOGY.md summary exactly. Visual QA: `topology/renders/gallery-qa-*.png`
(headless Chromium screenshots: top, donut filter, home, target,
film, dot-only, 15-surface max, lazy-loaded scroll depth).

The filled set (1,810 icons) is not included — outline only, as
scoped.
