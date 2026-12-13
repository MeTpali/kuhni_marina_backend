import logging
from typing import List, Optional, Set
from math import ceil
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException, status

from repositories.products import ProductRepository
from repositories.categories import CategoryRepository
from repositories.discounts import DiscountRepository
from repositories.reviews import ReviewRepository
from repositories.guest_session_favorites import GuestSessionFavoriteRepository
from core.models.products import ProductType
from core.models.categories import CategoryType
from core.models.attributes import Attribute, AttributeFilterType
from core.models.discounts import DiscountType
from core.schemas.attributes import is_numeric_attribute_value
from core.schemas.products import (
    ProductCreateRequest,
    ProductUpdateRequest,
    ProductResponse,
    ProductDetailResponse,
    ProductListItemResponse,
    ProductCatalogResponse,
    ProductIdListResponse,
    ProductListResponse,
    ProductDeleteResponse,
    ProductAttributeResponse,
    ProductImageResponse,
    ProductDiscountInfo,
    ProductSuggestionItemResponse,
    ProductSearchSuggestionsResponse,
    CatalogFacets,
    CategoryFacetTreeNode,
    AttributeFacetItem,
    AttributeFacetValue,
    ProductFavoriteMutationResponse,
)
from core.schemas.categories import CategoryResponse
from sqlalchemy import select

logger = logging.getLogger(__name__)


class ProductService:
    def __init__(self, repository: ProductRepository):
        self.repository = repository

    async def _validate_product_attribute_values(self, attributes: List[dict]) -> None:
        if not attributes:
            return
        for attr_data in attributes:
            attr_id = attr_data.get("attribute_id")
            value = attr_data.get("value")
            if attr_id is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="У атрибута продукта должен быть attribute_id",
                )
            if value is None or not str(value).strip():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Значение атрибута не может быть пустым",
                )
            result = await self.repository.session.execute(
                select(Attribute).where(Attribute.id == attr_id)
            )
            attribute = result.scalar_one_or_none()
            if attribute is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Атрибут с id {attr_id} не найден",
                )
            filter_type = attribute.filter_type
            if isinstance(filter_type, str):
                filter_type = AttributeFilterType(filter_type)
            cleaned = str(value).strip()
            if filter_type == AttributeFilterType.RANGE and not is_numeric_attribute_value(cleaned):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Для атрибута «{attribute.name}» (range) значение должно быть числом "
                        f"без единиц измерения, например: 2400"
                    ),
                )
            attr_data["value"] = cleaned

    def _calculate_discount_info(
        self,
        price: Optional[Decimal],
        real_discount=None,
        fake_discount=None,
    ) -> Optional[ProductDiscountInfo]:
        """
        Собрать ProductDiscountInfo из независимых real и fake скидок.
        price в БД не меняется; fake влияет только на display_price («было»).
        """
        if price is None or price <= 0:
            return None
        if real_discount is None and fake_discount is None:
            return None

        if not isinstance(price, Decimal):
            price = Decimal(str(price))

        final_price = price
        discount_percent: Optional[Decimal] = None
        discount_amount: Optional[Decimal] = None
        real_type: Optional[str] = None

        if real_discount is not None:
            discount_type = real_discount.discount_type
            if isinstance(discount_type, str):
                discount_type = DiscountType(discount_type)
            value = real_discount.value
            if not isinstance(value, Decimal):
                value = Decimal(str(value))

            if discount_type == DiscountType.PERCENTAGE:
                discount_percent = value
                discount_amount = price * (value / Decimal(100))
                final_price = price - discount_amount
            else:
                # FIXED
                discount_amount = min(value, price)
                discount_percent = (discount_amount / price) * Decimal(100) if price > 0 else Decimal(0)
                final_price = price - discount_amount

            if final_price < 0:
                final_price = Decimal(0)
                discount_amount = price
                discount_percent = Decimal(100)

            real_type = discount_type.value

        display_price: Optional[Decimal] = None
        is_fake = False
        fake_type: Optional[str] = None

        if fake_discount is not None:
            discount_type = fake_discount.discount_type
            if isinstance(discount_type, str):
                discount_type = DiscountType(discount_type)
            value = fake_discount.value
            if not isinstance(value, Decimal):
                value = Decimal(str(value))

            if discount_type == DiscountType.FAKE_PERCENTAGE:
                display_price = price * (Decimal(1) + value / Decimal(100))
            else:
                # FAKE_FIXED
                display_price = price + value

            is_fake = True
            fake_type = discount_type.value

            # Если реальной скидки нет — заполняем percent/amount для UI «скидки»
            if real_discount is None and display_price > final_price:
                discount_amount = display_price - final_price
                discount_percent = (
                    (discount_amount / display_price) * Decimal(100) if display_price > 0 else Decimal(0)
                )

        return ProductDiscountInfo(
            discount_percent=round(discount_percent, 2) if discount_percent is not None else None,
            discount_amount=round(discount_amount, 2) if discount_amount is not None else None,
            final_price=round(final_price, 2),
            display_price=round(display_price, 2) if display_price is not None else None,
            is_fake=is_fake,
            discount_type=real_type or fake_type,
        )

    async def _get_product_discount(
        self,
        product_id: int,
        category_id: int,
        product_type: ProductType,
        price: Optional[Decimal],
    ) -> Optional[ProductDiscountInfo]:
        """
        Получить информацию о скидке для продукта (real + fake слоты).
        """
        if price is None or price <= 0:
            return None

        discount_repo = DiscountRepository(self.repository.session)
        real, fake = await discount_repo.get_active_discounts_for_product(
            product_id=product_id,
            category_id=category_id,
            product_type=product_type,
        )

        return self._calculate_discount_info(price, real_discount=real, fake_discount=fake)

    @staticmethod
    def _truncate_description(description: Optional[str], max_length: int = 150) -> Optional[str]:
        """Обрезать описание до max_length символов с '...' в конце."""
        if not description or not description.strip():
            return None
        s = description.strip()
        if len(s) <= max_length:
            return s
        return s[:max_length].rstrip() + "..."

    async def _build_product_response(
        self,
        product,
        *,
        message: str,
        include_content_markdown: bool = False,
    ) -> ProductResponse | ProductDetailResponse:
        category_response = None
        if product.category:
            category_response = CategoryResponse(
                id=product.category.id,
                name=product.category.name,
                slug=product.category.slug,
                parent_id=product.category.parent_id,
                type=product.category.type,
                image_url=product.category.image_url,
                is_active=product.category.is_active,
                message=None,
            )

        attributes_response = []
        if product.attributes:
            for pa in product.attributes:
                attributes_response.append(
                    ProductAttributeResponse(
                        attribute_id=pa.attribute_id,
                        attribute_name=pa.attribute.name if pa.attribute else "",
                        attribute_unit=pa.attribute.unit if pa.attribute else None,
                        value=pa.value,
                    )
                )

        images_response = []
        if product.images:
            for img in product.images:
                images_response.append(
                    ProductImageResponse(
                        id=img.id,
                        image_url=img.image_url,
                        is_main=img.is_main,
                    )
                )

        discount = await self._get_product_discount(
            product_id=product.id,
            category_id=product.category_id,
            product_type=ProductType(product.type) if isinstance(product.type, str) else product.type,
            price=product.price,
        )

        common = dict(
            id=product.id,
            name=product.name,
            slug=product.slug,
            category_id=product.category_id,
            description=product.description,
            price=product.price,
            is_new=product.is_new,
            is_hit=product.is_hit,
            type=ProductType(product.type) if isinstance(product.type, str) else product.type,
            category=category_response,
            attributes=attributes_response,
            images=images_response,
            is_active=product.is_active,
            created_at=product.created_at.isoformat() if product.created_at else None,
            updated_at=product.updated_at.isoformat() if product.updated_at else None,
            message=message,
            discount=discount,
        )

        if include_content_markdown:
            return ProductDetailResponse(
                **common,
                content_markdown=product.content_markdown,
            )
        return ProductResponse(**common)

    @staticmethod
    def _build_category_facet_tree(
        categories_flat: list,
        facet_count_by_id: dict,
    ) -> List[CategoryFacetTreeNode]:
        """
        Строит дерево категорий для фасета. В каждом узле count = прямые товары этой категории;
        после агрегации у родителя count += сумма count всех детей (итого у родителя — сумма по поддереву).
        """
        nodes: dict[int, CategoryFacetTreeNode] = {}
        roots: List[CategoryFacetTreeNode] = []

        for cat in categories_flat:
            node = CategoryFacetTreeNode(
                id=cat.id,
                name=cat.name,
                slug=cat.slug,
                count=facet_count_by_id.get(cat.id, 0),
                children=[],
            )
            nodes[cat.id] = node

        for cat in categories_flat:
            node = nodes[cat.id]
            parent_id = getattr(cat, "parent_id", None)
            if parent_id and parent_id in nodes:
                nodes[parent_id].children.append(node)
            else:
                roots.append(node)

        def aggregate_count(node: CategoryFacetTreeNode) -> None:
            for child in node.children:
                aggregate_count(child)
            node.count += sum(c.count for c in node.children)

        for root in roots:
            aggregate_count(root)

        return roots

    async def _build_catalog_list_items(
        self,
        products: List,
        favorite_product_ids: Set[int],
    ) -> List[ProductListItemResponse]:
        """Собрать элементы списка каталога (рейтинги, скидки, is_favourite)."""
        if not products:
            return []
        product_ids = [p.id for p in products]
        review_repo = ReviewRepository(self.repository.session)
        review_stats = await review_repo.get_approved_review_stats_by_product_ids(product_ids)

        items: List[ProductListItemResponse] = []
        for product in products:
            sorted_images = sorted(
                product.images,
                key=lambda img: (0 if img.is_main else 1),
            )
            images = [img.image_url for img in sorted_images]

            discount = await self._get_product_discount(
                product_id=product.id,
                category_id=product.category_id,
                product_type=ProductType(product.type) if isinstance(product.type, str) else product.type,
                price=product.price,
            )

            rating, reviews_count = review_stats.get(product.id, (0.0, 0))
            items.append(
                ProductListItemResponse(
                    id=product.id,
                    name=product.name,
                    slug=product.slug,
                    category_id=product.category_id,
                    category_name=product.category.name if product.category else None,
                    price=product.price,
                    is_new=product.is_new,
                    is_hit=product.is_hit,
                    type=ProductType(product.type) if isinstance(product.type, str) else product.type,
                    images=images,
                    is_active=product.is_active,
                    discount=discount,
                    rating=rating,
                    reviews_count=reviews_count,
                    is_favourite=product.id in favorite_product_ids,
                )
            )
        return items

    async def get_catalog_items_by_ids(
        self,
        product_ids: List[int],
        guest_session_id: Optional[UUID] = None,
    ) -> List[ProductListItemResponse]:
        """Карточки каталога по списку id (порядок сохраняется)."""
        if not product_ids:
            return []

        products = await self.repository.get_products_by_ids_preserve_order(product_ids)
        favorite_ids: Set[int] = set()
        if guest_session_id and products:
            fav_repo = GuestSessionFavoriteRepository(self.repository.session)
            favorite_ids = await fav_repo.get_favorite_product_ids_among(
                guest_session_id,
                [p.id for p in products],
            )
        return await self._build_catalog_list_items(products, favorite_ids)

    async def get_product_catalog(
        self,
        page: int = 1,
        page_size: int = 20,
        category_ids: List[int] = None,
        attribute_filters: List[dict] = None,
        is_hit: Optional[bool] = None,
        is_new: Optional[bool] = None,
        has_discount: Optional[bool] = None,
        campaign_id: Optional[int] = None,
        product_type: Optional[ProductType] = None,
        search_query: Optional[str] = None,
        guest_session_id: Optional[UUID] = None,
    ) -> ProductCatalogResponse:
        """
        Получить каталог продуктов с фильтрами и пагинацией.
        """
        logger.info(
            "Service call: get_product_catalog page=%s, page_size=%s, category_ids=%s, is_hit=%s, is_new=%s, has_discount=%s, product_type=%s, search_query=%s",
            page,
            page_size,
            category_ids,
            is_hit,
            is_new,
            has_discount,
            product_type,
            search_query,
        )

        products, total = await self.repository.get_product_catalog(
            page=page,
            page_size=page_size,
            category_ids=category_ids,
            attribute_filters=attribute_filters,
            is_hit=is_hit,
            is_new=is_new,
            has_discount=has_discount,
            campaign_id=campaign_id,
            product_type=product_type,
            search_query=search_query,
        )

        # Фасеты: категории (дерево с count = сумма по себе и потомкам), атрибуты (без attribute_filters)
        category_facet_rows = await self.repository.get_catalog_category_facets(
            is_hit=is_hit,
            is_new=is_new,
            has_discount=has_discount,
            campaign_id=campaign_id,
            product_type=product_type,
            search_query=search_query,
        )
        attribute_facet_rows = await self.repository.get_catalog_attribute_facets(
            category_ids=category_ids,
            is_hit=is_hit,
            is_new=is_new,
            has_discount=has_discount,
            campaign_id=campaign_id,
            product_type=product_type,
            search_query=search_query,
        )

        # Прямые счётчики по category_id (товары с этой категорией)
        facet_count_by_id = {cat_id: count for cat_id, _name, _slug, count in category_facet_rows}

        # Дерево категорий: берём по типу продукта или все
        category_repo = CategoryRepository(self.repository.session)
        if product_type is not None:
            cat_type = CategoryType(product_type.value) if hasattr(product_type, "value") else product_type
            categories_flat = await category_repo.get_categories_by_type(cat_type)
        else:
            categories_flat = await category_repo.get_all_categories()

        categories_facet = self._build_category_facet_tree(categories_flat, facet_count_by_id)
        # Группируем атрибуты по attribute_id
        attributes_facet = [
            AttributeFacetItem(
                attribute_id=item["attribute_id"],
                attribute_name=item["attribute_name"],
                unit=item["unit"],
                filter_type=item["filter_type"],
                values=[
                    AttributeFacetValue(value=v["value"], count=v["count"])
                    for v in item.get("values", [])
                ],
                min=item.get("min"),
                max=item.get("max"),
            )
            for item in attribute_facet_rows
        ]

        facets = CatalogFacets(categories=categories_facet, attributes=attributes_facet)

        favorite_ids: Set[int] = set()
        if guest_session_id and products:
            fav_repo = GuestSessionFavoriteRepository(self.repository.session)
            favorite_ids = await fav_repo.get_favorite_product_ids_among(
                guest_session_id,
                [p.id for p in products],
            )

        items = await self._build_catalog_list_items(products, favorite_ids)

        total_pages = ceil(total / page_size) if page_size > 0 else 0

        response = ProductCatalogResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
            facets=facets,
            message="Каталог продуктов успешно получен",
        )
        logger.info("Service: fetched %d products (total: %d)", len(items), total)
        return response

    async def get_catalog_hits(
        self,
        page: int = 1,
        page_size: int = 20,
        category_ids: List[int] = None,
        attribute_filters: List[dict] = None,
        product_type: Optional[ProductType] = None,
        guest_session_id: Optional[UUID] = None,
    ) -> ProductCatalogResponse:
        """Получить каталог продуктов-хитов с пагинацией."""
        return await self.get_product_catalog(
            page=page,
            page_size=page_size,
            category_ids=category_ids,
            attribute_filters=attribute_filters,
            is_hit=True,
            product_type=product_type,
            guest_session_id=guest_session_id,
        )

    async def get_catalog_new(
        self,
        page: int = 1,
        page_size: int = 20,
        category_ids: List[int] = None,
        attribute_filters: List[dict] = None,
        product_type: Optional[ProductType] = None,
        guest_session_id: Optional[UUID] = None,
    ) -> ProductCatalogResponse:
        """Получить каталог новинок с пагинацией."""
        return await self.get_product_catalog(
            page=page,
            page_size=page_size,
            category_ids=category_ids,
            attribute_filters=attribute_filters,
            is_new=True,
            product_type=product_type,
            guest_session_id=guest_session_id,
        )

    async def get_catalog_discounts(
        self,
        page: int = 1,
        page_size: int = 20,
        category_ids: List[int] = None,
        attribute_filters: List[dict] = None,
        product_type: Optional[ProductType] = None,
        guest_session_id: Optional[UUID] = None,
    ) -> ProductCatalogResponse:
        """Получить каталог продуктов со скидкой с пагинацией."""
        return await self.get_product_catalog(
            page=page,
            page_size=page_size,
            category_ids=category_ids,
            attribute_filters=attribute_filters,
            has_discount=True,
            product_type=product_type,
            guest_session_id=guest_session_id,
        )

    async def get_favorite_products_catalog(
        self,
        guest_session_id: UUID,
        page: int = 1,
        page_size: int = 20,
    ) -> ProductCatalogResponse:
        """Страница избранных товаров в формате каталога (без фасетов)."""
        fav_repo = GuestSessionFavoriteRepository(self.repository.session)
        ids, total = await fav_repo.get_paginated_favorite_product_ids(
            guest_session_id, page, page_size
        )
        if not ids:
            total_pages = ceil(total / page_size) if page_size > 0 else 0
            return ProductCatalogResponse(
                items=[],
                total=total,
                page=page,
                page_size=page_size,
                total_pages=total_pages,
                facets=None,
                message="Избранные продукты успешно получены",
            )

        products = await self.repository.get_products_by_ids_preserve_order(ids)
        favorite_ids = set(ids)
        items = await self._build_catalog_list_items(products, favorite_ids)
        total_pages = ceil(total / page_size) if page_size > 0 else 0
        return ProductCatalogResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
            facets=None,
            message="Избранные продукты успешно получены",
        )

    async def add_product_to_favorites(
        self, guest_session_id: UUID, product_id: int
    ) -> ProductFavoriteMutationResponse:
        product = await self.repository.get_product_by_id(product_id)
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Продукт с id {product_id} не найден",
            )
        fav_repo = GuestSessionFavoriteRepository(self.repository.session)
        added = await fav_repo.add_if_absent(guest_session_id, product_id)
        return ProductFavoriteMutationResponse(
            product_id=product_id,
            message="Добавлено в избранное" if added else "Уже в избранном",
        )

    async def remove_product_from_favorites(
        self, guest_session_id: UUID, product_id: int
    ) -> ProductFavoriteMutationResponse:
        fav_repo = GuestSessionFavoriteRepository(self.repository.session)
        n = await fav_repo.remove(guest_session_id, product_id)
        if n == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Товар не найден в избранном",
            )
        return ProductFavoriteMutationResponse(
            product_id=product_id,
            message="Удалено из избранного",
        )

    async def get_search_suggestions(
        self,
        text: str,
        product_type: Optional[ProductType] = None,
        limit: int = 10,
    ) -> ProductSearchSuggestionsResponse:
        """
        Подсказки поиска для автодополнения: id, slug, картинка (опционально),
        описание не более 150 символов с троеточием, цена, скидка (опционально).
        """
        products = await self.repository.get_product_search_suggestions(
            search_query=text,
            product_type=product_type,
            limit=limit,
        )
        items = []
        for product in products:
            main_image = None
            for img in product.images:
                if img.is_main:
                    main_image = img.image_url
                    break
            if not main_image and product.images:
                main_image = product.images[0].image_url

            discount = await self._get_product_discount(
                product_id=product.id,
                category_id=product.category_id,
                product_type=ProductType(product.type) if isinstance(product.type, str) else product.type,
                price=product.price,
            )

            items.append(
                ProductSuggestionItemResponse(
                    id=product.id,
                    slug=product.slug,
                    name=product.name,
                    image=main_image,
                    description=self._truncate_description(product.description),
                    price=product.price,
                    discount=discount,
                )
            )
        return ProductSearchSuggestionsResponse(
            items=items,
            message="Подсказки поиска получены",
        )

    async def get_product_ids(
        self,
        category_ids: List[int] = None,
        attribute_filters: List[dict] = None,
    ) -> ProductIdListResponse:
        """
        Получить список ID продуктов с фильтрами.
        """
        logger.info(
            "Service call: get_product_ids category_ids=%s, attribute_filters=%s",
            category_ids,
            attribute_filters,
        )

        product_ids = await self.repository.get_product_ids(
            category_ids=category_ids,
            attribute_filters=attribute_filters,
        )

        response = ProductIdListResponse(
            product_ids=list(product_ids),
            total=len(product_ids),
            message="Список ID продуктов успешно получен",
        )
        logger.info("Service: fetched %d product IDs", len(product_ids))
        return response

    async def get_product_by_id(self, product_id: int) -> ProductDetailResponse:
        """
        Получить продукт по идентификатору с категорией, атрибутами и изображениями.
        """
        logger.info("Service call: get_product_by_id %s", product_id)
        product = await self.repository.get_product_by_id(product_id)
        if not product:
            logger.error("Product %s not found", product_id)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Продукт с id {product_id} не найден",
            )

        response = await self._build_product_response(
            product,
            message="Продукт успешно найден",
            include_content_markdown=True,
        )
        logger.info("Service: product %s retrieved", product_id)
        return response

    async def get_product_by_slug(self, slug: str) -> ProductDetailResponse:
        """
        Получить продукт по slug с категорией, атрибутами и изображениями.
        """
        logger.info("Service call: get_product_by_slug '%s'", slug)
        product = await self.repository.get_product_by_slug(slug)
        if not product:
            logger.error("Product with slug '%s' not found", slug)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Продукт со slug '{slug}' не найден",
            )
        return await self.get_product_by_id(product.id)

    async def create_product(self, request: ProductCreateRequest) -> ProductResponse:
        """
        Создать новый продукт.
        """
        logger.info("Service call: create_product name=%s", request.name)

        # Валидация категории
        from repositories.categories import CategoryRepository
        from db.session import get_async_session
        from sqlalchemy.ext.asyncio import AsyncSession

        # Получаем сессию из репозитория
        category_repo = CategoryRepository(self.repository.session)
        category = await category_repo.get_category_by_id(request.category_id)
        if not category:
            logger.error("Category %s not found", request.category_id)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Категория с id {request.category_id} не найдена",
            )

        await self._validate_product_attribute_values(request.attributes)

        product = await self.repository.create_product(request)

        # Формируем ответ
        category_response = CategoryResponse(
            id=category.id,
            name=category.name,
            slug=category.slug,
            parent_id=category.parent_id,
            type=category.type,
            image_url=category.image_url,
            is_active=category.is_active,
            message=None,
        )

        attributes_response = []
        if product.attributes:
            for pa in product.attributes:
                await self.repository.session.refresh(pa, ["attribute"])
                attributes_response.append(
                    ProductAttributeResponse(
                        attribute_id=pa.attribute_id,
                        attribute_name=pa.attribute.name if pa.attribute else "",
                        attribute_unit=pa.attribute.unit if pa.attribute else None,
                        value=pa.value,
                    )
                )

        images_response = []
        if product.images:
            for img in product.images:
                images_response.append(
                    ProductImageResponse(
                        id=img.id,
                        image_url=img.image_url,
                        is_main=img.is_main,
                    )
                )

        # Вычисляем скидку
        discount = await self._get_product_discount(
            product_id=product.id,
            category_id=product.category_id,
            product_type=ProductType(product.type) if isinstance(product.type, str) else product.type,
            price=product.price,
        )

        response = ProductResponse(
            id=product.id,
            name=product.name,
            slug=product.slug,
            category_id=product.category_id,
            description=product.description,
            price=product.price,
            is_new=product.is_new,
            is_hit=product.is_hit,
            type=ProductType(product.type) if isinstance(product.type, str) else product.type,
            category=category_response,
            attributes=attributes_response,
            images=images_response,
            is_active=product.is_active,
            created_at=product.created_at.isoformat() if product.created_at else None,
            updated_at=product.updated_at.isoformat() if product.updated_at else None,
            message="Продукт успешно создан",
            discount=discount,
        )
        logger.info("Service: product %s created", product.id)
        return response

    async def update_product(
        self, product_id: int, request: ProductUpdateRequest
    ) -> ProductResponse:
        """
        Обновить продукт по идентификатору.
        """
        logger.info("Service call: update_product %s", product_id)

        # Валидация категории, если указана
        if request.category_id is not None:
            from repositories.categories import CategoryRepository

            category_repo = CategoryRepository(self.repository.session)
            category = await category_repo.get_category_by_id(request.category_id)
            if not category:
                logger.error("Category %s not found", request.category_id)
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Категория с id {request.category_id} не найдена",
                )

        if request.attributes is not None:
            await self._validate_product_attribute_values(request.attributes)

        product = await self.repository.update_product(product_id, request)
        if not product:
            logger.error("Product %s not found for update", product_id)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Продукт с id {product_id} не найден",
            )

        # Формируем ответ
        category_response = None
        if product.category:
            category_response = CategoryResponse(
                id=product.category.id,
                name=product.category.name,
                slug=product.category.slug,
                parent_id=product.category.parent_id,
                type=product.category.type,
                image_url=product.category.image_url,
                is_active=product.category.is_active,
                message=None,
            )

        attributes_response = []
        if product.attributes:
            for pa in product.attributes:
                await self.repository.session.refresh(pa, ["attribute"])
                attributes_response.append(
                    ProductAttributeResponse(
                        attribute_id=pa.attribute_id,
                        attribute_name=pa.attribute.name if pa.attribute else "",
                        attribute_unit=pa.attribute.unit if pa.attribute else None,
                        value=pa.value,
                    )
                )

        images_response = []
        if product.images:
            for img in product.images:
                images_response.append(
                    ProductImageResponse(
                        id=img.id,
                        image_url=img.image_url,
                        is_main=img.is_main,
                    )
                )

        # Вычисляем скидку
        discount = await self._get_product_discount(
            product_id=product.id,
            category_id=product.category_id,
            product_type=ProductType(product.type) if isinstance(product.type, str) else product.type,
            price=product.price,
        )

        response = ProductResponse(
            id=product.id,
            name=product.name,
            slug=product.slug,
            category_id=product.category_id,
            description=product.description,
            price=product.price,
            is_new=product.is_new,
            is_hit=product.is_hit,
            type=ProductType(product.type) if isinstance(product.type, str) else product.type,
            category=category_response,
            attributes=attributes_response,
            images=images_response,
            is_active=product.is_active,
            created_at=product.created_at.isoformat() if product.created_at else None,
            updated_at=product.updated_at.isoformat() if product.updated_at else None,
            message="Продукт успешно обновлен",
            discount=discount,
        )
        logger.info("Service: product %s updated", product_id)
        return response

    async def delete_product(self, product_id: int) -> ProductDeleteResponse:
        """
        Удалить продукт (деактивировать).
        """
        logger.info("Service call: delete_product %s", product_id)
        success = await self.repository.deactivate_product(product_id)
        if not success:
            logger.error("Product %s not found for deletion", product_id)
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Продукт с id {product_id} не найден",
            )

        response = ProductDeleteResponse(
            product_id=product_id,
            message="Продукт успешно деактивирован",
        )
        logger.info("Service: product %s deactivated", product_id)
        return response
