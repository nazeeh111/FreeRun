# Action and trust contract

The model receives a fresh JSON view and returns one JSON object. Use the
operation names below as the value of `op`. Only the owner creates the session,
registers adapters, changes inputs or chooses the budget. Model-facing data
must be public to that model. The owner retains sole access to the journal and
the process running the adapters.

| Operation | Other fields | Result |
|---|---|---|
| `context` | `value` | Replace local notes with any finite JSON tree. |
| `call` | `tool`, `as`, optional `args`, `uses` | Verify a new result. The parent names in `uses` must be bound locally. |
| `checkpoint` | `name` | Save notes and checked binding references under a fresh name. |
| `fork` | `from`, `name` | Open a branch from a checkpoint and switch to it. |
| `delegate` | `name`, `role`, `goal`, optional `from` | Switch to a child, optionally using another permitted callback. |
| `switch` | `name` | Resume an open branch. |
| `fail`, `return` | optional `note` | Close this branch. Resume the parent or next open branch. |
| `reuse` | `id`, `as` | Recheck the entire artifact graph and bind a value. |
| `effect` | `name` | Attempt one owner-defined operation. An existing intent suppresses dispatch. |
| `reconcile` | `name` | Ask the provider about that exact operation. |
| `finish` | optional `answer`, `take` | Stop the job and optionally export a list of checked binding names. |

The free-form answer and notes are claims. Only exported artifact IDs carry a
tool's postcondition. Read them in `replay(path)["state"]["artifacts"]`. A
delegate shares the job's authority and budget. Use `roles=["reader"]` at
creation and `run(model, delegates={"reader": other_model})` for a separate
model callback. All callbacks run serially. The model can change strategy
without committing to a plan. A terminal job cannot spend further units.

## Delegation over the CLI

Grant roles at creation. Repeat `--role NAME` for more than one role.
The client reading `drive` sends each observation to the callback for
`view.role` and returns exactly one JSON action. One client owns the stream.
A role name is a routing label. It carries no extra tool grants or secrets.
The engine never starts a model service automatically. Model actions and
fields in the task file cannot add roles.

```sh
mkdir -p work
freerun start work/roles.sqlite examples/batch.json --budget 16 --role analyst
freerun drive work/roles.sqlite < examples/delegate.jsonl
freerun replay work/roles.sqlite --branch counts
freerun inspect work/roles.sqlite
```

The [recorded decisions](../examples/delegate.jsonl) demonstrate the protocol
without requiring a model. The parent saves a checkpoint. The analyst starts
from that checkpoint, replaces its own notes, calculates totals and returns.
The parent still has its own notes. It chooses to recheck and import the
result, then exports it. The two roles spend 13 of 16 units in total.

The fixture uses the known receipt ID for those inputs. In a live client,
use the returned IDs from `references` and `artifacts`. This allows the
model to choose whether a returned or failed child left anything useful.
Omitting `--role` grants no delegates. Use `--single` to disable the
branching operations as well.

## Trusted adapters

A `Tool` declares its source names, revision, fixed extra cost, deterministic
function and independent check. Each receives isolated JSON copies of declared
inputs, arguments and the chosen parent values. A result is admitted only when
the check returns exactly true. See [the example](../src/freerun/demo.py).
Include environment, datasets, random seeds and every relevant dependency in
declared inputs or the revision. Register a separate session for a changed
contract. Hidden I/O in a purportedly pure callback violates this contract.
Only use callbacks you trust. FreeRun provides no shell, object deserialization
or operating system isolation for arbitrary plugins.

Use `session.update_input(name, new_value)` when a source changes. Input
digests are global, so a checkpoint never rewinds freshness. A stale binding is
hidden from the current view and rejected on import, consumption, export or
fork. A matching unrelated input need not invalidate it. The engine cannot
invalidate facts the model wrote into its notes. Inspect those as unverified text.

An `Effect` binds one stable idempotency key and fixed payload to a trusted
sender and a read-only lookup. A confirmed response must refer to that exact
operation. Keep credentials inside the adapters. Register exactly one name per
logical operation and use a provider that honors that key globally if multiple
jobs or restored databases can address it. A committed intent remains unknown
across a crash. There is no automatic resend, even if a crash preceded the
send. Unresolved intent blocks finish. An owner can call `session.reconcile`
after budget exhaustion. Record this as an intervention. Without authoritative
lookup, leave the outcome unknown.

## Accounting and persistence

An action costs one integer unit. Dispatch reserves the declared tool cost
and one verifier unit. Import and export reserve one unit for each distinct
checker in the transitive closure before running any checker. Interrupted
calls and unused portions of these reservations stay charged. Hash lookups
and journal reads are included in the decision tariff. A send or lookup uses
the action unit. Malformed requests and unsuccessful calls count. `run` commits the decision
debit before the callback. With the line protocol `step` accounts at ingress.
When driving from a previously emitted view, pass `expected_head=view["head"]`
to `step` to reject a stale reply. The CLI does so automatically.
Adapters must enforce their own token, monetary, time and process limits within
the assigned tariff. The balance is a logical work limit. A job has one
serialized SQLite admission order. A concurrent change discards an outstanding
model decision or tool result. A crash can strand a debit with no result.
Reopen with `Session(path, tools=..., effects=...)` and inspect before continuing.

Only exact JSON primitives and trees with string keys are accepted. No open
files, process state, arbitrary object hooks, sessions, provider handles or
uncommitted external effects are cloned. Text and bindings are copied by value
and content ID. Each JSON field tree is bounded to 128 KiB in canonical form,
32 levels and 32,768 nodes. Use modest jobs. State reconstruction reads the
entire journal. Avoid storing sensitive data in task inputs, actions or notes.

The SHA-256 chain detects corruption. Pin the returned head independently and
pass `--head` for truncation detection. A party with write access to both the
log and its pin can replace history. The journal is local plaintext. Use a
private owner directory. Do not expose its filesystem or the privileged Python
objects to a model. Replay only folds recorded events and never reruns effects.


The inspector calls an open journal with zero free units **budget exhausted**.
No further model decision may start. A prepaid request could still return, or
the owner could perform a read-only reconciliation. A separate **outcome
unknown** flag persists until all authorized effects have confirmed receipts.
These labels leave the underlying lifecycle and all debits intact. A finished
status records a stop action. Final correctness still requires a task check.

## Portable inspection

An owner can export an entire journal to a new file.

```sh
freerun snapshot work/batch/run.sqlite work/batch.frlog
freerun inspect work/batch.frlog
freerun replay work/batch.frlog --branch batch
```

A `.frlog` contains a header and one canonical JSON record per line. The reader
checks ordering, row digests, the chain, the record count and the declared head.
It constructs a private, disposable SQLite database and folds the records.
It never instantiates a live session or invokes tools, providers or model code.
Keep the expected head in a separate trusted location. For the public
development fixture the following command checks the recorded head.

```sh
freerun replay examples/failed.frlog --branch b1 \
  --head e182dd20bb81db7518f09734b153ef09c74b87e59d8cf3bbe399d68ddb6f2d13
```

Both the HTML view and the portable log include all inputs, local notes, tool
results and recorded failures. These exports are for the task owner. Distribute
only examples that were made entirely from approved public data.

### Static receipts

Use `freerun inspect work/batch.frlog --svg work/batch.svg` to produce a
script-free receipt with action names, short IDs and the balance after each
step. An adjacent reservation and result share a row. A pending dispatch is
never labeled as a verified output. The exported figure omits free-form
notes, task input values and model answers. Branch names, aliases, digest
prefixes and result status remain visible. Review them before sharing.

![Receipt showing three reused functions across two failed branches and a completed export](../examples/failed.svg)
