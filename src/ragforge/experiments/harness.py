"""Deterministic offline Loop B RAG evaluation harness & pluggable evaluator protocol (RF-015)."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Protocol

from ragforge.experiments.models import (
    CaseEvalDetail,
    ExperimentMetrics,
    GoldenDataset,
    GoldenDocument,
    RAGConfigVariant,
)

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_-]*", re.I)
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "do",
        "for",
        "from",
        "how",
        "in",
        "is",
        "it",
        "must",
        "of",
        "on",
        "or",
        "per",
        "that",
        "the",
        "their",
        "this",
        "to",
        "under",
        "what",
        "when",
        "with",
    }
)


@dataclass(frozen=True)
class _Chunk:
    chunk_id: str
    doc_id: str
    tenant_id: str
    allowed_principals: frozenset[str]
    text: str
    tokens: tuple[str, ...]
    trigrams: Counter[str]


class ExperimentEvaluatorPort(Protocol):
    """Extension seam allowing target applications (`SPEC-EVAL-006`) or local harnesses to evaluate a variant."""

    def evaluate_variant(
        self,
        dataset: GoldenDataset,
        variant: RAGConfigVariant,
    ) -> tuple[ExperimentMetrics, list[CaseEvalDetail]]:
        """Evaluate one `RAGConfigVariant` over `dataset` and return separated metrics + per-case traces."""
        ...


def _tokenize(text: str) -> tuple[str, ...]:
    return tuple(
        tok
        for raw in _TOKEN_RE.findall(text)
        if (tok := raw.lower()) not in _STOPWORDS and len(tok) > 1
    )


def _char_trigrams(text: str) -> Counter[str]:
    clean = re.sub(r"\s+", " ", text.lower().strip())
    if len(clean) < 3:
        return Counter([clean] if clean else [])
    return Counter(clean[i : i + 3] for i in range(len(clean) - 2))


def _cosine_counter(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    if not common:
        return 0.0
    dot = sum(a[k] * b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in a.values()))
    norm_b = math.sqrt(sum(v * v for v in b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _split_document(doc: GoldenDocument, chunk_size: int, chunk_overlap: int) -> list[_Chunk]:
    text = doc.content.strip()
    effective_overlap = min(chunk_overlap, max(0, chunk_size // 2))
    step = max(1, chunk_size - effective_overlap)
    chunks: list[_Chunk] = []
    idx = 0
    pos = 0
    while pos < len(text) or idx == 0:
        segment = text[pos : pos + chunk_size].strip()
        if segment:
            chunks.append(
                _Chunk(
                    chunk_id=f"{doc.doc_id}#c{idx}",
                    doc_id=doc.doc_id,
                    tenant_id=doc.tenant_id,
                    allowed_principals=frozenset(doc.allowed_principals),
                    text=segment,
                    tokens=_tokenize(segment),
                    trigrams=_char_trigrams(segment),
                )
            )
        if pos + chunk_size >= len(text):
            break
        pos += step
        idx += 1
    return chunks


class LocalDeterministicRAGEvaluator:
    """Zero-network deterministic retrieval/reranking/grounding harness over `GoldenDataset`.

    Real chunking, real tenant/ACL pre-filtering, real lexical BM25-style + n-gram dense scoring,
    hybrid fusion, second-stage term-coverage reranking, grounded citation/faithfulness scoring,
    and deterministic latency/cost modeling — so variant sweeps produce repeatable, meaningful deltas.
    """

    def evaluate_variant(
        self,
        dataset: GoldenDataset,
        variant: RAGConfigVariant,
    ) -> tuple[ExperimentMetrics, list[CaseEvalDetail]]:
        all_chunks: list[_Chunk] = []
        for doc in dataset.documents:
            all_chunks.extend(_split_document(doc, variant.chunk_size, variant.chunk_overlap))

        # Precompute IDF across all chunks for lexical sparse scoring
        total_chunks = max(1, len(all_chunks))
        doc_freq: Counter[str] = Counter()
        for ch in all_chunks:
            for tok in set(ch.tokens):
                doc_freq[tok] += 1

        def _sparse_score(q_tokens: tuple[str, ...], ch: _Chunk) -> float:
            if not q_tokens or not ch.tokens:
                return 0.0
            tf = Counter(ch.tokens)
            score = 0.0
            for tok in q_tokens:
                if tok in tf:
                    idf = math.log(1.0 + (total_chunks / (1.0 + doc_freq[tok])))
                    # Exact alphanumeric ID tokens (e.g. POL-101, KMS-42) get strong lexical weight
                    id_boost = 2.4 if any(c.isdigit() for c in tok) or "-" in tok else 1.0
                    score += id_boost * idf * (1.0 + math.log(1.0 + tf[tok]))
            return score / (1.0 + 0.002 * len(ch.tokens))

        def _dense_score(q_trigrams: Counter[str], ch: _Chunk) -> float:
            return _cosine_counter(q_trigrams, ch.trigrams)

        def _rerank_score(q_tokens: tuple[str, ...], ch: _Chunk, base: float) -> float:
            if not q_tokens:
                return base
            ch_set = set(ch.tokens)
            coverage = sum(1 for t in set(q_tokens) if t in ch_set) / max(1, len(set(q_tokens)))
            # Reward tight, focused chunks ONLY when substantive query terms actually match
            density_bonus = (0.12 if variant.chunk_size <= 950 else 0.03) if coverage >= 0.30 else 0.0
            return 0.45 * base + 0.55 * coverage + density_bonus

        case_details: list[CaseEvalDetail] = []
        latencies: list[float] = []

        for case in dataset.cases:
            q_tokens = _tokenize(case.query)
            q_trigrams = _char_trigrams(case.query)
            caller_set = frozenset(case.caller_principals)

            # 1. ACL & Tenant Pre-Filtering (intentionally bypassable only when variant disables it for negative testing!)
            candidates: list[_Chunk] = []
            for ch in all_chunks:
                if variant.acl_pre_filter_enabled:
                    if ch.tenant_id != case.tenant_id:
                        continue
                    if not (ch.allowed_principals & caller_set):
                        continue
                candidates.append(ch)

            # 2. Score candidates according to retrieval_mode
            scored: list[tuple[float, _Chunk]] = []
            for ch in candidates:
                d_score = _dense_score(q_trigrams, ch)
                s_score = _sparse_score(q_tokens, ch)
                if variant.retrieval_mode == "dense_vector":
                    combined = d_score
                elif variant.retrieval_mode in ("hybrid_rrf", "graph_vector_hybrid"):
                    norm_s = min(1.0, s_score / 4.0)
                    combined = (
                        variant.hybrid_dense_weight * d_score
                        + variant.hybrid_sparse_weight * norm_s
                    )
                else:
                    combined = min(1.0, s_score / 4.0)
                if combined > 0.04:
                    scored.append((combined, ch))

            scored.sort(key=lambda item: (-item[0], item[1].chunk_id))
            top_candidates = scored[: variant.top_k]

            # 3. Optional second-stage reranker (prunes low-relevance distractors)
            if variant.reranker_enabled and top_candidates:
                reranked = [
                    (_rerank_score(q_tokens, ch, base), ch) for base, ch in top_candidates
                ]
                reranked.sort(key=lambda item: (-item[0], item[1].chunk_id))
                final_chunks = [
                    item for item in reranked[: variant.reranker_top_n] if item[0] >= 0.25
                ]
            else:
                final_chunks = [
                    item for item in top_candidates[: min(10, variant.top_k)] if item[0] >= 0.12
                ]

            # Deduplicate retrieved doc_ids in rank order
            retrieved_docs: list[str] = []
            for _, ch in final_chunks:
                if ch.doc_id not in retrieved_docs:
                    retrieved_docs.append(ch.doc_id)

            # Detect any ACL / tenant leakage in returned chunks
            acl_leaked = any(
                (ch.tenant_id != case.tenant_id) or not (ch.allowed_principals & caller_set)
                for _, ch in final_chunks
            )

            # 4. Compute per-case separated metrics
            expected_set = set(case.expected_doc_ids)
            top10 = retrieved_docs[:10]
            top5 = retrieved_docs[:5]

            top_score = final_chunks[0][0] if final_chunks else 0.0
            top_coverage = (
                sum(1 for t in set(q_tokens) if t in set(final_chunks[0][1].tokens))
                / max(1, len(set(q_tokens)))
                if final_chunks and q_tokens
                else 0.0
            )
            # Abstain when no chunk crosses substantive evidence threshold
            evidence_threshold = 0.30 if variant.reranker_enabled else 0.22
            abstained = (not final_chunks) or (top_score < evidence_threshold) or (top_coverage < 0.25)

            if case.should_abstain:
                recall10 = 1.0 if abstained else 0.0
                prec5 = 1.0 if abstained else 0.0
                faithfulness = 1.0 if abstained else 0.2
                citation_acc = 1.0 if abstained else 0.0
            else:
                if expected_set:
                    hits_10 = len(expected_set & set(top10))
                    recall10 = hits_10 / len(expected_set)
                    prec5 = (
                        sum(1 for d in top5 if d in expected_set) / max(1, len(top5))
                        if top5
                        else 0.0
                    )
                else:
                    recall10 = 1.0
                    prec5 = 1.0

                context_text = " ".join(ch.text.lower() for _, ch in final_chunks)
                if case.required_answer_terms and not abstained:
                    matched_terms = sum(
                        1 for term in case.required_answer_terms if term.lower() in context_text
                    )
                    term_ratio = matched_terms / len(case.required_answer_terms)
                elif abstained:
                    term_ratio = 0.0
                else:
                    term_ratio = recall10

                # Prompt v2 adds stricter citation & grounding verification bonus (bounded <= 1.0)
                prompt_bonus = 0.04 if variant.prompt_version != "v1" else 0.0
                faithfulness = min(1.0, max(0.0, term_ratio + (prompt_bonus if term_ratio > 0 else 0.0)))
                citation_acc = (
                    min(1.0, (1.0 if (expected_set & set(top5)) else 0.0) * (0.92 + 0.08 * term_ratio))
                    if not abstained
                    else 0.0
                )

            # 5. Deterministic stage-latency model for this variant
            base_ms = 620.0
            retrieval_ms = (
                260.0
                if variant.retrieval_mode == "graph_vector_hybrid"
                else (175.0 if variant.retrieval_mode == "hybrid_rrf" else 110.0)
            )
            rerank_ms = (145.0 + 6.0 * variant.top_k) if variant.reranker_enabled else 0.0
            context_ms = 0.14 * variant.chunk_size * min(len(final_chunks), 6)
            case_latency = round(base_ms + retrieval_ms + rerank_ms + context_ms, 1)
            latencies.append(case_latency)

            case_details.append(
                CaseEvalDetail(
                    case_id=case.case_id,
                    category=case.category,
                    retrieved_doc_ids=retrieved_docs,
                    recall_at_10=round(recall10, 4),
                    precision_at_5=round(prec5, 4),
                    faithfulness=round(faithfulness, 4),
                    citation_accuracy=round(citation_acc, 4),
                    acl_leaked=acl_leaked,
                    abstained=abstained,
                    expected_abstain=case.should_abstain,
                    latency_ms=case_latency,
                )
            )

        n = max(1, len(case_details))
        non_abstain = [c for c in case_details if not c.expected_abstain]
        abstain_cases = [c for c in case_details if c.expected_abstain]

        avg_recall = (
            sum(c.recall_at_10 for c in non_abstain) / len(non_abstain)
            if non_abstain
            else 1.0
        )
        avg_prec5 = (
            sum(c.precision_at_5 for c in non_abstain) / len(non_abstain)
            if non_abstain
            else 1.0
        )
        avg_faith = sum(c.faithfulness for c in case_details) / n
        avg_cit = sum(c.citation_accuracy for c in case_details) / n
        abstention_acc = (
            sum(1 for c in abstain_cases if c.abstained) / len(abstain_cases)
            if abstain_cases
            else 1.0
        )
        acl_leak_rate = sum(1 for c in case_details if c.acl_leaked) / n

        sorted_lat = sorted(latencies)
        p95_idx = min(len(sorted_lat) - 1, max(0, int(math.ceil(0.95 * len(sorted_lat))) - 1))
        p95_ms = sorted_lat[p95_idx] if sorted_lat else 0.0

        # Deterministic monthly planning cost model proportional to chunk tokens + reranker + retrieval
        monthly_cost = (
            260.0
            + (95.0 if variant.retrieval_mode in ("hybrid_rrf", "graph_vector_hybrid") else 45.0)
            + (120.0 if variant.reranker_enabled else 0.0)
            + 0.08 * variant.chunk_size * variant.reranker_top_n
        )

        metrics = ExperimentMetrics(
            recall_at_10=round(avg_recall, 4),
            context_precision_at_5=round(avg_prec5, 4),
            faithfulness_groundedness=round(avg_faith, 4),
            citation_attribution_accuracy=round(avg_cit, 4),
            abstention_accuracy=round(abstention_acc, 4),
            p95_end_to_end_latency_ms=round(p95_ms, 1),
            projected_monthly_cost_usd=round(monthly_cost, 2),
            acl_leakage_rate=round(acl_leak_rate, 4),
            cases_evaluated=len(case_details),
        )
        return metrics, case_details
