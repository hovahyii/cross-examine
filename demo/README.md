# demo/

Judged strings for the video, the X post and the entry-form pitch, plus the
checks that keep them honest. Nothing here is hand-typed: every number is a
placeholder filled from the manifest generated from the frozen table.

## Namespaces

One manifest, two namespaces:

- `demo.*` is a dev-split case. Only `beats.yaml` may reference it.
- `test.*` is the test set. Only `post.template.txt`, `alt.template.txt` and
  `pitch.yaml` may reference it.

The video shows a dev case; the table and the post show test numbers. A
template that mixes namespaces fails CI, and the ledger beat prints
`case: {split}/{case_id}` on screen so a viewer can tell which is which.

## Rules enforced by `check_templates.py`

1. No literal digits in `beats.yaml`, `post.template.txt`, `alt.template.txt`
   or `pitch.yaml`. Words and placeholders only.
2. Namespace rule above; every placeholder must be dotted (`demo.x` or `test.x`).
3. Every placeholder resolves against `fixtures/manifest.worst.json`.
4. The pitch fits the form's 500-character limit at every drop rung, using
   worst-case manifest values, and the invariant clauses survive every rung.
5. The post fits X's weighted length at the strict bound (280): a URL counts as
   23 characters and CJK counts double, so a post that passes here passes any
   account.
6. The project name fits the form's 100-character cap.

Run:

```bash
python3 demo/check_templates.py
```

After an intentional template change, refresh the pitch goldens:

```bash
python3 demo/check_templates.py --update-golden
```

and review the diff before committing.

## Files

| File | Role |
|---|---|
| `beats.yaml` | Video beat sheet, `demo.*` only, no timing (timing lives in `storyboard.md`) |
| `post.template.txt` | X post 1: hook, repo link, tag, hashtags |
| `alt.template.txt` | Alt text for the three post images |
| `pitch.yaml` | Form pitch clauses with invariant flags and an explicit drop order |
| `name.txt` | `projectName` field value (provisional until Hovah confirms) |
| `selection.md` | Pre-registration template for the demo trap pair, filled before the first run |
| `check_templates.py` | The checks above |
| `fixtures/manifest.worst.json` | Worst-case manifest values (max context, longest URL) |
| `fixtures/pitch_golden_r*.txt` | Golden output per drop rung |

## Renderer contract

The renderer emits a provenance map `token -> placeholder key` alongside every
rendered string (captions, alt text, image text). CI asserts the map, not the
string: value matching is a heuristic and fails when the two namespaces share a
number, provenance is a proof.

The graph screenshot is captured in `capture` mode, with counts, badges and
edge labels hidden, so the only digits in the post come from the generated
ledger card. The ledger card is rendered from `ledger/*.json`, never
screenshotted.
