# Third-party notices

Inventory of every third-party component this repository uses or can invoke.
The runtime code is stdlib-only; there is one optional package dependency,
declared in `requirements-dev.txt`. `scripts/check_third_party.py` verifies
this document against the actual imports and the corpus lock files.

## Package dependencies

| Name | Version | License | Scope | Used by |
| --- | --- | --- | --- | --- |
| `jsonschema` | `>=4.20` (`requirements-dev.txt`) | MIT | optional dev/test tool | `detect/check_schemas.py` |

Nothing third-party is vendored: no package source is committed to this
repository. `detect/check_schemas.py` prints `SKIP` and exits with status 2
when `jsonschema` is not installed, so the stdlib validators remain the only
hard requirement.

Python itself and its standard library (PSF-2.0) are the runtime. Every import
outside the table above resolves to the standard library or to a module in
this repository.

## External services

| Service | Version | License / terms | Scope |
| --- | --- | --- | --- |
| SubQ Savant API | model id recorded in `table/manifest.json` | SubQ terms of service; not redistributed | inference for the main path and the ablations |

The API is called at runtime only. No SubQ code, weights or data are
distributed in this repository.

## Corpus text

- Authored corpus documents in `corpus/dev/source/` and
  `corpus/test/source/`: CC0-1.0, dedicated in `corpus/LICENSE`.
- `corpus/dev/lock.json` and `corpus/test/lock.json` hold one entry per
  document with `license`, `redistribute` and the document SHA-256. Every
  entry is CC0-1.0 with `redistribute: true`; the checker confirms each
  committed file matches its hash. A `redistribute: false` entry would require
  the document to be absent from the repository and fetched only by script.

## Frontend

`graph/` is plain HTML, CSS and JavaScript: no libraries, no build step and no
external requests. The only assets are local files.

## Root license

The repository is MIT-licensed (`LICENSE`). That is compatible with every
component above: the corpus is CC0 (public-domain dedication), `jsonschema`
is MIT, and the Python standard library is PSF-2.0. No copyleft dependency
constrains the choice.

<!-- deps:begin -->
```json
{
  "dependencies": [
    {
      "name": "jsonschema",
      "version": ">=4.20",
      "license": "MIT",
      "scope": "optional-dev",
      "used_by": "detect/check_schemas.py"
    }
  ]
}
```
<!-- deps:end -->
