import pytest


def place_order(client, headers, lines, **extra):
    r = client.post("/api/orders", json={"items": lines, **extra}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_order_totals_are_computed_with_gst(client, auth, data):
    monitor = data["products"]["monitor"]
    order = place_order(client, auth("alpha"), [{"product_id": monitor.id, "quantity": 2}])
    assert order["status"] == "PENDING"
    assert order["order_number"].startswith("ORD-")
    assert order["subtotal"] == 200000
    assert order["tax_total"] == 24000
    assert order["grand_total"] == 224000


def test_staff_must_choose_hospital(client, auth, data):
    kit = data["products"]["kit"]
    r = client.post("/api/orders", json={"items": [{"product_id": kit.id, "quantity": 1}]}, headers=auth("staff"))
    assert r.status_code == 400


def test_hospital_cannot_accept_its_own_order(client, auth, data):
    kit = data["products"]["kit"]
    order = place_order(client, auth("alpha"), [{"product_id": kit.id, "quantity": 1}])
    r = client.post(
        f"/api/orders/{order['id']}/accept",
        json={"delivery_window_min_days": 7, "delivery_window_max_days": 15},
        headers=auth("alpha"),
    )
    assert r.status_code == 403


def test_hospital_list_only_shows_own_orders(client, auth, data):
    kit = data["products"]["kit"]
    place_order(client, auth("alpha"), [{"product_id": kit.id, "quantity": 1}])
    place_order(client, auth("beta"), [{"product_id": kit.id, "quantity": 1}])
    r = client.get("/api/orders", headers=auth("alpha"))
    assert r.json()["total"] == 1
    assert client.get("/api/orders", headers=auth("staff")).json()["total"] == 2


def test_accept_reserves_stock_and_sets_eta(client, auth, data):
    monitor = data["products"]["monitor"]
    order = place_order(client, auth("alpha"), [{"product_id": monitor.id, "quantity": 3}])

    check = client.get(f"/api/orders/{order['id']}/stock-check", headers=auth("staff")).json()
    assert check["all_available"] is True
    assert (check["suggested_min_days"], check["suggested_max_days"]) == (7, 15)

    r = client.post(
        f"/api/orders/{order['id']}/accept",
        json={"delivery_window_min_days": 7, "delivery_window_max_days": 15},
        headers=auth("staff"),
    )
    assert r.status_code == 200, r.text
    accepted = r.json()
    assert accepted["status"] == "ACCEPTED"
    assert accepted["expected_delivery_date"] is not None
    assert accepted["items"][0]["reserved_quantity"] == 3
    product = client.get(f"/api/products/{monitor.id}", headers=auth("staff")).json()
    assert product["stock_quantity"] == 7


def test_import_order_cannot_dispatch_until_purchase_order_received(client, auth, data):
    mri = data["products"]["mri"]
    order = place_order(client, auth("alpha"), [{"product_id": mri.id, "quantity": 1}])
    staff = auth("staff")

    check = client.get(f"/api/orders/{order['id']}/stock-check", headers=staff).json()
    assert check["all_available"] is False
    assert check["suggested_max_days"] == 60

    client.post(
        f"/api/orders/{order['id']}/accept",
        json={"delivery_window_min_days": 30, "delivery_window_max_days": 60},
        headers=staff,
    )
    dispatch = {"method": "COURIER", "courier_name": "Blue Dart", "tracking_number": "BD1"}
    r = client.post(f"/api/orders/{order['id']}/dispatch", json=dispatch, headers=staff)
    assert r.status_code == 409

    po = client.post(
        "/api/purchase-orders",
        json={
            "manufacturer_id": data["manufacturer"].id,
            "order_id": order["id"],
            "items": [{"product_id": mri.id, "quantity": 1, "unit_cost": 500000}],
        },
        headers=staff,
    ).json()
    for status in ("SHIPPED", "RECEIVED"):
        r = client.post(f"/api/purchase-orders/{po['id']}/status", json={"status": status}, headers=staff)
        assert r.status_code == 200, r.text

    r = client.post(f"/api/orders/{order['id']}/dispatch", json=dispatch, headers=staff)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "DISPATCHED"


def test_full_lifecycle_to_completion(client, auth, data):
    kit = data["products"]["kit"]
    staff = auth("staff")
    order = place_order(client, auth("alpha"), [{"product_id": kit.id, "quantity": 1}])
    oid = order["id"]

    client.post(
        f"/api/orders/{oid}/accept",
        json={"delivery_window_min_days": 7, "delivery_window_max_days": 15},
        headers=staff,
    )
    client.post(f"/api/orders/{oid}/start-processing", json={}, headers=staff)
    invoice = client.post("/api/invoices", json={"order_id": oid, "type": "TAX"}, headers=staff).json()

    r = client.post(
        f"/api/orders/{oid}/dispatch",
        json={"method": "OFFICE_DELIVERY", "delivery_person": "Sunil"},
        headers=staff,
    )
    shipment = r.json()["shipments"][0]
    assert shipment["tracking_number"].startswith("FMD")

    r = client.post(
        f"/api/shipments/{shipment['id']}/events",
        json={"status": "DELIVERED", "location": "Stores"},
        headers=staff,
    )
    assert r.status_code == 201, r.text
    delivered = client.get(f"/api/orders/{oid}", headers=staff).json()
    assert delivered["status"] == "DELIVERED"
    report_id = delivered["satisfaction_report"]["id"]

    r = client.post(
        f"/api/satisfaction-reports/{report_id}/sign",
        json={"signed_by_name": "Dr A", "signed_by_designation": "MS"},
        headers=auth("alpha"),
    )
    assert r.status_code == 200, r.text
    assert client.get(f"/api/orders/{oid}", headers=staff).json()["status"] == "DELIVERED"

    r = client.post(
        "/api/payments",
        json={"invoice_id": invoice["id"], "amount": invoice["grand_total"], "method": "NEFT"},
        headers=staff,
    )
    assert r.status_code == 201, r.text
    assert client.get(f"/api/orders/{oid}", headers=staff).json()["status"] == "COMPLETED"


def test_issue_blocks_signature_until_resolved(client, auth, data):
    kit = data["products"]["kit"]
    staff = auth("staff")
    oid = place_order(client, auth("alpha"), [{"product_id": kit.id, "quantity": 1}])["id"]
    client.post(
        f"/api/orders/{oid}/accept",
        json={"delivery_window_min_days": 7, "delivery_window_max_days": 15},
        headers=staff,
    )
    shipment = client.post(
        f"/api/orders/{oid}/dispatch",
        json={"method": "OFFICE_DELIVERY", "delivery_person": "Sunil"},
        headers=staff,
    ).json()["shipments"][0]
    client.post(f"/api/shipments/{shipment['id']}/events", json={"status": "DELIVERED"}, headers=staff)
    report_id = client.get(f"/api/orders/{oid}", headers=staff).json()["satisfaction_report"]["id"]

    issue = client.post(
        f"/api/satisfaction-reports/{report_id}/report-issue",
        json={"title": "Kit missing a forceps", "description": "One forceps short"},
        headers=auth("alpha"),
    ).json()
    sign = {"signed_by_name": "Dr A"}
    assert client.post(f"/api/satisfaction-reports/{report_id}/sign", json=sign, headers=staff).status_code == 409

    r = client.post(
        f"/api/issues/{issue['id']}/status",
        json={"status": "IN_PROGRESS"},
        headers=auth("engineer"),
    )
    assert r.status_code == 200, r.text
    r = client.post(
        f"/api/issues/{issue['id']}/status",
        json={"status": "RESOLVED", "resolution_notes": "Replaced forceps"},
        headers=auth("engineer"),
    )
    assert r.status_code == 200, r.text
    report = client.get(f"/api/satisfaction-reports/{report_id}", headers=staff).json()
    assert report["status"] == "PENDING_SIGNATURE"
    assert client.post(f"/api/satisfaction-reports/{report_id}/sign", json=sign, headers=staff).status_code == 200


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("get", "/api/orders/1/timeline", None),
        ("post", "/api/payments/reminders/run", None),
        ("get", "/api/satisfaction-reports/1/letter", None),
        ("post", "/api/issues/1/assign", {"engineer_id": 3, "visit_date": "2026-01-01"}),
        ("post", "/api/notifications/dispatch", None),
        ("get", "/api/reports/sales.csv?date_from=2026-01-01&date_to=2026-12-31", None),
        ("post", "/api/auth/change-password", {"current_password": "x", "new_password": "Password@999"}),
    ],
)
def test_pending_features_return_501(client, auth, method, path, body):
    r = getattr(client, method)(path, headers=auth("admin"), **({"json": body} if body else {}))
    assert r.status_code == 501
    assert r.json()["detail"]["code"] == "NOT_IMPLEMENTED"
