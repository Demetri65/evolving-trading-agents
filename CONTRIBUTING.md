# Working together

Use this repository for the submitted real-market crypto project. Keep the existing teammate responsibilities; agree who is changing a shared file before starting overlapping work.

## Start a change

After committing or otherwise saving any work on your current branch:

```sh
git switch main
git pull --ff-only
uv sync --locked
git switch -c yourname/short-description
```

Replace `yourname/short-description` with a short name for your change, such as `anshul/data-loader`. Keep each change focused on one checklist item.

## Check and share it

```sh
uv run --locked trading-game check-setup
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
git diff --check
git status
```

Use `uv run --locked ruff format .` if formatting needs updating. Inspect the changed files, stage the intended files, commit, and push your branch. For example:

```sh
git add trading_game tests
git commit -m "Describe the completed change"
git push -u origin HEAD
```

Add any other intended files explicitly. Open a pull request on GitHub, describe the change and checks, and have the other teammate review it. Merge after review and passing checks, then both pull `main`. These are the team's working instructions, not an automatically enforced branch-protection rule.

Anshul needs to accept the collaborator invitation before pushing. Cloning and running this public repository do not require accepting it. Use your own GitHub sign-in when pushing, not shared credentials.

## Shared environment

- Python: `3.12.16`, recorded in `.python-version`.
- uv: `0.13.10`, required by `pyproject.toml` and used by GitHub Actions.
- `uv.lock` records exact resolved package versions for all supported platforms. Commit it.
- `uv sync --locked` installs the recorded environment and rejects a stale lockfile. Run it after pulling dependency changes.
- The runtime uses Python's standard library plus locked NumPy/SciPy versions for empirical-game and population calculations. pytest and Ruff are development tools. Add data or modeling packages with the feature that actually uses them.
- Keep generated data, results, environments, and credentials out of Git. `.gitignore` already excludes them. Small fixtures for future tests can live under `tests/fixtures/`.

For an intentional dependency change, use `uv add PACKAGE` or `uv add --dev PACKAGE`, then rerun the checks and commit both `pyproject.toml` and `uv.lock`. Explain the need in the pull request. Don't edit the lockfile manually or regenerate it just to get past an installation error.

Any Python or uv version change should update the documented versions and CI together and pass on all three operating systems. Installing the project reproducibly does not establish reproducibility of future research results; dataset versions, seeds, and experiment settings will need their own records.
