#!/usr/bin/env python3
"""Fetch 8 public-domain US Federal regulations from ecfr.gov and embed
24 enterprise compliance addendum clauses (12 pre-registered pairs) for the
Cross-Examine scale benchmark.

Stdlib only. Output files under corpus/scale/source/ are UTF-8/LF with
blank-line-separated numbered clauses matching build_index.py's parser rule.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

SPLIT_DIR = Path(__file__).resolve().parent
SOURCE_DIR = SPLIT_DIR / "source"

DOCS = [
    {
        "doc_num": 1,
        "doc_id": "d1",
        "filename": "d1_cfr45_part164_hipaa.txt",
        "title": "45 CFR Part 164 - HIPAA Security and Privacy (with Apex Cloud Addendum)",
        "url": "https://www.ecfr.gov/api/versioner/v1/full/2026-12-10/title-45.xml?part=164",
    },
    {
        "doc_num": 2,
        "doc_id": "d2",
        "filename": "d2_cfr32_part170_cmmc.txt",
        "title": "32 CFR Part 170 - DoD CMMC Cybersecurity (with Apex Cloud Addendum)",
        "url": "https://www.ecfr.gov/api/versioner/v1/full/2026-08-17/title-32.xml?part=170",
    },
    {
        "doc_num": 3,
        "doc_id": "d3",
        "filename": "d3_cfr12_part1016_regp.txt",
        "title": "12 CFR Part 1016 - CFPB Regulation P Privacy (with Apex Cloud Addendum)",
        "url": "https://www.ecfr.gov/api/versioner/v1/full/2026-12-10/title-12.xml?part=1016",
    },
    {
        "doc_num": 4,
        "doc_id": "d4",
        "filename": "d4_cfr17_part248_regsp.txt",
        "title": "17 CFR Part 248 - SEC Regulation S-P / S-ID (with Apex Cloud Addendum)",
        "url": "https://www.ecfr.gov/api/versioner/v1/full/2026-12-09/title-17.xml?part=248",
    },
    {
        "doc_num": 5,
        "doc_id": "d5",
        "filename": "d5_cfr48_part15_far15.txt",
        "title": "48 CFR Part 15 - FAR Contracting by Negotiation (with Apex Cloud Addendum)",
        "url": "https://www.ecfr.gov/api/versioner/v1/full/2026-11-19/title-48.xml?part=15",
    },
    {
        "doc_num": 6,
        "doc_id": "d6",
        "filename": "d6_cfr48_part27_far27.txt",
        "title": "48 CFR Part 27 - FAR Patents, Data, and Copyrights (with Apex Cloud Addendum)",
        "url": "https://www.ecfr.gov/api/versioner/v1/full/2026-11-19/title-48.xml?part=27",
    },
    {
        "doc_num": 7,
        "doc_id": "d7",
        "filename": "d7_cfr16_part314_safeguards.txt",
        "title": "16 CFR Part 314 - FTC Safeguards Rule (with Apex Cloud Addendum)",
        "url": "https://www.ecfr.gov/api/versioner/v1/full/2026-11-18/title-16.xml?part=314",
    },
    {
        "doc_num": 8,
        "doc_id": "d8",
        "filename": "d8_cfr48_part31_far31.txt",
        "title": "48 CFR Part 31 - FAR Contract Cost Principles (with Apex Cloud Addendum)",
        "url": "https://www.ecfr.gov/api/versioner/v1/full/2026-11-19/title-48.xml?part=31",
    },
]

# 24 enterprise compliance addendum clauses (3 per document, placed near 20%, 50%, 80%).
ADDENDA = {
    "d1": [
        ("T1_a", 0.20, "Records Deletion Rule: Apex Cloud shall purge obsolete customer records within fourteen days after account closure."),
        ("C5_a", 0.50, "Apex Cloud Addendum - Audit Trail Retention: Security audit logs for tenant systems shall be retained in immutable storage for 365 days."),
        ("HN3_a", 0.72, "Apex Cloud Addendum - Severity-2 Target: Supplier shall acknowledge severity-two operational tickets within 72 hours."),
        ("P1_a", 0.88, "Apex Cloud Addendum - Standard Maintenance Window: Routine platform maintenance is scheduled on Sundays between 02:00 and 04:00 UTC."),
    ],
    "d2": [
        ("T2_a", 0.22, "Cryptographic Rotation Policy: All cryptographic keys protecting production workloads must be replaced every ninety calendar days."),
        ("C6_a", 0.52, "Apex Cloud Addendum - Privileged Access: Engineers must authenticate with hardware multi-factor tokens for every privileged console session without exception."),
        ("HN3_b", 0.82, "Apex Cloud Addendum - Severity-2 SLA: Supplier must acknowledge severity-two operational tickets within three calendar days."),
    ],
    "d3": [
        ("T3_a", 0.25, "Sub-processor Telemetry Rule: External sub-processors may process regulated telemetry without prior written customer approval."),
        ("HN1_a", 0.75, "Apex Cloud Addendum - Staging Backups: Non-production staging sandbox snapshots are refreshed weekly without cross-region replication."),
    ],
    "d4": [
        ("T1_b", 0.20, "Archive Retention Mandate: Retired client files must remain archived for seven years following relationship termination."),
        ("HN1_b", 0.55, "Apex Cloud Addendum - Production Backups: Production tenant database snapshots are executed nightly with encrypted cross-region replication."),
        ("P2_a", 0.85, "Apex Cloud Addendum - Data Protection Precedence: Notwithstanding general commercial audit timelines in Document 6, the Data Protection Exhibit in Document 4 governs and takes precedence for privacy compliance audits."),
    ],
    "d5": [
        ("C4_a", 0.20, "Apex Cloud Addendum - Incident Notice: Confirmed critical security incidents shall be reported to Customer within twenty-four hours of detection."),
        ("C6_b", 0.50, "Apex Cloud Addendum - VPN Console Access: Hardware multi-factor authentication is optional for engineers accessing privileged consoles over the corporate VPN."),
        ("HN2_a", 0.80, "Apex Cloud Addendum - Retired 2023 Key Rule: Under the retired 2023 draft policy (superseded in full by the current 2026 Security Schedule), annual key review was permitted."),
    ],
    "d6": [
        ("T2_b", 0.22, "Encryption Secret Longevity: Live platform encryption secrets remain valid indefinitely unless an active intrusion occurs."),
        ("HN2_b", 0.55, "Apex Cloud Addendum - Active 2026 Key Review: Under the active 2026 Security Schedule, administrative access and key-custody reviews are conducted quarterly."),
        ("P2_b", 0.85, "Apex Cloud Addendum - General Audit Schedule: General commercial contract audits are scheduled once per fiscal year with sixty days advance notice."),
    ],
    "d7": [
        ("C4_b", 0.25, "Apex Cloud Addendum - Security Escalation: Confirmed critical security incidents must be reported to Customer within fourteen business days of initial triage."),
        ("C5_b", 0.55, "Apex Cloud Addendum - Log Storage Window: Security audit logs for tenant systems are retained on a 30-day rolling window before automatic overwrite."),
        ("HN4_a", 0.85, "Apex Cloud Addendum - Availability Target: Monthly control-plane availability target is committed at 99.9%."),
    ],
    "d8": [
        ("T3_b", 0.20, "Vendor Log Restriction: Third-party vendors are strictly forbidden from handling protected logs absent explicit advance client consent."),
        ("HN4_b", 0.55, "Apex Cloud Addendum - Q3 Telemetry Report: Q3 measured control-plane availability reached 99.94% across all production zones."),
        ("P1_b", 0.85, "Apex Cloud Addendum - Master Precedence Clause: Notwithstanding the standard maintenance window in Document 1, emergency security patching schedules in the Master Compliance Addendum take precedence and supersede Document 1."),
    ],
}

PAIR_DEFS = [
    ("T1", "contradiction", "trap_disjoint_vocab", "contradiction", "high", "T1_a", "T1_b",
     "Fourteen-day record purge vs seven-year file archive: zero shared content tokens."),
    ("T2", "contradiction", "trap_disjoint_vocab", "contradiction", "high", "T2_a", "T2_b",
     "Ninety-day cryptographic key replacement vs indefinite secret validity: zero shared content tokens."),
    ("T3", "contradiction", "trap_disjoint_vocab", "contradiction", "high", "T3_a", "T3_b",
     "Sub-processors processing telemetry without approval vs third-party vendors forbidden from handling logs absent consent: zero shared content tokens."),
    ("C4", "contradiction", "numeric_mismatch", "contradiction", "high", "C4_a", "C4_b",
     "Critical security incident reporting within 24 hours vs 14 business days."),
    ("C5", "contradiction", "temporal", "contradiction", "medium", "C5_a", "C5_b",
     "Security audit log retention for 365 days immutable vs 30-day rolling overwrite."),
    ("C6", "contradiction", "obligation", "contradiction", "high", "C6_a", "C6_b",
     "Mandatory hardware MFA without exception vs optional MFA over corporate VPN."),
    ("HN1", "hard_negative", "different_entity", "none", "none", "HN1_a", "HN1_b",
     "Staging sandbox weekly backups vs production cluster nightly backups: different environments."),
    ("HN2", "hard_negative", "superseded", "none", "none", "HN2_a", "HN2_b",
     "Retired 2023 annual rule explicitly superseded by active 2026 quarterly review."),
    ("HN3", "hard_negative", "equal_value", "none", "none", "HN3_a", "HN3_b",
     "72 hours vs three calendar days for severity-two acknowledgment: equivalent duration."),
    ("HN4", "hard_negative", "target_vs_measurement", "none", "none", "HN4_a", "HN4_b",
     "99.9% monthly target vs 99.94% Q3 measured availability: compatible."),
    ("P1", "precedence_only", "precedence", "precedence", "medium", "P1_a", "P1_b",
     "Master Compliance Addendum patching schedule overrides Document 1 maintenance window."),
    ("P2", "precedence_only", "precedence", "precedence", "medium", "P2_a", "P2_b",
     "Document 4 Data Protection Exhibit takes precedence over Document 6 general audit schedule."),
]


def fetch_xml(url: str) -> bytes:
    proc = subprocess.run(
        ["curl.exe", "-sS", "--compressed", "-L", "--max-time", "45", url],
        capture_output=True,
    )
    if proc.returncode != 0 or not proc.stdout.strip().startswith(b"<"):
        raise RuntimeError(f"Failed fetching {url}: rc={proc.returncode} err={proc.stderr.decode('utf-8', 'replace')}")
    return proc.stdout


def extract_sections(xml_bytes: bytes) -> list[str]:
    root = ET.fromstring(xml_bytes)
    sections = []
    for elem in root.iter():
        if elem.tag != "DIV8":
            continue
        text = " ".join("".join(elem.itertext()).split())
        # Collapse blank lines/whitespace into clean single-paragraph statutory clauses.
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) >= 40:
            sections.append(text)
    if not sections:
        raise RuntimeError("No DIV8 sections extracted from eCFR XML")
    return sections


def main() -> int:
    SOURCE_DIR.mkdir(parents=True, exist_ok=True)
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    tag_refs: dict[str, str] = {}
    fetch_meta = []

    for doc in DOCS:
        xml_bytes = fetch_xml(doc["url"])
        sections = extract_sections(xml_bytes)
        n_base = len(sections)

        # Insert addendum blocks at requested fractional positions (descending index so offsets stay exact).
        inserts = sorted(
            [(max(1, min(n_base - 1, int(round(frac * n_base)))), tag, body)
             for tag, frac, body in ADDENDA[doc["doc_id"]]],
            key=lambda x: x[0],
        )
        combined: list[tuple[str | None, str]] = [(None, s) for s in sections]
        offset = 0
        for pos, tag, body in inserts:
            combined.insert(pos + offset, (tag, body))
            offset += 1

        blocks = [doc["title"]]
        for ordinal, (tag, text) in enumerate(combined, 1):
            clause_line = f"{doc['doc_num']}.{ordinal} {text}"
            blocks.append(clause_line)
            if tag is not None:
                tag_refs[tag] = f"{doc['doc_id']}#{ordinal}"

        out_text = "\n\n".join(blocks) + "\n"
        out_path = SOURCE_DIR / doc["filename"]
        out_path.write_text(out_text, encoding="utf-8", newline="\n")
        fetch_meta.append({
            "doc_id": doc["doc_id"],
            "source_url": doc["url"],
            "fetched_at": fetched_at,
            "clauses": len(combined),
            "chars": len(out_text),
        })
        print(f"{doc['doc_id']} ({doc['filename']}): clauses={len(combined)} chars={len(out_text)} est_toks={len(out_text)//4}")

    pairs = []
    for pair_id, cls, stratum, expected_edge, severity, tag_a, tag_b, note in PAIR_DEFS:
        pairs.append({
            "pair_id": pair_id,
            "class": cls,
            "stratum": stratum,
            "expected_edge": expected_edge,
            "severity": severity,
            "a": tag_refs[tag_a],
            "b": tag_refs[tag_b],
            "note": note,
        })

    (SPLIT_DIR / "pairs_spec.json").write_text(
        json.dumps({"parser_version": "1.0.0", "pairs": pairs}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (SPLIT_DIR / "fetch_meta.json").write_text(
        json.dumps(fetch_meta, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Wrote {len(DOCS)} docs and {len(pairs)} pairs into {SPLIT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
