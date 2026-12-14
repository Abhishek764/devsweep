# Releasing `devsweep`

DevSweep ships two artifacts from one source tree:

- a **Python package** (`devsweep`) on PyPI — the actual implementation;
- a **thin npm launcher** (`npm/`) that runs the Python package.

The version lives in one place only: `src/devsweep/__init__.py`
(`__version__`). `pyproject.toml` reads it dynamically and `npm/package.json`
must be set to the same value. The next release must be **greater than PyPI
0.2.0** (see `docs/engineering/decisions/0005-pypi-name-ownership.md`).

Publishing is always a deliberate, reviewed step. Nothing below runs
automatically on a push.

## 0. Pre-flight (local)

```bash
python -m pip install -e ".[dev]"
ruff check .
pytest -q
python -m build
python -m twine check --strict dist/*
python scripts/smoke_install.py dist        # installs the wheel in a clean venv
( cd npm && node --test )                    # launcher tests
```

All must pass. Confirm `src/devsweep/__init__.py` and `npm/package.json` carry
the same new version, and that `CHANGELOG.md` has an entry for it.

## 1. Tag the release

```bash
git tag vX.Y.Z           # must equal __version__
git push origin vX.Y.Z
```

The `Release` workflow then runs the full test matrix (Ubuntu, Windows,
macOS), `twine check --strict`, and the installed-wheel smoke test, and
attaches the built `dist/` artifacts to a GitHub release. It refuses to
continue if the tag does not match the package version. **It does not publish
to any registry.**

## 2. Publish to PyPI (maintainer-approved)

PyPI uploads use GitHub's trusted publishing, gated behind a `pypi`
environment with a required reviewer:

1. One time: on PyPI, add a trusted publisher for the project `devsweep-tool`
   (owner `Abhishek764`, repository `devsweep`, workflow `release.yml`,
   environment `pypi`), and create a GitHub environment named `pypi` with
   yourself as a required reviewer.
2. Run the `Release` workflow via **Actions → Release → Run workflow** and set
   the `publish` input to the exact version (e.g. `0.3.0`).
3. Approve the `publish-pypi` job when prompted.

The job re-checks that the requested version matches the package version
before uploading. After it finishes, verify a clean install:

```bash
pipx install devsweep-tool==X.Y.Z
uv tool install devsweep-tool==X.Y.Z
uvx --from devsweep-tool==X.Y.Z devsweep --version
```

Once the first `devsweep-tool` release is on PyPI, flip `DEFAULT_SOURCE` to
`"pypi"` in `src/devsweep/updater.py` so `devsweep update` tracks releases
instead of `main` (ADR 0008).

## 3. Publish the npm launcher

The launcher pins itself to the matching PyPI version, so publish it **after**
the PyPI release is live.

```bash
cd npm
npm whoami                 # must be logged in to npm
npm publish --access public
```

`package.json` `files` limits the tarball to `bin/`, `lib/`, and `README.md`;
`npm pack --dry-run` shows exactly what will be uploaded. pnpm and yarn install
the same published package — no separate publish step:

```bash
npm install -g devsweep-tool@X.Y.Z
pnpm add -g devsweep-tool@X.Y.Z
yarn global add devsweep-tool@X.Y.Z
```

## 4. Post-release checklist

- [ ] GitHub release has the `dist/` artifacts.
- [ ] `pip`/`uv` install the new version from PyPI.
- [ ] `npm`/`pnpm` install the new launcher and it runs.
- [ ] `CHANGELOG.md` moved the entry from *Unreleased* to the new version.
- [ ] If this is the first `devsweep-tool` release, `DEFAULT_SOURCE` is now `"pypi"`.
