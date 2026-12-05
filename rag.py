"""Simple PDF loader, BM25 retriever, and extractive answer builder (v1.1)."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterable

from pypdf import PdfReader

APPROVED_PDFS = (
    "02+Programs+and+Departments.pdf",
    "03+Academic+Processes.pdf",
    "09+Student+Welfare+policies.pdf",
)

# Cover pages and pure Table of Contents pages (skipped so bad TOC page numbers
# do not appear in search results or citations).
SKIP_PAGES: dict[str, set[int]] = {
    "02+Programs+and+Departments.pdf": {1, 2, 3},
    "03+Academic+Processes.pdf": {1, 2},
    "09+Student+Welfare+policies.pdf": {1, 2},
}

OUTDATED_WARNING = (
    "These reference PDFs appear to be from around 2022 (PDF metadata: April 2022). "
    "Policies, rules, intakes, and procedures may have changed—please verify current "
    "details with the institute or department."
)

STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "being", "by",
        "can", "could", "did", "do", "does", "for", "from", "had", "has",
        "have", "how", "i", "if", "in", "into", "is", "it", "its", "may",
        "me", "might", "my", "no", "not", "of", "on", "or", "our", "out",
        "should", "so", "some", "tell", "than", "that", "the", "their",
        "them", "then", "there", "these", "they", "this", "to", "us", "was",
        "we", "were", "what", "when", "where", "which", "who", "why", "will",
        "with", "would", "you", "your",
    }
)

# Running headers and footers present on every page of the three PDFs.
HEADER_RE = re.compile(
    r"^K\s+J\s+S\s+I\s+E\s+I\s+T\s+(?:DEPARTMENTS|ACADEMIC PROCESSES|STUDENT WELFARE\s*POLICIES)?$",
    re.IGNORECASE,
)
FOOTER_PAGE_RE = re.compile(r"^(?:2|3|9)-\d+$")
TOC_TAIL_RE = re.compile(r"^9\.(?:43|44|45)\s+.+\s+9-\d+$")
SECTION_NUM_ONLY_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?$")
SECTION_HEADER_RE = re.compile(r"^(\d+\.\d+(?:\.\d+)?)\s+([A-Za-z].+)$")
PRIVATE_BULLET_RE = re.compile(r"[\uf000-\uf0ff]+")

# Sub-headings inside sections used to break long pages into focused passages.
SUBHEADING_RE = re.compile(
    r"^(?:"
    r"Programme Highlights|Programme Objectives|Salient Features of the Programme|Courses Offered|"
    r"Vision|Mission|Objectives|Outcomes|Roles and Responsibilities|IoT Strategy|"
    r"Functions and Responsibilities(?: of [^:]+)?|Composition(?: of [^:]+)?|"
    r"Powers and duties of CWDC|Mechanism for Redressal of Grievances of Students and Staff|"
    r"Procedure for Redressal of Grievances|Functions|Responsibility for Redressal|"
    r"Short Term Goals|Long Term Goals|Following actions may be taken[^:]*"
    r")\s*:?$",
    re.IGNORECASE,
)

# These topics are not covered by the indexed academic and welfare documents.
# Abstain before generic terms like "rules" or "policy" can retrieve unrelated passages.
EXAM_POLICY_QUERY_TERMS = frozenset(
    {
        "atkt", "backlog", "cgpa", "ese", "exam", "examination", "grade",
        "grades", "grading", "kt", "passing", "revaluation", "sgpa",
    }
)

MAX_CHUNK_CHARS = 700


@dataclass(frozen=True)
class Chunk:
    """A focused section or sub-section text chunk tied to one exact PDF page."""

    chunk_id: int
    filename: str
    pdf_page: int
    printed_page: str | None
    section_title: str
    text: str

    @property
    def citation(self) -> str:
        if self.printed_page:
            return f"{self.filename}, Page {self.pdf_page} (printed {self.printed_page})"
        return f"{self.filename}, Page {self.pdf_page}"


@dataclass(frozen=True)
class SearchMatch:
    chunk: Chunk
    score: float
    matched_terms: tuple[str, ...]


@dataclass(frozen=True)
class AnswerPoint:
    """One concise answer fact associated with its supporting PDF page."""

    text: str
    citation: str
    filename: str
    pdf_page: int


@dataclass(frozen=True)
class FAQResponse:
    query: str
    found: bool
    message: str
    answer_points: tuple[AnswerPoint, ...]
    matches: tuple[SearchMatch, ...]
    outdated_warning: str | None
    conflict_notes: tuple[str, ...]


def _normalize_token(token: str) -> str:
    """Apply simple word-family and plural normalization."""
    if token.startswith("plagiar"):
        return "plagiarism"
    if token.startswith("eligib"):
        return "eligible"
    if token == "disciplinary":
        return "discipline"
    if len(token) > 4 and token.endswith("ies"):
        return f"{token[:-3]}y"
    if len(token) > 4 and token.endswith(("sses", "ches", "shes", "xes")):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokenization with simple normalization and stopword removal."""
    normalized_text = re.sub(r"\bm\s*\.\s*tech\b", "mtech", text.lower())
    normalized_text = re.sub(r"\bmaster\s+of\s+technology\b", "mtech", normalized_text)
    normalized_text = re.sub(r"\bb\s*\.\s*tech\b", "btech", normalized_text)
    normalized_text = re.sub(r"\bbachelor\s+of\s+technology\b", "btech", normalized_text)
    raw_tokens = re.findall(r"[a-z0-9]+", normalized_text)
    tokens: list[str] = []
    for raw in raw_tokens:
        if raw in STOPWORDS or len(raw) <= 1:
            continue
        norm = _normalize_token(raw)
        if norm not in STOPWORDS and len(norm) > 1:
            tokens.append(norm)
    return tokens


def _asks_for_course_list(query: str, query_terms: list[str]) -> bool:
    lowered_query = query.lower()
    return "course" in query_terms and (
        any(term in query_terms for term in ("offer", "offered", "list"))
        or bool(re.search(r"\b(?:what|which)\s+courses?\b", lowered_query))
    )


def _asks_for_duration(query: str, query_terms: list[str]) -> bool:
    return "duration" in query_terms or bool(re.search(r"\bhow\s+long\b", query.lower()))


def _asks_for_grievance_box_locations(query: str) -> bool:
    lowered_query = query.lower()
    return (
        "grievance" in lowered_query
        and any(term in lowered_query for term in ("complaint", "grievance"))
        and any(term in lowered_query for term in ("where", "drop", "location", "box"))
    )


def _asks_for_student_discipline_rules(query_terms: list[str]) -> bool:
    return "discipline" in query_terms and "rule" in query_terms


def _asks_for_festival_names(query_terms: list[str]) -> bool:
    return "festival" in query_terms and all(
        term in query_terms for term in ("sport", "cultural", "technical")
    )


def _build_discipline_answer_points(
    matches: list[SearchMatch],
) -> tuple[AnswerPoint, ...]:
    """Summarize only the conduct rules explicitly listed in section 3.3."""
    pages = {
        page: [
            match.chunk
            for match in matches
            if match.chunk.filename == "03+Academic+Processes.pdf"
            and match.chunk.pdf_page == page
            and match.chunk.section_title.startswith("3.3 DISCIPLINARY POLICY")
        ]
        for page in (13, 14)
    }

    def contains(page: int, pattern: str) -> bool:
        return any(
            re.search(pattern, chunk.text, re.IGNORECASE | re.DOTALL)
            for chunk in pages[page]
        )

    rule_specs = (
        (
            13,
            (
                "Students must attend lectures",
                "Students who do not submit term work",
                "Prolonged absence",
            ),
            "Attend scheduled lectures, practicals, and tutorials; complete required term work and avoid prolonged absences.",
        ),
        (
            13,
            ("Students should not get involved in ragging activities",),
            "Do not engage in ragging.",
        ),
        (
            13,
            ("clean and decent dress", "Identity Card"),
            "Wear clean, decent dress and keep your Identity Card with you on campus.",
        ),
        (
            14,
            (
                "Students should not cause any disturbance",
                "Students must not loiter on the floors",
                "Use of Mobile Telephones is strictly prohibited",
            ),
            "Do not disturb others or loiter during classes; do not use mobile phones in classrooms, laboratories, or the library.",
        ),
        (
            14,
            (
                "No student is allowed to display any Notice",
                "Outsiders are not permitted.*?prior permission",
                "All meetings, cultural programs.*?prior\\s+permission of the Principal",
            ),
            "Do not display notices or bring outsiders onto campus without prior permission; campus meetings and programs require teaching staff presence and the Principal's prior permission.",
        ),
        (
            14,
            (
                "Students must take proper care of the College property",
                "Smoking is strictly prohibited",
            ),
            "Take proper care of College property and do not smoke on campus.",
        ),
    )

    answer_points: list[AnswerPoint] = []
    for page, evidence_patterns, answer_text in rule_specs:
        if not all(contains(page, pattern) for pattern in evidence_patterns):
            return ()
        source = pages[page][0]
        answer_points.append(
            AnswerPoint(
                text=answer_text,
                citation=source.citation,
                filename=source.filename,
                pdf_page=source.pdf_page,
            )
        )
    return tuple(answer_points)


def _build_festival_answer_points(
    matches: list[SearchMatch],
) -> tuple[AnswerPoint, ...]:
    """Return only the three festival names, each tied to its source page."""
    festival_specs = (
        ("Sports festival: SCORE", 5, r"\bSCORE\b"),
        ("Cultural festival: SURGE", 5, r"\bSURGE\b"),
        ("Technical festival: RENAISSANCE", 12, r"\bRENAISSANCE\b"),
    )
    answer_points: list[AnswerPoint] = []
    for answer_text, page, evidence_pattern in festival_specs:
        source = next(
            (
                match.chunk
                for match in matches
                if match.chunk.filename == "09+Student+Welfare+policies.pdf"
                and match.chunk.pdf_page == page
                and re.search(evidence_pattern, match.chunk.text, re.IGNORECASE)
            ),
            None,
        )
        if source is None:
            return ()
        answer_points.append(
            AnswerPoint(
                text=answer_text,
                citation=source.citation,
                filename=source.filename,
                pdf_page=source.pdf_page,
            )
        )
    return tuple(answer_points)


def _clean_page_lines(filename: str, pdf_page: int, raw_text: str) -> tuple[str | None, list[str]]:
    """Strip running headers/footers, normalize bullets, and merge split section numbers."""
    printed_page: str | None = None
    cleaned: list[str] = []
    pending_section_num: str | None = None

    for raw_line in raw_text.splitlines():
        line = PRIVATE_BULLET_RE.sub("- ", raw_line)
        line = " ".join(line.split())
        if not line:
            continue
        if HEADER_RE.match(line):
            continue
        if line in {"STUDENT WELFARE", "POLICIES"}:
            continue
        if FOOTER_PAGE_RE.match(line):
            printed_page = line
            continue
        # Page 3 of 09 starts with 3 leftover TOC lines before the actual body text.
        if filename == "09+Student+Welfare+policies.pdf" and pdf_page == 3 and TOC_TAIL_RE.match(line):
            continue

        if SECTION_NUM_ONLY_RE.match(line):
            pending_section_num = line
            continue
        if pending_section_num is not None:
            line = f"{pending_section_num} {line}"
            pending_section_num = None

        cleaned.append(line)

    if pending_section_num is not None:
        cleaned.append(pending_section_num)

    return printed_page, cleaned


def _split_long_block(lines: list[str], max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split an oversized line block cleanly at sentence or bullet boundaries."""
    joined = "\n".join(lines).strip()
    if len(joined) <= max_chars:
        return [joined] if len(joined) >= 25 else []

    parts: list[str] = []
    current: list[str] = []
    current_len = 0

    for line in lines:
        is_bullet = bool(re.match(r"^(?:-|\*|\d+\)|\d+\.)\s+", line))
        prev_ends_sentence = bool(current and current[-1].rstrip().endswith((".", "!", "?")))
        should_split = current and (
            (current_len + len(line) + 1 > max_chars and (prev_ends_sentence or is_bullet))
            or (is_bullet and current_len > max_chars * 0.65)
            or current_len > max_chars * 1.25
        )
        if should_split:
            block = "\n".join(current).strip()
            if len(block) >= 25:
                parts.append(block)
            current = []
            current_len = 0
        current.append(line)
        current_len += len(line) + 1

    if current:
        block = "\n".join(current).strip()
        if len(block) >= 25:
            parts.append(block)

    return parts


def load_chunks(documents_dir: str | Path = "documents") -> list[Chunk]:
    """Load and chunk the approved PDFs into focused page-aware passages."""
    docs_path = Path(documents_dir)
    chunks: list[Chunk] = []
    chunk_id = 0

    for filename in APPROVED_PDFS:
        pdf_path = docs_path / filename
        if not pdf_path.exists():
            raise FileNotFoundError(f"Approved PDF not found: {pdf_path}")

        reader = PdfReader(str(pdf_path))
        current_section = filename.replace("+", " ").removesuffix(".pdf")

        for page_index, page in enumerate(reader.pages, start=1):
            if page_index in SKIP_PAGES.get(filename, set()):
                continue

            raw_text = page.extract_text() or ""
            printed_page, lines = _clean_page_lines(filename, page_index, raw_text)
            if not lines:
                continue

            # Split each page along numbered section headers AND internal subheadings.
            blocks: list[tuple[str, list[str]]] = []
            buffer: list[str] = []
            section_for_buffer = f"{current_section} (cont.)" if current_section else ""

            for line in lines:
                if SECTION_HEADER_RE.match(line):
                    if buffer:
                        blocks.append((section_for_buffer, buffer))
                        buffer = []
                    current_section = line
                    section_for_buffer = line
                elif SUBHEADING_RE.match(line) and sum(len(x) for x in buffer) > 180:
                    blocks.append((section_for_buffer, buffer))
                    buffer = []
                    sub_label = line.rstrip(":").strip()
                    base_section = current_section.removesuffix(" (cont.)")
                    section_for_buffer = f"{base_section} — {sub_label}"
                buffer.append(line)

            if buffer:
                blocks.append((section_for_buffer, buffer))

            for title, block_lines in blocks:
                for piece in _split_long_block(block_lines):
                    chunks.append(
                        Chunk(
                            chunk_id=chunk_id,
                            filename=filename,
                            pdf_page=page_index,
                            printed_page=printed_page,
                            section_title=title,
                            text=piece,
                        )
                    )
                    chunk_id += 1

    return chunks


def _detect_clear_conflicts(matches: Iterable[SearchMatch]) -> list[str]:
    """Check if retrieved chunks contain known clearly disagreeing passages."""
    match_list = list(matches)
    notes: list[str] = []

    coeps = [
        m for m in match_list
        if m.chunk.filename == "09+Student+Welfare+policies.pdf" and m.chunk.pdf_page in {8, 9}
        and "COEPS" in m.chunk.text
    ]
    coep = [
        m for m in match_list
        if m.chunk.filename == "09+Student+Welfare+policies.pdf" and m.chunk.pdf_page == 21
        and ("COEP" in m.chunk.text or "COESP" in m.chunk.text)
    ]
    if coeps and coep:
        notes.append(
            "Source conflict: The Public Sector career cell is described twice with "
            "different acronyms and details — as COEPS in "
            f"[{coeps[0].chunk.citation}] and as COEP/COESP in [{coep[0].chunk.citation}]. "
            "Both are shown without choosing one as current."
        )

    return notes


def _build_extractive_answer(
    query_terms: list[str],
    matches: list[SearchMatch],
    idf_lookup,
    max_points: int = 5,
    query: str = "",
) -> tuple[AnswerPoint, ...]:
    """Assemble a concise answer using only verbatim sentences/lines from matches."""
    query_set = set(query_terms)
    asks_course_list = _asks_for_course_list(query or " ".join(query_terms), query_terms)
    asks_duration = _asks_for_duration(query, query_terms)
    asks_mtech_eligibility = "mtech" in query_set and "eligible" in query_set
    asks_intake = any(term in query_set for term in ("seat", "intake", "capacity"))
    asks_grievance_box_locations = _asks_for_grievance_box_locations(query)
    asks_start_and_seats = (
        any(term in query_set for term in ("when", "start"))
        and asks_intake
    )
    if asks_course_list:
        max_points = 20
    elif asks_mtech_eligibility:
        max_points = max(max_points, 6)

    candidates: list[tuple[float, set[str], int, int, AnswerPoint]] = []
    seen_text: set[str] = set()

    for match_idx, match in enumerate(matches):
        chunk = match.chunk
        if asks_grievance_box_locations:
            location_sentence = re.search(
                r"In case the person is unwilling.*?Canteen\.",
                chunk.text,
                re.IGNORECASE | re.DOTALL,
            )
            if not location_sentence:
                continue
            chunk = replace(chunk, text=location_sentence.group(0))
        is_courses_offered_section = (
            asks_course_list and "courses offered" in chunk.section_title.lower()
        )
        logical_lines: list[str] = []
        for raw in chunk.text.splitlines():
            line = raw.strip()
            if not line:
                continue
            if SECTION_HEADER_RE.match(line) or (line.isupper() and len(line.split()) <= 5):
                continue
            starts_new = (
                bool(re.match(r"^(?:-|\*|\d+\)|\d+\.|[A-Z][A-Za-z /-]{2,30}\s*:)", line))
                or not logical_lines
                or logical_lines[-1][-1] in ".!?"
            )
            if starts_new:
                logical_lines.append(line)
            else:
                logical_lines[-1] = f"{logical_lines[-1]} {line}"

        units: list[str] = []
        for lline in logical_lines:
            if len(lline) > 220 and not re.match(r"^[A-Za-z /-]{2,30}\s*:", lline):
                sents = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", lline)
                units.extend(s.strip() for s in sents if s.strip())
            else:
                units.append(lline)

        for unit_idx, unit in enumerate(units):
            if len(unit) < 12 or SUBHEADING_RE.match(unit):
                continue
            unit_tokens = set(tokenize(unit))
            matched_unit_terms = unit_tokens & query_set
            is_attached_cont = "(cont.)" in chunk.section_title and unit_idx <= 2
            subhead_part = chunk.section_title.split(" — ", 1)[1] if " — " in chunk.section_title else ""
            is_subhead_lead = bool(subhead_part and (set(tokenize(subhead_part)) & query_set) and unit_idx <= 3)
            is_course_list_item = is_courses_offered_section and unit.startswith(("-", "*"))
            is_requested_duration = asks_duration and bool(
                re.search(r"\bDuration\s*:", unit, re.IGNORECASE)
            )
            is_requested_intake = asks_duration and asks_intake and bool(
                re.search(r"\b(?:Intake|Seats?)\s*:", unit, re.IGNORECASE)
            )
            is_eligibility_requisite = (
                asks_mtech_eligibility
                and "mtech" in chunk.section_title.lower()
                and bool(re.search(r"\bRequisite\s*:", unit, re.IGNORECASE))
            )
            if asks_start_and_seats and not (
                re.search(r"\bstart(?:ed|ing)?\b", unit, re.IGNORECASE)
                and re.search(r"\bseats?\b|\bintake\b|\bcapacity\b", unit, re.IGNORECASE)
            ):
                continue
            if asks_duration and not (
                re.search(r"\bDuration\s*:", unit, re.IGNORECASE)
                or (
                    asks_intake
                    and re.search(r"\b(?:Intake|Seats?)\s*:", unit, re.IGNORECASE)
                )
            ):
                continue
            if (
                not matched_unit_terms
                and not is_attached_cont
                and not is_subhead_lead
                and not is_course_list_item
                and not is_requested_duration
                and not is_requested_intake
                and not is_eligibility_requisite
            ):
                continue
            idf_score = sum(idf_lookup(t) for t in matched_unit_terms)
            if is_attached_cont:
                idf_score += 4.0
            elif is_subhead_lead:
                idf_score += 3.5
            elif is_course_list_item:
                idf_score += 3.5
            elif is_requested_duration or is_requested_intake:
                idf_score += 3.5
            elif is_eligibility_requisite:
                idf_score += 4.0
            key = unit.lower()
            if key in seen_text:
                continue
            seen_text.add(key)
            candidates.append(
                (
                    idf_score,
                    matched_unit_terms,
                    match_idx,
                    unit_idx,
                    AnswerPoint(
                        text=unit,
                        citation=chunk.citation,
                        filename=chunk.filename,
                        pdf_page=chunk.pdf_page,
                    ),
                )
            )

    if not candidates:
        return tuple(
            AnswerPoint(
                text=m.chunk.text.splitlines()[0],
                citation=m.chunk.citation,
                filename=m.chunk.filename,
                pdf_page=m.chunk.pdf_page,
            )
            for m in matches[:2]
        )

    max_unit_idf = max(item[0] for item in candidates)
    pool = candidates if asks_course_list else [
        item for item in candidates
        if max_unit_idf < 2.0 or item[0] >= max_unit_idf * 0.25
    ] or candidates

    # Greedily select lines that maximize new query-term coverage + IDF relevance.
    selected: list[tuple[float, set[str], int, int, AnswerPoint]] = []
    covered_terms: set[str] = set()
    remaining = list(pool)
    while remaining and len(selected) < max_points:
        best = max(
            remaining,
            key=lambda x: (
                x[0] + 2.5 * len(x[1] - covered_terms),
                -x[2],
                -x[3],
            ),
        )
        selected.append(best)
        covered_terms |= best[1]
        remaining.remove(best)

    if asks_mtech_eligibility and not any(
        re.search(r"\bRequisite\s*:", item[4].text, re.IGNORECASE)
        for item in selected
    ):
        requisite = next(
            (
                item
                for item in candidates
                if re.search(r"\bRequisite\s*:", item[4].text, re.IGNORECASE)
            ),
            None,
        )
        if requisite:
            if len(selected) >= max_points:
                selected[-1] = requisite
            else:
                selected.append(requisite)

    ordered = sorted(selected, key=lambda x: (x[2], x[3]))
    return tuple(item[4] for item in ordered)


class CampusFAQRetriever:
    """Straightforward BM25 text retriever over the three approved PDFs."""

    def __init__(
        self,
        documents_dir: str | Path = "documents",
        k1: float = 1.5,
        b: float = 0.75,
        min_score: float = 2.5,
    ) -> None:
        self.documents_dir = Path(documents_dir)
        self.k1 = k1
        self.b = b
        self.min_score = min_score

        self.chunks: list[Chunk] = load_chunks(self.documents_dir)
        self._doc_tokens: list[list[str]] = [
            tokenize(f"{c.section_title} {c.text}") for c in self.chunks
        ]
        self._doc_tf: list[Counter[str]] = [Counter(toks) for toks in self._doc_tokens]
        self._doc_len: list[int] = [len(toks) for toks in self._doc_tokens]
        self._avg_dl: float = (
            sum(self._doc_len) / len(self._doc_len) if self._doc_len else 0.0
        )

        # Document frequency for IDF calculation.
        self._df: Counter[str] = Counter()
        for tf in self._doc_tf:
            for term in tf:
                self._df[term] += 1

    def _idf(self, term: str) -> float:
        n_docs = len(self.chunks)
        df = self._df.get(term, 0)
        if df == 0 or n_docs == 0:
            return 0.0
        return math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))

    def _score_chunk(self, query_terms: list[str], idx: int) -> tuple[float, tuple[str, ...]]:
        tf_map = self._doc_tf[idx]
        dl = self._doc_len[idx]
        if dl == 0 or self._avg_dl == 0:
            return 0.0, ()

        score = 0.0
        matched: list[str] = []
        for term in query_terms:
            tf = tf_map.get(term, 0)
            if tf == 0:
                continue
            matched.append(term)
            idf = self._idf(term)
            denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / self._avg_dl))
            score += idf * ((tf * (self.k1 + 1.0)) / denom)

        return score, tuple(matched)

    def _base_section_key(self, section_title: str) -> str:
        """Return the numbered section prefix/base name without subheading or (cont.)."""
        base = section_title.split(" — ", 1)[0].removesuffix(" (cont.)").strip()
        return base

    def answer(self, query: str, top_k: int = 4) -> FAQResponse:
        """Retrieve focused passages with citations, or abstain if unsupported."""
        cleaned_query = query.strip()
        if not cleaned_query:
            return FAQResponse(
                query=query,
                found=False,
                message="Please enter a question.",
                answer_points=(),
                matches=(),
                outdated_warning=None,
                conflict_notes=(),
            )

        query_terms = list(dict.fromkeys(tokenize(cleaned_query)))
        if not query_terms:
            return FAQResponse(
                query=query,
                found=False,
                message="Not found in the provided documents.",
                answer_points=(),
                matches=(),
                outdated_warning=None,
                conflict_notes=(),
            )

        if any(term in EXAM_POLICY_QUERY_TERMS for term in query_terms):
            return FAQResponse(
                query=query,
                found=False,
                message="Not found in the provided documents.",
                answer_points=(),
                matches=(),
                outdated_warning=None,
                conflict_notes=(),
            )

        # Guard: Do not use faculty plagiarism rules (03 Sec 3.4) or unrelated student
        # club chunks to answer questions about student plagiarism penalties.
        lowered_q = cleaned_query.lower()
        if "plagiarism" in query_terms and "student" in query_terms:
            return FAQResponse(
                query=query,
                found=False,
                message=(
                    "Not found in the provided documents. Section 3.4 (Anti-Plagiarism Policy) "
                    "in 03+Academic+Processes.pdf (p. 14-15) only describes penalties for faculty, "
                    "not student plagiarism penalties."
                ),
                answer_points=(),
                matches=(),
                outdated_warning=None,
                conflict_notes=(),
            )

        # Guard: Do not answer Computer Engineering, IT, or Electronics Engineering UG
        # intake questions using a different program's intake (e.g., M.Tech AI or EXTC).
        if ("intake" in query_terms or "seat" in query_terms) and not any(
            kw in lowered_q
            for kw in ("m.tech", "mtech", "master", "post-graduate", "post graduate", "artificial intelligence")
        ):
            missing_intake_depts = []
            if "computer engineering" in lowered_q:
                missing_intake_depts.append("Computer Engineering")
            if "information technology" in lowered_q:
                missing_intake_depts.append("Information Technology")
            if "electronics engineering" in lowered_q and "telecommunication" not in lowered_q:
                missing_intake_depts.append("Electronics Engineering")
            if missing_intake_depts:
                dept_label = " / ".join(missing_intake_depts)
                return FAQResponse(
                    query=query,
                    found=False,
                    message=(
                        f"Not found in the provided documents. Seat intake is not stated for "
                        f"{dept_label} in 02+Programs+and+Departments.pdf (intakes are only "
                        f"listed for EXTC, AI & Data Science, and M.Tech in AI)."
                    ),
                    answer_points=(),
                    matches=(),
                    outdated_warning=None,
                    conflict_notes=(),
                )

        scored: list[SearchMatch] = []
        for idx, chunk in enumerate(self.chunks):
            score, matched = self._score_chunk(query_terms, idx)
            if score > 0:
                scored.append(SearchMatch(chunk=chunk, score=score, matched_terms=matched))

        scored.sort(key=lambda m: m.score, reverse=True)

        asks_course_list = _asks_for_course_list(cleaned_query, query_terms)
        asks_duration = _asks_for_duration(cleaned_query, query_terms)
        asks_grievance_box_locations = _asks_for_grievance_box_locations(cleaned_query)
        asks_discipline_rules = _asks_for_student_discipline_rules(query_terms)
        asks_festival_names = _asks_for_festival_names(query_terms)
        if asks_course_list or asks_duration:
            intent_matches: list[SearchMatch] = []
            for idx, chunk in enumerate(self.chunks):
                if asks_course_list and "courses offered" not in chunk.section_title.lower():
                    continue
                if asks_duration and not re.search(
                    r"\bDuration\s*:", chunk.text, re.IGNORECASE
                ):
                    continue
                if asks_duration and any(
                    term in query_terms for term in ("seat", "intake", "capacity")
                ) and not re.search(r"\b(?:Intake|Seats?)\s*:", chunk.text, re.IGNORECASE):
                    continue
                score, matched = self._score_chunk(query_terms, idx)
                if "mtech" in query_terms and "mtech" not in matched:
                    continue
                if "btech" in query_terms and "btech" not in matched:
                    continue
                intent_matches.append(SearchMatch(chunk=chunk, score=score, matched_terms=matched))
            if intent_matches:
                scored = intent_matches
        if asks_grievance_box_locations:
            grievance_matches: list[SearchMatch] = []
            for match in scored:
                location_sentence = re.search(
                    r"In case the person is unwilling.*?Canteen\.",
                    match.chunk.text,
                    re.IGNORECASE | re.DOTALL,
                )
                if (
                    match.chunk.filename == "09+Student+Welfare+policies.pdf"
                    and match.chunk.pdf_page == 17
                    and location_sentence
                ):
                    focused_chunk = replace(match.chunk, text=location_sentence.group(0))
                    grievance_matches.append(
                        SearchMatch(
                            chunk=focused_chunk,
                            score=match.score,
                            matched_terms=match.matched_terms,
                        )
                    )
            if grievance_matches:
                scored = grievance_matches

        # Require minimum BM25 score and meaningful query-term overlap.
        eligible_matches = [
            m for m in scored
            if m.score >= self.min_score
            and (
                len(query_terms) == 1
                or len(m.matched_terms) >= 2
                or (len(query_terms) == 2 and m.score >= 6.0)
            )
        ]

        if not eligible_matches:
            return FAQResponse(
                query=query,
                found=False,
                message="Not found in the provided documents.",
                answer_points=(),
                matches=(),
                outdated_warning=None,
                conflict_notes=(),
            )

        # If the query specifies M.Tech and matching M.Tech chunks exist, filter out
        # non-M.Tech programs (such as undergraduate AI & DS).
        if "mtech" in query_terms:
            mtech_matches = [m for m in eligible_matches if "mtech" in m.matched_terms]
            if mtech_matches:
                eligible_matches = mtech_matches

        # Filter out weak/irrelevant secondary passages relative to the best match.
        top_score = eligible_matches[0].score
        score_floor = max(self.min_score, top_score * 0.58)
        focused_matches = [
            m for m in eligible_matches
            if m.score >= score_floor
        ][:top_k]

        # Include immediate (cont.) chunk on pdf_page + 1 only when needed:
        # i.e. the parent ends mid-sentence AND either the trailing incomplete clause
        # or the (cont.) chunk itself matches the query terms.
        query_set = set(query_terms)
        expanded_matches: list[SearchMatch] = []
        seen_ids: set[int] = set()
        for match in focused_matches:
            if match.chunk.chunk_id not in seen_ids:
                expanded_matches.append(match)
                seen_ids.add(match.chunk.chunk_id)

            text_stripped = match.chunk.text.rstrip()
            if text_stripped and text_stripped[-1] not in ".!?":
                last_sentence = re.split(
                    r"(?:[.!?]\s+|\n(?=[A-Z][A-Za-z /-]{2,30}\s*:))",
                    text_stripped,
                )[-1]
                trailing_overlap = bool(set(tokenize(last_sentence)) & query_set)
                base_key = self._base_section_key(match.chunk.section_title)
                next_idx = match.chunk.chunk_id + 1
                if next_idx < len(self.chunks):
                    nxt = self.chunks[next_idx]
                    if (
                        nxt.filename == match.chunk.filename
                        and nxt.pdf_page == match.chunk.pdf_page + 1
                        and self._base_section_key(nxt.section_title) == base_key
                        and "(cont.)" in nxt.section_title
                        and trailing_overlap
                        and nxt.chunk_id not in seen_ids
                    ):
                        expanded_matches.append(
                            SearchMatch(chunk=nxt, score=match.score, matched_terms=match.matched_terms)
                        )
                        seen_ids.add(nxt.chunk_id)

        query_text = cleaned_query.lower()
        asks_course_list = _asks_for_course_list(cleaned_query, query_terms)
        if asks_course_list:
            course_list_matches = [
                match for match in expanded_matches
                if "courses offered" in match.chunk.section_title.lower()
            ]
            if course_list_matches:
                expanded_matches = course_list_matches

        asks_start_and_seats = (
            ("when" in query_text or "start" in query_terms)
            and any(term in query_terms for term in ("seat", "intake", "capacity"))
        )
        if asks_start_and_seats:
            start_and_seat_matches = [
                match for match in expanded_matches
                if re.search(r"\bstart(?:ed|ing)?\b", match.chunk.text, re.IGNORECASE)
                and re.search(r"\bseats?\b|\bintake\b|\bcapacity\b", match.chunk.text, re.IGNORECASE)
            ]
            if start_and_seat_matches:
                expanded_matches = start_and_seat_matches
        if asks_grievance_box_locations:
            expanded_matches = [
                match for match in expanded_matches
                if match.chunk.pdf_page == 17
                and match.chunk.filename == "09+Student+Welfare+policies.pdf"
            ]
        if asks_discipline_rules:
            discipline_matches: list[SearchMatch] = []
            for idx, chunk in enumerate(self.chunks):
                if (
                    chunk.filename == "03+Academic+Processes.pdf"
                    and chunk.pdf_page in {13, 14}
                    and chunk.section_title.startswith("3.3 DISCIPLINARY POLICY")
                    and "Following actions may be taken" not in chunk.section_title
                ):
                    score, matched = self._score_chunk(query_terms, idx)
                    discipline_matches.append(
                        SearchMatch(chunk=chunk, score=score, matched_terms=matched)
                    )
            if discipline_matches:
                expanded_matches = discipline_matches
        if asks_festival_names:
            expanded_matches = [
                match
                for match in expanded_matches
                if match.chunk.filename == "09+Student+Welfare+policies.pdf"
                and match.chunk.pdf_page in {5, 12}
            ]

        conflicts = tuple(_detect_clear_conflicts(expanded_matches))
        answer_points = _build_extractive_answer(
            query_terms, expanded_matches, self._idf, query=cleaned_query
        )
        if asks_discipline_rules:
            discipline_points = _build_discipline_answer_points(expanded_matches)
            if discipline_points:
                answer_points = discipline_points
        if asks_festival_names:
            festival_points = _build_festival_answer_points(expanded_matches)
            if festival_points:
                answer_points = festival_points

        return FAQResponse(
            query=query,
            found=True,
            message=f"Found {len(expanded_matches)} relevant passage(s) in the approved documents.",
            answer_points=answer_points,
            matches=tuple(expanded_matches),
            outdated_warning=OUTDATED_WARNING,
            conflict_notes=conflicts,
        )
