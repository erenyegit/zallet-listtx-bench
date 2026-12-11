# Site

The single page published from this folder with GitHub Pages. Plain HTML, CSS and JavaScript: no build step, no
external requests, no cookies, no analytics. It is personal, independent work, not an official Zallet page.

| File | Purpose |
|---|---|
| `index.html` | The page. Figures that come from the results carry a `data-check` attribute. |
| `assets/style.css` | Styles (system fonts only). |
| `assets/chart.js` | The before/after chart and the per-round table. |
| `assets/data.js` | Chart data, generated from `results/verified/`; do not edit by hand. |
| `tools/build_data.py` | Regenerates `assets/data.js` from the results in this repository. |
| `tools/verify_site.py` | Recomputes every marked figure from the results and checks the page, the data, links and wording. |
| `.nojekyll` | Tells GitHub Pages to serve the files as they are. |

From the repository root:

```bash
python3 -I docs/tools/build_data.py . docs/assets/data.js
python3 -I docs/tools/verify_site.py docs .
python3 -m http.server --bind 127.0.0.1 8741 --directory docs
```

The data was generated from commit `81a689f603210d00303eb72cb77019c83a73892b`.

`SHA256SUMS` at the repository root covers only the benchmark package (version 0.2.3, 55 files); it does not
list the files in this folder, and adding the site did not change it or any result file.

The files in this folder are licensed like the rest of this repository's own files: MIT OR Apache-2.0.
