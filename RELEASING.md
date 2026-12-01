# Releasing a new version

Releases are published to [PyPI](https://pypi.org/project/api-mock-ai/) automatically by
GitHub Actions when a GitHub release is published. No passwords or tokens are needed: PyPI
trusts the `publish.yml` workflow of `kashy96/api-mock-ai` (trusted publishing).

## 1. Choose the version number

The project uses [semantic versioning](https://semver.org): `MAJOR.MINOR.PATCH`.

| Change | Example | New version |
|---|---|---|
| Bug fixes only | wrong IBAN format fixed | `0.1.0` -> `0.1.1` |
| New features, nothing breaks | new country pack, new CLI option | `0.1.0` -> `0.2.0` |
| Breaking change | an option removed or renamed | `0.x` -> next minor while below 1.0, else `1.0.0` -> `2.0.0` |

PyPI never accepts the same version twice, even after deleting it, so every release needs a
new number.

## 2. Make sure `main` is green

```powershell
cd "D:\office projects\api-mock-ai"
git checkout main
git pull
.venv\Scripts\activate
ruff check .
ruff format --check .
pytest
api-mock-ai validate examples/banking.yaml
```

Everything must pass. The **CI** badge on GitHub should also be green.

## 3. Update the version and the changelog

1. In `src/api_mock_ai/__init__.py`, change the version:

   ```python
   __version__ = "0.2.0"
   ```

2. In `CHANGELOG.md`, rename `## [Unreleased]` to the new version and date, and add a
   fresh empty `Unreleased` section above it:

   ```markdown
   ## [Unreleased]

   ## [0.2.0] - 2027-01-15

   ### Added
   - ...

   ### Fixed
   - ...
   ```

3. Optional: build locally to catch packaging problems early.

   ```powershell
   python -m build
   python -m twine check dist/*
   ```

## 4. Commit and push

```powershell
git add src/api_mock_ai/__init__.py CHANGELOG.md
git commit -m "Release 0.2.0"
git push
```

Wait for the **CI** workflow to pass on GitHub before releasing.

## 5. Publish the GitHub release

1. Open https://github.com/kashy96/api-mock-ai/releases/new
2. **Choose a tag:** type `v0.2.0` (with the `v`) and pick *Create new tag on publish*.
   The tag must match `__version__`.
3. **Title:** `v0.2.0`
4. **Description:** paste the changelog section for this version, or click
   *Generate release notes*.
5. Click **Publish release**.

The **Publish** workflow builds the package and uploads it to PyPI in about a minute.
Follow it in the **Actions** tab.

## 6. Check the release

```powershell
python -m venv C:\temp\check-release
C:\temp\check-release\Scripts\pip install --no-cache-dir api-mock-ai==0.2.0
C:\temp\check-release\Scripts\api-mock-ai --version
```

- https://pypi.org/project/api-mock-ai/ shows the new version.
- The PyPI badge in the README updates within a few minutes.

## Troubleshooting

| Problem | Fix |
|---|---|
| Publish fails with `invalid-publisher` | On https://pypi.org/manage/project/api-mock-ai/settings/publishing/ the publisher must be: owner `kashy96`, repo `api-mock-ai`, workflow `publish.yml`, environment `pypi`. |
| `File already exists` | That version is already on PyPI. Bump the version, commit, and make a new release. |
| Wrong version on PyPI | `__version__` wasn't updated before tagging. Bump to the next patch version and release again. |
| CI fails after pushing | Fix it on `main` first. Never release a red build. |
| A release is broken | On PyPI, **yank** that version (Manage > Releases > Options > Yank) so `pip` skips it, then release a fixed patch version. |

## Release checklist

- [ ] Tests, lint and format pass locally
- [ ] `__version__` updated
- [ ] `CHANGELOG.md` updated, with a new empty `Unreleased` section
- [ ] Committed and pushed; CI is green
- [ ] GitHub release published with tag `vX.Y.Z`
- [ ] Publish workflow succeeded
- [ ] `pip install api-mock-ai==X.Y.Z` works
