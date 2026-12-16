from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.core.config import Settings
from app.core.demo import require_synthetic_demo_org
from app.core.errors import AppError
from app.services.receivables import recognize_ar_invoice_revenue
from scripts.seed_demo_v3 import money, trade_spec


@pytest.mark.parametrize(
    "environment,allowed,org,passes",
    [
        ("development", "org-demo-acme-v3", "org-demo-acme-v3", True),
        ("production", "org-demo-acme-v3", "org-demo-acme-v3", False),
        ("development", "org-demo-acme-v3", "real-business", False),
        ("development", "", "org-demo-acme-v3", False),
    ],
)
def test_demo_tax_exception_is_server_scoped(monkeypatch, environment, allowed, org, passes):
    settings = Settings(app_env=environment, synthetic_demo_org_ids=allowed)
    monkeypatch.setattr("app.core.demo.get_settings", lambda: settings)
    if passes:
        require_synthetic_demo_org(org)
    else:
        with pytest.raises(AppError) as error:
            require_synthetic_demo_org(org)
        assert error.value.code == "SYNTHETIC_DEMO_NOT_AUTHORIZED"


@pytest.mark.parametrize("tax_status", ["uncalculated", "unsupported"])
def test_revenue_requires_calculated_tax_even_for_demo(monkeypatch, tax_status):
    settings = Settings(synthetic_demo_org_ids="org-demo-acme-v3")
    monkeypatch.setattr("app.core.demo.get_settings", lambda: settings)
    session = Mock()
    session.exec.return_value.first.return_value = SimpleNamespace(
        approval_status="approved", tax_status=tax_status
    )
    with pytest.raises(AppError) as error:
        recognize_ar_invoice_revenue(
            session,
            org_id="org-demo-acme-v3",
            ar_invoice_id="i",
            actor_user_id="checker",
            period_id="p",
            allow_synthetic_demo=True,
        )
    assert error.value.code == "TAX_REVIEW_REQUIRED"
    session.add.assert_not_called()


def test_trade_economics_and_exact_large_money():
    lots = [trade_spec(i) for i in range(1, 181)]
    costs = sum(lot["base"] for lot in lots)
    sales = sum(lot["qty"] * lot["unit_sale"] for lot in lots)
    assert (costs, sales) == (9_000_000_000, 11_250_000_000)
    assert (sales - costs) * 100 == sales * 20
    assert money(9007199254740993) == "90071992547409.93"
