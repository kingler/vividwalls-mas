from test_pictorem import FakePictorem, FakeShop, order, sent

from vividwalls_ops import supplier


def test_quote_shows_cost_margin_and_town_only():
    q = supplier.order_quote(FakeShop([order()]), FakePictorem(cost=150.0), "#1009")
    assert q["ready"] and q["approval_code"] and q["problems"] == []
    assert (q["cost"], q["paid"], q["ship_to"]) == (150.0, 315.94, "Newark, NJ")


def test_high_cost_warns_but_other_problems_block():
    q = supplier.order_quote(FakeShop([order()]), FakePictorem(cost=200.0), "#1009")
    assert q["ready"] and "above the expected" in q["problems"][0]
    q = supplier.order_quote(FakeShop([order(collection=None)]), FakePictorem(cost=200.0), "#1009")
    assert not q["ready"] and not q["approval_code"]


def test_real_orders_are_offered():
    assert [o["order"] for o in supplier.orders_waiting(FakeShop([order()]))] == ["#1009"]


def test_test_orders_are_never_offered_or_placed(monkeypatch):
    monkeypatch.setenv("VIVIDWALLS_ALLOW_WRITES", "1")
    shop, pic = FakeShop([order(customer="Store Owner")]), FakePictorem()
    assert supplier.orders_waiting(shop) == []
    assert not supplier.order_quote(shop, pic, "#1009")["ready"]
    assert not supplier.order_place(shop, pic, "#1009", "x")["placed"]
    assert sent(pic) == []


def test_place_needs_the_shown_code_and_the_write_switch(monkeypatch):
    shop, pic = FakeShop([order()]), FakePictorem()
    code = supplier.order_quote(shop, pic, "#1009")["approval_code"]
    monkeypatch.delenv("VIVIDWALLS_ALLOW_WRITES", raising=False)
    assert "switched off" in supplier.order_place(shop, pic, "#1009", code)["problems"][0]
    monkeypatch.setenv("VIVIDWALLS_ALLOW_WRITES", "1")
    assert "changed" in supplier.order_place(shop, pic, "#1009", "older")["problems"][0]
    assert sent(pic) == []
    assert supplier.order_place(shop, pic, "#1009", code) == {
        "placed": True, "supplier_order_id": "472175", "problems": []}
    assert len(sent(pic)) == 1


def test_an_order_pictorem_holds_is_not_placed_again(monkeypatch):
    monkeypatch.setenv("VIVIDWALLS_ALLOW_WRITES", "1")
    pic, shop = FakePictorem(placed={"VW-1009": 99}), FakeShop([order()])
    assert supplier.order_place(shop, pic, "#1009", "any") == {
        "placed": True, "supplier_order_id": "99", "problems": []}
    assert sent(pic) == []
    assert ("TagOrder", {"id": "gid://shopify/Order/1009", "tags": ["pictorem:99"]}) in shop.calls


def test_status():
    assert supplier.order_status(FakePictorem(), "#1009") == {"found": False}
    s = supplier.order_status(FakePictorem(placed={"VW-1009": 99}), "#1009")
    assert s["found"] and s["tracking_number"] == "1Z999" and s["carrier"] == "UPS"


def test_ship_needs_pictorems_own_tracking_number_and_emails_once(monkeypatch):
    monkeypatch.setenv("VIVIDWALLS_ALLOW_WRITES", "1")
    pic, oid = FakePictorem(placed={"VW-1009": 99}), "gid://shopify/Order/1009"
    shop = FakeShop([order()])
    assert not supplier.order_ship(shop, pic, "#1009", oid, "WRONG")["done"]
    assert not supplier.order_ship(shop, FakePictorem(), "#1009", oid, "1Z999")["done"]
    shop = FakeShop([order() | {"displayFulfillmentStatus": "FULFILLED"}])
    assert supplier.order_ship(shop, pic, "#1009", oid, "1Z999") == {"done": True, "problems": []}
    assert not [c for c in shop.calls if c[0] == "Fulfill"]
