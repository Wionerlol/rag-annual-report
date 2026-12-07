"""M0 annotation contracts, independent of parser/chunk identifiers.

Validation checks completeness and provenance consistency, not whether a human
actually inspected the PDF. Human attestations remain an explicit audit record.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

NonEmpty = Annotated[str, Field(min_length=1)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
TaskType = Literal[
    "exact_fact",
    "business_understanding",
    "cross_year_calculation",
    "cross_company",
    "synthesis_risk",
    "ambiguity_insufficient",
]
TEST_DISTRIBUTION = {
    "exact_fact": 35,
    "business_understanding": 30,
    "cross_year_calculation": 25,
    "cross_company": 20,
    "synthesis_risk": 20,
    "ambiguity_insufficient": 20,
}


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceAnchor(Contract):
    anchor_id: NonEmpty
    document_version_id: NonEmpty
    sha256: Sha256
    page_index: int = Field(ge=0)
    printed_page: str | None = None
    exact_text: NonEmpty
    # Required original labels, headers, period, unit, scope and notes are retained
    # as content requirements, not inferred from a parser's table/cell IDs.
    context_requirements: list[NonEmpty] = Field(min_length=1)
    bbox: tuple[float, float, float, float] | None = None
    coordinate_system: Literal["normalized_top_left_unrotated_cropbox"] | None = None
    page_width: float | None = Field(default=None, gt=0)
    page_height: float | None = Field(default=None, gt=0)
    page_rotation: Literal[0, 90, 180, 270] | None = None

    @model_validator(mode="after")
    def valid_box(self) -> Self:
        if self.bbox is not None:
            x0, y0, x1, y1 = self.bbox
            if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
                raise ValueError("bbox must be a nonempty normalized rectangle")
            if self.coordinate_system is None:
                raise ValueError("bbox requires its coordinate system")
            if self.page_width is None or self.page_height is None or self.page_rotation is None:
                raise ValueError("bbox requires original page dimensions and rotation")
        elif self.coordinate_system is not None:
            raise ValueError("coordinate system without bbox")
        return self


class EvidenceRequirement(Contract):
    requirement_id: NonEmpty
    description: NonEmpty
    # OR across alternatives; AND across anchor IDs in each alternative.
    alternatives: list[list[NonEmpty]] = Field(min_length=1)

    @model_validator(mode="after")
    def nonempty_paths(self) -> Self:
        if any(not path or len(path) != len(set(path)) for path in self.alternatives):
            raise ValueError("evidence alternatives need nonempty, unique anchor IDs")
        return self


class AnswerItem(Contract):
    item_id: NonEmpty
    description: NonEmpty
    company_ids: list[NonEmpty]
    data_periods: list[NonEmpty]
    metric_or_topic: NonEmpty
    reporting_scope: NonEmpty
    allowed_values: list[NonEmpty] = Field(default_factory=list)
    unit: str | None = None
    absolute_tolerance: Decimal | None = Field(default=None, ge=0)
    relative_tolerance: Decimal | None = Field(default=None, ge=0)
    required_semantic_conclusions: list[NonEmpty] = Field(default_factory=list)
    evidence_requirement_ids: list[NonEmpty] = Field(default_factory=list)

    @model_validator(mode="after")
    def answer_content(self) -> Self:
        if not self.allowed_values and not self.required_semantic_conclusions:
            raise ValueError("answer item needs values or semantic success criteria")
        if self.allowed_values and (
            self.unit is None or self.absolute_tolerance is None or self.relative_tolerance is None
        ):
            raise ValueError("numerical values need unit and frozen numerical tolerances")
        return self


class Reasoning(Contract):
    applicable: bool
    rationale: NonEmpty
    # Descriptive formula only; annotation tooling never executes model code.
    formula: str | None = None
    operand_anchor_ids: list[NonEmpty] = Field(default_factory=list)
    unit_conversion_and_rounding: str | None = None

    @model_validator(mode="after")
    def calculation_complete(self) -> Self:
        if self.applicable and not (
            self.formula and self.operand_anchor_ids and self.unit_conversion_and_rounding
        ):
            raise ValueError("calculation reasoning needs formula, operand anchors and rounding")
        if not self.applicable and (self.formula or self.operand_anchor_ids):
            raise ValueError("non-calculation reasoning must not include calculation operands")
        return self


class Behavior(Contract):
    expected_status: Literal["ANSWER", "PARTIAL", "CLARIFY", "ABSTAIN", "OUT_OF_SCOPE"]
    success_conditions: list[NonEmpty] = Field(min_length=1)
    insufficiency_or_ambiguity_reason: str | None = None
    allowed_partial_content: list[NonEmpty] = Field(default_factory=list)

    @model_validator(mode="after")
    def reason_for_nonanswer(self) -> Self:
        if self.expected_status != "ANSWER" and not self.insufficiency_or_ambiguity_reason:
            raise ValueError("non-ANSWER behavior requires an explicit reason")
        return self


class GroundTruth(Contract):
    answer: list[AnswerItem]
    anchors: list[SourceAnchor]
    evidence: list[EvidenceRequirement]
    reasoning: Reasoning
    behavior: Behavior

    @model_validator(mode="after")
    def references(self) -> Self:
        anchors = [anchor.anchor_id for anchor in self.anchors]
        requirements = [item.requirement_id for item in self.evidence]
        items = [item.item_id for item in self.answer]
        if any(len(ids) != len(set(ids)) for ids in (anchors, requirements, items)):
            raise ValueError("duplicate gold identifiers")
        if self.behavior.expected_status in ("ANSWER", "PARTIAL") and not self.answer:
            raise ValueError("ANSWER/PARTIAL require necessary answer items")
        for requirement in self.evidence:
            for path in requirement.alternatives:
                if not set(path) <= set(anchors):
                    raise ValueError("evidence references unknown original anchors")
        for item in self.answer:
            if not item.evidence_requirement_ids or not set(item.evidence_requirement_ids) <= set(
                requirements
            ):
                raise ValueError("answer items need valid evidence requirements")
        if not set(self.reasoning.operand_anchor_ids) <= set(anchors):
            raise ValueError("reasoning references unknown operand anchors")
        return self


class HumanReview(Contract):
    actor_type: Literal["human"]
    reviewer: NonEmpty
    reviewed_at: datetime
    record_version: int = Field(ge=1)
    content_sha256: Sha256
    original_pdf_checked: Literal[True]
    checked_fields: list[Literal["question", "answer", "evidence", "reasoning", "behavior"]]
    elapsed_seconds: float = Field(gt=0)
    notes: NonEmpty

    @model_validator(mode="after")
    def timezone_required(self) -> Self:
        if self.reviewed_at.utcoffset() is None:
            raise ValueError("reviewed_at needs a timezone")
        return self


class Question(Contract):
    schema_version: Literal["m0.annotation.v1"] = "m0.annotation.v1"
    question_id: NonEmpty
    version: int = Field(ge=1)
    split: Literal["dev", "held_out"]
    dependency_group: NonEmpty
    task_type: TaskType
    difficulty_tags: list[NonEmpty] = Field(default_factory=list)
    question: NonEmpty
    company_ids: list[NonEmpty]
    data_periods: list[NonEmpty]
    report_policy: NonEmpty
    as_of_date: date | None = None
    allowed_document_version_ids: list[NonEmpty] = Field(default_factory=list)
    required_scope: NonEmpty
    annotation_status: Literal["draft", "needs_human_review", "uncertain", "gold"] = "draft"
    ground_truth: GroundTruth | None = None
    reviews: list[HumanReview] = Field(default_factory=list)
    preparation_notes: list[NonEmpty] = Field(default_factory=list)

    def content_hash(self) -> str:
        """Bind a review to this exact version, question and gold content."""
        payload = self.model_dump(mode="json", exclude={"reviews", "annotation_status"})
        return hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    @model_validator(mode="after")
    def reviewed_gold(self) -> Self:
        if self.annotation_status == "gold":
            required = {"question", "answer", "evidence", "reasoning", "behavior"}
            if self.ground_truth is None or not any(
                review.record_version == self.version
                and review.content_sha256 == self.content_hash()
                and set(review.checked_fields) == required
                for review in self.reviews
            ):
                raise ValueError("gold needs complete, current human PDF review of all four truths")
        return self


class ParsingPageGroup(Contract):
    schema_version: Literal["m0.parsing.v1"] = "m0.parsing.v1"
    group_id: NonEmpty
    dependency_family: NonEmpty
    version: int = Field(default=1, ge=1)
    split: Literal["parsing_dev", "parsing_test"]
    document_version_id: NonEmpty
    sha256: Sha256
    page_indices: list[int] = Field(min_length=1)
    difficulty_tags: list[NonEmpty] = Field(min_length=1)
    selection_reason: NonEmpty
    source_inventory_record: dict = Field(default_factory=dict)
    annotation_status: Literal["draft", "needs_human_review", "uncertain", "gold"] = "draft"
    expected_text: str | None = None
    structural_assertions: list[NonEmpty] = Field(default_factory=list)
    reviewer: str | None = None
    reviewed_at: datetime | None = None
    original_pdf_checked: bool = False
    reviewed_content_sha256: Sha256 | None = None
    elapsed_seconds: float | None = Field(default=None, gt=0)

    def content_hash(self) -> str:
        payload = self.model_dump(
            mode="json",
            exclude={
                "annotation_status",
                "reviewer",
                "reviewed_at",
                "original_pdf_checked",
                "reviewed_content_sha256",
                "elapsed_seconds",
            },
        )
        return hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    @model_validator(mode="after")
    def valid_pages_and_review(self) -> Self:
        if min(self.page_indices) < 0 or len(self.page_indices) != len(set(self.page_indices)):
            raise ValueError("parsing page indices must be unique and nonnegative")
        if self.annotation_status == "gold" and not (
            self.reviewer
            and self.reviewed_at
            and self.reviewed_at.utcoffset() is not None
            and self.original_pdf_checked
            and self.expected_text
            and self.structural_assertions
            and self.reviewed_content_sha256 == self.content_hash()
            and self.elapsed_seconds
        ):
            raise ValueError("parsing gold needs human PDF review and expected content/structure")
        return self


def validate_partition(records: list[Question] | list[ParsingPageGroup]) -> None:
    """Detect duplicate IDs and shared dependency groups crossing a split."""
    ids: set[str] = set()
    groups: dict[str, str] = {}
    pages: dict[tuple[str, int], str] = {}
    for record in records:
        if isinstance(record, Question):
            identifier, group = record.question_id, record.dependency_group
        else:
            identifier, group = record.group_id, record.dependency_family
            for page in record.page_indices:
                key = (record.sha256, page)
                if key in pages and pages[key] != record.split:
                    raise ValueError("same original parsing page crosses dev/test splits")
                pages[key] = record.split
        if identifier in ids:
            raise ValueError(f"duplicate record ID: {identifier}")
        ids.add(identifier)
        if group in groups and groups[group] != record.split:
            raise ValueError(f"dependency group crosses splits: {group}")
        groups[group] = record.split


def validate_source_bounds(
    records: list[Question] | list[ParsingPageGroup], registry: dict[str, dict]
) -> None:
    """Verify original version/hash/page bounds using acquired PDF registry metadata."""
    for record in records:
        if isinstance(record, Question):
            anchors = record.ground_truth.anchors if record.ground_truth else []
            for anchor in anchors:
                _check_source(
                    anchor.document_version_id, anchor.sha256, [anchor.page_index], registry
                )
                if record.allowed_document_version_ids and (
                    anchor.document_version_id not in record.allowed_document_version_ids
                ):
                    raise ValueError("anchor violates explicit report policy")
                document = registry[anchor.document_version_id]
                if record.as_of_date and (
                    not document.get("disclosed_at")
                    or date.fromisoformat(document["disclosed_at"][:10]) > record.as_of_date
                ):
                    raise ValueError("anchor disclosure is unknown or later than as-of date")
        else:
            _check_source(record.document_version_id, record.sha256, record.page_indices, registry)


def _check_source(version: str, sha256: str, pages: list[int], registry: dict[str, dict]) -> None:
    document = registry.get(version)
    if document is None or document.get("sha256") != sha256:
        raise ValueError(f"unknown document version or hash mismatch: {version}")
    count = document.get("page_count")
    if not isinstance(count, int) or count <= 0 or any(page >= count for page in pages):
        raise ValueError(f"missing PDF page count or out-of-bounds anchor: {version}")
