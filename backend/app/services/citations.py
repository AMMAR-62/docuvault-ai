"""Exact Citation Validation & Anti-Hallucination Post-Processor."""

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Set, Tuple

# Matches citations like [Doc Name, p.2] or [Q4 Scanned Vendor Invoice Ledger, p.1]
CITATION_PATTERN = re.compile(r"\[([^\[\],]+?),\s*p\.(\d+)\]")


@dataclass
class CitationValidationResult:
    cleaned_answer: str
    valid_citations: List[Dict[str, Any]]
    stripped_citations: List[str]


def validate_and_prune_citations(
    answer: str,
    retrieved_chunks: List[Dict[str, Any]],
) -> CitationValidationResult:
    """
    Post-process LLM output to strip any `[Doc Name, p.X]` citation not present
    in the actually retrieved context chunks (anti-hallucination guardrail).
    """
    allowed_pairs: Set[Tuple[str, int]] = set()
    chunk_lookup: Dict[Tuple[str, int], Dict[str, Any]] = {}

    for chunk in retrieved_chunks:
        doc_title = str(chunk.get("doc_title", "")).strip()
        page_num = int(chunk.get("page_number", 1))
        key = (doc_title.lower(), page_num)
        allowed_pairs.add(key)
        if key not in chunk_lookup:
            chunk_lookup[key] = chunk

    stripped: List[str] = []
    seen_valid_keys: Set[Tuple[str, int]] = set()
    valid_citations: List[Dict[str, Any]] = []

    def _replace(match: re.Match[str]) -> str:
        raw = match.group(0)
        cited_doc = match.group(1).strip()
        cited_page = int(match.group(2))
        key = (cited_doc.lower(), cited_page)

        if key not in allowed_pairs:
            stripped.append(raw)
            return ""

        if key not in seen_valid_keys:
            seen_valid_keys.add(key)
            chunk = chunk_lookup[key]
            valid_citations.append(
                {
                    "citation_label": f"[{chunk['doc_title']}, p.{cited_page}]",
                    "chunk_id": chunk["chunk_id"],
                    "doc_id": chunk["doc_id"],
                    "doc_title": chunk["doc_title"],
                    "page_number": cited_page,
                    "section_title": chunk.get("section_title", "General"),
                    "chunk_type": chunk.get("chunk_type", "text"),
                    "score": round(float(chunk.get("rerank_score", chunk.get("score", 0.0))), 4),
                    "content": chunk["content"],
                    "raw_markdown": chunk.get("raw_markdown", chunk["content"]),
                }
            )
        return raw

    cleaned = CITATION_PATTERN.sub(_replace, answer)
    # Clean up double spaces left by stripped citations
    cleaned = re.sub(r" {2,}", " ", cleaned).strip()

    return CitationValidationResult(
        cleaned_answer=cleaned,
        valid_citations=valid_citations,
        stripped_citations=stripped,
    )
