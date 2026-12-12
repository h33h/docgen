"""Strict scalar types and partial role overrides for style profiles."""

from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field, FiniteFloat, model_validator

from .common import StrictModel

PROFILE_DIR = Path(__file__).with_name("defaults")

PositiveNumber = Annotated[FiniteFloat, Field(gt=0)]
NonNegativeNumber = Annotated[FiniteFloat, Field(ge=0)]
HexColor = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]
FontName = Annotated[str, Field(min_length=1)]


class RoleDefaultsModel(StrictModel):
    """Keep the role's defaults when only some of its properties are supplied."""

    @model_validator(mode="before")
    @classmethod
    def merge_role_defaults(cls, data):
        if not isinstance(data, dict):
            return data
        result = dict(data)
        for name, value in data.items():
            field = cls.model_fields.get(name)
            if field and isinstance(field.default, BaseModel) and isinstance(value, dict):
                result[name] = field.default.model_dump() | value
        return result
