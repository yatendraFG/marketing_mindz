"""What the AI will know about a company: business profile and brand guidelines.

The company filter on every query below is added by the session (tenancy.py),
so another company's rows are simply "not found".
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import audit
from app.auth import Account, Db
from app.models import (
    Audience,
    Base,
    BrandGuidelines,
    BusinessProfile,
    MarketingGoal,
    Objective,
    Product,
)
from app.permissions import Permission, require
from app.schemas import (
    AudienceData,
    AudienceInfo,
    AudienceUpdate,
    BrandInfo,
    BrandUpdate,
    MissingInfo,
    ObjectiveData,
    ObjectiveInfo,
    ObjectiveUpdate,
    ProductData,
    ProductInfo,
    ProductUpdate,
    ProfileInfo,
    ProfileUpdate,
)
from app.tenancy import CompanySession

router = APIRouter(tags=["profile"])
CanView = Depends(require(Permission.VIEW_COMPANY))
Editor = Annotated[Account, Depends(require(Permission.EDIT_PROFILE))]

CHANGED_BY_SOMEONE_ELSE = HTTPException(
    status.HTTP_409_CONFLICT,
    "Someone else changed this in the meantime. Reload the page to see the"
    " latest version, then make your change again.",
)

# The AI does not start without these (user's decision S1). See missing_info.
REQUIRED_FIELDS = ("about", "industry", "target_market")
REQUIRED_LISTS = {"products": Product, "audiences": Audience, "objectives": Objective}


def missing_info(db: CompanySession) -> MissingInfo:
    """What is not filled in yet.

    AI work must stop while "required" is not empty, and must tell the user
    about "recommended".
    """
    profile = db.scalar(select(BusinessProfile))
    brand = db.scalar(select(BrandGuidelines))
    required = [field for field in REQUIRED_FIELDS if not getattr(profile, field, None)]
    required += [
        name
        for name, model in REQUIRED_LISTS.items()
        if db.scalar(select(model.id).limit(1)) is None
    ]
    recommended = [
        field
        for field in ("category", "website", "location")
        if not getattr(profile, field, None)
    ]
    if db.scalar(select(MarketingGoal.id).limit(1)) is None:
        recommended.append("marketing_goals")
    recommended += [
        f"brand_{field}"
        for field in ("voice", "dos", "donts")
        if not getattr(brand, field, None)
    ]
    return MissingInfo(required=required, recommended=recommended)


def apply_changes(row: Base, data: BaseModel) -> list[str]:
    """Copies the values that are different, and returns their names."""
    values = data.model_dump(exclude={"version"})
    changed = [name for name, value in values.items() if getattr(row, name) != value]
    for name in changed:
        setattr(row, name, values[name])
    return changed


def _save_single(
    db: CompanySession,
    request: Request,
    account: Account,
    model: type[BusinessProfile] | type[BrandGuidelines],
    data: ProfileUpdate | BrandUpdate,
    action: str,
) -> None:
    """Saves the one row that each company has. Version 0 means "not created"."""
    row = db.scalar(select(model))
    if data.version != (row.version if row else 0):
        raise CHANGED_BY_SOMEONE_ELSE
    if row is None:
        row = model()
    changed = apply_changes(row, data)
    if not changed:
        return
    db.add(row)
    # The log says which parts changed, but does not copy the text.
    audit.record(
        db, action, request, user_id=account.user.id, details={"fields": changed}
    )
    try:
        db.commit()
    except IntegrityError:  # someone else created it a moment ago
        raise CHANGED_BY_SOMEONE_ELSE from None


@router.get("/profile", response_model=ProfileInfo, dependencies=[CanView])
def get_profile(db: Db):
    return db.scalar(select(BusinessProfile)) or ProfileInfo(version=0)


@router.put("/profile", response_model=ProfileInfo)
def save_profile(data: ProfileUpdate, account: Editor, request: Request, db: Db):
    _save_single(db, request, account, BusinessProfile, data, "profile_changed")
    return get_profile(db)


@router.get("/profile/missing", response_model=MissingInfo, dependencies=[CanView])
def get_missing_info(db: Db):
    return missing_info(db)


@router.get("/brand", response_model=BrandInfo, dependencies=[CanView])
def get_brand(db: Db):
    return db.scalar(select(BrandGuidelines)) or BrandInfo(version=0)


@router.put("/brand", response_model=BrandInfo)
def save_brand(data: BrandUpdate, account: Editor, request: Request, db: Db):
    _save_single(db, request, account, BrandGuidelines, data, "brand_changed")
    return get_brand(db)


def _add_list_routes(
    name: str,
    model: type[Base],
    new_data: type[BaseModel],
    update_data: type[BaseModel],
    info: type[BaseModel],
) -> None:
    """Products, audiences, objectives and marketing goals work in the same way."""
    path = f"/profile/{name}"

    def find(db: CompanySession, item_id: int, version: int) -> Base:
        row = db.get(model, item_id)
        if row is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "This entry does not exist any more."
            )
        if row.version != version:
            raise CHANGED_BY_SOMEONE_ELSE
        return row

    def record(db: CompanySession, request: Request, account: Account, what: str):
        audit.record(db, f"{name}_{what}", request, user_id=account.user.id)

    @router.get(path, response_model=list[info], dependencies=[CanView])
    def list_items(db: Db):
        return db.scalars(select(model).order_by(model.id)).all()

    @router.post(path, status_code=status.HTTP_201_CREATED, response_model=info)
    def add_item(data: new_data, account: Editor, request: Request, db: Db):
        row = model(**data.model_dump())
        db.add(row)
        record(db, request, account, "added")
        db.commit()
        return row

    @router.put(path + "/{item_id}", response_model=info)
    def change_item(
        item_id: int, data: update_data, account: Editor, request: Request, db: Db
    ):
        row = find(db, item_id, data.version)
        if apply_changes(row, data):
            record(db, request, account, "changed")
            db.commit()
        return row

    @router.delete(path + "/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
    def remove_item(
        item_id: int, version: int, account: Editor, request: Request, db: Db
    ) -> Response:
        db.delete(find(db, item_id, version))
        record(db, request, account, "removed")
        db.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)


_add_list_routes("products", Product, ProductData, ProductUpdate, ProductInfo)
_add_list_routes("audiences", Audience, AudienceData, AudienceUpdate, AudienceInfo)
_add_list_routes("objectives", Objective, ObjectiveData, ObjectiveUpdate, ObjectiveInfo)
# A marketing goal has the same shape as an objective.
_add_list_routes(
    "marketing_goals", MarketingGoal, ObjectiveData, ObjectiveUpdate, ObjectiveInfo
)
