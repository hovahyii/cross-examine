# Submission checklist

Rules-mapped. Each line is verified against the actual artifact, not from
memory. Source: https://subq.ai/contextmax/rules

## Entry requirements

- [ ] Project uses SubQ Savant via the SubQ API, OpenCode or Vercel.
- [ ] Public code repository, any license, public until winners are announced.
- [ ] README explains how the project uses Savant.
- [ ] X post from a public account containing: repo link, demo video or
      screenshots, @subquadratic tag, #BuiltWithSavant and #contest.
- [ ] Entry form at subq.ai/contextmax: name, email, country, project name,
      <=500-char description, repo URL, X post URL, eligibility checkbox.
- [ ] Entrant is 18+ and in an eligible country (Malaysia is eligible).

## Public remote (after the window)

- [ ] Create the public remote under Hovah's account; proposed repo name
      `cross-examine` (rename if the project name changes).
- [ ] LICENSE present at the repo root before the first push.
- [ ] `git ls-remote <remote>` verifies the remote before any push (do not
      discover a bad remote through a hanging push).
- [ ] If the credential helper stalls, bypass it for the push.
- [x] Push `main`; record the public repo URL for the form.
      Value: https://github.com/hovahyii/cross-examine
- [x] Clone test at `046b08f`: fresh clone of the public repo rebuilds the
      corpus byte-identically (`git status --porcelain` empty) and
      `validate_key.py` prints `VALID`; `git ls-files --eol` shows `i/lf w/lf`
      with `attr/text=auto eol=lf`.

## Pre-submission

- [ ] `submission/frozen.sha256` committed over post text, images, alt text,
      form field values, and the email draft (post URL still a placeholder).
- [ ] Post text measured with X's weighted counting (URL = 23 chars).
- [ ] Post images generated from `demo/out/`, hashes verified, never retyped.
- [ ] Contingency email drafted (`submission/contingency-email.md`).
- [ ] Form fields rehearsed from frozen files; paste, never retype.

## Ceremony (two irreversible steps)

1. Fill every form field that can be known in advance.
2. Read back all fields from the DOM and compare byte-for-byte.
3. Publish the X post.
4. Paste only the post URL into the form; read back again.
5. Submit; capture the confirmation screenshot.
6. `submission/receipt.sha256` over read-back DOM values, post URL, and the
   confirmation screenshot hash.

If `postUrl`, `repoUrl`, `country` or eligibility is wrong after submission:
email press@subq.ai before the deadline with the contingency draft.

## Repo compliance

- [ ] LICENSE at repo root.
- [ ] THIRD_PARTY.md generated from lock files, with each dependency license.
- [ ] No copyleft dependency forces the repo license.
- [ ] Corpus CC0 text committed; lock file `redistribute` flags machine-checked.
