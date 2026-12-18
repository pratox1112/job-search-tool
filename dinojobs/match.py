"""Keyword tiers and scoring.

Tier 1: DINOv3 (100).  Tier 2: DINOv2 (40), plain case-sensitive "DINO" (40, or 10 if DINOv2 matched).
Tier 3: self-supervised / foundation-model vocabulary.  Tier 4: computational pathology vocabulary.
Tiers 3 + 4 together are capped at 30 points so buzzwords can't outrank a real DINO mention.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MODES = ("strict", "dino", "broad")
SUPPORTING_CAP = 30

DINOV3 = re.compile(r"(?<![a-z0-9])dino[\s\-_]?v3(?!\d)", re.I)
DINOV2 = re.compile(r"(?<![a-z0-9])dino[\s\-_]?v2(?!\d)", re.I)
# Plain DINO: case-sensitive, not DINOv2/v3, not Grounding DINO, not DINO-DETR.
PLAIN_DINO = re.compile(r"(?<!Grounding )(?<!Grounding-)\bDINO\b(?![\s\-_]?[vV]\d)(?![\s\-]?DETR)")


@dataclass(frozen=True)
class Term:
    label: str
    tier: int
    weight: int
    pattern: re.Pattern


def _t(label: str, tier: int, weight: int, regex: str, flags: int = re.I) -> Term:
    return Term(label, tier, weight, re.compile(regex, flags))


TERMS: list[Term] = [
    # Tier 3: self-supervised / vision foundation models
    _t("Grounding DINO / DINO-DETR", 3, 3, r"\bGrounding[\s\-]?DINO\b|\bDINO[\s\-]?DETR\b"),
    _t("self-supervised", 3, 10, r"\bself[\s\-]?supervised\b|\bself[\s\-]?supervision\b"),
    _t("iBOT", 3, 5, r"\biBOT\b", 0),
    _t("JEPA", 3, 5, r"\b(?:[IV]-)?JEPA\b", 0),
    _t("masked image modeling", 3, 5,
       r"\bmasked[\s\-](?:image|autoencoder)s?[\s\-]model(?:l)?ing\b|\bmasked[\s\-]autoencoders?\b"
       r"|\bMAE\b(?=[^.\n]{0,40}autoencod)|autoencod[^.\n]{0,40}\bMAE\b"),
    # Weight 10 = enough on its own to pass --mode broad (default --min-score 10). The owner asked for
    # VLMs, image segmentation, computational pathology and WSIs to each qualify alone (2026-12-16).
    _t("vision language model", 3, 10,
       r"\bvision[\s\-]+(?:and[\s\-]+)?language[\s\-]+(?:models?|pre-?training)\b"
       r"|\bvisual[\s\-]+language[\s\-]+models?\b|(?-i:\bVLMs?\b)"),
    _t("image segmentation", 3, 10,
       r"\b(?:image|semantic|instance|panoptic|medical[\s\-]image|cell|nuclei|nucleus|tissue|gland)"
       r"[\s\-]+segmentation\b"),
    _t("vision foundation model", 3, 8, r"\b(?:vision|visual|image)[\s\-]foundation[\s\-]models?\b"),
    # Added from the owner's resume (2026-12-16).
    _t("foundation model", 3, 10, r"\bfoundation[\s\-]models?\b"),
    _t("multiple instance learning", 3, 10,
       r"\bmultiple[\s\-]instance[\s\-]learning\b|(?-i:\bCLAM\b)|\battention[\s\-]based[\s\-]MIL\b"),
    _t("linear probing", 3, 5, r"\blinear[\s\-]prob(?:e|es|ing)\b"),
    _t("distributed training", 3, 5,
       r"\bdistributed[\s\-](?:training|pre-?training|deep[\s\-]learning)\b|\bmulti[\s\-]?GPU\b"
       r"|\bmulti[\s\-]node[\s\-]training\b"),
    _t("ViT", 3, 5, r"\bViTs?\b|\bvision[\s\-]transformers?\b"),
    _t("contrastive learning", 3, 5, r"\bcontrastive[\s\-](?:learning|pre-?training)\b"),
    _t("representation learning", 3, 5, r"\brepresentation[\s\-]learning\b"),
    # Tier 4: computational pathology
    _t("computational pathology", 4, 10, r"\bcomputational[\s\-]pathology\b"),
    _t("digital pathology", 4, 10, r"\bdigital[\s\-]pathology\b"),
    _t("whole-slide images", 4, 10, r"\bwhole[\s\-]slide[\s\-]imag(?:es?|ing)\b|\bWSIs?\b"),
    _t("pathology foundation model", 4, 10, r"\bpathology[\s\-]foundation[\s\-]models?\b"),
    _t("UNI", 4, 5, r"\bUNI\b", 0),
    _t("Virchow", 4, 5, r"\bVirchow\s?2?\b", 0),
    _t("CONCH", 4, 5, r"\bCONCH\b", 0),
    _t("Phikon", 4, 5, r"\bPhikon\b"),
    _t("H-optimus", 4, 5, r"\bH[\s\-]?optimus\b"),
    _t("GigaPath", 4, 5, r"\b(?:Prov-)?GigaPath\b"),
    # Pathology / medical imaging, added from the owner's resume (2026-12-16).
    _t("histopathology", 4, 10, r"\bhisto-?patholog(?:y|ical|ic)\b"),
    _t("OpenSlide", 4, 10, r"\bOpenSlide\b"),
    _t("medical imaging", 4, 10, r"\bmedical[\s\-]imag(?:ing|es?)\b"),
    # Bare "CT" is also Connecticut, so it only counts next to an imaging word.
    _t("CT / DICOM", 4, 10,
       r"\bDICOM\b|\bcomputed[\s\-]tomography\b|\bintracranial[\s\-]hemorrhage\b"
       r"|(?-i:\bCT\b)(?=[\s\-]+(?:scans?|imag(?:ing|es?)|data|volumes?|reconstruction))"),
    _t("oncology / cancer", 4, 5, r"\boncology\b|\bcancer\b"),
]


@dataclass
class Match:
    score: int = 0
    tier: int | None = None
    labels: list[str] = field(default_factory=list)
    tiers: set[int] = field(default_factory=set)


def score_text(text: str) -> Match:
    m = Match()
    if not text:
        return m
    if DINOV3.search(text):
        m.score += 100
        m.labels.append("DINOv3")
        m.tiers.add(1)
    has_v2 = bool(DINOV2.search(text))
    if has_v2:
        m.score += 40
        m.labels.append("DINOv2")
        m.tiers.add(2)
    if PLAIN_DINO.search(text):
        m.score += 10 if has_v2 else 40
        m.labels.append("DINO")
        m.tiers.add(2)
    supporting = 0
    for term in TERMS:
        if term.pattern.search(text):
            supporting += term.weight
            m.labels.append(term.label)
            m.tiers.add(term.tier)
    m.score += min(supporting, SUPPORTING_CAP)
    m.tier = min(m.tiers) if m.tiers else None
    return m


def passes(mode: str, m: Match, min_score: int = 10) -> bool:
    if mode == "strict":
        return 1 in m.tiers
    if mode == "dino":
        return 1 in m.tiers or 2 in m.tiers
    if mode == "broad":
        return bool(m.tiers) and m.score >= min_score
    raise ValueError(f"unknown mode {mode!r}; expected one of {MODES}")


def search_terms_for(mode: str) -> list[str]:
    """Query strings for sources that search by keyword (Google Jobs, JSearch, JobSpy, discover)."""
    if mode == "strict":
        return ["DINOv3"]
    if mode == "dino":
        return ["DINOv3", "DINOv2"]
    if mode == "broad":
        # One query (per page) per term on the keyword sources; SerpApi and JSearch bill per request.
        return ["DINOv3", "vision language model", "computational pathology", "image segmentation",
                "whole slide images", "histopathology", "medical imaging", "foundation model"]
    raise ValueError(f"unknown mode {mode!r}; expected one of {MODES}")
