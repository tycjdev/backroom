from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import Field, field_validator, model_validator

from backroom.api.common import Schema
from backroom.api.schemas_core import DepartmentRef, UserRef
from backroom.models.cmdb import (
    BILLING,
    CI_STATUSES,
    CI_TYPES,
    CRITICALITY,
    HARDWARE_TYPES,
    LICENCE_TYPES,
    LOCATION_KINDS,
    REL_KINDS,
)


def _one_of(values: tuple[str, ...], label: str):
    def check(v: str | None) -> str | None:
        if v is not None and v not in values:
            raise ValueError(f"{label} must be one of: {', '.join(values)}")
        return v

    return check


class Ref(Schema):
    id: int
    name: str


class LocationIn(Schema):
    name: str = Field(min_length=1, max_length=120)
    kind: str = "office"
    address: str | None = Field(default=None, max_length=300)
    _k = field_validator("kind")(_one_of(LOCATION_KINDS, "Kind"))


class LocationOut(Ref):
    kind: str
    address: str | None
    items: int = 0


class VendorIn(Schema):
    name: str = Field(min_length=1, max_length=120)
    website: str | None = Field(default=None, max_length=300)
    contact_name: str | None = Field(default=None, max_length=120)
    contact_email: str | None = Field(default=None, max_length=254)
    contact_phone: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=5000)


class VendorOut(Ref):
    website: str | None
    contact_name: str | None
    contact_email: str | None
    contact_phone: str | None
    notes: str | None


class ModelIn(Schema):
    manufacturer: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    ci_type: str
    refresh_months: int = Field(default=48, ge=1, le=240)
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    _t = field_validator("ci_type")(_one_of(HARDWARE_TYPES, "Type"))


class ModelOut(Ref):
    manufacturer: str
    ci_type: str
    refresh_months: int
    unit_cost: Decimal | None
    items: int = 0


class ModelRef(Ref):
    manufacturer: str


class ProductIn(Schema):
    publisher: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=160)
    match_pattern: str | None = Field(default=None, max_length=160)


class ProductOut(Ref):
    publisher: str
    match_pattern: str | None


class CIBase(Schema):
    name: str | None = Field(default=None, max_length=160)
    status: str | None = None
    tag: str | None = Field(default=None, max_length=40)
    serial: str | None = Field(default=None, max_length=80)
    hostname: str | None = Field(default=None, max_length=120)
    model_id: int | None = None
    location_id: int | None = None
    owner_id: int | None = None
    department_id: int | None = None
    vendor_id: int | None = None
    purchase_date: date | None = None
    purchase_cost: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    warranty_end: date | None = None
    refresh_due: date | None = None
    criticality: str | None = None
    description: str | None = Field(default=None, max_length=20000)
    attributes: dict[str, Any] | None = None

    _s = field_validator("status")(_one_of(CI_STATUSES, "Status"))
    _c = field_validator("criticality")(_one_of(CRITICALITY, "Criticality"))

    @field_validator("tag", "serial", "hostname")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return v.strip() or None if isinstance(v, str) else v


class CICreate(CIBase):
    ci_type: str
    _t = field_validator("ci_type")(_one_of(CI_TYPES, "Type"))

    @model_validator(mode="after")
    def _needs_name(self):
        if not (self.name or self.tag or self.model_id):
            raise ValueError("Give it a name, an asset tag or a model")
        return self


class CIUpdate(CIBase):
    pass


class AssignmentOut(Schema):
    id: int
    user: UserRef | None
    location: Ref | None
    checked_out_at: datetime
    by_user: UserRef | None
    expected_return: date | None
    acknowledged_at: datetime | None
    returned_at: datetime | None
    note: str | None
    return_note: str | None


class CIOut(Schema):
    id: int
    ci_type: str
    name: str
    status: str
    tag: str | None
    serial: str | None
    hostname: str | None
    model: ModelRef | None
    location: Ref | None
    owner: UserRef | None
    department: DepartmentRef | None
    vendor: Ref | None
    purchase_date: date | None
    purchase_cost: Decimal | None
    warranty_end: date | None
    refresh_due: date | None
    criticality: str | None
    description: str | None
    attributes: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    facts: dict[str, Any] = {}
    last_seen_at: datetime | None = None
    retired_at: datetime | None


class CIRef(Schema):
    id: int
    name: str
    ci_type: str
    tag: str | None
    status: str


class CheckoutIn(Schema):
    user_id: int | None = None
    location_id: int | None = None
    expected_return: date | None = None
    note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _holder(self):
        if self.user_id is None and self.location_id is None:
            raise ValueError("Choose a person or a location")
        return self


class CheckinIn(Schema):
    note: str | None = Field(default=None, max_length=2000)
    status: str = "in_stock"
    location_id: int | None = None
    _s = field_validator("status")(_one_of(("in_stock", "in_repair", "retired"), "Status"))


class RelationshipIn(Schema):
    target_id: int
    kind: str
    _k = field_validator("kind")(_one_of(REL_KINDS, "Kind"))


class RelationshipOut(Schema):
    id: int
    kind: str
    direction: str  # "out": this item -> other; "in": other -> this item
    other: CIRef


class LicenceIn(Schema):
    product_id: int
    vendor_id: int | None = None
    name: str = Field(min_length=1, max_length=160)
    licence_type: str
    billing: str
    seats_total: int | None = Field(default=None, ge=0, le=1_000_000)
    cost: Decimal = Field(default=Decimal(0), ge=0, max_digits=12, decimal_places=2)
    start_date: date | None = None
    renewal_date: date | None = None
    auto_renew: bool = False
    owner_id: int | None = None
    department_id: int | None = None
    notes: str | None = Field(default=None, max_length=5000)

    _t = field_validator("licence_type")(_one_of(LICENCE_TYPES, "Type"))
    _b = field_validator("billing")(_one_of(BILLING, "Billing"))

    @model_validator(mode="after")
    def _seats(self):
        if self.licence_type != "site" and self.seats_total is None:
            raise ValueError("Enter how many seats were bought")
        if self.licence_type == "site":
            self.seats_total = None
        if self.start_date and self.renewal_date and self.renewal_date < self.start_date:
            raise ValueError("The renewal date can't be before the start date")
        return self


class LicenceOut(Schema):
    id: int
    product: ProductOut
    vendor: Ref | None
    name: str
    licence_type: str
    billing: str
    seats_total: int | None
    seats_used: int = 0
    cost: Decimal
    annual_cost: Decimal = Decimal(0)
    start_date: date | None
    renewal_date: date | None
    auto_renew: bool
    owner: UserRef | None
    department: DepartmentRef | None
    notes: str | None
    cancelled_at: datetime | None


class SeatIn(Schema):
    user_id: int | None = None
    ci_id: int | None = None

    @model_validator(mode="after")
    def _one(self):
        if (self.user_id is None) == (self.ci_id is None):
            raise ValueError("Give the seat to one person or one device")
        return self


class SeatOut(Schema):
    id: int
    user: UserRef | None
    ci: CIRef | None
    assigned_at: datetime
    released_at: datetime | None


class AlertOut(Schema):
    id: int
    kind: str
    due_date: date | None
    status: str
    snoozed_until: date | None
    message: str
    created_at: datetime
    ci: CIRef | None
    licence: Ref | None


class AlertUpdate(Schema):
    action: str
    snooze_days: int | None = Field(default=None, ge=1, le=365)
    _a = field_validator("action")(_one_of(("snooze", "close", "reopen"), "Action"))
