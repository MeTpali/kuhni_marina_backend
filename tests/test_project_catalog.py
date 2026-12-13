import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import configure_mappers

from core.models.base import Base
from core.models.products import Product
from core.schemas.products import ProductCreateRequest, ProductUpdateRequest
from repositories.products import ProductRepository


@pytest.mark.parametrize(
    ('payload', 'expected'),
    [({}, Decimal('125000')), ({'price': None}, None), ({'price': '45000'}, Decimal('45000'))],
)
def test_optional_price_update(payload, expected):
    """An omitted price is preserved; explicit null clears it."""
    session = AsyncMock(spec=AsyncSession)
    product = Product(id=7, price=Decimal('125000'), attributes=[])
    repository = ProductRepository(session)
    repository.get_product_by_id = AsyncMock(return_value=product)

    result = asyncio.run(repository.update_product(7, ProductUpdateRequest(**payload)))

    assert result.price == expected
    session.commit.assert_awaited_once()


def test_project_can_be_created_without_price():
    request = ProductCreateRequest(name='Kitchen project', category_id=1, type='KITCHEN')
    assert request.price is None
    assert request.model_dump(mode='json')['price'] is None
    assert Product.__table__.c.price.nullable


def test_retired_models_are_not_registered():
    configure_mappers()
    assert not {'projects', 'project_images', 'project_products'} & set(Base.metadata.tables)
    assert 'products' in Base.metadata.tables


def test_catalog_routes_remain_and_legacy_routes_are_removed():
    from main import app

    paths = app.openapi()['paths']
    assert any('/products' in path for path in paths)
    assert not any('/projects' in path or '/project-images' in path for path in paths)
