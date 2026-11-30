"""Restricted symmetric empirical games and continuous replicator dynamics.

Results apply to the supplied payoff table, never all possible trading policies.
"""

from itertools import combinations

import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import linprog
from scipy.signal import find_peaks

from trading_game.data_plan import DataError


def matrix(value) -> np.ndarray:
    result = np.asarray(value, dtype=float)
    if (
        result.ndim != 2
        or result.shape[0] != result.shape[1]
        or not 2 <= len(result) <= 10
        or not np.isfinite(result).all()
    ):
        raise DataError("Payoff table must be a finite square matrix of 2 to 10 strategies.")
    return result


def distribution(value, size: int) -> np.ndarray:
    result = np.asarray(value, dtype=float)
    if result.shape != (size,) or not np.isfinite(result).all() or (result < 0).any():
        raise DataError("Population shares must be finite, nonnegative and match the game.")
    if abs(result.sum() - 1) > 1e-8:
        raise DataError("Population shares must sum to one.")
    return result / result.sum()


def deviation_gains(payoffs, shares) -> dict:
    a = matrix(payoffs)
    x = distribution(shares, len(a))
    values = a @ x
    average, best = float(x @ values), float(values.max())
    return {
        "strategy_payoffs_against_fixed_population": values.tolist(),
        "population_payoff": average,
        "best_response_indices": np.flatnonzero(
            np.isclose(values, best, atol=1e-9, rtol=0)
        ).tolist(),
        "gain_from_each_incumbent": (best - values).tolist(),
        "population_regret": max(0.0, best - average),
        "scope": "deviations within the evaluated strategy library only",
    }


def replicator_rhs(a, x):
    fitness = a @ x
    return x * (fitness - x @ fitness)


def local_stability(a, x, support, tolerance=1e-7) -> dict:
    fitness = a @ x
    average = x @ fitness
    jacobian = np.diag(fitness - average) + np.diag(x) @ (
        a - np.ones((len(x), 1)) @ (fitness + a.T @ x)[None, :]
    )
    if len(support) > 1:
        basis = np.zeros((len(x), len(support) - 1))
        for k, index in enumerate(support[:-1]):
            basis[index, k], basis[support[-1], k] = 1, -1
        eigenvalues = list(np.linalg.eigvals((jacobian @ basis)[support[:-1], :]))
    else:
        eigenvalues = []
    invasion = [float(fitness[i] - average) for i in range(len(x)) if i not in support]
    real_parts = [float(v.real) for v in eigenvalues] + invasion
    if any(value > tolerance for value in real_parts):
        classification = "unstable"
    elif real_parts and all(value < -tolerance for value in real_parts):
        classification = "locally_asymptotically_stable"
    else:
        classification = "nonhyperbolic_or_neutral_inconclusive"
    return {
        "classification": classification,
        "face_eigenvalues": [[float(v.real), float(v.imag)] for v in eigenvalues],
        "outside_invasion_rates": invasion,
    }


def symmetric_equilibria(payoffs, tolerance=1e-8) -> dict:
    original = matrix(payoffs)
    scale = max(float(np.abs(original).max()), 1e-12)
    a = original / scale
    candidates, degenerate = [], []
    for count in range(1, len(a) + 1):
        for indices in combinations(range(len(a)), count):
            support = list(indices)
            block = a[np.ix_(support, support)]
            equalities = np.block(
                [[block, -np.ones((count, 1))], [np.ones((1, count)), np.zeros((1, 1))]]
            )
            target = np.r_[np.zeros(count), 1.0]
            if np.linalg.matrix_rank(equalities, tol=tolerance) == count + 1:
                solution = np.linalg.solve(equalities, target)
            else:
                # Maximize the smallest supported share to find a representative of
                # a potentially continuous equilibrium set; do not claim completeness.
                eq = np.c_[equalities, np.zeros(count + 1)]
                inequalities, bounds = [], []
                for row in range(count):
                    constraint = np.zeros(count + 2)
                    constraint[row], constraint[-1] = -1, 1
                    inequalities.append(constraint)
                    bounds.append(0)
                for outside in set(range(len(a))) - set(support):
                    inequalities.append(np.r_[a[outside, support], -1, 0])
                    bounds.append(0)
                result = linprog(
                    np.r_[np.zeros(count + 1), -1],
                    A_eq=eq,
                    b_eq=target,
                    A_ub=inequalities,
                    b_ub=bounds,
                    bounds=[(0, 1)] * count + [(None, None), (0, 1)],
                    method="highs",
                )
                if not result.success or result.x[-1] <= tolerance:
                    continue
                degenerate.append(support)
                solution = result.x[:-1]
            if min(solution[:-1]) <= tolerance or max(solution[:-1]) > 1 + tolerance:
                continue
            x = np.zeros(len(a))
            x[support] = solution[:-1]
            x /= x.sum()
            gains = deviation_gains(a, x)
            if gains["population_regret"] > tolerance * 10:
                continue
            if any(
                np.max(np.abs(x - np.asarray(item["shares"]))) < tolerance for item in candidates
            ):
                continue
            candidates.append(
                {
                    "shares": x.tolist(),
                    "support": support,
                    "mixed": len(support) > 1,
                    "restricted_regret": deviation_gains(original, x)["population_regret"],
                    "local_replicator_stability": local_stability(a, x, support),
                }
            )
    return {
        "equilibria": candidates,
        "degenerate_supports": degenerate,
        "scope": "symmetric Nash equilibria of the supplied finite game",
        "continuum_warning": bool(degenerate),
    }


def replicator_trajectory(payoffs, initial, *, horizon=200.0, samples=2001) -> dict:
    original = matrix(payoffs)
    x = distribution(initial, len(original))
    if not np.isfinite(horizon) or horizon <= 0 or type(samples) is not int or samples < 3:
        raise DataError("Dynamics need a positive finite horizon and at least three samples.")
    scale = max(float(np.abs(original).max()), 1e-12)
    a = original / scale
    times = np.linspace(0, horizon, samples)
    result = solve_ivp(
        lambda _, shares: replicator_rhs(a, shares),
        (0, horizon),
        x,
        method="DOP853",
        t_eval=times,
        rtol=1e-9,
        atol=1e-11,
        max_step=0.5,
    )
    if not result.success or result.y.min() < -1e-7:
        raise DataError("Replicator integration failed or left the population simplex.")
    shares = np.maximum(result.y.T, 0)
    shares /= shares.sum(axis=1, keepdims=True)
    tail = shares[len(shares) // 2 :]
    movement = float(np.max(np.ptp(tail, axis=0)))
    residual = float(np.max(np.abs(replicator_rhs(a, shares[-1]))))
    label = "not_converged_within_horizon"
    if movement < 1e-4 and residual < 1e-6:
        label = "stationary_or_converged_trajectory"
    else:
        column = int(np.argmax(np.ptp(tail, axis=0)))
        peaks, _ = find_peaks(tail[:, column], prominence=0.001)
        if len(peaks) >= 4:
            periods = np.diff(peaks)
            first, second = (
                np.std(tail[: len(tail) // 2, column]),
                np.std(tail[len(tail) // 2 :, column]),
            )
            if (
                np.std(periods) / np.mean(periods) < 0.1
                and first > 0.01
                and 0.85 < second / first < 1.15
            ):
                label = "persistent_oscillation_candidate_not_cycle_proof"
    return {
        "times": times.tolist(),
        "shares": shares.tolist(),
        "payoff_time_scale": scale,
        "diagnostic": label,
        "tail_range": movement,
        "final_rhs_norm": residual,
        "final_deviations": deviation_gains(original, shares[-1]),
    }


def analyze_game(payoffs, *, seed=2026, starts=5, horizon=200.0) -> dict:
    a = matrix(payoffs)
    if type(starts) is not int or starts < 2:
        raise DataError("Use at least two initial populations.")
    rng = np.random.default_rng(seed)
    initial = [np.full(len(a), 1 / len(a))] + list(rng.dirichlet(np.ones(len(a)), starts - 1))
    return {
        **symmetric_equilibria(a),
        "payoff_matrix": a.tolist(),
        "uniform_population_deviations": deviation_gains(a, initial[0]),
        "trajectories": [replicator_trajectory(a, x, horizon=horizon) for x in initial],
        "interpretation": (
            "Frozen-table local stability and finite-time dynamics, "
            "not proof of market stability or profitability."
        ),
    }
