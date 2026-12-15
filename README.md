# FreeRun

FreeRun gives a model one budget for a task. It can stay in a single attempt,
fork a checkpoint, hand work to another model, or import a verified result
from a failed branch. Each choice leaves a receipt in a local SQLite journal.

[Paper](paper/paper.pdf) · [LaTeX source](paper/source.tar.gz) · [Run the recovery](#run-the-recovery) · [Study results](#does-reuse-beat-another-attempt) · [Python API](docs/engine.md) · [Run data](results/README.md)

In a recorded [Freehand run](results/freehand/tolerant.json), the model sorted
seven IDs and then dropped every ID that occurred twice. The sort was useful.
FreeRun can reconstruct the two operations separately, check the sort, and
replace just the faulty step. Changing the input invalidates the saved sort
and every result that depends on it.

![A failed numeric pipeline loses IDs 3 and 20. A verified sort is reused to restore them. When 8 is added, FreeRun rejects the stale sort and recomputes the answer.](docs/pipeline.svg)

## Run the recovery

The CLI and Python API require Python 3.11 or later and have no runtime
dependencies. In a fresh virtual environment, install the wheel from
[Releases](https://github.com/nazeeh111/FreeRun/releases) by running the
following command in the download directory.

```sh
python -m pip install --no-index --no-deps freerun_engine-0.1.0-py3-none-any.whl
```

The examples and study files live in the source checkout. To build and
install from that checkout offline with uv 0.11, use the commands below.
With access to the `uv_build` package, `python -m pip install .` is another
option.

```sh
uv build --offline --wheel
python -m pip install --no-index --no-deps dist/freerun_engine-0.1.0-py3-none-any.whl
```

From the repository root, run the recovery without a model service or API key.

```sh
freerun replay examples/failed.frlog --branch b1
freerun recover work/pipeline results/freehand/tolerant.json
freerun replay work/pipeline/run.sqlite --branch pipeline
freerun inspect work/pipeline/run.sqlite --html work/pipeline.html
```

The first replay opens an original [development journal](examples/failed.frlog).
Branch `b1` verified three functions before a fourth failed. The
[static receipt](examples/failed.svg) follows those same three artifact IDs
through both subsequent branches. Regenerate it with
`freerun inspect examples/failed.frlog --svg work/receipt.svg` after creating `work`.

The recovery command reads the recorded pipeline input and output as data.
It reconstructs the pipeline using two Python tools. It never executes
the model's shell text. Expect the repaired list `[-1, 0, 3, 11, 20]`, two
`dependency changed` rejections and a new list that includes 8.

Open `work/pipeline.html` locally to follow receipt links, filter failed steps
and step through the budget. An HTML export contains the entire journal. Keep
it as private as the task. A [synthetic example](examples/inspection.html)
is safe to download. For a terminal timeline, omit `--html`.

### Recover an uncertain action

```sh
freerun demo work/batch
freerun inspect work/batch/run.sqlite
```

A separate local provider commits the delivery, then loses its acknowledgement.
After restart, another dispatch is suppressed and a lookup confirms one delivery.
The updated batch total is 18. Use a fresh output directory for each demonstration.

## Connect a model

A model can return its answer on the first turn. No plan or supervisor is
required. The default mode permits branching. Pass `mode="single"` to disable
it. Supply your own trusted, bounded model adapter.

```python
from freerun import Session

task = Session.create("greeting.sqlite", "Write a short greeting.", budget=8)
result = task.run(lambda view: {"op": "finish", "answer": "Hello!"})
print(result["final"]["answer"])
```

For a language model, use `task.run(JSONPolicy(complete))` with
`from freerun.models import JSONPolicy`. The host's `complete(messages)`
function receives a system message and an observation and returns one JSON
string. Credentials stay in the adapter. The runtime reinserts the owner's
instructions and current permissions on every turn. Register trusted tools
and role callbacks as described in the [API and action contract](docs/engine.md).

A separate process can consume JSON views and send one action per line. This
example uses two recorded actions.

```sh
mkdir -p work
freerun start work/one.sqlite examples/batch.json --single
freerun drive work/one.sqlite < examples/one.jsonl
freerun inspect work/one.sqlite
```

For [delegation over the CLI](docs/engine.md#delegation-over-the-cli),
the owner grants named roles. The model decides when to use one.

FreeRun meters logical work. The adapter must enforce wall time, token and
currency limits within its tariff. Only finite JSON state and checked artifact
references can be copied. Keep arbitrary code outside the host process and
give models no filesystem access to the journal. See [trust assumptions](docs/engine.md#trusted-adapters).

## Does reuse beat another attempt?

We ran 19,440 jobs on 120 held-out tasks in string processing, scientific
computing and automation. Within each matched block the nine policies saw the
same task, weights, public examples, tools and cap. Two implementations agreed
on every final grade. Only the selected submission counted.

| Strategy | Independently verified | Mean units |
|---|---:|---:|
| Adaptive search | 49.7% | 40.5 |
| One uninterrupted attempt | 48.4% | 42.3 |
| Transfer from failed branches | 37.5% | 50.7 |
| Copy an accepted prefix | 37.0% | 52.3 |
| Two Freehand attempts | 35.2% | 41.3 |
| Sequential retries | 35.1% | 47.2 |
| Rebuild the same accepted work | 33.2% | 53.4 |

**Transfer beat rebuilding by 4.35 percentage points** (95% paired interval
3.33 to 5.46). It lost to a continuous attempt in 235 matched blocks and
beat it in none. In each of their 811 joint successes the continuous attempt
spent fewer units.

**Matching the cap and matching mean spending give different answers.**
Compared with repeated Freehand, transfer gained 2.31 points at the same
caps. In a post-hoc projection at equal average spending across all scorers it
trailed by 3.20 points. The ranking differed by scorer. The [offline comparison](results/compare.html) lets you vary spending
within the measured range. Download and open it locally.

This is a controlled synthesis benchmark with two trained classifiers and
a restricted Qwen3-0.6B readout. Both classifiers together accounted for 93
of the 94 gains over rebuilding. The [full results](docs/study.md) cover all
nine policies and the limits of this comparison. The direct language-model
file task above is separate. A second, [model-controlled trial in FreeRun](docs/reproduction.md#direct-model-decisions-in-freerun)
exhausted its budget with no accepted action.

### Inspect a real pair

```sh
python -m analysis.evidence
freerun replay examples/held.frlog --branch b1
python -m analysis.trace salvage branch
python -m analysis.trace native salvage
```

These commands show the first transfer win over rebuilding and the first
single-attempt win over transfer in archive order. In the [held-out journal](examples/held.frlog) the first branch
verified one function and failed three. Ten imports let the sixth branch
finish for 93 of 96 units. Rebuilding would have required 113.

### Run your own comparison

```sh
python -m bench.play work/choice --task dev-coding-006 --tier large
python -m bench.play work/transfer --task dev-coding-006 --tier large --arm salvage
freerun inspect work/transfer/journal.sqlite
```

The first command uses the development selector. The second fixes the
transfer policy so you can inspect its decisions. For larger experiments
see the [frozen protocol](docs/protocol.md), [run manifests and data](results/README.md)
and [reproduction instructions](docs/reproduction.md).

## Check a change

```sh
python -m unittest discover -s tests
node --test tests/inspector.test.mjs tests/test_comparison.mjs
```

The second command checks both interactive reports with DOM test doubles.
Contributions should include a small reproduction and a regression test.
Report issues with sanitized inputs and the package version. Never attach
private journals, keys or held-out graders.

[MIT license](LICENSE) · [Acceptance criteria](docs/acceptance.md) · [Source and releases](https://github.com/nazeeh111/FreeRun/releases)
