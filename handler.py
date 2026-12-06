import math
import json
import hmac
import hashlib
import re
import datetime
import decimal
import statistics
from urllib.parse import urlencode

# Constants for TikTok Shop
TIKTOK_MARKETPLACE_FEE_RATE = decimal.Decimal('0.05')  # 5% marketplace fee
TIKTOK_PAYMENT_PROCESSING_FEE = decimal.Decimal('0.02')  # 2% payment fee
TIKTOK_SHIPPING_SUBSIDY = decimal.Decimal('3.00')  # Flat $3 shipping subsidy per order
TIKTOK_VIRAL_AD_CPA_FLOOR = decimal.Decimal('8.00')  # Minimum CPA for viral ads

def _to_decimal(val) -> decimal.Decimal:
    """Convert value to Decimal safely."""
    try:
        return decimal.Decimal(str(val))
    except Exception:
        raise ValueError(f"Invalid decimal value: {val}")

def _validate_payload(payload: dict, required_fields: list):
    """Ensure required fields are present and valid."""
    for field in required_fields:
        if field not in payload:
            raise ValueError(f"Missing required field: {field}")

def _calculate_marketplace_fees(product_price: decimal.Decimal) -> decimal.Decimal:
    """Calculate TikTok marketplace fees."""
    return (product_price * TIKTOK_MARKETPLACE_FEE_RATE).quantize(decimal.Decimal('0.01'))

def _calculate_payment_processing_fees(product_price: decimal.Decimal) -> decimal.Decimal:
    """Calculate payment processing fees."""
    return (product_price * TIKTOK_PAYMENT_PROCESSING_FEE).quantize(decimal.Decimal('0.01'))

def _calculate_creator_commission(product_price: decimal.Decimal, commission_rate: decimal.Decimal) -> decimal.Decimal:
    """Calculate creator/affiliate commission."""
    return (product_price * commission_rate).quantize(decimal.Decimal('0.01'))

def _calculate_shipping_subsidy() -> decimal.Decimal:
    """Return shipping subsidy (could be dynamic)."""
    return TIKTOK_SHIPPING_SUBSIDY

def _calculate_order_margin(payload: dict) -> dict:
    """
    Calculate the net margin for a TikTok Shop order after all fees, commissions, and subsidies.
    """
    _validate_payload(payload, ['order_id', 'shipping_cost', 'product_price', 'creator_commission_rate'])
    order_id = payload['order_id']
    shipping_cost = _to_decimal(payload['shipping_cost'])
    product_price = _to_decimal(payload['product_price'])
    commission_rate = _to_decimal(payload['creator_commission_rate'])

    marketplace_fee = _calculate_marketplace_fees(product_price)
    payment_fee = _calculate_payment_processing_fees(product_price)
    creator_commission = _calculate_creator_commission(product_price, commission_rate)
    shipping_subsidy = _calculate_shipping_subsidy()

    net_margin = (product_price
                  - marketplace_fee
                  - payment_fee
                  - creator_commission
                  - shipping_cost
                  + shipping_subsidy).quantize(decimal.Decimal('0.01'))

    margin_percent = ((net_margin / product_price) * 100).quantize(decimal.Decimal('0.01')) if product_price > 0 else decimal.Decimal('0.00')

    return {
        "order_id": order_id,
        "product_price": float(product_price),
        "shipping_cost": float(shipping_cost),
        "marketplace_fee": float(marketplace_fee),
        "payment_processing_fee": float(payment_fee),
        "creator_commission": float(creator_commission),
        "shipping_subsidy": float(shipping_subsidy),
        "net_margin": float(net_margin),
        "margin_percent": float(margin_percent),
        "status": "success" if net_margin > 0 else "warning",
        "breakdown": [
            {"item": "Product Price", "amount": float(product_price)},
            {"item": "Marketplace Fee", "amount": float(marketplace_fee)},
            {"item": "Payment Processing Fee", "amount": float(payment_fee)},
            {"item": "Creator Commission", "amount": float(creator_commission)},
            {"item": "Shipping Cost", "amount": float(shipping_cost)},
            {"item": "Shipping Subsidy", "amount": float(shipping_subsidy)},
            {"item": "Net Margin", "amount": float(net_margin)},
        ]
    }

def _predict_churn_risk(payload: dict) -> dict:
    """
    Predict customer churn risk using simple cohort and CLV heuristics.
    """
    _validate_payload(payload, ['customer_lifetime_value', 'churn_probability'])
    clv = _to_decimal(payload['customer_lifetime_value'])
    churn_probability = float(payload['churn_probability'])
    if not (0 <= churn_probability <= 1):
        raise ValueError("churn_probability must be between 0 and 1")

    # Simple risk banding
    if churn_probability < 0.1:
        risk_band = "low"
    elif churn_probability < 0.3:
        risk_band = "medium"
    else:
        risk_band = "high"

    # Potential revenue loss
    expected_loss = (clv * decimal.Decimal(str(churn_probability))).quantize(decimal.Decimal('0.01'))

    # Cohort adjustment: If CLV > $500 and churn is high, flag as urgent
    urgent = clv > 500 and churn_probability > 0.3

    return {
        "customer_lifetime_value": float(clv),
        "churn_probability": churn_probability,
        "risk_band": risk_band,
        "expected_revenue_loss": float(expected_loss),
        "urgent": urgent,
        "status": "alert" if urgent else "ok"
    }

def _optimize_commission_structure(payload: dict) -> dict:
    """
    Suggest optimal commission rate to maximize net margin while incentivizing creators.
    """
    _validate_payload(payload, ['product_price', 'shipping_cost'])
    product_price = _to_decimal(payload['product_price'])
    shipping_cost = _to_decimal(payload['shipping_cost'])
    # Use current commission if provided, else default to 15%
    current_commission_rate = _to_decimal(payload.get('creator_commission_rate', 0.15))

    # Simulate commission rates from 10% to 25%
    rates = [decimal.Decimal(str(r/100)) for r in range(10, 26, 1)]
    best_margin = None
    best_rate = None
    margin_map = []

    for rate in rates:
        commission = _calculate_creator_commission(product_price, rate)
        margin = (product_price
                  - _calculate_marketplace_fees(product_price)
                  - _calculate_payment_processing_fees(product_price)
                  - commission
                  - shipping_cost
                  + _calculate_shipping_subsidy()).quantize(decimal.Decimal('0.01'))
        margin_percent = ((margin / product_price) * 100).quantize(decimal.Decimal('0.01')) if product_price > 0 else decimal.Decimal('0.00')
        margin_map.append({"commission_rate": float(rate), "net_margin": float(margin), "margin_percent": float(margin_percent)})
        # Business rule: Only consider rates where margin > 10%
        if margin_percent > 10:
            if best_margin is None or margin > best_margin:
                best_margin = margin
                best_rate = rate

    if best_rate is None:
        best_rate = decimal.Decimal('0.10')  # fallback to minimum
        best_margin = margin_map[0]['net_margin']

    return {
        "current_commission_rate": float(current_commission_rate),
        "optimal_commission_rate": float(best_rate),
        "expected_net_margin": float(best_margin),
        "margin_simulation": margin_map,
        "status": "optimized" if best_rate != current_commission_rate else "no_change"
    }

def _verify_hmac_signature(secret: str, payload: dict, signature: str) -> bool:
    """
    Verify HMAC-SHA256 signature for webhook payload.
    """
    body = json.dumps(payload, separators=(',', ':'), sort_keys=True).encode('utf-8')
    computed = hmac.new(secret.encode('utf-8'), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(computed, signature)

def _crc16_ccitt(data: bytes) -> int:
    """
    Compute CRC16-CCITT (0x1021) for BRCode/PIX validation.
    """
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = (crc << 1) ^ 0x1021
            else:
                crc <<= 1
            crc &= 0xFFFF
    return crc

def _mod11_check(number: str) -> bool:
    """
    Validate CPF/CNPJ using mod-11 checksum.
    """
    digits = [int(d) for d in re.sub(r'\D', '', number)]
    if len(digits) not in (11, 14):
        return False
    def calc_check(digs, weights):
        s = sum(d*w for d, w in zip(digs, weights))
        r = 11 - (s % 11)
        return 0 if r >= 10 else r
    if len(digits) == 11:
        v1 = calc_check(digits[:9], range(10, 1, -1))
        v2 = calc_check(digits[:10], range(11, 1, -1))
        return digits[9] == v1 and digits[10] == v2
    else:
        v1 = calc_check(digits[:12], list(range(5, 1, -1)) + list(range(9, 1, -1)))
        v2 = calc_check(digits[:13], list(range(6, 1, -1)) + list(range(9, 1, -1)))
        return digits[12] == v1 and digits[13] == v2

def _tiktok_api_request(endpoint: str, params: dict, tenant_ctx: dict) -> dict:
    """
    Make an authenticated TikTok API request if access_token is present.
    """
    access_token = tenant_ctx.get('access_token')
    if not access_token:
        return {"error": "No access_token"}
    try:
        import httpx
    except ImportError:
        return {"error": "httpx not installed"}
    base_url = "https://open-api.tiktokglobalshop.com"
    headers = {"Authorization": f"Bearer {access_token}"}
    url = f"{base_url}{endpoint}?{urlencode(params)}"
    resp = httpx.get(url, headers=headers, timeout=10)
    return resp.json()

def execute_action(action: str, payload: dict, tenant_ctx: dict) -> dict:
    """
    Main entrypoint for supported actions.
    """
    if not isinstance(payload, dict):
        raise ValueError("Payload must be a dict")
    if action == "calculate_order_margin":
        return _calculate_order_margin(payload)
    elif action == "predict_churn_risk":
        return _predict_churn_risk(payload)
    elif action == "optimize_commission_structure":
        return _optimize_commission_structure(payload)
    else:
        return {
            "status": "unknown_action",
            "message": f"Action '{action}' is not supported.",
            "supported_actions": [
                "calculate_order_margin",
                "predict_churn_risk",
                "optimize_commission_structure"
            ]
        }

def handle_webhook(event_type: str, payload: dict, tenant_ctx: dict) -> dict:
    """
    Classify and handle TikTok webhook events.
    """
    # Optionally verify HMAC signature if secret is present
    secret = tenant_ctx.get("webhook_secret")
    signature = tenant_ctx.get("webhook_signature")
    if secret and signature:
        if not _verify_hmac_signature(secret, payload, signature):
            return {"handled": False, "event_type": event_type, "error": "Invalid signature"}

    # Event routing
    if event_type in ("orders/paid", "order.created"):
        # Calculate margin for new/paid order
        result = execute_action("calculate_order_margin", payload, tenant_ctx)
        return {"handled": True, "event_type": event_type, "action": "calculate_order_margin", "result": result}
    elif event_type in ("invoice.payment_failed", "PAYMENT_OVERDUE"):
        # Predict churn risk for failed payment
        result = execute_action("predict_churn_risk", payload, tenant_ctx)
        return {"handled": True, "event_type": event_type, "action": "predict_churn_risk", "result": result}
    elif event_type == "commission.optimize":
        result = execute_action("optimize_commission_structure", payload, tenant_ctx)
        return {"handled": True, "event_type": event_type, "action": "optimize_commission_structure", "result": result}
    else:
        return {"handled": False, "event_type": event_type, "message": "Event type not recognized"}