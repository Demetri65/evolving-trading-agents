import numpy as np
import pytest

from trading_game.data_plan import DataError
from trading_game.game_analysis import (
    analyze_game,
    deviation_gains,
    replicator_trajectory,
    symmetric_equilibria,
)
from trading_game.research import block_bootstrap


def test_hawk_dove_has_stable_mixed_equilibrium_and_converges():
    a = [[-1, 2], [0, 1]]
    result = symmetric_equilibria(a)
    assert len(result["equilibria"]) == 1
    mixed = result["equilibria"][0]
    assert mixed["shares"] == pytest.approx([0.5, 0.5])
    assert mixed["local_replicator_stability"]["classification"] == "locally_asymptotically_stable"
    trajectory = replicator_trajectory(a, [0.9, 0.1])
    assert trajectory["shares"][-1] == pytest.approx([0.5, 0.5], abs=1e-6)
    assert trajectory["diagnostic"] == "stationary_or_converged_trajectory"


def test_coordination_has_two_stable_pure_and_one_unstable_mixed():
    result = symmetric_equilibria([[2, 0], [0, 1]])
    assert len(result["equilibria"]) == 3
    assert [e["local_replicator_stability"]["classification"] for e in result["equilibria"]] == [
        "locally_asymptotically_stable",
        "locally_asymptotically_stable",
        "unstable",
    ]
    assert result["equilibria"][-1]["shares"] == pytest.approx([1 / 3, 2 / 3])


def test_rock_paper_scissors_is_neutral_with_nonconvergent_orbits():
    a = [[0, -1, 1], [1, 0, -1], [-1, 1, 0]]
    result = symmetric_equilibria(a)
    assert len(result["equilibria"]) == 1
    assert result["equilibria"][0]["shares"] == pytest.approx([1 / 3] * 3)
    assert result["equilibria"][0]["local_replicator_stability"]["classification"] == (
        "nonhyperbolic_or_neutral_inconclusive"
    )
    path = replicator_trajectory(a, [0.6, 0.3, 0.1])
    assert path["diagnostic"] == "persistent_oscillation_candidate_not_cycle_proof"
    shares = np.asarray(path["shares"])
    assert np.all(shares >= 0)
    assert np.allclose(shares.sum(axis=1), 1)
    # The product of shares is conserved in zero-sum rock-paper-scissors.
    assert np.allclose(shares.prod(axis=1), 0.018, atol=1e-8)


def test_degenerate_zero_game_reports_continuum_and_zero_regret():
    result = symmetric_equilibria(np.zeros((3, 3)))
    assert result["continuum_warning"]
    assert any(np.allclose(e["shares"], [1 / 3] * 3) for e in result["equilibria"])
    assert deviation_gains(np.zeros((3, 3)), [0.2, 0.3, 0.5])["population_regret"] == 0


def test_negative_payoffs_and_fixed_opponent_deviation():
    a = [[-1, -1], [-2, -2]]
    result = symmetric_equilibria(a)
    assert len(result["equilibria"]) == 1
    assert result["equilibria"][0]["shares"] == [1.0, 0.0]
    deviations = deviation_gains(a, [0, 1])
    assert deviations["population_regret"] == 1
    assert deviations["gain_from_each_incumbent"] == [0, 1]
    assert analyze_game(a, starts=2, horizon=1)["trajectories"]


@pytest.mark.parametrize("value", [[[1, 2, 3], [1, 2, 3]], [[1]], [[0, float("nan")], [0, 1]]])
def test_invalid_matrices_rejected(value):
    with pytest.raises(DataError):
        symmetric_equilibria(value)


def test_bootstrap_resamples_entire_games_together_and_is_repeatable():
    windows = np.arange(8).reshape(2, 2, 2)
    samples, report = block_bootstrap(windows, draws=20, block_length=1)
    again, _ = block_bootstrap(windows, draws=20, block_length=1)
    assert np.array_equal(samples, again)
    assert np.all(samples[:, 1, 1] - samples[:, 0, 0] == 3)
    assert report["block_length_windows"] == 1
    with pytest.raises(DataError):
        block_bootstrap(windows, block_length=0)
    with pytest.raises(DataError):
        block_bootstrap(windows, draws=0)
