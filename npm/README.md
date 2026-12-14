# devsweep (npm launcher)

This package installs a `devsweep` command that runs the Python
[DevSweep](https://github.com/Abhishek764/devsweep) implementation. It contains
no cleanup logic of its own.

```bash
npm install -g devsweep      # or: pnpm add -g devsweep / yarn global add devsweep
devsweep scan ~/code

npx devsweep scan ~/code     # run once without installing
```

## How it finds DevSweep

In order:

1. `DEVSWEEP_PYTHON` — a Python interpreter with `devsweep` installed.
2. A Python on `PATH` (`py -3`, `python`, `python3`) whose installed
   `devsweep` has exactly this package's version.
3. `uvx --from devsweep==<version> devsweep`, if `uv` is installed.
4. `pipx run --spec devsweep==<version> devsweep`, if `pipx` is installed.
5. Any installed `devsweep` module, with a version warning.

If none is available it prints installation help and exits with status 127.
Arguments, standard input/output and the exit code are passed through
unchanged; no shell is involved.

Requirements: Node.js 18+, and Python 3.9+ (directly, or through `uv`/`pipx`).
