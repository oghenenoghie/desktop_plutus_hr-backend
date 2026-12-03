import uuid
from datetime import UTC, date, datetime, timedelta

from app.core.db import tenant_session
from app.models import Role
from app.models.bill import Bill, BillStatus
from tests.integration.api_helpers import (
    auth_headers,
    client,
    create_account_with_membership,
    create_org,
    login,
    login_with_mfa,
)


def _admin_headers(org_id, email: str = "aging-admin@example.com") -> dict[str, str]:
    account_id = create_account_with_membership(org_id, Role.ADMIN, email=email)
    tokens = login_with_mfa(account_id, email, Role.ADMIN)
    return auth_headers(tokens["access_token"])


def test_ap_aging_only_includes_approved_bills_bucketed_by_due_date() -> None:
    org_id = create_org()
    headers = _admin_headers(org_id)
    client.post("/api/v1/chart-of-accounts/seed-defaults", headers=headers)
    vendor_id = client.post(
        "/api/v1/vendors", headers=headers, json={"name": "Overdue Supplies Ltd"}
    ).json()["id"]

    overdue_bill = client.post(
        "/api/v1/bills",
        headers=headers,
        json={
            "vendor_id": vendor_id,
            "bill_number": "BILL-AGE-1",
            "bill_date": "2026-01-01",
            "due_date": "2026-01-10",
            "expense_account_code": "contractor_expense",
            "amount_minor": 100_000_00,
        },
    ).json()
    client.post(f"/api/v1/bills/{overdue_bill['id']}/approve", headers=headers)

    draft_bill = client.post(
        "/api/v1/bills",
        headers=headers,
        json={
            "vendor_id": vendor_id,
            "bill_number": "BILL-AGE-2",
            "bill_date": "2026-01-01",
            "due_date": "2026-01-10",
            "expense_account_code": "contractor_expense",
            "amount_minor": 50_000_00,
        },
    ).json()
    # left in draft — should not appear in the aging report at all

    report = client.get("/api/v1/reports/ap-aging", headers=headers, params={"as_of": "2026-03-01"})
    assert report.status_code == 200, report.text
    lines = report.json()
    assert [line["reference_number"] for line in lines] == ["BILL-AGE-1"]
    assert lines[0]["counterparty_name"] == "Overdue Supplies Ltd"
    assert lines[0]["amount_minor"] == 100_000_00
    # 2026-01-10 to 2026-03-01 is 50 days overdue.
    assert lines[0]["bucket"] == "31_60"
    assert draft_bill["status"] == "draft"


def test_ar_aging_only_includes_sent_invoices() -> None:
    org_id = create_org()
    headers = _admin_headers(org_id, email="aging-admin2@example.com")
    client.post("/api/v1/chart-of-accounts/seed-defaults", headers=headers)
    customer_id = client.post(
        "/api/v1/customers", headers=headers, json={"name": "Northgate Traders"}
    ).json()["id"]

    invoice = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "customer_id": customer_id,
            "invoice_number": "INV-AGE-1",
            "issue_date": "2026-01-01",
            "due_date": "2026-01-15",
            "revenue_account_code": "revenue",
            "amount_minor": 200_000_00,
        },
    ).json()
    client.post(f"/api/v1/invoices/{invoice['id']}/send", headers=headers)

    report = client.get("/api/v1/reports/ar-aging", headers=headers, params={"as_of": "2026-01-20"})
    assert report.status_code == 200, report.text
    lines = report.json()
    assert [line["reference_number"] for line in lines] == ["INV-AGE-1"]
    assert lines[0]["bucket"] == "1_30"


def test_non_admin_cannot_view_aging_reports() -> None:
    org_id = create_org()
    email = "aging-manager@example.com"
    create_account_with_membership(org_id, Role.MANAGER, email=email)
    headers = auth_headers(login(email)["access_token"])
    denied = client.get("/api/v1/reports/ap-aging", headers=headers)
    assert denied.status_code == 403


def _approved_bill(
    headers: dict[str, str], vendor_id: str, bill_number: str, **extra: object
) -> dict[str, object]:
    created = client.post(
        "/api/v1/bills",
        headers=headers,
        json={
            "vendor_id": vendor_id,
            "bill_number": bill_number,
            "bill_date": "2026-01-01",
            "due_date": "2026-01-10",
            "expense_account_code": "contractor_expense",
            "amount_minor": 100_000_00,
            **extra,
        },
    )
    assert created.status_code == 201, created.text
    approved = client.post(f"/api/v1/bills/{created.json()['id']}/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    body: dict[str, object] = approved.json()
    return body


def _ap_aging(headers: dict[str, str], as_of: str) -> dict[str, int]:
    report = client.get("/api/v1/reports/ap-aging", headers=headers, params={"as_of": as_of})
    assert report.status_code == 200, report.text
    return {line["reference_number"]: line["amount_minor"] for line in report.json()}


def test_ap_aging_shows_what_is_still_owed_on_a_partly_paid_bill() -> None:
    org_id = create_org()
    headers = _admin_headers(org_id, email="aging-admin4@example.com")
    client.post("/api/v1/chart-of-accounts/seed-defaults", headers=headers)
    vendor_id = client.post(
        "/api/v1/vendors", headers=headers, json={"name": "Partial Pay Supplies"}
    ).json()["id"]

    # 100,000 + 7,500 VAT − 10,000 WHT ("services" is 10% in NG_2026_1).
    bill = _approved_bill(
        headers, vendor_id, "BILL-PART-1", vat_minor=7_500_00, wht_category="services"
    )
    assert bill["net_payable_minor"] == 97_500_00
    paid_in_full = _approved_bill(headers, vendor_id, "BILL-FULL-1")
    client.post(f"/api/v1/bills/{paid_in_full['id']}/pay", headers=headers)

    paid = client.post(
        f"/api/v1/bills/{bill['id']}/pay", headers=headers, json={"amount_minor": 40_000_00}
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "partially_paid"
    payments = client.get(f"/api/v1/bills/{bill['id']}/payments", headers=headers).json()
    payment_date = date.fromisoformat(payments[0]["payment_date"])

    # The partly paid bill ages at what is left; the settled one drops out.
    assert _ap_aging(headers, payment_date.isoformat()) == {"BILL-PART-1": 57_500_00}
    # The day before the payments, both bills were still owed in full.
    assert _ap_aging(headers, (payment_date - timedelta(days=1)).isoformat()) == {
        "BILL-PART-1": 97_500_00,
        "BILL-FULL-1": 100_000_00,
    }


def test_ap_aging_counts_a_reversed_payment_as_owed_again() -> None:
    org_id = create_org()
    headers = _admin_headers(org_id, email="aging-admin5@example.com")
    client.post("/api/v1/chart-of-accounts/seed-defaults", headers=headers)
    vendor_id = client.post(
        "/api/v1/vendors", headers=headers, json={"name": "Reversal Supplies"}
    ).json()["id"]
    bill = _approved_bill(headers, vendor_id, "BILL-REV-1")

    client.post(
        f"/api/v1/bills/{bill['id']}/pay", headers=headers, json={"amount_minor": 30_000_00}
    )
    payment = client.get(f"/api/v1/bills/{bill['id']}/payments", headers=headers).json()[0]
    as_of = payment["payment_date"]
    assert _ap_aging(headers, as_of) == {"BILL-REV-1": 70_000_00}

    reversed_ = client.post(
        f"/api/v1/bills/{bill['id']}/payments/{payment['id']}/reverse",
        headers=headers,
        json={"reason": "Paid to the wrong account"},
    )
    assert reversed_.status_code == 200, reversed_.text
    assert _ap_aging(headers, as_of) == {"BILL-REV-1": 100_000_00}


def test_ap_aging_keeps_bills_paid_before_payment_records_existed_out() -> None:
    org_id = create_org()
    headers = _admin_headers(org_id, email="aging-legacy@example.com")
    client.post("/api/v1/chart-of-accounts/seed-defaults", headers=headers)
    vendor_id = client.post(
        "/api/v1/vendors", headers=headers, json={"name": "Legacy Supplies"}
    ).json()["id"]
    bill = _approved_bill(headers, vendor_id, "BILL-LEGACY-1")

    # What the bill_payments migration left for a bill already paid: status
    # paid and paid_minor filled in, but no payment rows.
    with tenant_session(org_id, uuid.uuid4(), "admin") as db:
        row = db.get(Bill, uuid.UUID(str(bill["id"])))
        assert row is not None
        row.status = BillStatus.PAID
        row.paid_minor = row.net_payable_minor
        row.paid_at = datetime(2026, 2, 1, 12, tzinfo=UTC)

    assert _ap_aging(headers, "2026-03-01") == {}
    assert _ap_aging(headers, "2026-01-20") == {"BILL-LEGACY-1": 100_000_00}
