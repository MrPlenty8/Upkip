"""Shared request types."""

from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, StringConstraints

from app.config import get_settings
from app.services.contacts import normalize_phone


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


def _currency(value: str) -> str:
    if value not in get_settings().currencies:
        raise ValueError(f"Choose one of {', '.join(get_settings().currencies)}.")
    return value


NameStr = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Text = Annotated[str, StringConstraints(min_length=1, max_length=5000)]
OptText = Annotated[str, StringConstraints(max_length=5000)]
Email = Annotated[EmailStr, StringConstraints(max_length=254, to_lower=True)]
Phone = Annotated[str, AfterValidator(normalize_phone)]
Currency = Annotated[str, AfterValidator(_currency)]


class Note(Input):
    note: Text
