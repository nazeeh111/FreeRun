# FreeRun 0.1.0

This directory contains the installable Python distributions. For the
benchmarks, examples and study, use the full tagged GitHub source archive.
From its root, verify the six release files and install with Python 3.11
or later in a fresh virtual environment.

```sh
shasum -a 256 -c release/SHA256SUMS
python -m pip install --no-index --no-deps release/freerun_engine-0.1.0-py3-none-any.whl
freerun replay examples/held.frlog --branch b1
freerun recover work/pipeline results/freehand/tolerant.json
```

The recovery should restore 3 and 20, reject both old outputs when the source
changes, and include 8 in the rebuilt result. The [study](../docs/study.md)
explains the budget comparison. The [paper](../paper/paper.pdf) and
[LaTeX archive](../paper/source.tar.gz) are included. Open the
[comparison](../results/compare.html) and [inspector example](../examples/inspection.html)
locally.

## Verify the build

The release used uv 0.11.20. Rebuild the packages from the same checkout
without a registry connection.

```sh
uv build --offline --wheel
uv build --offline --sdist
cmp release/freerun_engine-0.1.0-py3-none-any.whl dist/freerun_engine-0.1.0-py3-none-any.whl
cmp release/freerun_engine-0.1.0.tar.gz dist/freerun_engine-0.1.0.tar.gz
```
