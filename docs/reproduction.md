# Reproduce the comparison

Use Python 3.12 for the study. The project CLI and the finite policies require
only the standard library at runtime. The analysis uses NumPy 2.3.5. Git and
a POSIX environment are needed for the pinned Freehand runtime. The release
contains the trained lexical weights, cached language model readouts and
selected synthetic journals. The GGUF, third-party code, full journal collection,
private test generators, answer keys and grader inputs stay outside the release.

## Replay a decision locally

From an installed checkout, run one development task using one of `native`,
`retry`, `branch`, `prefix`, `salvage`, `adaptive` or `choice`. The selector
uses confidence and budget, respects the same meter, and can choose a single
attempt. It chose adaptive search in all occupied development cells. Empty
cells default to the uninterrupted policy.

```sh
python -m bench.play work/sample --task dev-coding-006 --tier large --arm salvage
freerun replay work/sample/journal.sqlite --branch b1
freerun inspect work/sample/journal.sqlite
```

Expect `[16, 24, 9, 2]` in 47 units. Each program encodes a first opcode
`code // 8` and a second opcode `code % 8`. The [interpreter](../bench/domain.py)
defines the semantics. This is a controlled language with 64 programs per
domain. Numerical integration uses unit spacing. Automation returns keyed
JSON actions without contacting any customer.

## Set up the actual Freehand loop

```sh
git clone --no-checkout https://github.com/microsoft/FreeHand.git work/upstream
git -C work/upstream checkout --detach a5e3ebefb17393649549ff855551e4fd74bccadc
export PYTHONPATH="$PWD/src:$PWD/work/upstream/src"
```

The runtime imports directly from the pinned source. The desktop app, provider
login and model SDKs are unnecessary. The [comparison bridge](../bench/upstream.py)
uses the upstream Agent.run loop, transcript, meter, stop handling and tool
dispatch. A model call receives the same FreeRun view and local policy as the
native arm. The bridge maps the single bash tool to the typed compiler. There
is no unrestricted shell in this experiment. Equal native and single Freehand
traces are an expected parity check. This setup cannot estimate the effect of
Freehand's prompt on a general language model.

## A fresh, public replica

The following smoke test draws one new task per domain. Use fresh directories.
Remove `--limit 9` for all 162 jobs at one tier. The smoke test only checks
mechanics. Its incomplete grid is unsuitable for a strategy comparison.

```sh
python -m bench.generate test 1 demonstration work/tasks.json work/answers.json
python -m bench.campaign work/tasks.json work/replica --replica --tier medium --limit 9
python -m analysis.replica work/replica work/answers.json
```

The public replica grades on 32 fresh examples from the public generator. Keep
the answer file separate. The controlled model code only receives a redacted
task and the observations produced by the host. For a custom or untrusted
model, run the grader in a separate account or environment. Never give the
model credentials, direct Python execution, or filesystem access to the host.

### Verify all public demonstration decisions

To run all three scorers on those same three public tasks, use a new
directory. These instructions use the `work/tasks.json` and `work/answers.json`
files from the previous commands.

```sh
python -m bench.campaign work/tasks.json work/full-demo --replica
python -m analysis.replica work/full-demo work/answers.json --check-demo
```

The check requires all 486 final selections and charges to match the
[published demonstration receipt](../results/reproduction.json). It checks
the task and answer digests as well. Repeating the campaign command verifies
each saved row and reuses every completed job. One library per domain is a
reproduction test. Keep these outcomes separate from the held-out estimates.

## Fit and select

The development split is regenerated from `python -m bench.generate dev 10
dev-01 work/dev.json work/dev-answers.json`. The training code in
`python -m bench.model` rewrites the three lexical weight files in a scratch
checkout. Only the 64 and 128 example fits are used in the study. Training
draws from 38 opcode pairs per domain. The 32 example fit was a pilot.

```sh
python -m bench.campaign bench/data/dev.json work/development --dev
python -m analysis.select work/development work/fitted
```

Compare the regenerated selector with [the fitted table](../bench/data/selector.json).
Timing and journal hashes change from run to run. Development receipts report
all 720 corrected jobs. An earlier development run discovered an eager
evaluation error in the mail reducer and stopped. The corrected development
split was run in full before the freeze. After analysis a fresh checkout
using the frozen execution files reproduced all 720 selected programs,
success bits, confidence bins and charges, and the identical selector table.
The run timings were measured again.

## Held-out execution

[The frozen protocol](protocol.md) predates test execution. The frozen source
commit is [fef6f963](https://github.com/nazeeh111/FreeRun/commit/fef6f963d7b171e35c9d5e39b0fa0d10f69e9151).
Use the release checkout for the archive and Qwen lookup data. The campaign
verifies the same frozen core and policy files before each held-out block.
Allow hours on a local CPU. Each process writes its own job directory and
per-job JSON receipt. The two lexical commands may run concurrently.

```sh
python -m bench.campaign bench/data/test.json work/lex --tier medium --tier large --parts 2 --part 0
python -m bench.campaign bench/data/test.json work/lex --tier medium --tier large --parts 2 --part 1
python -m bench.campaign bench/data/test.json work/language --tier qwen
python -m analysis.audit work/locked work/lex work/language
```

Identical resumes reuse completed records with a verified contract and seal.
An unfinished directory stops the worker for inspection. Check the journal,
preserve the partial charges and record any operational retry. The audit
requires 19,440 distinct jobs. It re-executes public checks, verifies receipts,
reconstructs the chosen answer, matches the common proposals and charges
imports as full builds to recover the comparison arm. A priced action trace
is independent of its timestamps. Compare task, tier, arm, seed, cap, program
IDs, debits and branch logs across machines.

### Check policy decisions from the public record

Run the following against either a local lock or the published selection
directory. This step requires neither Freehand nor a grader.

```sh
python -m analysis.decisions work/locked
```

The check verifies the source and weight fingerprints, replays the public
compiler and prices each trace. It then reconstructs the observation used
for each decision and reruns the frozen policy. A turn must match the
recorded action, including the chosen program or receipt identifier. Both
halves of a repeated run are checked. This procedure can detect a changed
proposal even if someone has recomputed the affected row's checksum. It
checks the published history for consistency with the policies. The compact
records alone cannot prove which machine produced a run.

### Interpreting single-attempt wins

As a supplementary descriptive check, `analysis.alignment` tests a sufficient
condition for comparing costs under identical proposals. This check was added
after the freeze. It does not change the estimand, selection or any submission.
Start with a single attempt that passed all public examples. Its proposals
for each slot must be an unbroken prefix of the unconstrained ranking, and
no earlier rejected proposal can equal a code ultimately accepted elsewhere.
Under these conditions, changing the order of slots cannot cause an accepted
code to displace any probe. A sweep that takes more rounds than the cap
permits must truncate exactly that sequence. For every qualifying pair, the
script checks its observed prefix and predicts the exact export cost or the
absence of a complete export. It withholds this explanation when the
condition fails. This is a lower bound on how many single wins can be
explained by branching overhead.

## Direct Freehand reproduction

The [three local runs](../results/freehand/) are separate from the paired
study. The [adapter](../bench/freehand_run.py) supplies greedy Qwen3-0.6B
generation to the actual upstream loop with its runtime prompt and editable
transcript. Only the tiny file-processing command language in the adapter can
reach the upstream shell. The initial line protocol and strict tool tags each
ended without producing the file. The third parser accepted a JSON call. It
ran the command and the model declared success, but the independent output
check failed. The pipeline retained only IDs appearing exactly once. Treat
these three changing configurations as a development trace.

After setting up the upstream checkout above, replay all three runs in fresh
temporary directories with the recorded decoder responses.

```sh
python -m bench.replay_freehand
```

This command exercises the pinned runtime and the original parser. It allows
only the exact file transformation printed in the tolerant trace. It checks
the input, actual file contents, tool count, stopping status and prompts.
All four prompt digests must match. The second tolerant prompt includes the
time spent in the shell and the elapsed time of the first model turn. The
comparison restores the two original clock readings after execution. It
leaves the runtime's clock untouched. This checks the use of the recorded
responses. Regenerating the responses themselves requires the model.

To regenerate scores or run this file task, obtain the [Qwen3-0.6B Q4_K_M model layer](https://ollama.com/library/qwen3:0.6b/blobs/7f4030143c1c).
The study used the GGUF whose SHA-256 is
`7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa`.
The runner verifies it before inference. Use the CPU libraries and headers
from [llama.cpp at aa16847d](https://github.com/ggml-org/llama.cpp/tree/aa16847d7c49c1094d076dc8e1cdd2413b485a98).
The study used Apple arm64, Clang, four inference threads and GPU offload
disabled. Set `MODEL` to the model path in the host shell. Set `LLAMA` to
that source checkout. No GGUF is needed to audit the stored results.

```sh
cmake -S "$LLAMA" -B work/llama-build -DGGML_METAL=OFF -DGGML_NATIVE=OFF -DBUILD_SHARED_LIBS=ON
cmake --build work/llama-build --config Release --target llama -j 4
LIB="$PWD/work/llama-build/bin"
c++ -O2 -std=c++17 -I"$LLAMA/include" -I"$LLAMA/ggml/include" bench/greedy.cpp \
  -L"$LIB" -Wl,-rpath,"$LIB" -lllama -lggml -lggml-base -o work/decoder
python -m bench.score_qwen work/decoder "$MODEL" work/grammar.jsonl work/qwen.json
python -m bench.freehand_run work/decoder "$MODEL" work/file-task --native --tolerant
```

Omit both flags for the first protocol, or omit `--tolerant` for strict tags.
Use a new directory for each attempt. The transcript path in Freehand's
prompt is literal. The study used `qwen-run` for the first directory and
`qwen-native` in separate working directories for the other two. Path, runtime
meter, library build and floating point differences may change text. The
offline `freerun recover` example instead reconstructs the observed pipeline
from a published fixture. Its repair is scripted.

The Qwen scoring pass uses eight candidate next-token logits and an identical
choice list for each clause within a head, covering the full public grammar
before the Qwen task block. It caches prompt prefixes and records readouts
after every clause. No hidden cases or expected programs enter those calls.
This is a structured prediction comparison. It does not test whether a chat
model spontaneously decides to branch.

## Verify the model inputs

```sh
python -m analysis.materialize
python -m analysis.calibrate --refit
python -m analysis.diagnostics
```

The first command reconstructs the readout table from the 240 recorded
eight-way logits and checks the prompt digests, option order, weights and
decoder identity. The second regenerates the lexical parameters and measures
exact first-choice accuracy on development slots. The last recomputes the
position diagnostic from 12 saved probes.

The two heads matched the reference opcode pair in 66 of 120 development
slots for Lex64, 105 for Lex128, and 6 for the restricted Qwen readout.
In 236 of 240 clause readouts Qwen favored A or H. A post-hoc diagnostic
used the third canonical operation in each of the six option lists. Each
query ran in a fresh process with the original list and again with its order
reversed. All six original choices matched the cached top choices. In every
pair the selected position stayed fixed, even though the correct letter moved
from C to F. No result from this diagnostic changed the table or its uses in
the comparison. Treat this as evidence about one readout protocol.

To repeat the diagnostic with the exact binary and weights used to create
the original table, run the following in the source directory. The binary
digest is checked because this is a cache consistency test. For a separate
build, generate and pin a separate table in a scratch copy first.

```sh
python -m analysis.check_positions work/decoder "$MODEL" work/positions.jsonl
```

## Direct model decisions in FreeRun

A separate, unscored demonstration gave the same local Qwen3 model the seven
IDs, the sort and distinct tools, a peer role and a 12-unit limit. It could
answer immediately. The fifth model call was interrupted after its decision
debit. Reopening the same journal left seven units. All eleven completed
responses used the full 64-token allowance and failed to produce an accepted
action. Ten had identical response digests. The model returned no answer.

```sh
python -m analysis.direct
freerun inspect examples/model.frlog
```

The checker reconstructs the views before each call, checks prompt digests,
reconciles the interrupted reservation and compares any selected answer with
the sorted set of input IDs. The [receipt](../results/direct-engine.json)
records response hashes and usage. It omits raw generation text. The
[portable journal](../examples/model.frlog) contains the public task and
owner-selected grants. Neither file enters the paired analysis.

To run fresh inference with the previously described decoder and GGUF, use
a new directory. This example is CPU intensive. The original run took over
six hours including the interruption. No external service is required.

```sh
python examples/local_qwen.py work/decoder "$MODEL" work/direct
```

The same adapter handles the optional peer role. After a process interruption,
verify the journal, preserve the complete call receipts and use
`--resume-head` with the independently saved head if the job remains open.
The interrupted call stays charged. A fresh run may differ in token usage
and output and will have a different head.
