# c2b_rules.py - the rules for payments that arrive on a Paybill (no database in here, so it is easy to test)

# Import the tools we need
import hashlib
import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

# What an M-Pesa code looks like
RECEIPT = re.compile(r"^[A-Z0-9]{8,12}$")
# A payment bigger than this is never recorded by itself
MAX_AUTO_AMOUNT = 500_000
# Words tenants sometimes type before their house number ("Unit A4", "House 12")
FILLER = re.compile(r"^(unit|house|hse|apt|flat|room|rm|no)+")


# Make a text comparable: "A-4" and "a4" become the same
def simple(text) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


# The ways an account text could be read as a house number
def account_keys(text) -> list:
    plain = simple(text)
    keys = [plain] if plain else []
    stripped = FILLER.sub("", plain)
    if stripped and stripped != plain:
        keys.append(stripped)
    return keys


# Which tenancies have this house number? leases: [{lease_id, unit_number}]
def match_account(account, leases) -> list:
    keys = account_keys(account)
    found = []
    for lease in leases:
        if simple(lease["unit_number"]) in keys and lease["lease_id"] not in found:
            found.append(lease["lease_id"])
    return found


# Read the time Safaricom sends, like 20261124101500 (None if it is not that)
def parse_trans_time(text):
    try:
        return datetime.strptime(str(text).strip(), "%Y%m%d%H%M%S")
    except ValueError:
        return None


# Read an amount like "6000.00". It gives back (whole shillings, whether it had cents), or (None, False)
def parse_amount(text):
    try:
        number = Decimal(str(text).replace(",", "").strip())
    except InvalidOperation:
        return None, False
    if not number.is_finite() or number <= 0:
        return None, False
    return int(number.quantize(Decimal(1), rounding=ROUND_HALF_UP)), number != number.to_integral_value()


# What Safaricom sends instead of a phone number: a SHA-256 of 2547XXXXXXXX (64 letters and numbers), or a masked number
HASH = re.compile(r"^[0-9a-fA-F]{64}$")
MASKED = re.compile(r"^(\d{5})\*+(\d{3})$")


# The scrambled form of a phone number written like 254711000001
def phone_hash(phone) -> str:
    return hashlib.sha256(str(phone).strip().encode()).hexdigest()


# Which tenancies belong to the phone that paid? leases: [{lease_id, tenant_phone}]
def match_phone(msisdn, leases) -> list:
    text = str(msisdn or "").strip()
    found = []
    for lease in leases:
        phone = str(lease["tenant_phone"] or "")
        masked = MASKED.match(text)
        if HASH.match(text):
            same = bool(phone) and phone_hash(phone) == text.lower()
        elif masked:
            same = len(phone) == 12 and phone.startswith(masked.group(1)) and phone.endswith(masked.group(2))
        else:
            same = bool(text) and text.isdigit() and text == phone
        if same and lease["lease_id"] not in found:
            found.append(lease["lease_id"])
    return found
