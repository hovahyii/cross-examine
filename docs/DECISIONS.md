# Decision log (v0.1)

Frozen spec decisions from the design thread. New entries append; nothing is
rewritten silently.

## Entry

- Competition: The Contextmaxxing Competition, Subquadratic.
- Deadline: Dec 15, 2026, 11:59pm PT = **Dec 16, 2026, 3:59pm MYT**.
- Entry: contradiction graph + retrieval ablation.
- Category framing: Document Intelligence (the form has no category field;
  every entry is considered for every category it fits).
- Lead entrant: Hovah (prize is paid in full to the lead entrant only).
- Posting account: Hovah's own public X account.

## Core claims

- Exactly **one Savant HTTP call per case** in the main path. Local parsing,
  validation and graph rendering are not model calls.
- No silent retries: if JSON fails validation and we retry, `model_calls`
  becomes 2 and the case is disclosed as such.
- Contradiction detection has no query, so retrieval baselines are answering a
  narrower task by construction. The trap pairs are the empirical proof.

## Method

- Retrieval baseline is best-effort, not a strawman: same model, same prompt,
  same schema; only context assembly changes. Clause-level chunks, 10%
  overlap, reranker, top-5 and top-20 reported separately, plus an agentic
  multi-hop variant bounded at 10 queries.
- Metrics pre-registered: trap-stratum pair recall + adjudicated precision.
- Dev/test split with a hashed key commitment before any test run.
- Every number shown on screen or in the post is rendered from the frozen
  table/manifest, never typed by hand.

## Repo and submission

- Public repo: **https://github.com/hovahyii/cross-examine** (pushed `a257afb`;
  `.gitattributes` normalization `046b08f`). This is the form's `repoUrl` value.
- Public repo until winners are announced; README explains Savant usage.
- Two-phase hashing: `submission/frozen.sha256` (intent) and
  `submission/receipt.sha256` (read-back DOM values + post URL + confirmation).
- No edits after publishing the X post; corrections go in a reply.
- Post 1 carries the hook, three screenshots, repo link, @subquadratic and both
  hashtags; reply 1 carries the video.

## Open

- Name: Cross-Examine vs Contradiction Map.
- Corpus: authored CC0 core vs sourced public documents.
- SubQ API key and token ceiling.
