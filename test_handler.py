import pytest
import decimal
import copy
from handler import execute_action, handle_webhook

def test_calculate_order_margin_default_sample():
    payload = {
        "order_id": "123456",
        "shipping_cost": 5.99,
        "product_price": 49.99,
        "creator_commission_rate": 0.15,
        "customer_lifetime_value": 200,
        "churn_probability": 0.25
    }
    tenant_ctx = {}
    result = execute_action("calculate_order_margin", payload, tenant_ctx)
    # Check required keys
    for key in [
        "order_id", "product_price", "shipping_cost", "marketplace_fee",
        "payment_processing_fee", "creator_commission", "shipping_subsidy",
        "net_margin", "margin_percent", "status", "breakdown"
    ]:
        assert key in result
    assert result["order_id"] == "123456"
    # Numeric invariants
    assert result["product_price"] == 49.99
    assert result["shipping_cost"] == 5.99
    assert result["marketplace_fee"] == pytest.approx(round(49.99 * 0.05, 2))
    assert result["payment_processing_fee"] == pytest.approx(round(49.99 * 0.02, 2))
    assert result["creator_commission"] == pytest.approx(round(49.99 * 0.15, 2))
    assert result["shipping_subsidy"] == 3.0
    # Net margin calculation
    expected_net_margin = (
        decimal.Decimal("49.99")
        - decimal.Decimal("2.50")  # marketplace_fee
        - decimal.Decimal("1.00")  # payment_processing_fee
        - decimal.Decimal("7.50")  # creator_commission
        - decimal.Decimal("5.99")  # shipping_cost
        + decimal.Decimal("3.00")  # shipping_subsidy
    ).quantize(decimal.Decimal("0.01"))
    assert result["net_margin"] == float(expected_net_margin)
    # Margin percent
    expected_margin_percent = ((expected_net_margin / decimal.Decimal("49.99")) * 100).quantize(decimal.Decimal("0.01"))
    assert result["margin_percent"] == float(expected_margin_percent)
    assert result["status"] == "success"
    # Breakdown structure
    assert isinstance(result["breakdown"], list)
    assert any(item["item"] == "Net Margin" and item["amount"] == float(expected_net_margin) for item in result["breakdown"])

def test_predict_churn_and_optimize_commission_edge_cases():
    # Edge case: high CLV, high churn (urgent)
    churn_payload = {
        "customer_lifetime_value": 1000,
        "churn_probability": 0.45
    }
    tenant_ctx = {}
    churn_result = execute_action("predict_churn_risk", churn_payload, tenant_ctx)
    assert churn_result["customer_lifetime_value"] == 1000.0
    assert churn_result["churn_probability"] == 0.45
    assert churn_result["risk_band"] == "high"
    assert churn_result["urgent"] is True
    assert churn_result["status"] == "alert"
    expected_loss = (decimal.Decimal("1000") * decimal.Decimal("0.45")).quantize(decimal.Decimal("0.01"))
    assert churn_result["expected_revenue_loss"] == float(expected_loss)

    # Edge case: optimize commission with very low product price (margin may be negative)
    optimize_payload = {
        "product_price": 8.00,
        "shipping_cost": 4.00
    }
    optimize_result = execute_action("optimize_commission_structure", optimize_payload, tenant_ctx)
    assert "optimal_commission_rate" in optimize_result
    assert "expected_net_margin" in optimize_result
    # Margin simulation must be a list of dicts
    assert isinstance(optimize_result["margin_simulation"], list)
    # All margin_percent in simulation must be <= 100 and >= -100
    for sim in optimize_result["margin_simulation"]:
        assert -100.0 <= sim["margin_percent"] <= 100.0
    # If all margins are low, optimal_commission_rate should fallback to 0.10
    if all(sim["margin_percent"] <= 10 for sim in optimize_result["margin_simulation"]):
        assert optimize_result["optimal_commission_rate"] == 0.10

def test_handle_webhook_paid_event_success():
    # Simulate a webhook event for a paid order
    payload = {
        "order_id": "A98765",
        "shipping_cost": 7.50,
        "product_price": 120.00,
        "creator_commission_rate": 0.20
    }
    tenant_ctx = {}
    event_type = "orders/paid"
    result = handle_webhook(event_type, payload, tenant_ctx)
    assert result["handled"] is True
    assert result["event_type"] == event_type
    assert result["action"] == "calculate_order_margin"
    assert isinstance(result["result"], dict)
    # Check margin is positive and status is success
    assert result["result"]["net_margin"] > 0
    assert result["result"]["status"] == "success"

def test_boundary_and_invalid_values():
    tenant_ctx = {}
    # Zero product price (should not crash, margin_percent = 0)
    payload_zero = {
        "order_id": "Z0",
        "shipping_cost": 0,
        "product_price": 0,
        "creator_commission_rate": 0.10
    }
    result_zero = execute_action("calculate_order_margin", payload_zero, tenant_ctx)
    assert result_zero["net_margin"] == pytest.approx(3.0)  # Only shipping subsidy remains
    assert result_zero["margin_percent"] == 0.0
    # Negative shipping cost (should be accepted mathematically)
    payload_neg = {
        "order_id": "NEG1",
        "shipping_cost": -5,
        "product_price": 100,
        "creator_commission_rate": 0.10
    }
    result_neg = execute_action("calculate_order_margin", payload_neg, tenant_ctx)
    # Net margin should be higher due to negative shipping cost
    assert result_neg["net_margin"] > 0
    # Invalid churn_probability (>1)
    invalid_churn = {
        "customer_lifetime_value": 100,
        "churn_probability": 1.5
    }
    with pytest.raises(ValueError):
        execute_action("predict_churn_risk", invalid_churn, tenant_ctx)
    # Missing required field
    incomplete_payload = {
        "shipping_cost": 5.0,
        "product_price": 20.0
    }
    with pytest.raises(ValueError):
        execute_action("calculate_order_margin", incomplete_payload, tenant_ctx)
    # Non-dict payload
    with pytest.raises(ValueError):
        execute_action("calculate_order_margin", "not_a_dict", tenant_ctx)
    # Unknown action
    unknown = execute_action("unknown_action", {}, tenant_ctx)
    assert unknown["status"] == "unknown_action"
    assert "supported_actions" in unknown

def test_handle_webhook_invalid_signature():
    # Simulate webhook with HMAC signature, but wrong secret
    payload = {
        "order_id": "SIG1",
        "shipping_cost": 10.0,
        "product_price": 50.0,
        "creator_commission_rate": 0.12
    }
    # Correct signature for secret "goodsecret"
    import hmac, hashlib, json
    secret = "goodsecret"
    body = json.dumps(payload, separators=(',', ':'), sort_keys=True).encode('utf-8')
    signature = hmac.new(secret.encode('utf-8'), body, hashlib.sha256).hexdigest()
    # Use wrong secret in tenant_ctx
    tenant_ctx = {
        "webhook_secret": "badsecret",
        "webhook_signature": signature
    }
    event_type = "orders/paid"
    result = handle_webhook(event_type, payload, tenant_ctx)
    assert result["handled"] is False
    assert result["event_type"] == event_type
    assert result["error"] == "Invalid signature"

def test_handle_webhook_unrecognized_event():
    payload = {
        "foo": "bar"
    }
    tenant_ctx = {}
    event_type = "unknown.event"
    result = handle_webhook(event_type, payload, tenant_ctx)
    assert result["handled"] is False
    assert result["event_type"] == event_type
    assert "message" in result