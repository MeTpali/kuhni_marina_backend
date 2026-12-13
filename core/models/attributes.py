from sqlalchemy import (
    Column,
    Integer,
    String,
    Enum,
)
from sqlalchemy.orm import relationship
import enum
from .base import Base


class AttributeFilterType(str, enum.Enum):
    CHECKBOX = "CHECKBOX"
    RANGE = "RANGE"


# 5. Модель Attribute
class Attribute(Base):
    __tablename__ = "attributes"

    # ID характеристики
    id = Column(Integer, primary_key=True, index=True)
    # Название характеристики
    name = Column(String, nullable=False)
    # Единица измерения
    unit = Column(String, nullable=True)
    # Тип фильтра в каталоге
    filter_type = Column(
        Enum(
            AttributeFilterType,
            name="attribute_filter_type",
            create_type=False,
            native_enum=True,
        ),
        nullable=False,
        default=AttributeFilterType.CHECKBOX,
        server_default=AttributeFilterType.CHECKBOX.value,
    )

    # Связи
    product_attributes = relationship("ProductAttribute", back_populates="attribute")

    def __repr__(self):
        unit_str = f" ({self.unit})" if self.unit else ""
        return f"{self.id} - {self.name}{unit_str}"
