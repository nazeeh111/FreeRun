# FreeRun

FreeRun gives a model one budget for a task. It can stay in a single attempt,
fork a checkpoint, hand work to another model, or import a verified result
from a failed branch. Each choice leaves a receipt in a local SQLite journal.

In a recorded [Freehand run](results/freehand/tolerant.json), the model sorted
seven IDs and then dropped every ID that occurred twice. The sort was useful.
FreeRun can reconstruct the two operations separately, check the sort, and
replace just the faulty step. Changing the input invalidates the saved sort
and every result that depends on it.

![A failed numeric pipeline loses IDs 3 and 20. A verified sort is reused to restore them. When 8 is added, FreeRun rejects the stale sort and recomputes the answer.](docs/pipeline.svg)

## Run the recovery

From a checkout with Python 3.11 or later, install into a fresh virtual
environment. The engine has no runtime dependencies. No model service, API
key or network connection is needed to run the examples.

```sh
python -m pip install .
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
freerun start work/one.sqlite examples/batch.json --single
freerun drive work/one.sqlite < examples/one.jsonl
freerun inspect work/one.sqlite
```

FreeRun meters logical work. The adapter must enforce wall time, token and
currency limits within its tariff. Only finite JSON state and checked artifact
references can be copied. Keep arbitrary code outside the host process and
give models no filesystem access to the journal. See [trust assumptions](docs/engine.md#trusted-adapters).

## Does salvage beat retries?

Try a trained selection policy on one development task from the checkout.

```sh
python -m bench.play work/choice --task dev-coding-006 --tier large
python -m bench.play work/transfer --task dev-coding-006 --tier large --arm salvage
freerun inspect work/transfer/journal.sqlite
```

In this illustration, three functions pass while the fourth needs another
proposal. Rebuilding the first three on every branch cannot fit a third sweep.
Importing them leaves enough budget. One uninterrupted attempt also succeeds
and costs less.

| Development strategy | All four functions correct | Units charged out of 48 |
|---|---:|---:|
| Rebuild on each branch | No | 38 |
| Import verified work | Yes | 47 |
| One uninterrupted attempt | Yes | 29 |
| Adaptive search | Yes | 25 |

This example was chosen to display the mechanism. The [prospective study](docs/protocol.md)
fixes nine strategies, two budgets and three scorers on separate tasks.
[Reproduction instructions](docs/reproduction.md) distinguish the direct
Freehand run from the controlled program-synthesis comparison.

## Check a change

```sh
python -m unittest discover -s tests
node --test tests/inspector.test.mjs
```

The second command exercises inspector interactions with a DOM test double.
Contributions should include a small reproduction and a regression test.
Report issues with sanitized inputs and the package version. Never attach
private journals, keys or held-out graders.

[MIT license](LICENSE) · [Acceptance criteria](docs/acceptance.md) · [Source and releases](https://github.com/nazeeh111/FreeRun/releases)
