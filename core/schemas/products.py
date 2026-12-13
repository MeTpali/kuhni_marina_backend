from typing import List, Optional
from decimal import Decimal

from pydantic import Field, field_serializer

from core.models.products import ProductType
from core.models.attributes import AttributeFilterType
from core.schemas.categories import CategoryResponse
from .base import BaseSchema


def _decimal_to_json_string(value: Optional[Decimal]) -> Optional[str]:
    """Сериализация Decimal в строку: без дробной части, если она нулевая (например "100" вместо "100.0")."""
    if value is None:
        return None
    if value % 1 == 0:
        return str(int(value))
    return str(value)


# Вложенные схемы для атрибутов и изображений
class ProductAttributeResponse(BaseSchema):
    attribute_id: int
    attribute_name: str
    attribute_unit: Optional[str] = None
    value: str


class ProductImageResponse(BaseSchema):
    id: int
    image_url: str
    is_main: bool


class ProductDiscountInfo(BaseSchema):
    """
    Информация о скидке на продукт.
    final_price — цена для клиента (после реальной скидки или = price в БД).
    display_price — зачёркнутая «было» от FAKE_* (если есть).
    is_fake — True, если display_price сформирован фейковой скидкой.
    """
    discount_percent: Optional[Decimal] = None
    discount_amount: Optional[Decimal] = None
    final_price: Optional[Decimal] = None
    display_price: Optional[Decimal] = None
    is_fake: bool = False
    discount_type: Optional[str] = None  # тип реальной скидки, либо FAKE_* если только fake

    @field_serializer("discount_percent", "discount_amount", "final_price", "display_price")
    def _serialize_decimal_fields(self, value: Optional[Decimal]):
        return _decimal_to_json_string(value)


# Базовые схемы продукта
class ProductBase(BaseSchema):
    name: str
    slug: Optional[str] = None
    category_id: int
    description: Optional[str] = None
    price: Optional[Decimal] = None
    is_new: bool = False
    is_hit: bool = False
    type: ProductType

    @field_serializer("price")
    def _serialize_price(self, value: Optional[Decimal]):
        return _decimal_to_json_string(value)


class ProductCreateRequest(ProductBase):
    content_markdown: Optional[str] = None
    attributes: List[dict] = Field(default_factory=list)  # [{"attribute_id": int, "value": str}]
    images: List[dict] = Field(default_factory=list)  # [{"image_url": str, "is_main": bool}]


class ProductUpdateRequest(BaseSchema):
    name: Optional[str] = None
    slug: Optional[str] = None
    category_id: Optional[int] = None
    description: Optional[str] = None
    content_markdown: Optional[str] = None
    price: Optional[Decimal] = None
    is_new: Optional[bool] = None
    is_hit: Optional[bool] = None
    type: Optional[ProductType] = None
    attributes: Optional[List[dict]] = None
    images: Optional[List[dict]] = None


class ProductResponse(ProductBase):
    id: int
    category: CategoryResponse
    attributes: List[ProductAttributeResponse] = Field(default_factory=list)
    images: List[ProductImageResponse] = Field(default_factory=list)
    is_active: bool = True
    created_at: str
    updated_at: Optional[str] = None
    message: Optional[str] = None
    discount: Optional[ProductDiscountInfo] = None


class ProductDetailResponse(ProductResponse):
    """Полная карточка продукта (GET /products/{id} и GET /products/slug/{slug})."""
    content_markdown: Optional[str] = None


class ProductListItemResponse(BaseSchema):
    id: int
    name: str
    slug: str
    category_id: int
    category_name: Optional[str] = None
    price: Optional[Decimal] = None
    is_new: bool = False
    is_hit: bool = False
    type: ProductType
    images: List[str] = Field(default_factory=list)  # URL изображений, первым — главное
    is_active: bool = True
    discount: Optional[ProductDiscountInfo] = None
    rating: float = 0.0  # средний рейтинг по одобренным отзывам
    reviews_count: int = 0  # количество одобренных отзывов
    is_favourite: bool = False  # в избранном у текущей гостевой сессии

    @field_serializer("price")
    def _serialize_price(self, value: Optional[Decimal]):
        return _decimal_to_json_string(value)


# Фасеты для фильтров каталога
class CategoryFacetItem(BaseSchema):
    id: int
    name: str
    slug: str
    count: int


class CategoryFacetTreeNode(BaseSchema):
    """Узел дерева категорий в фасете: count у родителя = сумма по себе и всем потомкам."""
    id: int
    name: str
    slug: str
    count: int = 0
    children: List["CategoryFacetTreeNode"] = Field(default_factory=list)


class AttributeFacetValue(BaseSchema):
    value: str
    count: int


class AttributeFacetItem(BaseSchema):
    attribute_id: int
    attribute_name: str
    unit: Optional[str] = None
    filter_type: AttributeFilterType = AttributeFilterType.CHECKBOX
    values: List[AttributeFacetValue] = Field(default_factory=list)
    min: Optional[Decimal] = None
    max: Optional[Decimal] = None

    @field_serializer("min", "max")
    def _serialize_range_bounds(self, value: Optional[Decimal]):
        return _decimal_to_json_string(value)


class CatalogFacets(BaseSchema):
    categories: List[CategoryFacetTreeNode] = Field(default_factory=list)
    attributes: List[AttributeFacetItem] = Field(default_factory=list)


# Разрешение прямой ссылки в CategoryFacetTreeNode
CategoryFacetTreeNode.model_rebuild()


class ProductCatalogResponse(BaseSchema):
    items: List[ProductListItemResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
    facets: Optional[CatalogFacets] = None
    message: Optional[str] = None


class ProductIdListResponse(BaseSchema):
    product_ids: List[int]
    total: int
    message: Optional[str] = None


class ProductListResponse(BaseSchema):
    items: List[ProductResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
    message: Optional[str] = None


class ProductDeleteResponse(BaseSchema):
    product_id: int
    message: Optional[str] = None


class ProductFavoriteMutationResponse(BaseSchema):
    product_id: int
    message: Optional[str] = None


# Подсказки поиска (краткий элемент для автодополнения)
class ProductSuggestionItemResponse(BaseSchema):
    """Элемент подсказки поиска: id, slug, наименование, картинка, описание до 150 символов, цена, скидка"""
    id: int
    slug: str
    name: str
    image: Optional[str] = None
    description: Optional[str] = None  # не более 150 символов + "..."
    price: Optional[Decimal] = None
    discount: Optional[ProductDiscountInfo] = None

    @field_serializer("price")
    def _serialize_price(self, value: Optional[Decimal]):
        return _decimal_to_json_string(value)


class ProductSearchSuggestionsResponse(BaseSchema):
    items: List[ProductSuggestionItemResponse]
    message: Optional[str] = None
