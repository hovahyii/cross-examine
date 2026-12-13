#!/usr/bin/env python3
"""Best-effort lexical retrieval for the ablation conditions. Stdlib only.

Design (pre-registered in eval/README.md and docs/DECISIONS.md):

- Chunks are clause-level: one chunk per clause. The *scoring* text of a
  chunk is the clause text extended by 10% of its length on each side
  (clamped to the document), so adjacent chunks overlap by 10%. The prompt
  always renders the exact clause text and span, never the overlap margin.
- First stage: BM25 over chunk texts (k1=1.5, b=0.75), one query per chunk
  (leave-one-out: a chunk never retrieves itself).
- Reranker: a second lexical stage over candidate pairs, combining
  symmetric normalised BM25 with an idf-weighted token cosine.
- top-k selects exactly k clauses: a clause's score is its best reranked
  pair score, ties broken by summed BM25 then index order.

Nothing here calls the network; the runners in eval/run_condition.py do
that through detect/client.py.
"""
import math
import re
from collections import Counter

TOKEN_RE = re.compile(r"[a-z0-9]+")
CLAUSE_MARK_RE = re.compile(r"^\d+\.\d+\s*")
# Same stopword set as corpus/dev/build_index.py: the metric must not treat
# boilerplate as content.
STOPWORDS = frozenset(
    "a an and any are as at be before by each every for from in into is it its "
    "may no not of on only or shall that the their this to under with within "
    "during after least".split()
)

OVERLAP = 0.10          # chunk overlap, as a fraction of the clause length
BM25_K1 = 1.5
BM25_B = 0.75
NEIGHBOR_M = 20         # first-stage neighbours per chunk forming candidate pairs


def content_tokens(text):
    """Lowercased content tokens; the leading section marker is structure."""
    body = CLAUSE_MARK_RE.sub("", text)
    return [t for t in TOKEN_RE.findall(body.lower()) if t not in STOPWORDS]


def chunk_spans(clauses, docs, overlap=OVERLAP):
    """Clause-level chunks with 10% overlap on each side, clamped to the doc."""
    chunks = []
    for clause in clauses:
        doc = docs[clause["doc_id"]]
        start, end = clause["span"]["start"], clause["span"]["end"]
        margin = int(round((end - start) * overlap))
        lo = max(0, start - margin)
        hi = min(len(doc), end + margin)
        chunks.append({
            "clause_id": clause["clause_id"],
            "doc_id": clause["doc_id"],
            "span": clause["span"],
            "text": doc[lo:hi],
        })
    return chunks


class BM25:
    """Okapi BM25 over a fixed list of tokenised documents."""

    def __init__(self, doc_tokens, k1=BM25_K1, b=BM25_B):
        self.k1 = k1
        self.b = b
        self.docs = doc_tokens
        self.n = len(doc_tokens)
        self.avgdl = (sum(len(d) for d in doc_tokens) / self.n) if self.n else 0.0
        self.tf = [Counter(d) for d in doc_tokens]
        df = Counter()
        for tokens in doc_tokens:
            for term in set(tokens):
                df[term] += 1
        self.idf = {
            term: math.log(1 + (self.n - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }

    def scores(self, query_tokens):
        query = Counter(query_tokens)
        out = []
        for index in range(self.n):
            dl = len(self.docs[index])
            denom_norm = self.k1 * (1 - self.b + self.b * dl / self.avgdl) if self.avgdl else 0.0
            score = 0.0
            for term in query:
                freq = self.tf[index].get(term)
                if not freq:
                    continue
                score += self.idf.get(term, 0.0) * (
                    freq * (self.k1 + 1) / (freq + denom_norm)
                )
            out.append(score)
        return out


def idf_cosine(tokens_a, tokens_b, idf):
    """idf-weighted cosine of two token multisets (a reranker signal)."""
    set_a, set_b = set(tokens_a), set(tokens_b)
    shared = set_a & set_b
    if not shared:
        return 0.0
    num = sum(idf.get(term, 0.0) for term in shared)
    norm_a = math.sqrt(sum(idf.get(term, 0.0) ** 2 for term in set_a))
    norm_b = math.sqrt(sum(idf.get(term, 0.0) ** 2 for term in set_b))
    if not norm_a or not norm_b:
        return 0.0
    return num / (norm_a * norm_b)


def rank_clauses(clauses, docs, neighbor_m=NEIGHBOR_M):
    """Score every clause by its best reranked candidate pair.

    Returns (ranking, scores, pairs) where ranking is a list of clause
    indexes best-first and pairs maps a clause index to its best partner.
    """
    chunks = chunk_spans(clauses, docs)
    tokens = [content_tokens(chunk["text"]) for chunk in chunks]
    bm25 = BM25(tokens)
    n = len(chunks)

    matrix = []
    for i in range(n):
        row = bm25.scores(tokens[i])
        row[i] = 0.0
        matrix.append(row)
    max_bm25 = max((max(row) for row in matrix), default=0.0) or 1.0

    candidates = set()
    for i in range(n):
        order = sorted(range(n), key=lambda j: (-matrix[i][j], j))[:neighbor_m]
        for j in order:
            if j != i:
                candidates.add((min(i, j), max(i, j)))

    best = [0.0] * n
    best_pair = [None] * n
    pair_scores = {}
    for i, j in sorted(candidates):
        score = (0.5 * (matrix[i][j] + matrix[j][i]) / max_bm25
                 + idf_cosine(tokens[i], tokens[j], bm25.idf))
        pair_scores[(i, j)] = score
        for a, b in ((i, j), (j, i)):
            if score > best[a]:
                best[a] = score
                best_pair[a] = (i, j)

    bm25_sum = [sum(row) for row in matrix]
    ranking = sorted(range(n), key=lambda i: (-best[i], -bm25_sum[i], i))
    return ranking, {"pair_score": best, "best_pair": best_pair,
                     "bm25_sum": bm25_sum, "pair_scores": pair_scores,
                     "chunks": chunks}


def select_top_k(clauses, docs, k, neighbor_m=NEIGHBOR_M):
    """The top-k clause indexes, with a trace for the run record."""
    ranking, info = rank_clauses(clauses, docs, neighbor_m)
    selected = ranking[:max(0, min(k, len(ranking)))]
    trace = []
    for rank, index in enumerate(selected, 1):
        trace.append({
            "rank": rank,
            "clause_id": clauses[index]["clause_id"],
            "pair_score": round(info["pair_score"][index], 6),
            "bm25_sum": round(info["bm25_sum"][index], 6),
            "best_pair": [clauses[p]["clause_id"] for p in info["best_pair"][index]]
                         if info["best_pair"][index] else None,
        })
    return selected, trace


class Retriever:
    """Query interface used by the agentic condition (top-k per query)."""

    def __init__(self, clauses, docs):
        self.clauses = clauses
        self.chunks = chunk_spans(clauses, docs)
        self.tokens = [content_tokens(chunk["text"]) for chunk in self.chunks]
        self.bm25 = BM25(self.tokens)

    def query(self, text, k=5):
        query_tokens = content_tokens(text)
        scores = self.bm25.scores(query_tokens) if query_tokens else [0.0] * len(self.chunks)
        order = sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:k]
        return [{
            "clause_id": self.clauses[i]["clause_id"],
            "score": round(scores[i], 6),
        } for i in order]
