from fastapi import Request
from sqladmin import ModelView
from sqlalchemy import select

from core.models.attributes import Attribute, AttributeFilterType
from core.models.db_helper import db_helper
from core.models.product_attributes import ProductAttribute
from core.schemas.attributes import is_numeric_attribute_value


class ProductAttributeAdmin(ModelView, model=ProductAttribute):
    name = "Атрибут продукта"
    name_plural = "Атрибуты продуктов"
    icon = "fa-solid fa-list"
    column_list = [ProductAttribute.product_id, ProductAttribute.attribute_id, ProductAttribute.value]
    column_details_list = [ProductAttribute.product_id, ProductAttribute.attribute_id, ProductAttribute.value]
    column_searchable_list = [ProductAttribute.value]
    column_sortable_list = [ProductAttribute.product_id, ProductAttribute.attribute_id]
    column_labels = {
        ProductAttribute.product_id: "Продукт",
        ProductAttribute.attribute_id: "Атрибут",
        ProductAttribute.value: "Значение",
    }
    form_columns = [ProductAttribute.product, ProductAttribute.attribute, ProductAttribute.value]
    form_ajax_refs = {
        "product": {
            "fields": ("name", "id"),
            "order_by": "name",
        },
        "attribute": {
            "fields": ("name", "id"),
            "order_by": "name",
        }
    }

    async def _validate_range_value(self, data: dict) -> None:
        attribute = data.get("attribute")
        value = data.get("value")
        attribute_id = None

        if attribute is not None:
            attribute_id = getattr(attribute, "id", attribute)
        elif data.get("attribute_id") is not None:
            attribute_id = data.get("attribute_id")

        if attribute_id is None or value is None:
            return

        async with db_helper.session_factory() as session:
            result = await session.execute(select(Attribute).where(Attribute.id == int(attribute_id)))
            attr = result.scalar_one_or_none()
            if attr is None:
                raise ValueError(f"Атрибут с id {attribute_id} не найден")

            filter_type = attr.filter_type
            if isinstance(filter_type, str):
                filter_type = AttributeFilterType(filter_type)

            cleaned = str(value).strip()
            if filter_type == AttributeFilterType.RANGE and not is_numeric_attribute_value(cleaned):
                raise ValueError(
                    f"Для атрибута «{attr.name}» (range) значение должно быть числом "
                    f"без единиц измерения, например: 2400"
                )
            data["value"] = cleaned

    async def insert_model(self, request: Request, data: dict) -> ProductAttribute:
        await self._validate_range_value(data)
        return await super().insert_model(request, data)

    async def update_model(self, request: Request, pk: str, data: dict) -> ProductAttribute:
        await self._validate_range_value(data)
        return await super().update_model(request, pk, data)
