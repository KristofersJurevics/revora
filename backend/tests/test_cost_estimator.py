"""Rates and budget filtering at the cost estimator service boundary."""

from uuid import uuid4

import pytest

from app.services.cost_estimator import cost_estimator


@pytest.mark.parametrize(
    ("provider", "rates"),
    [
        (" OPENAI ", {"input": 0.0025, "output": 0.01}),
        ("gemini", {"input": 0.000125, "output": 0.0005}),
        ("ollama", {"input": 0.0, "output": 0.0}),
        ("unknown-provider", {"input": 0.001, "output": 0.003}),
    ],
)
def test_provider_rates(provider, rates):
    assert cost_estimator.get_rates(provider) == rates


def test_estimate_rounds_combined_input_and_output_to_six_places():
    assert cost_estimator.estimate("openai", 123, 456) == 0.004868


async def test_budget_update_and_delete_select_the_requested_owner(test_db, mock_user):
    budget = await cost_estimator.create_budget(
        test_db, mock_user.id, {"budget_type": "monthly", "limit_usd": 10}
    )
    other_owner = uuid4()

    assert (
        await cost_estimator.update_budget(
            test_db, budget.id, other_owner, {"limit_usd": 20}
        )
        is None
    )
    assert not await cost_estimator.delete_budget(test_db, budget.id, other_owner)
    await test_db.refresh(budget)
    assert budget.limit_usd == 10

    updated = await cost_estimator.update_budget(
        test_db, budget.id, mock_user.id, {"limit_usd": 15}
    )
    assert updated is not None
    assert updated.limit_usd == 15
    assert await cost_estimator.delete_budget(test_db, budget.id, mock_user.id)
    assert await cost_estimator.get_budgets(test_db, mock_user.id) == []


async def test_record_spend_matches_provider_and_unrestricted_budgets(
    test_db, mock_user
):
    async def budget_for(provider):
        return await cost_estimator.create_budget(
            test_db,
            mock_user.id,
            {"budget_type": "daily", "limit_usd": 10, "provider": provider},
        )

    unrestricted = await budget_for(None)
    openai = await budget_for("openai")
    gemini = await budget_for("gemini")
    await cost_estimator.record_spend(test_db, mock_user.id, 2.5, provider="openai")

    for budget, expected in ((unrestricted, 2.5), (openai, 2.5), (gemini, 0.0)):
        await test_db.refresh(budget)
        assert budget.spent_usd == expected
