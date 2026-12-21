"""Known data-quality issues that the API reports with the data they affect.

Each entry records a discrepancy that has been found and documented but not resolved. The stored values are never
changed here: the note only tells API clients that a value is disputed and where the evidence is.
"""

from typing import Literal

from pydantic import BaseModel, Field


class DataQualityNote(BaseModel):
    code: str = Field(description="Stable identifier, e.g. yardage_discrepancy")
    severity: Literal["info", "warning"]
    field: str = Field(description="The response field the note is about")
    stored_value: str | None = Field(description="What the database holds and the API returns")
    reported_value: str | None = Field(description="What another source says")
    status: Literal["flagged", "source_discrepancy"]
    message: str
    reference: str = Field(description="Repository document with the evidence")


ROYAL_KAANAPALI_YARDAGE = DataQualityNote(
    code="yardage_discrepancy", severity="warning", field="rounds[].yards", stored_value="5993", reported_value="6013",
    status="flagged",
    message=("The stored hole yardages add up to 5,993; the UC Davis recap gives 6,013. Unresolved until the host "
             "school's official tournament scorecard confirms the set-up, so the stored value is kept."),
    reference="docs/validation-2025.md",
)

# Clippd tournament id -> notes. Add an entry only for a documented discrepancy.
TOURNAMENT_NOTES: dict[str, tuple[DataQualityNote, ...]] = {
    "232994": (ROYAL_KAANAPALI_YARDAGE,),  # 2025 Dr. Donnis Thompson Invitational, Royal Ka'anapali
}


def tournament_notes(tournament_id: str) -> list[DataQualityNote]:
    return list(TOURNAMENT_NOTES.get(tournament_id, ()))


def source_discrepancy_note(school_name: str, note: str | None) -> DataQualityNote:
    """A team row of an official PDF whose printed values disagree with each other (kept exactly as printed)."""
    return DataQualityNote(
        code="printed_total_differs_from_rounds", severity="info", field="teams[].total_strokes", stored_value=None,
        reported_value=None, status="source_discrepancy",
        message=f"{school_name}: {note}" if note else f"{school_name}: the printed total differs from its printed rounds",
        reference="docs/historical-round-totals.md",
    )
