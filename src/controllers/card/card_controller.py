from datetime import datetime
from uuid import UUID

from fastapi import UploadFile
from sqlmodel import Session, select

from src.helpers.image_uploader import save_image
from src.helpers.paginator import Paginate, PaginationResponse, PaginatorQuery
from src.models.authentication_model import Institutions
from src.models.card_model import Card, Category
from src.schemas.card_schema import (
    CardFullResponse,
    CardResponse,
    CardVariantFullResponse,
    UpdateCardSchema,
)
from src.schemas.common_schema import CommonResponseSchema
from src.schemas.institution_schema import InstitutionGetschema
from src.utils.custom_errors import AppError
from src.utils.fetcher import Fetcher

def _get_card(db: Session, card_id: UUID) -> Card:
    return Fetcher(
        database=db,
        table=(Card,),
        where=(Card.id == card_id,),
        error="Card not found",
    ).get_one()

def _ensure_exists(db: Session, model, id_: UUID, label: str) -> None:
    if not db.get(model, id_):
        raise AppError(status_code=400, detail=f"{label} does not exist")

def _save(db: Session, obj):
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj

def _to_full_response(card: Card) -> CardFullResponse:
    return CardFullResponse(
        card=CardResponse(**card.model_dump()),
        variants=[CardVariantFullResponse(**v.model_dump()) for v in card.variants],
        institution=InstitutionGetschema(**card.institution.model_dump()),
    )

async def create_card_controller(
    usage_time: str,
    category_id: UUID,
    institution_id: UUID,
    name: str,
    description: str,
    started_date: datetime,
    expiration_date: datetime,
    image: list[UploadFile],
    db: Session,
):
    _ensure_exists(db, Category, category_id, "Category")
    _ensure_exists(db, Institutions, institution_id, "Institution")

    if expiration_date <= started_date:
        raise AppError(
            status_code=400, detail="Expiration date must be after start date"
        )

    if db.exec(select(Card).where(Card.name == name)).first():
        raise AppError(status_code=400, detail="Card already exists")

    new_card = _save(
        db,
        Card(
            institution_id=institution_id,
            category_id=category_id,
            name=name,
            description=description,
            started_date=started_date,
            expiration_date=expiration_date,
            usage_time=usage_time,
            image_url=[save_image(i) for i in image],
        ),
    )
    return CardResponse(**new_card.model_dump())

async def get_all_cards_controller(
    db: Session,
    status_,
    start_date,
    ending_date,
    institution: list[UUID],
    category: list[UUID],
    input_data: Paginate,
    search,
) -> PaginationResponse[CardFullResponse]:
    conditions = (
        Card.status == status_ if status_ else None,
        Card.created_at >= start_date if start_date else None,
        Card.created_at <= ending_date if ending_date else None,
        Card.institution_id.in_(institution) if institution else None,
        Card.category_id.in_(category) if category else None,
    )
    filters = tuple(c for c in conditions if c is not None)

    pagination, data = await PaginatorQuery.paginate(
        table_name=Card,
        input_data=input_data,
        session=db,
        filters=filters,
        search=search,
    )

    return PaginationResponse(
        pagination=pagination,
        data=[_to_full_response(card) for card in data],
    )

async def get_card_by_id_controller(card_id: UUID, db: Session):
    return _to_full_response(_get_card(db, card_id))

async def update_card_by_id_controller(
    card_id: UUID,
    input_data: UpdateCardSchema,
    db: Session,
):
    card = _get_card(db, card_id)
    card.sqlmodel_update(input_data.model_dump(exclude_unset=True, exclude_none=True))
    _save(db, card)

    return CommonResponseSchema(
        message="Card updated successfully",
        data=CardResponse(**card.model_dump()),
    )

async def mark_card_as_deleted_controller(card_id: UUID, db: Session) -> dict:
    card = _get_card(db, card_id)
    card.is_deleted = True
    _save(db, card)

    return {"detail": "Card marked as deleted successfully"}
