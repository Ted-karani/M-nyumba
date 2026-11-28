# c2b_rules.py - the rules for payments that arrive on a Paybill (no database in here, so it is easy to test)

# Import the tools we need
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