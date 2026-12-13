"""
Единые правила «действует сейчас» для сущностей с is_active и окном дат.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.sql import ColumnElement

from core.models.campaigns import Campaign
from core.models.discounts import (
    Discount,
    DiscountScope,
    FAKE_DISCOUNT_TYPES,
    REAL_DISCOUNT_TYPES,
)
from core.models.products import Product


def current_moment(current_date: Optional[datetime] = None) -> datetime:
    return current_date or datetime.now()


def campaign_is_effective_conditions(now: datetime) -> ColumnElement:
    return and_(
        Campaign.is_active.is_(True),
        Campaign.start_date <= now,
        Campaign.end_date >= now,
    )


def discount_is_effective_conditions(now: datetime) -> ColumnElement:
    return and_(
        Discount.is_active.is_(True),
        Discount.start_date <= now,
        Discount.end_date >= now,
    )


def discount_applies_to_product_conditions() -> ColumnElement:
    return or_(
        Discount.scope == DiscountScope.ALL,
        and_(
            Discount.scope == DiscountScope.PRODUCT,
            Discount.product_id == Product.id,
        ),
        and_(
            Discount.scope == DiscountScope.CATEGORY,
            Discount.category_id == Product.category_id,
        ),
        and_(
            Discount.scope == DiscountScope.TYPE,
            Discount.product_type == Product.type,
        ),
    )


def discount_is_effective_for_client_conditions(now: datetime) -> ColumnElement:
    """
    Скидка effective для клиента.
    Если привязана к акции — акция тоже должна быть effective.
    """
    return and_(
        discount_is_effective_conditions(now),
        or_(
            Discount.campaign_id.is_(None),
            and_(
                Campaign.id == Discount.campaign_id,
                campaign_is_effective_conditions(now),
            ),
        ),
    )


def product_has_effective_discount_exists(
    *,
    now: datetime,
    campaign_id: Optional[int] = None,
    real_only: bool = True,
) -> ColumnElement:
    """
    EXISTS: у продукта есть effective-скидка (опционально в конкретной акции).
    real_only=True — только PERCENTAGE/FIXED (для has_discount).
    real_only=False — любые типы, включая FAKE_* (для фильтра по акции).
    """
    conditions = [
        discount_applies_to_product_conditions(),
        discount_is_effective_conditions(now),
    ]

    if real_only:
        conditions.append(Discount.discount_type.in_(REAL_DISCOUNT_TYPES))
    # Если фильтр по акции — учитываем и fake, и real скидки этой акции
    elif campaign_id is None:
        conditions.append(
            Discount.discount_type.in_([*REAL_DISCOUNT_TYPES, *FAKE_DISCOUNT_TYPES])
        )

    if campaign_id is not None:
        conditions.extend([
            Discount.campaign_id == campaign_id,
            exists(
                select(1).where(
                    and_(
                        Campaign.id == campaign_id,
                        campaign_is_effective_conditions(now),
                    )
                )
            ),
        ])
        return exists().where(and_(*conditions))

    conditions.append(
        or_(
            Discount.campaign_id.is_(None),
            exists(
                select(1).where(
                    and_(
                        Campaign.id == Discount.campaign_id,
                        campaign_is_effective_conditions(now),
                    )
                )
            ),
        )
    )
    return exists().where(and_(*conditions))
