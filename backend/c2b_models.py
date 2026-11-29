# c2b_models.py - the payments that arrived on a landlord's Paybill

# Import the date and time tool
from datetime import datetime
# Import the column types we need for the table
from sqlalchemy import Column, Date, DateTime, ForeignKey, Integer, String, Text

# Import our own files
from database import Base


# This class is the "c2b_payments" table. Each payment that arrives on a Paybill is one row.
class C2BPayment(Base):
    # The name of the table inside the database
    __tablename__ = "c2b_payments"

    # A unique number for each row, created automatically
    id = Column(Integer, primary_key=True, index=True)
    # The landlord whose Paybill it was (points to the users table)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    # The Paybill number it was paid to
    shortcode = Column(String, nullable=False)
    # The M-Pesa code (one code is only ever stored once)
    receipt = Column(String, nullable=False, unique=True, index=True)
    # The amount in whole shillings, and the day it was paid
    amount = Column(Integer, nullable=False)
    paid_on = Column(Date, nullable=False)
    # What the tenant typed as the account, and the name M-Pesa gave
    account = Column(String, nullable=True)
    payer_name = Column(String, nullable=True)
    # The scrambled code Safaricom sends instead of the payer's phone number (used only to recognise the same payer again)
    payer_hash = Column(String, nullable=True, index=True)
    # "recorded" (it is in the tenant's statement), "needs_look" (the landlord decides) or "ignored"
    status = Column(String, nullable=False, default="needs_look")
    # Why it needs a look
    reason = Column(String, nullable=True)
    # The tenancies it could belong to (written as text like [3, 7])
    candidates = Column(Text, nullable=False, default="[]")
    # The tenancy and the payment it became
    lease_id = Column(Integer, ForeignKey("leases.id"), nullable=True)
    payment_id = Column(Integer, ForeignKey("payments.id"), nullable=True)
    # When it arrived, and when it was dealt with
    created_at = Column(DateTime, default=datetime.utcnow)
    handled_at = Column(DateTime, nullable=True)