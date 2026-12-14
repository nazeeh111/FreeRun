# FreeRun

Give a model one budget. It can finish immediately, work in a single context,
branch from a checkpoint, or recover a checked result from a failed attempt.
Every attempt draws from the same balance. A journal lets you see where it went.

## Try a failure and recovery

Python 3.11 or later. The engine has no runtime dependencies.

```sh
python -m pip install .
freerun demo work/example
freerun inspect work/example/run.sqlite
freerun replay work/example/run.sqlite --branch batch
```

The demo verifies a grouping, loses the branch to a downstream failure, and
imports the grouping in a sibling trajectory. A new row invalidates both the
grouping and a derived total. Recalculation gives 18. The separate local
provider commits a delivery and loses the acknowledgement. After restart a
lookup confirms the single delivery. No network access or API key is required.

## Connect a model

```python
from freerun import Session

job = Session.create("work/task.sqlite", "Write a short greeting.", budget=8)
view = job.run(lambda observation: {"op": "finish", "answer": "Hello!"})
print(view["final"])
```

Replace the callback with a trusted model adapter that sends the observation
and returns an action. One decision costs one unit, plus the tool cost and one unit per reserved
artifact check. A first-turn answer is valid. Pass `mode="single"` to disable branching,
delegation and import. A model in the default mode may simply keep working in
the main branch. No planner or supervisor runs.

The CLI also supports a line-oriented protocol. It emits an observation before
the first action and after every decision. The two example actions are a fixture.

```sh
freerun start work/one.sqlite examples/batch.json --single
freerun drive work/one.sqlite < examples/one.jsonl
freerun inspect work/one.sqlite
```

Read the [action and trust contract](docs/engine.md) and [acceptance checks](docs/acceptance.md).
Run tests with `PYTHONPATH=src python -m unittest discover -s tests`.
