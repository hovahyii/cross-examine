#!/usr/bin/env python3
"""Render every demo artifact from the manifest.

    1. build_manifest()          -> every number, read from table/ledger/graphs
    2. template rendering        -> post, alt texts, pitch, beat captions
    3. HTML pages + headless Edge -> ledger card, ablation table, beat frames
    4. replay page + frame list  -> the 7-beat video input for ffmpeg
    5. --verify                  -> re-derive, re-check every digit, check templates

No number is typed by hand in any template: each one is a placeholder filled
from demo/out/manifest.json, and demo/out/provenance.json records which
placeholder produced which on-screen token. ffmpeg encoding is the separate
step in demo/render.sh (spawning the bundled ffmpeg is gated on this host).

Usage:
    python3 demo/render.py            # render everything except the mp4
    python3 demo/render.py --verify   # verify artifacts against their sources
"""
import argparse
import functools
import html
import http.server
import json
import re
import string
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo"
OUT = DEMO / "out"
TEMPLATES = DEMO / "templates"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
SIZE = (1600, 900)
BEAT_SECONDS = 4
FPS = 30

sys.path.insert(0, str(DEMO))
sys.path.insert(0, str(ROOT))
from build_manifest import build_manifest, read_json, rel  # noqa: E402
import check_templates  # noqa: E402

PLACEHOLDER = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z0-9_]+)+)\}")
DIGITS = re.compile(r"[0-9]+(?:[.,][0-9]+)*")

BEAT_LABELS = {
    "corpus_stack": "the corpus",
    "ledger_card": "the ledger",
    "ledger_replay": "the ledger, replayed",
    "edge_focus": "the trap",
    "table": "the ablation",
    "verdict_click": "the adjudication",
    "end_card": "",
}

BEAT_SECONDARY = {
    "mass": "the whole corpus in one prompt",
    "trap": "the pre-registered pair: same subject, opposite commitments",
    "ablation": "best retrieval vs full context: same model, same schema",
    "adjudication": "severity, confidence and rationale on every edge",
    "endcard": "one request · whole corpus · a graph you can audit",
}


# --------------------------------------------------------------------------
# provenance
# --------------------------------------------------------------------------

class Provenance:
    """One entry per on-screen token: value + where it came from."""

    def __init__(self):
        self.units = {}

    def add(self, unit, value, placeholder=None, source=None, pointer=None, note=None):
        entry = {"value": str(value)}
        if placeholder:
            entry["placeholder"] = placeholder
        if source:
            entry["source"] = source
        if pointer:
            entry["pointer"] = pointer
        if note:
            entry["note"] = note
        self.units.setdefault(unit, []).append(entry)
        return str(value)

    def as_dict(self):
        return {
            "generated_by": "demo/render.py",
            "manifest": "demo/out/manifest.json",
            "units": self.units,
        }


def record(prov, unit, value, source, pointer, note=None):
    """Record an exact displayed string and return it."""
    return prov.add(unit, value, source=source, pointer=pointer, note=note)


# --------------------------------------------------------------------------
# template rendering
# --------------------------------------------------------------------------

def resolve(manifest, key):
    namespace, name = key.split(".", 1)
    return manifest[namespace][name]


def render_text(text, manifest, prov, unit):
    def sub(match):
        key = match.group(1)
        value = str(resolve(manifest, key))
        prov.add(unit, value, placeholder=key)
        return value

    out = PLACEHOLDER.sub(sub, text)
    if "{" in out:
        raise SystemExit(f"{unit}: unresolved placeholder in {out!r}")
    return out


def parse_beats(path):
    """The beats.yaml subset: id, visual, on_screen, secondary."""
    beats, current = [], None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.match(r"\s*- id:\s*(\S+)", line)
        if match:
            current = {"id": match.group(1)}
            beats.append(current)
            continue
        match = re.match(r"\s+(visual|on_screen|secondary):\s*(.*)$", line)
        if match and current is not None:
            value = match.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] == '"':
                value = value[1:-1]
            current[match.group(1)] = value
    return beats


def page(template, name, context):
    text = string.Template((TEMPLATES / template).read_text(encoding="utf-8"))
    rendered = text.substitute(**context)
    path = OUT / "pages" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered, encoding="utf-8", newline="\n")
    return path


# --------------------------------------------------------------------------
# headless Edge
# --------------------------------------------------------------------------

class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def serve():
    handler = functools.partial(QuietHandler, directory=str(ROOT))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, httpd.server_address[1]


def shoot(url, png, port):
    if not EDGE.exists():
        raise SystemExit(f"headless Edge not found at {EDGE}")
    png.parent.mkdir(parents=True, exist_ok=True)
    profile = OUT / ".edge-profile"
    command = [
        str(EDGE), "--headless=new", "--disable-gpu", "--no-first-run",
        "--no-default-browser-check", f"--user-data-dir={profile}",
        "--hide-scrollbars", f"--window-size={SIZE[0]},{SIZE[1]}",
        "--virtual-time-budget=5000", f"--screenshot={png}", url,
    ]
    for attempt in range(3):
        proc = subprocess.run(command, capture_output=True, text=True, timeout=180)
        if png.exists():
            return png
        print(proc.stderr[-400:], file=sys.stderr)
    raise SystemExit(f"screenshot failed for {url}")


def dump_dom(url):
    profile = OUT / ".edge-profile"
    command = [
        str(EDGE), "--headless=new", "--disable-gpu", "--no-first-run",
        "--no-default-browser-check", f"--user-data-dir={profile}",
        "--virtual-time-budget=5000", "--dump-dom", url,
    ]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=180)
    return proc.stdout


# --------------------------------------------------------------------------
# formatting
# --------------------------------------------------------------------------

def num(value, digits=2):
    return "n/a" if value is None else f"{value:.{digits}f}"


def human_seconds(ms):
    return f"{ms / 1000:.1f}"


# --------------------------------------------------------------------------
# render
# --------------------------------------------------------------------------

def render():
    manifest = build_manifest()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    for sub in ("alt", "img", "pages", "frames", "post", "video", "dev_scores"):
        (OUT / sub).mkdir(parents=True, exist_ok=True)
    (OUT / "pages" / "style.css").write_bytes((TEMPLATES / "style.css").read_bytes())
    (OUT / "style.css").write_bytes((TEMPLATES / "style.css").read_bytes())
    prov = Provenance()
    beats = parse_beats(DEMO / "beats.yaml")

    # ---- dev scores, written for audit (same scorer as the frozen table) ----
    from build_manifest import score_dev
    dev_scores, _ = score_dev()
    for condition, result in dev_scores.items():
        (OUT / "dev_scores" / f"dev-001.{condition}.score.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")

    # ---- judged strings ---------------------------------------------------
    post = render_text((DEMO / "post.template.txt").read_text(encoding="utf-8"),
                       manifest, prov, "post.txt")
    (OUT / "post.txt").write_text(post, encoding="utf-8", newline="\n")

    alt_lines = (DEMO / "alt.template.txt").read_text(encoding="utf-8").splitlines()
    alt_labels = {"first": "1", "second": "2", "third": "3"}
    alt_all = []
    for line in alt_lines:
        if not line.strip():
            continue
        label, _, text = line.partition(":")
        index = alt_labels[label.strip()]
        rendered = render_text(text.strip(), manifest, prov, f"alt/{index}.txt")
        (OUT / "alt" / f"{index}.txt").write_text(rendered + "\n", encoding="utf-8", newline="\n")
        alt_all.append(f"{index}. {rendered}")
    (OUT / "alt.md").write_text("\n\n".join(alt_all) + "\n", encoding="utf-8", newline="\n")

    clauses, _drop_order = check_templates.parse_pitch(DEMO / "pitch.yaml")
    pitch = " ".join(clause["text"] for clause in clauses)
    pitch = re.sub(r" +", " ", render_text(pitch, manifest, prov, "pitch.txt")).strip()
    (OUT / "pitch.txt").write_text(pitch + "\n", encoding="utf-8", newline="\n")

    # ---- beats ------------------------------------------------------------
    rendered_beats = []
    for index, beat in enumerate(beats, 1):
        unit = "beats.json"
        on_screen = render_text(beat["on_screen"], manifest, prov, unit)
        secondary = beat.get("secondary")
        if secondary:
            secondary = render_text(secondary, manifest, prov, unit)
        else:
            secondary = BEAT_SECONDARY.get(beat["id"], "")
        rendered_beats.append({**beat, "on_screen": on_screen, "secondary": secondary})
    (OUT / "beats.json").write_text(
        json.dumps(rendered_beats, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8", newline="\n")

    # ---- graph shots ------------------------------------------------------
    dev_graph = read_json(ROOT / "detect/out/dev-001.full_context.graph.json")
    claims = {claim["claim_id"]: claim for claim in dev_graph["claims"]}
    dev_key = read_json(ROOT / "corpus/dev/dev_key.json")
    trap_pair = next(pair for pair in dev_key["pairs"] if pair["pair_id"] == "T1")
    trap_clauses = {trap_pair["a"]["clause_id"], trap_pair["b"]["clause_id"]}
    trap_edge = next(
        edge["edge_id"] for edge in dev_graph["edges"]
        if {claims[edge["a_claim"]]["clause_id"],
            claims[edge["b_claim"]]["clause_id"]} == trap_clauses)

    httpd, port = serve()
    base = f"http://127.0.0.1:{port}"
    try:
        viewer = f"{base}/graph/index.html?graph=full-context"
        shoot(f"{viewer}&capture=1&edge={trap_edge}", OUT / "img" / "graph-capture.png", port)
        shoot(f"{viewer}&edge={trap_edge}", OUT / "img" / "graph-verdict-click.png", port)

        # ---- ledger card (test split: the post shows test numbers) --------
        table_manifest = read_json(ROOT / "table/manifest.json")
        ledger_path = ROOT / "ledger" / (table_manifest["runs"]["full_context"] + ".json")
        ledger = read_json(ledger_path)
        unit = "pages/ledger-card.html"
        source = rel(ledger_path)
        coverage = ledger["coverage"]
        claims_returned = sum(cell["claims_returned"] for cell in coverage)
        clauses_parsed = sum(cell["clauses_parsed"] for cell in coverage)
        tokens_in = record(prov, unit, f"{ledger['tokens']['in']:,}", source, "tokens.in",
                           "formatted with thousands separators")
        tokens_out = record(prov, unit, f"{ledger['tokens']['out']:,}", source, "tokens.out",
                            "formatted with thousands separators")
        cells = [
            ("case", record(prov, unit, f"{ledger['split']}/{ledger['case_id']}",
                            source, "split + case_id")),
            ("condition", record(prov, unit, ledger["condition"], source, "condition")),
            ("latency", record(prov, unit, human_seconds(ledger["latency_ms"]), source,
                               "latency_ms", "ms/1000, one decimal") + " s"),
            ("http", record(prov, unit, str(ledger["http_status"]), source, "http_status")),
            ("model calls", record(prov, unit, str(ledger["counters"]["model_calls"]),
                                   source, "counters.model_calls")),
            ("http attempts", record(prov, unit, str(ledger["counters"]["http_attempts"]),
                                     source, "counters.http_attempts")),
            ("coverage", record(prov, unit, f"{claims_returned}/{clauses_parsed}", source,
                                "coverage[*].claims_returned / clauses_parsed",
                                "summed over documents") + " clauses"),
            ("documents", record(prov, unit, str(len(coverage)), source, "coverage",
                                 "length")),
        ]
        cell_html = "\n        ".join(
            f'<div class="ledger-cell"><div class="k">{html.escape(k)}</div>'
            f'<div class="v mono">{html.escape(v)}</div></div>'
            for k, v in cells)
        ledger_page = page("ledger-card.html", "ledger-card.html", {
            "title": "Cross-Examine ledger",
            "run_id": html.escape(record(prov, unit, ledger["run_id"], source, "run_id")),
            "validation": "VALID" if ledger["validation"]["valid"] else "INVALID",
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cells": cell_html,
            "graph_file": html.escape(record(prov, unit, ledger["graph_file"], source,
                                             "graph_file")),
            "model": html.escape(record(
                prov, unit, f"{ledger['model']['name']} · {ledger['model']['provider']}",
                source, "model.name + model.provider")),
        })
        shoot(f"{base}/demo/out/pages/ledger-card.html", OUT / "post" / "screenshot-2-ledger.png", port)

        # ---- ablation table (test split) ----------------------------------
        summary = read_json(ROOT / "table/summary.json")
        unit = "pages/ablation-table.html"
        order = ["full_context", "retrieval_top5", "retrieval_top20", "agentic"]
        labels = {
            "full_context": "full context",
            "retrieval_top5": "top-5 retrieval",
            "retrieval_top20": "top-20 retrieval",
            "agentic": "agentic · multi-hop",
        }
        full_counts = summary["conditions"]["full_context"]
        full_count_data = read_json(ROOT / "table/scores/full_context.json")["score"]["counts"]
        case_id = record(prov, unit, table_manifest["case_ids"][0],
                         "table/manifest.json", "case_ids[0]")
        keyed = record(prov, unit, str(full_count_data["keyed_pairs"]),
                       "table/scores/full_context.json", "score.counts.keyed_pairs")
        positive = record(prov, unit, str(full_count_data["positive_pairs"]),
                          "table/scores/full_context.json", "score.counts.positive_pairs")
        negatives = record(prov, unit, str(full_count_data["hard_negative_pairs"]),
                           "table/scores/full_context.json", "score.counts.hard_negative_pairs")
        rows = []
        for condition in order:
            score = read_json(ROOT / f"table/scores/{condition}.json")["score"]
            calls = summary["conditions"][condition]["model_calls"]
            contradiction = score["by_class"]["contradiction"]
            label = record(prov, unit, labels[condition], "table/summary.json",
                           f"conditions.{condition}", "condition label")
            contrad = record(prov, unit, f"{contradiction['recalled']}/{contradiction['pairs']}",
                             f"table/scores/{condition}.json",
                             "score.by_class.contradiction.recalled/pairs")
            overall = record(prov, unit, num(score["overall"]["pair_recall"]),
                             f"table/scores/{condition}.json",
                             "score.overall.pair_recall", "two decimals")
            precision = record(prov, unit, num(score["overall"]["adjudicated_precision"]),
                               f"table/scores/{condition}.json",
                               "score.overall.adjudicated_precision", "two decimals")
            specificity = record(prov, unit, num(score["overall"]["hard_negative_specificity"]),
                                 f"table/scores/{condition}.json",
                                 "score.overall.hard_negative_specificity", "two decimals")
            row_calls = record(prov, unit, str(calls), "table/summary.json",
                               f"conditions.{condition}.model_calls")
            main = " class=\"main\"" if condition == "full_context" else ""
            tag = " · main path" if condition == "full_context" else ""
            rows.append(
                f"<tr{main}><td><span class=\"cond\">{label}</span>"
                f"<span class=\"tag\">{tag}</span></td>"
                f"<td class=\"num\">{contrad}</td><td class=\"num\">{overall}</td>"
                f"<td class=\"num\">{precision}</td><td class=\"num\">{specificity}</td>"
                f"<td class=\"num\">{row_calls}</td></tr>")
        subtitle = (f"{case_id} · {keyed} keyed pairs · "
                    f"{positive} positive · {negatives} hard negatives")
        table_page = page("ablation-table.html", "ablation-table.html", {
            "title": f"Ablation · {case_id}",
            "subtitle": html.escape(subtitle),
            "model": html.escape(record(prov, unit, table_manifest["model"]["name"],
                                        "table/manifest.json", "model.name")),
            "rows": "\n          ".join(rows),
            "source": "source: table/summary.json · table/scores/*.json",
            "date": html.escape(record(prov, unit, table_manifest["date"],
                                       "table/manifest.json", "date")),
        })
        shoot(f"{base}/demo/out/pages/ablation-table.html", OUT / "post" / "screenshot-3-ablation.png", port)

        # ---- post screenshot 1: graph capture -----------------------------
        (OUT / "post" / "screenshot-1-graph.png").write_bytes(
            (OUT / "img" / "graph-capture.png").read_bytes())

        # ---- beat pages ---------------------------------------------------
        total = len(beats)
        frame_paths = []
        for index, beat in enumerate(rendered_beats, 1):
            name = f"beat-{index:02d}-{beat['id']}"
            unit = f"pages/{name}.html"
            raw = beats[index - 1]
            caption = render_text(raw["on_screen"], manifest, prov, unit)
            if caption != beat["on_screen"]:
                raise SystemExit(f"{unit}: beat caption drifted")
            secondary = (render_text(raw["secondary"], manifest, prov, unit)
                         if raw.get("secondary") else beat["secondary"])
            position = record(prov, unit, f"{index} / {total}", "demo/beats.yaml",
                              f"beats[{index - 1}]", "beat position, 1-based")
            context = {
                "title": html.escape(beat["id"]),
                "index": str(index),
                "total": str(total),
                "position": position,
                "kicker": html.escape(BEAT_LABELS.get(beat["visual"], beat["visual"])),
                "caption": html.escape(caption),
                "secondary": html.escape(secondary),
                "footer_left": "contextmaxxing competition · document intelligence",
                "footer_right": "rendered from the frozen ledger",
            }
            if beat["visual"] in ("edge_focus", "verdict_click"):
                shot = ("../img/graph-capture.png" if beat["visual"] == "edge_focus"
                        else "../img/graph-verdict-click.png")
                context["shot"] = shot
                beat_page = page("beat-media.html", f"{name}.html", context)
            else:
                beat_page = page("beat.html", f"{name}.html", context)
            frame = OUT / "frames" / f"{name}.png"
            shoot(f"{base}/demo/out/pages/{beat_page.name}", frame, port)
            frame_paths.append(frame)
    finally:
        httpd.shutdown()

    # ---- replay page and video frame list ---------------------------------
    replay_beats = []
    for index, (raw, beat, path) in enumerate(zip(beats, rendered_beats, frame_paths)):
        title = (render_text(raw["on_screen"], manifest, prov, "replay.html")
                 if index == 0 else beat["on_screen"])
        if title != beat["on_screen"]:
            raise SystemExit("replay.html: beat caption drifted")
        replay_beats.append({"src": f"frames/{path.name}", "title": title})
    position = record(prov, "replay.html", f"1 / {len(replay_beats)}", "demo/beats.yaml",
                      "beats", "initial position, 1-based")
    replay = string.Template((TEMPLATES / "replay.html").read_text(encoding="utf-8")).substitute(
        title="Cross-Examine · 7-beat replay",
        first_src=replay_beats[0]["src"],
        first_title=html.escape(replay_beats[0]["title"]),
        position=position,
        project="Cross-Examine",
        beats_json=json.dumps(replay_beats, ensure_ascii=False),
    )
    (OUT / "replay.html").write_text(replay, encoding="utf-8", newline="\n")

    lines = []
    for path in frame_paths:
        lines.append(f"file '../frames/{path.name}'")
        lines.append(f"duration {BEAT_SECONDS}")
    lines.append(f"file '../frames/{frame_paths[-1].name}'")
    (OUT / "video" / "frames.txt").write_text("\n".join(lines) + "\n",
                                             encoding="utf-8", newline="\n")
    total_seconds = BEAT_SECONDS * len(frame_paths)
    encode = (
        "ffmpeg -y -f concat -safe 0 -i demo/out/video/frames.txt "
        f"-t {total_seconds} "
        f"-vf \"fps={FPS},fade=t=in:st=0:d=0.6,"
        f"fade=t=out:st={total_seconds - 0.6:g}:d=0.6,format=yuv420p\" "
        "-c:v libx264 -crf 18 -movflags +faststart "
        "demo/out/video/cross-examine-demo.mp4"
    )
    (OUT / "video" / "encode.sh").write_text("#!/usr/bin/env bash\n" + encode + "\n",
                                            encoding="utf-8", newline="\n")

    (OUT / "provenance.json").write_text(
        json.dumps(prov.as_dict(), indent=2) + "\n", encoding="utf-8", newline="\n")

    print(f"rendered {len(frame_paths)} beat frames, 3 post screenshots, "
          f"post/alt/pitch and replay into {OUT}")
    print("encode the video with:")
    print("  " + encode)
    return 0


# --------------------------------------------------------------------------
# verify
# --------------------------------------------------------------------------

def visible_text(markup):
    markup = re.sub(r"<script\b.*?</script>", " ", markup, flags=re.S | re.I)
    markup = re.sub(r"<style\b.*?</style>", " ", markup, flags=re.S | re.I)
    return html.unescape(re.sub(r"<[^>]+>", " ", markup))


def digit_runs(text):
    return {match.group() for match in DIGITS.finditer(text)}


def verify():
    errors = []

    def fail(message):
        errors.append(message)

    saved = read_json(OUT / "manifest.json")
    fresh = build_manifest()
    if saved != fresh:
        fail("manifest.json does not match a fresh derivation from the sources")

    provenance = read_json(OUT / "provenance.json")["units"]
    for unit, entries in provenance.items():
        path = OUT / unit
        if not path.exists():
            fail(f"{unit}: missing output")
            continue
        text = path.read_text(encoding="utf-8")
        if unit.endswith(".html"):
            text = visible_text(text)
        allowed = set()
        for entry in entries:
            value = entry["value"]
            if value not in text:
                fail(f"{unit}: recorded value {value!r} not found in the output")
            allowed |= digit_runs(value)
        stray = digit_runs(text) - allowed
        if stray:
            fail(f"{unit}: digit runs without provenance: {sorted(stray)}")

    required = [
        "post/screenshot-1-graph.png", "post/screenshot-2-ledger.png",
        "post/screenshot-3-ablation.png",
        "alt/1.txt", "alt/2.txt", "alt/3.txt",
        "post.txt", "pitch.txt", "replay.html",
        "video/cross-examine-demo.mp4",
    ]
    for name in required:
        if not (OUT / name).exists():
            fail(f"missing artifact demo/out/{name}")

    beats = parse_beats(DEMO / "beats.yaml")
    frames = sorted((OUT / "frames").glob("beat-*.png"))
    expected = [f"beat-{index:02d}-{beat['id']}.png" for index, beat in enumerate(beats, 1)]
    if [frame.name for frame in frames] != expected:
        fail(f"beat frames out of order: {[f.name for f in frames]} != {expected}")

    mp4 = OUT / "video" / "cross-examine-demo.mp4"
    if mp4.exists() and mp4.stat().st_size < 10_000:
        fail("video mp4 looks empty")

    httpd, port = serve()
    try:
        dom = dump_dom(f"http://127.0.0.1:{port}/graph/index.html"
                       "?graph=full-context&capture=1&selftest=1")
        if "SELFTEST PASS" not in dom:
            fail("graph viewer self-test did not pass in capture mode")
    finally:
        httpd.shutdown()

    if check_templates.main() != 0:
        fail("demo/check_templates.py is not green")

    if errors:
        print(f"VERIFY FAIL ({len(errors)} errors)")
        for error in errors:
            print(" -", error)
        return 1
    print(f"VERIFY OK: {len(provenance)} provenance units, "
          f"{len(frames)} beat frames in order, all artifacts present, templates green")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--verify", action="store_true", help="verify instead of render")
    args = parser.parse_args(argv)
    return verify() if args.verify else render()


if __name__ == "__main__":
    sys.exit(main())
