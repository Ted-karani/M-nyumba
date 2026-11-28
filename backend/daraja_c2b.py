# daraja_c2b.py - tells Safaricom where to send Paybill payments, and (in the test environment) pretends to pay

# Import the tools we need
import os
import requests

# Import nothing else: this file only talks to Safaricom


# Read a setting (empty if it is not set)
def setting(name: str) -> str:
    return os.getenv(name, "").strip()


# Safaricom's test address, unless the real one is chosen
def base_url() -> str:
    return (setting("MPESA_BASE_URL") or "https://sandbox.safaricom.co.ke").rstrip("/")


# The version of the Paybill API (v2 unless changed)
def version() -> str:
    return setting("C2B_API_VERSION") or "v2"


# The address Safaricom will call when a payment arrives. It has a secret in it, and never the words Safaricom blocks.
def confirmation_url() -> str:
    return f"{setting('PUBLIC_API_URL').rstrip('/')}/payments/c2b/{setting('MPESA_CALLBACK_SECRET')}/confirmation"


def validation_url() -> str:
    return f"{setting('PUBLIC_API_URL').rstrip('/')}/payments/c2b/{setting('MPESA_CALLBACK_SECRET')}/validation"


# Check that everything needed is set, and say what is missing
def check_settings() -> None:
    missing = [name for name in ("MPESA_CONSUMER_KEY", "MPESA_CONSUMER_SECRET", "MPESA_CALLBACK_SECRET", "PUBLIC_API_URL") if not setting(name)]
    if missing:
        raise RuntimeError("These settings are missing: " + ", ".join(missing))
    if len(setting("MPESA_CALLBACK_SECRET")) < 16:
        raise RuntimeError("MPESA_CALLBACK_SECRET is too short (use at least 16 characters)")
    lowered = confirmation_url().lower()
    if any(word in lowered for word in ("mpesa", "safaricom", "exec", "cmd", "sql", "query")):
        raise RuntimeError("The callback address contains a word Safaricom blocks. Change PUBLIC_API_URL or the secret")
    if "sandbox" not in base_url() and not confirmation_url().startswith("https://"):
        raise RuntimeError("In production the callback address must start with https://")


# Get a short-lived access token
def access_token() -> str:
    response = requests.get(f"{base_url()}/oauth/v1/generate?grant_type=client_credentials", auth=(setting("MPESA_CONSUMER_KEY"), setting("MPESA_CONSUMER_SECRET")), timeout=20)
    response.raise_for_status()
    return response.json()["access_token"]


# Safaricom's answer, or a readable error
def answer(response) -> dict:
    try:
        data = response.json()
    except ValueError:
        data = {"raw": response.text[:300]}
    if response.status_code >= 400:
        raise RuntimeError(f"Safaricom said {response.status_code}: {data}")
    return data


# Register the addresses for a Paybill (the same shortcode can only be registered a limited number of times in production)
def register(shortcode: str) -> dict:
    check_settings()
    body = {"ShortCode": shortcode, "ResponseType": "Completed", "ConfirmationURL": confirmation_url(), "ValidationURL": validation_url()}
    response = requests.post(f"{base_url()}/mpesa/c2b/{version()}/registerurl", json=body, headers={"Authorization": f"Bearer {access_token()}"}, timeout=30)
    return answer(response)


# Pretend a customer paid (only in Safaricom's test environment)
def simulate(shortcode: str, amount: int, account: str) -> dict:
    check_settings()
    if "sandbox" not in base_url():
        raise RuntimeError("Pretend payments only work in the test environment")
    body = {"ShortCode": int(shortcode), "CommandID": "CustomerPayBillOnline", "Amount": int(amount), "Msisdn": 254708374149, "BillRefNumber": account}
    response = requests.post(f"{base_url()}/mpesa/c2b/{version()}/simulate", json=body, headers={"Authorization": f"Bearer {access_token()}"}, timeout=30)
    return answer(response)