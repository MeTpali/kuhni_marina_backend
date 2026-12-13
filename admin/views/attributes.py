from sqladmin import ModelView

from core.models.attributes import Attribute, AttributeFilterType


class AttributeAdmin(ModelView, model=Attribute):
    name = "Атрибут"
    name_plural = "Атрибуты"
    icon = "fa-solid fa-tag"
    column_list = [Attribute.id, Attribute.name, Attribute.unit, Attribute.filter_type]
    column_details_list = [Attribute.id, Attribute.name, Attribute.unit, Attribute.filter_type]
    column_searchable_list = [Attribute.name]
    column_sortable_list = [Attribute.id, Attribute.name, Attribute.filter_type]
    column_labels = {
        Attribute.id: "ID",
        Attribute.name: "Название",
        Attribute.unit: "Единица измерения",
        Attribute.filter_type: "Тип фильтра",
    }
    form_columns = [Attribute.name, Attribute.unit, Attribute.filter_type]
    form_args = {
        "filter_type": {
            "choices": [
                (AttributeFilterType.CHECKBOX.value, "Чекбоксы"),
                (AttributeFilterType.RANGE.value, "Слайдер (диапазон)"),
            ],
        }
    }
