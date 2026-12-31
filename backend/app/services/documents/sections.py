"""Validate section edits before sending them to the active editor."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LayoutInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StoryEdit(LayoutInput):
    kind: Literal["header", "footer"]
    variant: Literal["default", "first", "even"] = "default"
    linkedToPrevious: bool | None = None
    alignment: Literal["left", "center", "right"] | None = None
    text: str | None = Field(
        default=None,
        max_length=4096,
        description=(
            "Replace the complete story with this single paragraph. Tokens {PAGE}, {NUMPAGES}, "
            "{SECTIONPAGES}, {TITLE} insert native fields. Empty string clears. Omit to retain all contents."
        ),
    )

    @model_validator(mode="after")
    def check_edit(self):
        if self.linkedToPrevious and (self.text is not None or self.alignment):
            raise ValueError("An inherited story cannot have local edits")
        if self.text is not None and any(x in self.text for x in ("\r", "\n", "\x00")):
            raise ValueError("Header/footer text must be a single paragraph")
        return self


class SectionEdit(LayoutInput):
    section: int = Field(ge=1, description="One-based section index in the resulting document.")
    differentFirstPage: bool | None = None
    evenAndOddHeaders: bool | None = Field(None, description="Document-wide odd/even switch.")
    pageFormat: Literal["decimal", "upperRoman", "lowerRoman", "upperLetter", "lowerLetter"] | None = None
    pageStart: int | Literal["continue"] | None = Field(
        None, description="Start at this number, or continue numbering."
    )
    stories: list[StoryEdit] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def check_edit(self):
        if isinstance(self.pageStart, int) and not 0 <= self.pageStart <= 32767:
            raise ValueError("pageStart must be 0–32767")
        if len({(s.kind, s.variant) for s in self.stories}) != len(self.stories):
            raise ValueError("Duplicate story edits")
        if self.section == 1 and any(s.linkedToPrevious for s in self.stories):
            raise ValueError("The first section has no previous section")
        return self
