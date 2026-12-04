"""Effective-Date Hybrid RAG (BM25 + Dense Vector + RRF + Pairwise Reranker) & Naive Baseline."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from src.config import settings
from src.models import CoveragePolicy, EvidenceSnippet, PolicyClause, RetrievedClause

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[./-][a-z0-9]+)?")
_CLINICAL_SECTIONS = (
    "PATIENT HEADER",
    "CLINICAL SUMMARY",
    "PRIOR TREATMENTS",
    "IMAGING",
    "DIAGNOSTICS",
    "LABS",
    "VITALS",
    "PHYSICAL EXAM",
    "CLEARANCE",
    "ASSESSMENT",
    "PLAN",
)

# Domain synonym expansion for dense semantic projection
_MEDICAL_CONCEPTS: dict[str, tuple[str, ...]] = {
    "lumbar_mri": ("lumbar", "spine", "mri", "72148", "radiculopathy", "sciatica", "physical", "therapy", "radiograph", "neurological", "cauda"),
    "ra_biologic": ("rheumatoid", "arthritis", "adalimumab", "j0135", "dmard", "csdmard", "methotrexate", "tuberculosis", "quantiferon", "hepatitis", "das28"),
    "cardiac_cath": ("cardiac", "catheterization", "93458", "angina", "ccs", "stress", "ischemia", "ecg", "creatinine", "egfr", "coronary"),
    "cpap_osa": ("cpap", "e0601", "sleep", "apnea", "ahi", "psg", "hsat", "epworth", "ess", "somnolence", "polysomnography"),
    "bariatric": ("bariatric", "sleeve", "gastrectomy", "43775", "bmi", "obesity", "weight", "psychological", "dietitian"),
    "asthma_biologic": ("asthma", "dupilumab", "j0591", "eosinophil", "eosinophils", "ics", "laba", "exacerbation", "steroid", "corticosteroid"),
}


def tokenize(text: str) -> list[str]:
    """Lowercase clinical tokenizer preserving CPT/HCPCS codes and units."""
    return _TOKEN_RE.findall(text.lower())


def embed_text(text: str, dim: int = 256) -> np.ndarray:
    """Deterministic dense embedding combining word/char-trigram hashing + medical concept axes.

    Produces L2-normalized dense vectors in R^dim without external API calls,
    capturing both lexical morphology and clinical domain semantics.
    """
    vec = np.zeros(dim, dtype=np.float32)
    tokens = tokenize(text)
    if not tokens:
        return vec

    # Reserve last 12 dimensions for clinical concept axes
    hash_dim = dim - 12

    for tok in tokens:
        h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).hexdigest(), 16)
        idx = h % hash_dim
        sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
        vec[idx] += sign * 1.5

        # Character trigrams for morphological similarity (e.g. eosinophil/eosinophilic)
        padded = f"<{tok}>"
        for i in range(max(0, len(padded) - 2)):
            tri = padded[i : i + 3]
            th = int(hashlib.blake2b(tri.encode("utf-8"), digest_size=8).hexdigest(), 16)
            tidx = th % hash_dim
            tsign = 1.0 if ((th >> 8) & 1) == 0 else -1.0
            vec[tidx] += tsign * 0.35

    token_set = set(tokens)
    for c_idx, (_, keywords) in enumerate(_MEDICAL_CONCEPTS.items()):
        overlap = sum(1 for kw in keywords if kw in token_set)
        if overlap:
            vec[hash_dim + c_idx * 2] += float(overlap) * 2.5
            vec[hash_dim + c_idx * 2 + 1] += math.sqrt(float(overlap)) * 1.5

    norm = float(np.linalg.norm(vec))
    if norm > 1e-9:
        vec /= norm
    return vec


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom < 1e-9:
        return 0.0
    return float(np.dot(a, b) / denom)


def _date_in_range(service_date: str, start: str, end: str) -> bool:
    return start <= service_date <= end


class PolicyRepository:
    """In-memory repository of effective-dated CMS-style coverage policies and clauses."""

    def __init__(self, policies_path: Path | None = None) -> None:
        path = policies_path or settings.policies_path
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        self.policies: list[CoveragePolicy] = [CoveragePolicy.model_validate(item) for item in raw]
        self.policies_by_id: dict[str, CoveragePolicy] = {p.policy_id: p for p in self.policies}
        self.all_clauses: list[PolicyClause] = [c for p in self.policies for c in p.clauses]
        self.clauses_by_key: dict[tuple[str, str], PolicyClause] = {
            (c.policy_id, c.clause_id): c for c in self.all_clauses
        }
        self.clauses_by_id: dict[str, PolicyClause] = {c.clause_id: c for c in self.all_clauses}

    def get_active_policy(self, procedure_code: str, service_date: str) -> CoveragePolicy | None:
        """Return the exact policy version active on `service_date` for `procedure_code`."""
        for policy in self.policies:
            if policy.procedure_code.upper() == procedure_code.upper() and _date_in_range(
                service_date, policy.effective_start, policy.effective_end
            ):
                return policy
        return None

    def get_clause(self, policy_id: str, clause_id: str) -> PolicyClause | None:
        return self.clauses_by_key.get((policy_id, clause_id))

    def get_policy_clauses(self, policy_id: str) -> list[PolicyClause]:
        policy = self.policies_by_id.get(policy_id)
        return list(policy.clauses) if policy else []


class HybridPolicyRetriever:
    """Effective-date-filtered Hybrid RAG: BM25 + Dense Vector + RRF + Pairwise Reranker."""

    def __init__(self, repo: PolicyRepository) -> None:
        self.repo = repo
        self._clause_docs: list[str] = [self._clause_doc(c) for c in repo.all_clauses]
        self._clause_tokens: list[list[str]] = [tokenize(d) for d in self._clause_docs]
        self._clause_embeddings: np.ndarray = np.vstack(
            [embed_text(d) for d in self._clause_docs]
        )
        self._bm25_all = BM25Okapi(self._clause_tokens)

    @staticmethod
    def _clause_doc(c: PolicyClause) -> str:
        return (
            f"{c.procedure_code} {c.procedure_name} {c.policy_id} {c.clause_id} "
            f"{c.criterion_key} {c.title} {c.text}"
        )

    def _pairwise_rerank(
        self,
        query: str,
        procedure_code: str,
        clause: PolicyClause,
        rrf_score: float,
    ) -> float:
        """Cross-encoder-style pairwise interaction scoring over (query, clause)."""
        q_tokens = set(tokenize(query))
        c_tokens = set(tokenize(f"{clause.title} {clause.text} {clause.criterion_key}"))
        if not q_tokens or not c_tokens:
            return rrf_score

        # 1. Precision/recall harmonic overlap on informative tokens (len >= 3)
        q_info = {t for t in q_tokens if len(t) >= 3}
        c_info = {t for t in c_tokens if len(t) >= 3}
        inter = q_info & c_info
        overlap_ratio = len(inter) / max(1, min(len(q_info), len(c_info)))

        # 2. Exact title-term alignment
        title_tokens = {t for t in tokenize(clause.title) if len(t) >= 3}
        title_hit = len(q_info & title_tokens) / max(1, len(title_tokens))

        # 3. Procedure code & required-clause prior
        proc_boost = 0.25 if clause.procedure_code.upper() == procedure_code.upper() else 0.0
        req_boost = 0.08 if clause.required else 0.0

        score = (
            0.42 * min(1.0, rrf_score * 20.0)
            + 0.25 * overlap_ratio
            + 0.15 * title_hit
            + proc_boost
            + req_boost
        )
        return round(min(1.0, score), 4)

    def search_policy_criteria(
        self,
        procedure_code: str,
        service_date: str,
        clinical_query: str,
        top_k: int = 5,
    ) -> list[RetrievedClause]:
        """Hybrid search strictly constrained to policy clauses active on `service_date`."""
        # Hard temporal + procedure filter BEFORE ranking (prevents version contamination!)
        eligible_indices = [
            i
            for i, c in enumerate(self.repo.all_clauses)
            if c.procedure_code.upper() == procedure_code.upper()
            and _date_in_range(service_date, c.effective_start, c.effective_end)
        ]
        if not eligible_indices:
            return []

        enriched_query = f"{procedure_code} {clinical_query}"
        q_tokens = tokenize(enriched_query)
        q_emb = embed_text(enriched_query)

        # BM25 lexical scores over full corpus, then sliced to eligible active-version clauses
        bm25_raw = self._bm25_all.get_scores(q_tokens)
        bm25_scores = {i: float(bm25_raw[i]) for i in eligible_indices}

        # Dense cosine similarity over eligible clauses
        dense_scores = {
            i: _cosine(q_emb, self._clause_embeddings[i]) for i in eligible_indices
        }

        # Reciprocal Rank Fusion (k = 60)
        bm25_ranked = sorted(eligible_indices, key=lambda i: bm25_scores[i], reverse=True)
        dense_ranked = sorted(eligible_indices, key=lambda i: dense_scores[i], reverse=True)
        bm25_rank = {idx: r + 1 for r, idx in enumerate(bm25_ranked)}
        dense_rank = {idx: r + 1 for r, idx in enumerate(dense_ranked)}

        k_rrf = 60.0
        results: list[RetrievedClause] = []
        for idx in eligible_indices:
            clause = self.repo.all_clauses[idx]
            rrf = (1.0 / (k_rrf + bm25_rank[idx])) + (1.0 / (k_rrf + dense_rank[idx]))
            rerank = self._pairwise_rerank(enriched_query, procedure_code, clause, rrf)
            results.append(
                RetrievedClause(
                    clause=clause,
                    bm25_score=round(bm25_scores[idx], 4),
                    dense_score=round(dense_scores[idx], 4),
                    rrf_score=round(rrf, 5),
                    rerank_score=rerank,
                    effective_date_matched=True,
                )
            )

        results.sort(key=lambda r: (r.rerank_score, r.clause.clause_id), reverse=True)
        return results[:top_k]


class NaiveVectorRetriever:
    """Naive single-pass vector RAG baseline (NO effective-date filter, NO BM25, NO reranker).

    Used in the 50-case evaluation suite to benchmark against Effective-Date Hybrid RAG + LangGraph.
    """

    def __init__(self, repo: PolicyRepository) -> None:
        self.repo = repo
        self._clause_docs = [
            f"{c.procedure_code} {c.procedure_name} {c.title} {c.text}" for c in repo.all_clauses
        ]
        self._clause_embeddings = np.vstack([embed_text(d) for d in self._clause_docs])

    def search_top_k(
        self,
        procedure_code: str,
        clinical_query: str,
        service_date: str,
        top_k: int = 3,
    ) -> list[RetrievedClause]:
        """Pure dense cosine similarity across ALL policy versions without date filtering."""
        q_emb = embed_text(f"{procedure_code} {clinical_query}")
        scored: list[tuple[int, float]] = []
        for i, c in enumerate(self.repo.all_clauses):
            sim = _cosine(q_emb, self._clause_embeddings[i])
            # Naive systems often prefer newer/longer amended text slightly due to "Effective ... 2025" tokens
            scored.append((i, sim))

        scored.sort(key=lambda item: item[1], reverse=True)
        out: list[RetrievedClause] = []
        for idx, sim in scored[:top_k]:
            clause = self.repo.all_clauses[idx]
            matched = (
                clause.procedure_code.upper() == procedure_code.upper()
                and _date_in_range(service_date, clause.effective_start, clause.effective_end)
            )
            out.append(
                RetrievedClause(
                    clause=clause,
                    bm25_score=0.0,
                    dense_score=round(sim, 4),
                    rrf_score=round(sim, 4),
                    rerank_score=round(sim, 4),
                    effective_date_matched=matched,
                )
            )
        return out


def extract_evidence_snippets(redacted_notes: str) -> list[EvidenceSnippet]:
    """Segment redacted clinical notes into auditable sections with exact character span offsets."""
    snippets: list[EvidenceSnippet] = []
    lines = redacted_notes.splitlines(keepends=True)
    offset = 0
    current_section = "CLINICAL_NOTE"
    buf_start = 0
    buf_text: list[str] = []

    def flush(end_offset: int) -> None:
        text = "".join(buf_text).strip()
        if text:
            # Find exact start offset of stripped text inside original string
            raw_joined = "".join(buf_text)
            leading_ws = len(raw_joined) - len(raw_joined.lstrip())
            start_pos = buf_start + leading_ws
            end_pos = start_pos + len(text)
            snippets.append(
                EvidenceSnippet(
                    snippet_id=f"EV-{len(snippets) + 1:02d}",
                    section=current_section,
                    text=text,
                    span_start=start_pos,
                    span_end=end_pos,
                )
            )

    for line in lines:
        matched_section = None
        upper = line.strip().upper()
        for sec in _CLINICAL_SECTIONS:
            if upper.startswith((f"{sec}:", f"{sec} (")):
                matched_section = sec
                break

        if matched_section is not None:
            flush(offset)
            current_section = matched_section
            buf_start = offset
            buf_text = [line]
        else:
            if not buf_text:
                buf_start = offset
            buf_text.append(line)
        offset += len(line)

    flush(offset)
    return snippets


def find_matching_snippets(
    snippets: Iterable[EvidenceSnippet],
    keywords: Iterable[str],
) -> list[EvidenceSnippet]:
    """Return redacted evidence snippets matching any keyword (for citation grounding)."""
    kw_list = [k.lower() for k in keywords]
    matched = [
        s
        for s in snippets
        if s.section != "PATIENT HEADER"
        and any(k in s.text.lower() or k in s.section.lower() for k in kw_list)
    ]
    return matched
