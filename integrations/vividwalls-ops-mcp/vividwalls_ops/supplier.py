"""Pictorem as VividWalls' order supplier for MABOS.

MABOS runs any business and knows no supplier. It asks a business's own server five questions
(orders_waiting, order_quote, order_place, order_status, order_ship); these functions answer them
for VividWalls with the same checks as the agent tools: no test orders, the approval code, and one
Pictorem order per Shopify order.
"""

from . import orders, pictorem
from .pictorem import Pictorem
from .shopify import Shopify, ShopifyError

OVER_PRICE = "more than 10% above the expected"


def orders_waiting(shop: Shopify) -> list[dict]:
    return [{"order_id": o["order_id"], "order": o["order"], "items": o["items"], "sent": o["sent_to_pictorem"]}
            for o in orders.fulfillment_queue(shop)]


def order_quote(shop: Shopify, pic: Pictorem, order: str) -> dict:
    """A cost above the pricing rule does not block the order here: the owner sees the cost, the
    warning and what is left before allowing it. Everything else that blocks an order still does."""
    quote = orders.quote_order(shop, pic, order)
    warnings = [p for p in quote["problems"] if OVER_PRICE in p]
    if warnings and len(warnings) == len(quote["problems"]):
        quote = orders.quote_order(shop, pic, order, accept_quote=True)
        warnings = [p.split("; check the price")[0] for p in warnings]
    else:
        warnings = []
    addr = quote.get("ship_to") or {}
    lines = quote.get("lines") or []
    return {
        "ready": quote["ready"], "problems": quote["problems"] + warnings,
        "cost": quote.get("pictorem_total"),
        "paid": round(sum(ln["paid_each"] * ln["quantity"] for ln in lines), 2) if lines else None,
        "currency": "USD",
        # Read with the price, so what the owner sees and what the code stands for are one order.
        "items": [f'{ln["quantity"]} x {ln["artwork"]} ({ln["size"]}, {ln["format"]})' for ln in lines] or None,
        "ship_to": ", ".join(v for v in (addr.get("city"), addr.get("provinceCode")) if v) or None,
        "approval_code": quote.get("approval_code"),
    }


def order_place(shop: Shopify, pic: Pictorem, order: str, approval_code: str) -> dict:
    # Allowed again after a lost answer: Pictorem may have it already. Nothing is ordered then;
    # this only reports what Pictorem holds, and adds the Shopify tag if it never landed.
    held = pictorem.find_order_by_po(pic, orders.purchase_order(order))
    if held:
        pid, problems = str(held.get("orderid")), []
        found, _ = orders._find_order(shop, order)
        if found and not any(t.lower().startswith("pictorem:") for t in found.get("tags", [])):
            try:
                tagged = orders.record_pictorem_submission(shop, found["id"], pid, confirm=True)
                problems = tagged.get("errors") or []
            except (ShopifyError, RuntimeError) as e:
                problems = [f"Pictorem has the order, but Shopify could not be tagged: {e}"]
        return {"placed": True, "supplier_order_id": pid, "problems": problems}
    done = orders.submit_order(shop, pic, order, confirm=True, accept_quote=True, approval_code=approval_code)
    if done["applied"]:
        return {"placed": True, "supplier_order_id": str(done["pictorem_order_id"]),
                "problems": [done["warning"]] if done.get("warning") else []}
    if "approval_code does not match" in " ".join(done.get("errors") or []):
        return {"placed": False, "problems": ["The order or its price changed since you saw it. Nothing was ordered."]}
    return {"placed": False, "problems": done.get("errors") or [done.get("reason") or "Pictorem did not take it."]}


def order_status(pic: Pictorem, order: str) -> dict:
    if not pictorem.find_order_by_po(pic, orders.purchase_order(order)):
        return {"found": False}
    s = orders.pictorem_status(pic, order)
    return {
        "found": True, "supplier_order_id": str(s["pictorem_order_id"]),
        "stage": s["production"] or s["order_status"],
        "tracking_number": s["tracking_number"] or None, "carrier": s["carrier"] or None,
    }


def order_ship(shop: Shopify, pic: Pictorem, order: str, order_id: str, tracking_number: str, carrier: str = "",
               tracking_url: str = "") -> dict:
    """Emails the customer, so only with the tracking number Pictorem itself gives for this order."""
    if order_status(pic, order).get("tracking_number") != tracking_number:
        return {"done": False, "problems": ["Pictorem does not show that tracking number for this order."]}
    found, problems = orders._find_order(shop, order)
    if not found or found["id"] != order_id:
        return {"done": False, "problems": problems or ["The order number and ID do not match."]}
    # Done already, for example when the last answer was lost: the customer is not emailed twice.
    if found.get("displayFulfillmentStatus") == "FULFILLED":
        return {"done": True, "problems": []}
    done = orders.mark_fulfilled(shop, order_id, tracking_number, tracking_url, carrier, confirm=True)
    return {"done": done["applied"], "problems": done.get("errors") or ([done["reason"]] if done.get("reason") else [])}
