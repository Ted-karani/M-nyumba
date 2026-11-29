# Import the tools we need
import hmac
import json
import os
from datetime import date, datetime, timedelta

# Import FastAPI tools for building endpoints and errors
from fastapi import APIRouter, Depends, HTTPException, Query, Request
# Import the tool that describes data shapes
from pydantic import BaseModel
# Import the tools that count and compare rows
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
# Import the database session type
from sqlalchemy.orm import Session

# Import our own files
import c2b_rules as rules
import models
from c2b_models import C2BPayment
from dependencies import get_db, get_current_user
from portal_models import OwnerSettings
from routers.properties import require_owner
from routers.reconcile import LeaseOption, owner_leases

# The endpoints Safaricom calls (no sign-in: the secret in the address is the protection)
public_router = APIRouter(tags=["Paybill (Safaricom)"])
# The endpoints a landlord uses
owner_router = APIRouter(prefix="/paybill", tags=["Paybill payments"])

# The words shown for each reason a payment needs a look
REASONS = {
    "no_account": "No account number was typed",
    "unknown_account": "No tenant has that house number",
    "several_matches": "Several tenants could match",
    "amount_has_cents": "The amount has cents",
    "amount_too_large": "A very large amount: please check it",
    "code_used_elsewhere": "This M-Pesa code is already recorded for another payment",
    "amount_differs": "A payment with this code is recorded with a different amount",
}


# The landlords this is switched on for (their emails, in the C2B_OWNER_EMAILS setting)
def enabled_emails() -> set:
    return {item.strip().lower() for item in os.getenv("C2B_OWNER_EMAILS", "").split(",") if item.strip()}


# Is the secret in the address right?
def secret_ok(secret: str) -> bool:
    expected = os.getenv("MPESA_CALLBACK_SECRET", "")
    return len(expected) >= 16 and hmac.compare_digest(secret.encode(), expected.encode())


# Find the landlord a Paybill belongs to (nothing if no switched-on landlord has it, or if two do)
def owner_for_shortcode(db: Session, shortcode: str):
    emails = enabled_emails()
    if not emails or not shortcode:
        return None
    found = (
        db.query(models.User)
        .join(OwnerSettings, OwnerSettings.owner_id == models.User.id)
        .filter(func.lower(models.User.email).in_(emails), models.User.role == "owner", OwnerSettings.paybill_number == shortcode)
        .all()
    )
    return found[0] if len(found) == 1 else None


# Make the Payment row for a payment that arrived
def record_payment(db: Session, owner: models.User, row: C2BPayment, lease_id: int, note: str) -> None:
    payment = models.Payment(lease_id=lease_id, amount=row.amount, paid_on=row.paid_on, method="mpesa", reference=row.receipt, recorded_by_id=owner.id, notes=note)
    db.add(payment)
    db.flush()
    row.payment_id = payment.id
    row.lease_id = lease_id
    row.status = "recorded"
    row.reason = None
    row.handled_at = datetime.utcnow()


# Tenancies of the tenant this payer was matched to before (nothing if they were matched to nobody, or to several tenants)
def known_payer(db: Session, owner_id: int, payer_hash, active: list) -> list:
    if not payer_hash:
        return []
    earlier = (
        db.query(models.Lease.tenant_id)
        .join(C2BPayment, C2BPayment.lease_id == models.Lease.id)
        .filter(C2BPayment.owner_id == owner_id, C2BPayment.payer_hash == payer_hash, C2BPayment.status == "recorded")
        .distinct()
        .all()
    )
    tenants = {tenant_id for (tenant_id,) in earlier}
    if len(tenants) != 1:
        return []
    only = next(iter(tenants))
    return [lease["lease_id"] for lease in active if lease["tenant_id"] == only]


# Decide what to do with a payment that just arrived: record it, link it, or leave it for the landlord
def decide(db: Session, owner: models.User, row: C2BPayment, has_cents: bool, payer: str = "") -> None:
    leases = owner_leases(db, owner.id)
    own_ids = {lease["lease_id"] for lease in leases}
    # Already recorded by hand with this code?
    existing = db.query(models.Payment).filter(models.Payment.reference == row.receipt).first()
    if existing is not None:
        if existing.lease_id in own_ids and existing.amount == row.amount:
            row.status, row.payment_id, row.lease_id, row.reason = "recorded", existing.id, existing.lease_id, None
            row.handled_at = datetime.utcnow()
        else:
            row.reason = "amount_differs" if existing.lease_id in own_ids else "code_used_elsewhere"
        return
    if has_cents:
        row.reason = "amount_has_cents"
        return
    if row.amount > rules.MAX_AUTO_AMOUNT:
        row.reason = "amount_too_large"
        return
    active = [lease for lease in leases if lease["active"]]
    # 1. The account typed is one tenant's house number
    by_account = rules.match_account(row.account, active) if rules.simple(row.account) else []
    by_phone = rules.match_phone(payer, active)
    if len(by_account) > 1 and by_phone:
        # The paying phone can settle which of several houses with the same number it is
        by_account = [lease_id for lease_id in by_account if lease_id in by_phone] or by_account
    if len(by_account) == 1:
        record_payment(db, owner, row, by_account[0], "Paid to the Paybill, recorded automatically")
        return
    # 2. The paying phone is one tenant's phone
    if len(by_phone) == 1:
        record_payment(db, owner, row, by_phone[0], "Paid to the Paybill, recorded automatically (matched by the paying phone)")
        return
    # 3. The same payer was matched to one tenant before
    by_known = known_payer(db, owner.id, row.payer_hash, active)
    if len(by_known) == 1:
        record_payment(db, owner, row, by_known[0], "Paid to the Paybill, recorded automatically (a payer you matched before)")
        return
    # 4. Not sure: the landlord decides
    candidates = by_account or by_phone or by_known
    if candidates:
        row.reason = "several_matches"
        row.candidates = json.dumps(candidates)
    else:
        row.reason = "unknown_account" if rules.simple(row.account) else "no_account"


# Store a payment that Safaricom told us about (anything we cannot read, or that is not for a switched-on landlord, is ignored)
def handle_confirmation(db: Session, data: dict) -> None:
    receipt = str(data.get("TransID", "")).strip().upper()
    shortcode = str(data.get("BusinessShortCode", "")).strip()
    if not rules.RECEIPT.match(receipt):
        return
    owner = owner_for_shortcode(db, shortcode)
    if owner is None or db.query(C2BPayment.id).filter(C2BPayment.receipt == receipt).first():
        return
    amount, has_cents = rules.parse_amount(data.get("TransAmount"))
    if amount is None:
        return
    when = rules.parse_trans_time(data.get("TransTime")) or (datetime.utcnow() + timedelta(hours=3))
    name = " ".join(str(data.get(key, "")).strip() for key in ("FirstName", "MiddleName", "LastName") if str(data.get(key, "")).strip())
    row = C2BPayment(
        owner_id=owner.id, shortcode=shortcode, receipt=receipt, amount=amount, paid_on=when.date(),
        account=str(data.get("BillRefNumber", "")).strip()[:40] or None, payer_name=name[:80] or None, status="needs_look",
        payer_hash=(str(data.get("MSISDN", "")).strip().lower() if rules.HASH.match(str(data.get("MSISDN", "")).strip()) else None),
    )
    decide(db, owner, row, has_cents, str(data.get("MSISDN", "")).strip())
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        # The same payment arrived twice at the same moment: the first one wins
        db.rollback()


# Safaricom asks "should I accept this payment?" (we always say yes: the confirmation is what we act on)
@public_router.post("/payments/c2b/{secret}/validation")
async def validation(secret: str):
    if not secret_ok(secret):
        raise HTTPException(status_code=404, detail="Not found")
    return {"ResultCode": "0", "ResultDesc": "Accepted"}


# Safaricom tells us a payment arrived
@public_router.post("/payments/c2b/{secret}/confirmation")
async def confirmation(secret: str, request: Request, db: Session = Depends(get_db)):
    if not secret_ok(secret):
        raise HTTPException(status_code=404, detail="Not found")
    try:
        data = await request.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        handle_confirmation(db, data)
    return {"ResultCode": 0, "ResultDesc": "Success"}


# ---------- the landlord's side ----------

class StatusOut(BaseModel):
    enabled: bool
    paybill_number: str | None
    needs_look: int
    recorded_30d: int
    recorded_total_30d: int


class PaybillRow(BaseModel):
    id: int
    receipt: str
    amount: int
    paid_on: date
    account: str | None
    payer_name: str | None
    status: str
    reason_text: str | None
    # The tenancy it was recorded for, and the ones it could be (for the choice)
    lease_label: str | None
    candidates: list[int]


class ListOut(BaseModel):
    items: list[PaybillRow]
    leases: list[LeaseOption]


class AssignIn(BaseModel):
    lease_id: int


# Where Paybill payments stand for this landlord
@owner_router.get("/status", response_model=StatusOut)
def paybill_status(db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    require_owner(current_user)
    settings = db.query(OwnerSettings).filter(OwnerSettings.owner_id == current_user.id).first()
    number = settings.paybill_number if settings else None
    since = date.today() - timedelta(days=30)
    recorded = db.query(func.count(C2BPayment.id), func.coalesce(func.sum(C2BPayment.amount), 0)).filter(C2BPayment.owner_id == current_user.id, C2BPayment.status == "recorded", C2BPayment.paid_on >= since).one()
    return StatusOut(
        enabled=bool(number) and current_user.email.lower() in enabled_emails(),
        paybill_number=number,
        needs_look=db.query(func.count(C2BPayment.id)).filter(C2BPayment.owner_id == current_user.id, C2BPayment.status == "needs_look").scalar(),
        recorded_30d=recorded[0],
        recorded_total_30d=int(recorded[1]),
    )


# The payments that arrived (the ones that need a look come first)
@owner_router.get("/payments", response_model=ListOut)
def paybill_payments(
    status: str = Query(default="all", pattern="^(all|needs_look|recorded|ignored)$"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user),
):
    require_owner(current_user)
    query = db.query(C2BPayment).filter(C2BPayment.owner_id == current_user.id)
    if status != "all":
        query = query.filter(C2BPayment.status == status)
    rows = query.order_by(C2BPayment.id.desc()).limit(150).all()
    leases = owner_leases(db, current_user.id)
    labels = {lease["lease_id"]: f"{lease['unit_number']} · {lease['tenant_name']} ({lease['property_name']})" for lease in leases}
    rows.sort(key=lambda row: 0 if row.status == "needs_look" else 1)
    return ListOut(
        items=[
            PaybillRow(
                id=row.id, receipt=row.receipt, amount=row.amount, paid_on=row.paid_on, account=row.account, payer_name=row.payer_name, status=row.status,
                reason_text=REASONS.get(row.reason or ""), lease_label=labels.get(row.lease_id), candidates=json.loads(row.candidates or "[]"),
            )
            for row in rows
        ],
        leases=[LeaseOption(lease_id=lease["lease_id"], label=labels[lease["lease_id"]] + ("" if lease["active"] else " · moved out"), active=lease["active"]) for lease in leases[:600]],
    )


# Find one of this landlord's payments that still needs a look
def waiting_row(db: Session, payment_id: int, owner: models.User) -> C2BPayment:
    row = db.query(C2BPayment).filter(C2BPayment.id == payment_id, C2BPayment.owner_id == owner.id).first()
    # Say "not found" for missing and for someone else's, so nothing leaks
    if row is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    if row.status != "needs_look":
        raise HTTPException(status_code=400, detail="This payment has already been dealt with")
    return row


# Record a payment for the tenant the landlord chose
@owner_router.post("/payments/{payment_id}/assign", response_model=PaybillRow)
def assign_payment(payment_id: int, data: AssignIn, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    require_owner(current_user)
    row = waiting_row(db, payment_id, current_user)
    leases = {lease["lease_id"]: lease for lease in owner_leases(db, current_user.id)}
    if data.lease_id not in leases:
        raise HTTPException(status_code=404, detail="Tenant not found")
    try:
        with db.begin_nested():
            record_payment(db, current_user, row, data.lease_id, "Paid to the Paybill, assigned by the landlord")
    except IntegrityError:
        raise HTTPException(status_code=409, detail="A payment with this M-Pesa code is already recorded")
    db.commit()
    lease = leases[data.lease_id]
    return PaybillRow(id=row.id, receipt=row.receipt, amount=row.amount, paid_on=row.paid_on, account=row.account, payer_name=row.payer_name, status=row.status, reason_text=None, lease_label=f"{lease['unit_number']} · {lease['tenant_name']} ({lease['property_name']})", candidates=[])


# Set a payment aside (money that is not rent, for example)
@owner_router.post("/payments/{payment_id}/ignore", response_model=PaybillRow)
def ignore_payment(payment_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(get_current_user)):
    require_owner(current_user)
    row = waiting_row(db, payment_id, current_user)
    row.status = "ignored"
    row.handled_at = datetime.utcnow()
    db.commit()
    return PaybillRow(id=row.id, receipt=row.receipt, amount=row.amount, paid_on=row.paid_on, account=row.account, payer_name=row.payer_name, status=row.status, reason_text=None, lease_label=None, candidates=[])