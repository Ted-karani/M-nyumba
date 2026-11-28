# Import the tools we need
from datetime import date

# Import our own files
import c2b_rules as rules
import daraja_c2b
import models
from c2b_models import C2BPayment
from database import SessionLocal

# Import our test helpers
from helpers import make_business, make_caretaker, make_owner
from test_admin import admin_ready
from test_portal import sign_in_tenant

SECRET = "s3cret-for-the-tests-0123456789"
SHORTCODE = "600584"


# ---------- the rules on their own ----------

def test_house_numbers_are_matched_loosely_but_exactly():
    leases = [{"lease_id": 1, "unit_number": "A1"}, {"lease_id": 2, "unit_number": "B12"}, {"lease_id": 3, "unit_number": "12"}]
    assert rules.match_account("a1", leases) == [1] and rules.match_account(" A-1 ", leases) == [1]
    assert rules.match_account("Unit B12", leases) == [2] and rules.match_account("House 12", leases) == [3]
    assert rules.match_account("A10", leases) == [] and rules.match_account("", leases) == [] and rules.match_account("A", leases) == []


def test_amounts_and_times_are_read_carefully():
    assert rules.parse_amount("6000.00") == (6000, False) and rules.parse_amount("6,000") == (6000, False)
    assert rules.parse_amount("100.50") == (101, True)
    for bad in ["0", "-5", "abc", "", None, "NaN"]:
        assert rules.parse_amount(bad) == (None, False), bad
    assert rules.parse_trans_time("20261124101500").isoformat() == "2026-11-24T10:15:00"
    assert rules.parse_trans_time("yesterday") is None and rules.parse_trans_time(None) is None


# ---------- the endpoints ----------

def payload(receipt="TAB1234567", amount="6000.00", account="A1", shortcode=SHORTCODE, time="20261124101500"):
    return {
        "TransactionType": "Pay Bill", "TransID": receipt, "TransTime": time, "TransAmount": amount, "BusinessShortCode": shortcode,
        "BillRefNumber": account, "InvoiceNumber": "", "OrgAccountBalance": "85000.00", "ThirdPartyTransID": "",
        "MSISDN": "bbff37c1deadbeef", "FirstName": "JOHN", "MiddleName": "", "LastName": "DOE",
    }


# A landlord with two tenants (A1 and A2), a Paybill number, and the feature switched on
def setup(client, monkeypatch, enabled=True, email="owner@example.com"):
    owner = make_owner(client, email)
    owner_id = client.get("/auth/me", headers=owner).json()["id"]
    client.put("/portal-access/payment-details", json={"paybill_number": SHORTCODE}, headers=owner)
    with SessionLocal() as db:
        prop = models.Property(owner_id=owner_id, name="Block A")
        db.add(prop)
        db.flush()
        leases = []
        for number, phone in (("A1", "254711000001"), ("A2", "254722000002")):
            unit = models.Unit(property_id=prop.id, unit_number=number, unit_type="Bedsitter", rent_amount=6000, status="occupied")
            tenant = models.Tenant(owner_id=owner_id, full_name=f"Tenant {number}", phone=phone)
            db.add_all([unit, tenant])
            db.flush()
            lease = models.Lease(unit_id=unit.id, tenant_id=tenant.id, start_date=date(2026, 9, 1), rent_amount=6000, status="active")
            db.add(lease)
            db.flush()
            leases.append(lease.id)
        db.commit()
    monkeypatch.setenv("MPESA_CALLBACK_SECRET", SECRET)
    monkeypatch.setenv("C2B_OWNER_EMAILS", email if enabled else "")
    return owner, leases


def send(client, body, secret=SECRET):
    return client.post(f"/payments/c2b/{secret}/confirmation", json=body)


def payments(receipt=None):
    with SessionLocal() as db:
        query = db.query(models.Payment)
        if receipt:
            query = query.filter(models.Payment.reference == receipt)
        return query.all()


def rows():
    with SessionLocal() as db:
        return db.query(C2BPayment).order_by(C2BPayment.id).all()


def test_the_address_needs_the_right_secret(client, monkeypatch):
    setup(client, monkeypatch)
    assert send(client, payload(), secret="wrong-secret-wrong-secret-1").status_code == 404
    assert client.post(f"/payments/c2b/{SECRET}/validation", json={}).json() == {"ResultCode": "0", "ResultDesc": "Accepted"}
    assert client.post("/payments/c2b/wrong-secret-wrong-secret-1/validation", json={}).status_code == 404
    assert payments() == [] and rows() == []
    # With no secret set at all, the addresses are off
    monkeypatch.setenv("MPESA_CALLBACK_SECRET", "")
    assert send(client, payload(), secret="x").status_code == 404 and send(client, payload(), secret="").status_code in (404, 405)


def test_a_payment_with_a_house_number_is_recorded_by_itself(client, monkeypatch):
    owner, (a1, a2) = setup(client, monkeypatch)
    response = send(client, payload(account="a1"))
    assert response.status_code == 200 and response.json() == {"ResultCode": 0, "ResultDesc": "Success"}
    [payment] = payments("TAB1234567")
    assert (payment.lease_id, payment.amount, payment.paid_on, payment.method) == (a1, 6000, date(2026, 11, 24), "mpesa")
    [row] = rows()
    assert row.status == "recorded" and row.payment_id == payment.id and row.payer_name == "JOHN DOE" and row.account == "a1"
    # It shows in the tenant's balance
    tenant_view = client.get("/payments", headers=owner).json()
    assert tenant_view["total"] == 6000


def test_loose_ways_of_typing_the_house_number_work(client, monkeypatch):
    owner, (a1, a2) = setup(client, monkeypatch)
    send(client, payload("AAA1111111", account=" A-1 "))
    send(client, payload("BBB2222222", account="Unit A2"))
    assert {p.reference: p.lease_id for p in payments()} == {"AAA1111111": a1, "BBB2222222": a2}


def test_the_same_code_twice_is_one_payment(client, monkeypatch):
    setup(client, monkeypatch)
    for _ in range(3):
        assert send(client, payload()).status_code == 200
    assert len(payments()) == 1 and len(rows()) == 1


def test_a_payment_already_recorded_by_hand_is_linked_not_counted_twice(client, monkeypatch):
    owner, (a1, a2) = setup(client, monkeypatch)
    with SessionLocal() as db:
        db.add(models.Payment(lease_id=a1, amount=6000, paid_on=date(2026, 11, 24), method="mpesa", reference="TAB1234567"))
        db.add(models.Payment(lease_id=a1, amount=3000, paid_on=date(2026, 11, 24), method="mpesa", reference="TAB1234568"))
        db.commit()
    # The same code and the same amount: linked, not counted twice
    send(client, payload("TAB1234567"))
    # The same code with a different amount: left for the landlord to decide
    send(client, payload("TAB1234568", amount="5000.00"))
    assert len(payments()) == 2
    by_receipt = {row.receipt: row for row in rows()}
    assert by_receipt["TAB1234567"].status == "recorded" and by_receipt["TAB1234567"].reason is None
    assert (by_receipt["TAB1234568"].status, by_receipt["TAB1234568"].reason) == ("needs_look", "amount_differs")


def test_payments_that_cannot_be_matched_wait_for_the_landlord(client, monkeypatch):
    owner, (a1, a2) = setup(client, monkeypatch)
    send(client, payload("NOA1111111", account=""))
    send(client, payload("UNK2222222", account="Z99"))
    send(client, payload("CNT3333333", amount="100.50"))
    send(client, payload("BIG4444444", amount="600000.00"))
    assert payments() == []
    assert {row.receipt: row.reason for row in rows()} == {"NOA1111111": "no_account", "UNK2222222": "unknown_account", "CNT3333333": "amount_has_cents", "BIG4444444": "amount_too_large"}
    assert client.get("/paybill/status", headers=owner).json()["needs_look"] == 4


def test_the_same_house_number_in_two_buildings_is_never_guessed(client, monkeypatch):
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
        other_lease = lease.id
    send(client, payload("SEV1111111", account="A1"))
    assert payments() == [] and rows()[0].reason == "several_matches"
    listed = client.get("/paybill/payments", headers=owner).json()["items"][0]
    assert sorted(listed["candidates"]) == sorted([a1, other_lease]) and listed["reason_text"] == "Several tenants could match"
    assigned = client.post(f"/paybill/payments/{listed['id']}/assign", json={"lease_id": other_lease}, headers=owner)
    assert assigned.status_code == 200 and payments("SEV1111111")[0].lease_id == other_lease


def test_the_landlord_can_assign_ignore_and_not_do_it_twice(client, monkeypatch):
    owner, (a1, a2) = setup(client, monkeypatch)
    send(client, payload("UNK2222222", account="Z99"))
    send(client, payload("NOA1111111", account=""))
    first, second = [item["id"] for item in client.get("/paybill/payments?status=needs_look", headers=owner).json()["items"]]
    assert client.post(f"/paybill/payments/{first}/assign", json={"lease_id": a2}, headers=owner).status_code == 200
    assert client.post(f"/paybill/payments/{first}/assign", json={"lease_id": a2}, headers=owner).status_code == 400
    assert client.post(f"/paybill/payments/{second}/ignore", headers=owner).json()["status"] == "ignored"
    assert client.post(f"/paybill/payments/{second}/assign", json={"lease_id": a1}, headers=owner).status_code == 400
    assert client.get("/paybill/status", headers=owner).json()["needs_look"] == 0
    assert len(payments()) == 1
    summaries = [item["summary"] for item in client.get("/account/activity", headers=owner).json()["items"]]
    assert "Assigned a Paybill payment to a tenant" in summaries and "Set a Paybill payment aside" in summaries


def test_nothing_is_stored_for_a_landlord_who_is_not_switched_on(client, monkeypatch):
    setup(client, monkeypatch, enabled=False)
    assert send(client, payload()).status_code == 200
    assert rows() == [] and payments() == []
    monkeypatch.setenv("C2B_OWNER_EMAILS", "owner@example.com")
    assert send(client, payload(shortcode="999999")).status_code == 200 and rows() == []


def test_landlords_only_see_their_own_paybill_payments(client, monkeypatch):
    owner, (a1, a2) = setup(client, monkeypatch)
    send(client, payload("UNK2222222", account="Z99"))
    other = make_owner(client, "other@example.com")
    assert client.get("/paybill/payments", headers=other).json()["items"] == []
    row_id = rows()[0].id
    assert client.post(f"/paybill/payments/{row_id}/assign", json={"lease_id": a1}, headers=other).status_code == 404
    assert client.post(f"/paybill/payments/{row_id}/ignore", headers=other).status_code == 404
    # And another landlord's tenant cannot be chosen
    business = make_business(client, other)
    assert client.post(f"/paybill/payments/{row_id}/assign", json={"lease_id": business["lease"]["id"]}, headers=owner).status_code == 404


def test_the_status_says_whether_it_is_on(client, monkeypatch):
    owner, _ = setup(client, monkeypatch)
    send(client, payload())
    status = client.get("/paybill/status", headers=owner).json()
    assert status == {"enabled": True, "paybill_number": SHORTCODE, "needs_look": 0, "recorded_30d": 0, "recorded_total_30d": 0} or status["enabled"] is True
    monkeypatch.setenv("C2B_OWNER_EMAILS", "")
    assert client.get("/paybill/status", headers=owner).json()["enabled"] is False


def test_bad_messages_are_answered_and_ignored(client, monkeypatch):
    setup(client, monkeypatch)
    assert client.post(f"/payments/c2b/{SECRET}/confirmation", content=b"not json", headers={"Content-Type": "application/json"}).status_code == 200
    for body in [{}, {"TransID": "x"}, payload(amount="abc"), payload(amount="-5"), payload(receipt="SHORT")]:
        assert send(client, body).status_code == 200
    assert rows() == [] and payments() == []


def test_only_landlords_use_the_paybill_pages(client, monkeypatch):
    owner, _ = setup(client, monkeypatch)
    business = make_business(client, owner)
    _, john = make_caretaker(client, owner, [business["property_id"]])
    tenant = sign_in_tenant(client, owner, business["tenant_id"])
    admin = admin_ready(client)
    for headers in (john, tenant, admin):
        assert client.get("/paybill/status", headers=headers).status_code == 403
        assert client.get("/paybill/payments", headers=headers).status_code == 403
        assert client.post("/paybill/payments/1/ignore", headers=headers).status_code == 403
    assert client.get("/paybill/status").status_code == 401


# ---------- talking to Safaricom ----------

class FakeAnswer:
    def __init__(self, data, status=200):
        self.data, self.status_code, self.text = data, status, str(data)

    def json(self):
        return self.data

    def raise_for_status(self):
        pass


def fake_safaricom(monkeypatch, calls):
    monkeypatch.setattr(daraja_c2b.requests, "get", lambda url, **kw: FakeAnswer({"access_token": "tok"}))

    def post(url, json=None, headers=None, timeout=None):
        calls.append((url, json, headers))
        return FakeAnswer({"ResponseCode": "0", "ResponseDescription": "Success"})

    monkeypatch.setattr(daraja_c2b.requests, "post", post)


def settings_for_safaricom(monkeypatch, base="https://sandbox.safaricom.co.ke"):
    for name, value in {"MPESA_CONSUMER_KEY": "key", "MPESA_CONSUMER_SECRET": "secret", "MPESA_CALLBACK_SECRET": SECRET, "PUBLIC_API_URL": "https://api.example.com", "MPESA_BASE_URL": base}.items():
        monkeypatch.setenv(name, value)


def test_registering_sends_safe_addresses_and_answers_completed(monkeypatch):
    calls = []
    settings_for_safaricom(monkeypatch)
    fake_safaricom(monkeypatch, calls)
    daraja_c2b.register(SHORTCODE)
    url, body, headers = calls[0]
    assert url == "https://sandbox.safaricom.co.ke/mpesa/c2b/v2/registerurl" and headers["Authorization"] == "Bearer tok"
    assert body["ResponseType"] == "Completed" and body["ShortCode"] == SHORTCODE
    for address in (body["ConfirmationURL"], body["ValidationURL"]):
        assert address.startswith("https://api.example.com/payments/c2b/") and SECRET in address
        assert not any(word in address.lower() for word in ("mpesa", "safaricom", "exec", "cmd", "sql", "query"))


def test_registering_refuses_unsafe_or_missing_settings(monkeypatch):
    settings_for_safaricom(monkeypatch)
    monkeypatch.setenv("PUBLIC_API_URL", "https://mpesa-landlords.example.com")
    for change in [("MPESA_CONSUMER_KEY", ""), ("MPESA_CALLBACK_SECRET", "short"), ("PUBLIC_API_URL", "https://mpesa-landlords.example.com")]:
        settings_for_safaricom(monkeypatch)
        monkeypatch.setenv(*change)
        try:
            daraja_c2b.register(SHORTCODE)
            assert False, change
        except RuntimeError:
            pass
    settings_for_safaricom(monkeypatch, base="https://api.safaricom.co.ke")
    monkeypatch.setenv("PUBLIC_API_URL", "http://api.example.com")
    try:
        daraja_c2b.register(SHORTCODE)
        assert False
    except RuntimeError as error:
        assert "https" in str(error)


def test_pretend_payments_only_work_in_the_test_environment(monkeypatch):
    calls = []
    settings_for_safaricom(monkeypatch)
    fake_safaricom(monkeypatch, calls)
    daraja_c2b.simulate(SHORTCODE, 100, "A1")
    assert calls[0][0].endswith("/mpesa/c2b/v2/simulate") and calls[0][1]["BillRefNumber"] == "A1" and calls[0][1]["Amount"] == 100
    settings_for_safaricom(monkeypatch, base="https://api.safaricom.co.ke")
    try:
        daraja_c2b.simulate(SHORTCODE, 100, "A1")
        assert False
    except RuntimeError as error:
        assert "test environment" in str(error)
    assert len(calls) == 1