"""The order supplier server MABOS starts for VividWalls (see vividwalls_ops/supplier.py).

Separate from server.py so its tools are never offered to an agent: order_place charges the
card, and MABOS calls it only after the owner presses Allow on that exact order.
"""

from functools import wraps

import httpx
from mcp.server.fastmcp import FastMCP

from vividwalls_ops import supplier
from vividwalls_ops.pictorem import Pictorem
from vividwalls_ops.shopify import Shopify, ShopifyError

mcp = FastMCP("vividwalls-order-supplier")
_shop: Shopify | None = None
_pic: Pictorem | None = None


def shop() -> Shopify:
    global _shop
    _shop = _shop or Shopify()
    return _shop


def pic() -> Pictorem:
    global _pic
    _pic = _pic or Pictorem()
    return _pic


def safe(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (ShopifyError, RuntimeError, ValueError) as e:
            return {"error": str(e)}
        except httpx.HTTPError as e:
            return {"error": f"The store or Pictorem could not be reached: {e}"}

    return wrapper


@mcp.tool()
@safe
def orders_waiting() -> list | dict:
    """Paid orders not yet fulfilled, oldest first, test orders left out."""
    return supplier.orders_waiting(shop())


@mcp.tool()
@safe
def order_quote(order: str) -> dict:
    """What it costs to make an order, and the code that ties an approval to exactly this."""
    return supplier.order_quote(shop(), pic(), order)


@mcp.tool()
@safe
def order_place(order: str, approval_code: str) -> dict:
    """Place an order the owner allowed. Charges the card. Never places one order twice."""
    return supplier.order_place(shop(), pic(), order, approval_code)


@mcp.tool()
@safe
def order_status(order: str) -> dict:
    """Whether Pictorem has the order, how far it is, and its tracking number."""
    return supplier.order_status(pic(), order)


@mcp.tool()
@safe
def order_ship(order: str, order_id: str, tracking_number: str, carrier: str = "", tracking_url: str = "") -> dict:
    """Mark the Shopify order shipped, which emails the customer the tracking number."""
    return supplier.order_ship(shop(), pic(), order, order_id, tracking_number, carrier, tracking_url)


if __name__ == "__main__":
    mcp.run()
