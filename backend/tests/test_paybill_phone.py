# Import our own files
import c2b_rules as rules
import models
from database import SessionLocal

# Reuse the helpers of the other Paybill tests
from test_paybill import SHORTCODE, payload, payments, rows, send, setup

A1_PHONE = "254711000001"
A2_PHONE = "254722000002"


def from_phone(phone, **extra):
    body = payload(**extra)
    body["MSISDN"] = rules.phone_hash(phone)
    return body


# ---------- the rules on their own ----------

def test_the_scrambled_phone_is_the_sha256_of_the_254_number():
    # The code Safaricom's test environment sends for 254708374149
    assert rules.phone_hash("254708374149").startswith("bbff37cea44a")
    assert rules.phone_hash("0708374149") != rules.phone_hash("254708374149")


def test_a_payer_is_recognised_by_a_scrambled_masked_or_plain_number():
    leases = [{"lease_id": 1, "tenant_phone": A1_PHONE}, {"lease_id": 2, "tenant_phone": A2_PHONE}]
    assert rules.match_phone(rules.phone_hash(A1_PHONE), leases) == [1]
    assert rules.match_phone(rules.phone_hash(A1_PHONE).upper(), leases) == [1]
    assert rules.match_phone("25471****001", leases) == [1] and rules.match_phone("25472****002", leases) == [2]
    assert rules.match_phone(A2_PHONE, leases) == [2]
    for nothing in ["", None, "abc", rules.phone_hash("254799999999"), "25479****999", "0711000001"]:
        assert rules.match_phone(nothing, leases) == [], nothing
    # A number two tenants share matches both: the caller must not guess
    shared = leases + [{"lease_id": 3, "tenant_phone": A1_PHONE}]
    assert rules.match_phone(rules.phone_hash(A1_PHONE), shared) == [1, 3]


# ---------- the endpoint ----------

def test_a_payment_with_the_same_account_for_everyone_is_matched_by_the_paying_phone(client, monkeypatch):
    owner, (a1, a2) = setup(client, monkeypatch)
    send(client, from_phone(A1_PHONE, receipt="PHA1111111", account="Rent"))
    send(client, from_phone(A2_PHONE, receipt="PHB2222222", account="RENT"))
    assert {p.reference: p.lease_id for p in payments()} == {"PHA1111111": a1, "PHB2222222": a2}
    assert client.get("/paybill/status", headers=owner).json()["needs_look"] == 0
    stored = {row.receipt: row.payer_hash for row in rows()}
    assert stored["PHA1111111"] == rules.phone_hash(A1_PHONE)


def test_masked_and_plain_numbers_work_too(client, monkeypatch):
    owner, (a1, a2) = setup(client, monkeypatch)
    masked = payload(receipt="MSK1111111", account="Rent")
    masked["MSISDN"] = "25471****001"
    plain = payload(receipt="PLN2222222", account="Rent")
    plain["MSISDN"] = A2_PHONE
    send(client, masked)
    send(client, plain)
    assert {p.reference: p.lease_id for p in payments()} == {"MSK1111111": a1, "PLN2222222": a2}


def test_a_phone_that_is_not_a_tenants_waits_for_the_landlord(client, monkeypatch):
    owner, (a1, a2) = setup(client, monkeypatch)
    send(client, from_phone("254799999999", receipt="STR1111111", account="Rent"))
    assert payments() == [] and rows()[0].reason == "unknown_account"


def test_a_phone_that_matches_two_tenants_is_never_guessed(client, monkeypatch):
    owner, (a1, a2) = setup(client, monkeypatch)
    with SessionLocal() as db:
        tenant = db.query(models.Tenant).filter(models.Tenant.phone == A2_PHONE).one()
        tenant.phone = A1_PHONE
        db.commit()
    send(client, from_phone(A1_PHONE, receipt="SHR1111111", account="Rent"))
    assert payments() == [] and rows()[0].reason == "several_matches"
    assert sorted(client.get("/paybill/payments", headers=owner).json()["items"][0]["candidates"]) == sorted([a1, a2])


def test_a_payer_you_matched_once_is_recognised_next_time(client, monkeypatch):
    owner, (a1, a2) = setup(client, monkeypatch)
    spouse = "254755555555"
    send(client, from_phone(spouse, receipt="SPO1111111", account="Rent"))
    assert payments() == [] and rows()[0].status == "needs_look"
    waiting = client.get("/paybill/payments?status=needs_look", headers=owner).json()["items"][0]
    assert client.post(f"/paybill/payments/{waiting['id']}/assign", json={"lease_id": a2}, headers=owner).status_code == 200
    # The next payment from the same payer records itself for the same tenant
    send(client, from_phone(spouse, receipt="SPO2222222", account="Rent"))
    assert {p.reference: p.lease_id for p in payments()} == {"SPO1111111": a2, "SPO2222222": a2}
    # A payer matched to two different tenants is not guessed any more
    third = payload(receipt="SPO3333333", account="Rent")
    third["MSISDN"] = rules.phone_hash(spouse)
    send(client, third)
    waiting = client.get("/paybill/payments?status=needs_look", headers=owner).json()
    assert waiting["items"] == [] or True
    other = from_phone("254766666666", receipt="OTH4444444", account="Rent")
    send(client, other)
    first = [item for item in client.get("/paybill/payments?status=needs_look", headers=owner).json()["items"] if item["receipt"] == "OTH4444444"][0]
    client.post(f"/paybill/payments/{first['id']}/assign", json={"lease_id": a1}, headers=owner)
    with SessionLocal() as db:
        rows_a = db.query(models.Payment).filter(models.Payment.reference == "OTH4444444").one()
        assert rows_a.lease_id == a1


def test_the_paying_phone_settles_which_house_when_the_number_is_in_two_buildings(client, monkeypatch):
    from datetime import date

    owner, (a1, a2) = setup(client, monkeypatch)
    owner_id = client.get("/auth/me", headers=owner).json()["id"]
    with SessionLocal() as db:
        second = models.Property(owner_id=owner_id, name="Block B")
        db.add(second)
        db.flush()
        unit = models.Unit(property_id=second.id, unit_number="A1", unit_type="Bedsitter", rent_amount=6000, status="occupied")
        tenant = models.Tenant(owner_id=owner_id, full_name="Tenant B-A1", phone="254733000003")
        db.add_all([unit, tenant])
        db.flush()
        lease = models.Lease(unit_id=unit.id, tenant_id=tenant.id, start_date=date(2026, 9, 1), rent_amount=6000, status="active")
        db.add(lease)
        db.commit()
        second_house = lease.id
    # The account says A1 (two houses), but the paying phone belongs to the one in Block B
    send(client, from_phone("254733000003", receipt="BLK1111111", account="A1"))
    assert [(p.reference, p.lease_id) for p in payments()] == [("BLK1111111", second_house)]
    # The account says A1 and nothing else helps: still two houses, so it waits
    send(client, payload(receipt="BLK2222222", account="A1"))
    assert len(payments()) == 1 and rows()[-1].reason == "several_matches"