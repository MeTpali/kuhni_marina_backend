from typing import List, Optional
from decimal import Decimal, InvalidOperation
import re

from .base import BaseSchema
from core.models.attributes import AttributeFilterType


_NUMERIC_VALUE_RE = re.compile(r"^-?\d+(\.\d+)?$")


def is_numeric_attribute_value(value: str) -> bool:
    """Числовое значение для range: только цифры, опционально минус и точка."""
    if value is None:
        return False
    s = value.strip()
    if not s or not _NUMERIC_VALUE_RE.match(s):
        return False
    try:
        Decimal(s)
        return True
    except (InvalidOperation, ValueError):
        return False


def parse_numeric_attribute_value(value: str) -> Decimal:
    return Decimal(value.strip())


class AttributeBase(BaseSchema):
    name: str
    unit: Optional[str] = None
    filter_type: AttributeFilterType = AttributeFilterType.CHECKBOX


class AttributeCreateRequest(AttributeBase):
    pass


class AttributeUpdateRequest(BaseSchema):
    name: str
    unit: Optional[str] = None
    filter_type: Optional[AttributeFilterType] = None


class AttributeResponse(AttributeBase):
    id: int
    message: Optional[str] = None


class AttributeListResponse(BaseSchema):
    items: List[AttributeResponse]
    message: Optional[str] = None


class AttributeDeleteResponse(BaseSchema):
    attribute_id: int
    message: Optional[str] = None
