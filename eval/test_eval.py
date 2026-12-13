#!/usr/bin/env python3
"""Offline tests for the eval harness: retrieval, scoring, agentic protocol.

No network, no API key, no test-split model runs.

  python3 eval/test_eval.py
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _sub in ("detect", "prompt", "eval"):
    sys.path.insert(0, str(ROOT / _sub))

import build_prompt  # noqa: E402
import retrieval  # noqa: E402
import run_condition  # noqa: E402
import score as scorer  # noqa: E402


class PromptTest(unittest.TestCase):
    def test_render_matches_committed_prompt(self):
        """The shared renderer must reproduce prompt/out/dev-001.input.txt byte for byte."""
        clauses, docs = build_prompt.load_split("dev")
        template = (ROOT / "prompt" / "template.txt").read_text(encoding="utf-8")
        committed = (ROOT / "prompt" / "out" / "dev-001.input.txt").read_text(encoding="utf-8")
        self.assertEqual(build_prompt.render_prompt(clauses, docs, template), committed)


class RetrievalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clauses, cls.docs = build_prompt.load_split("dev")

    def test_chunks_are_clause_level_with_ten_percent_overlap(self):
        chunks = retrieval.chunk_spans(self.clauses, self.docs)
        self.assertEqual(len(chunks), len(self.clauses))
        for chunk, clause in zip(chunks, self.clauses):
            doc = self.docs[clause["doc_id"]]
            length = clause["span"]["end"] - clause["span"]["start"]
            margin = int(round(length * 0.10))
            start = max(0, clause["span"]["start"] - margin)
            end = min(len(doc), clause["span"]["end"] + margin)
            self.assertEqual(chunk["clause_id"], clause["clause_id"])
            self.assertEqual(chunk["text"], doc[start:end])

    def test_top_k_selects_exactly_k_unique_clauses(self):
        for k in (5, 20):
            selected, trace = retrieval.select_top_k(self.clauses, self.docs, k)
            self.assertEqual(len(selected), k)
            self.assertEqual(len(set(selected)), k)
            self.assertEqual([t["rank"] for t in trace], list(range(1, k + 1)))
            self.assertEqual({t["clause_id"] for t in trace},
                             {self.clauses[i]["clause_id"] for i in selected})

    def test_top_k_is_deterministic(self):
        first, _ = retrieval.select_top_k(self.clauses, self.docs, 5)
        second, _ = retrieval.select_top_k(self.clauses, self.docs, 5)
        self.assertEqual(first, second)

    def test_k_larger_than_corpus_is_capped(self):
        selected, _ = retrieval.select_top_k(self.clauses, self.docs, 10_000)
        self.assertEqual(len(selected), len(self.clauses))

    def test_retriever_query(self):
        retriever = retrieval.Retriever(self.clauses, self.docs)
        hits = retriever.query("maintenance notice business days", 5)
        self.assertEqual(len(hits), 5)
        self.assertEqual(len({h["clause_id"] for h in hits}), 5)
        self.assertEqual(hits, retriever.query("maintenance notice business days", 5))


def claim(claim_id, clause_id, span):
    return {"claim_id": claim_id, "clause_id": clause_id, "span": span}


class ScoreTest(unittest.TestCase):
    CLAUSES = {
        "aaaa:0-10": {"clause_id": "aaaa:0-10", "doc_id": "d1",
                      "span": {"start": 0, "end": 10}},
        "aaaa:20-30": {"clause_id": "aaaa:20-30", "doc_id": "d1",
                       "span": {"start": 20, "end": 30}},
        "aaaa:40-50": {"clause_id": "aaaa:40-50", "doc_id": "d1",
                       "span": {"start": 40, "end": 50}},
        "bbbb:0-10": {"clause_id": "bbbb:0-10", "doc_id": "d2",
                      "span": {"start": 0, "end": 10}},
    }
    KEY = {
        "key_version": "1.0.0", "split": "dev",
        "pairs": [
            {"pair_id": "T1", "class": "contradiction", "stratum": "trap_disjoint_vocab",
             "expected_edge": "contradiction",
             "a": {"clause_id": "aaaa:0-10"}, "b": {"clause_id": "aaaa:20-30"}},
            {"pair_id": "H1", "class": "hard_negative", "stratum": "equal_value",
             "expected_edge": "none",
             "a": {"clause_id": "aaaa:40-50"}, "b": {"clause_id": "bbbb:0-10"}},
        ],
    }

    @staticmethod
    def graph(claims, edges):
        return {"schema_version": "1.1.0", "case_id": "dev-001",
                "claims": claims, "edges": edges}

    def test_perfect_contradiction(self):
        graph = self.graph(
            [claim("c-0001", "aaaa:0-10", {"start": 0, "end": 10}),
             claim("c-0002", "aaaa:20-30", {"start": 20, "end": 30})],
            [{"edge_id": "e-0001", "a_claim": "c-0001", "b_claim": "c-0002",
              "type": "contradiction"}])
        result = scorer.score_graph(graph, self.KEY, self.CLAUSES)
        self.assertEqual(result["overall"]["pair_recall"], 1.0)
        self.assertEqual(result["overall"]["adjudicated_precision"], 1.0)
        self.assertEqual(result["overall"]["citation_accuracy"], 1.0)
        self.assertEqual(result["overall"]["hard_negative_specificity"], 1.0)
        self.assertEqual(result["by_stratum"]["trap_disjoint_vocab"]["pair_recall"], 1.0)

    def test_wrong_type_keeps_pair_recall_but_fails_precision(self):
        graph = self.graph(
            [claim("c-0001", "aaaa:0-10", {"start": 0, "end": 10}),
             claim("c-0002", "aaaa:20-30", {"start": 20, "end": 30})],
            [{"edge_id": "e-0001", "a_claim": "c-0001", "b_claim": "c-0002",
              "type": "precedence"}])
        result = scorer.score_graph(graph, self.KEY, self.CLAUSES)
        self.assertEqual(result["overall"]["pair_recall"], 1.0)
        self.assertEqual(result["overall"]["pair_recall_type_matched"], 0.0)
        self.assertEqual(result["overall"]["adjudicated_precision"], 0.0)

    def test_bad_span_fails_citation_accuracy(self):
        graph = self.graph(
            [claim("c-0001", "aaaa:0-10", {"start": 0, "end": 11}),
             claim("c-0002", "aaaa:20-30", {"start": 20, "end": 30})],
            [{"edge_id": "e-0001", "a_claim": "c-0001", "b_claim": "c-0002",
              "type": "contradiction"}])
        result = scorer.score_graph(graph, self.KEY, self.CLAUSES)
        self.assertEqual(result["overall"]["citation_accuracy"], 0.0)
        self.assertEqual(result["overall"]["adjudicated_precision"], 1.0)

    def test_hard_negative_false_positive(self):
        graph = self.graph(
            [claim("c-0001", "aaaa:40-50", {"start": 40, "end": 50}),
             claim("c-0002", "bbbb:0-10", {"start": 0, "end": 10})],
            [{"edge_id": "e-0001", "a_claim": "c-0001", "b_claim": "c-0002",
              "type": "contradiction"}])
        result = scorer.score_graph(graph, self.KEY, self.CLAUSES)
        self.assertEqual(result["overall"]["hard_negative_specificity"], 0.0)
        self.assertEqual(result["overall"]["adjudicated_precision"], 0.0)
        self.assertEqual(result["false_positive_pairs"], ["H1"])

    def test_pair_matching_is_order_insensitive(self):
        graph = self.graph(
            [claim("c-0001", "aaaa:20-30", {"start": 20, "end": 30}),
             claim("c-0002", "aaaa:0-10", {"start": 0, "end": 10})],
            [{"edge_id": "e-0001", "a_claim": "c-0001", "b_claim": "c-0002",
              "type": "contradiction"}])
        result = scorer.score_graph(graph, self.KEY, self.CLAUSES)
        self.assertEqual(result["overall"]["pair_recall"], 1.0)

    def test_empty_graph_scores_zero_recall(self):
        result = scorer.score_graph(self.graph([], []), self.KEY, self.CLAUSES)
        self.assertEqual(result["overall"]["pair_recall"], 0.0)
        self.assertIsNone(result["overall"]["adjudicated_precision"])


class AgenticProtocolTest(unittest.TestCase):
    def test_query_cap_is_ten(self):
        self.assertEqual(run_condition.MAX_QUERIES, 10)
        self.assertEqual(run_condition.plan_queries(["q"] * 12, 0), ["q"] * 10)
        self.assertEqual(run_condition.plan_queries(["q"] * 12, 9), ["q"])
        self.assertEqual(run_condition.plan_queries(["q"] * 12, 10), [])

    def test_parse_search_action(self):
        action = run_condition.parse_action('{"action": "search", "queries": ["a", " b "]}')
        self.assertEqual(action["action"], "search")
        self.assertEqual(action["queries"], ["a", "b"])

    def test_parse_fenced_answer(self):
        action = run_condition.parse_action('```json\n{"action": "answer"}\n```')
        self.assertEqual(action["action"], "answer")

    def test_prose_is_treated_as_answer(self):
        action = run_condition.parse_action("I think these two clauses conflict.")
        self.assertEqual(action["action"], "answer")
        self.assertFalse(action["parsed"])

    def test_committed_test_split_passes_the_gate(self):
        self.assertIsNone(run_condition.test_commitment_problem())

    def test_tampered_test_key_is_refused(self):
        source = ROOT / "corpus" / "test"
        with tempfile.TemporaryDirectory() as tmp:
            split = Path(tmp)
            shutil.copy(source / "commitment.txt", split / "commitment.txt")
            shutil.copy(source / "clauses.jsonl", split / "clauses.jsonl")
            key = json.loads((source / "dev_key.json").read_text(encoding="utf-8"))
            key["pairs"][0]["note"] = "tampered after pre-registration"
            (split / "dev_key.json").write_text(json.dumps(key), encoding="utf-8")
            problem = run_condition.test_commitment_problem(split)
        self.assertIn("key_sha256 mismatch", problem)


if __name__ == "__main__":
    unittest.main(verbosity=2)
