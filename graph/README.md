# graph/ - Cross-Examine graph viewer

Client-only viewer for the schema 1.1.0 graph output: documents are lanes,
claims are nodes, and contradiction / precedence / duplicate relations are
edges. Plain HTML, CSS and JavaScript - no build step, no dependencies, no
network calls, no API key.

## Run

Open `graph/index.html` directly (`file://` works) or serve the repo root:

```bash
python3 -m http.server 8791
# http://127.0.0.1:8791/graph/index.html
```

## URL parameters

| Parameter | Effect |
| --- | --- |
| `graph=full-context` / `graph=fixture` | Pick the embedded graph (default: full context) |
| `capture=1` | Capture mode: hides counts, badges, edge labels, legend and inspector |
| `edge=e-0001` | Preselect a relation (inspector opens on it) |
| `claim=c-0001` | Preselect a claim |
| `selftest=1` | Render into a hidden `#selftest` block and set the title to `SELFTEST PASS` / `FAIL` |

Keyboard: `c` toggles capture mode, `Esc` clears the selection (or leaves
capture mode).

## Data

`data/graphs.js` is generated from the detect/ outputs and is the only data
source the UI reads:

```bash
python3 graph/build-data.py
```

It embeds `detect/out/dev-001.full_context.graph.json` and
`detect/fixtures/dev-001/graph.valid.json` verbatim. detect/ is only read.
Every count, confidence, severity, span, clause id and rationale shown in the
UI is derived from that JSON at runtime; the UI has no hand-typed case data.

## Verification

Self-test (DOM-level: every claim and edge rendered, no missing or broken
references; in capture mode zero visible counts/badges/edge labels):

```bash
# file://
chrome --headless=new --dump-dom "file:///D:/Contextmaxxing/graph/index.html?selftest=1" | grep -o 'SELFTEST [A-Z]*'
# http://
python3 -m http.server 8791
chrome --headless=new --dump-dom "http://127.0.0.1:8791/graph/index.html?selftest=1" | grep -o 'SELFTEST [A-Z]*'
```

Observed on this tree: `SELFTEST PASS` for full-context and fixture graphs,
normal and capture modes, over both `file://` and `http://`. The full-context
graph renders 30 claims across 4 documents and 10 relations; the fixture
renders its 3 claims and 2 relations.

Interaction check (live browser): clicking relation `e-0002` opens the
inspector with the contradiction pair `c-0002` / `c-0011`, both clause ids,
severity, confidence and the rationale text. Capture mode then reports zero
visible counts, badges and edge labels while all 30 nodes and 10 edges remain
in the DOM.

Layout audit at 1440x900 and 540x960: no chip overlaps, no chips outside their
document lane, no edge-label collisions, no horizontal overflow.

## Screenshots

`out/viewer-1440x900.png`, `out/capture-1440x900.png`,
`out/viewer-540x960.png`, `out/capture-540x960.png` - normal mode with a
relation preselected, and capture mode, at both target sizes.
