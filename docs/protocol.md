# Prospective comparison

The selection and analysis rules below precede held-out execution. This is a
controlled study of **finite program synthesis**. Its unit is one requested
four-function library. It cannot estimate the performance of a general coding
agent on arbitrary repositories or reproduce a frontier leaderboard.

## Population and split

The public grammar in `bench/domain.py` has three domains. Each function is
a two-instruction program with eight possible first and eight possible second
instructions. String processing, signal statistics, and event-to-action plans
use different operators. Each domain has 38 training pairs, 10 development
pairs, and 16 disjoint test pairs. Primitive names recur. Every specification
has two visible examples and a verbal description assembled from paraphrases.
All agents know the four target pairs are distinct. A working module must pass
both public examples. An admitted artifact certifies only that postcondition.

Use 10 development and 40 test tasks per domain. Each task draws four distinct
pairs from its split. The random test key, reference assignments, final cases
and separate grader remain outside the repository. Hashes in
`bench/data/commitments.json` bind them before selection. The grader implements
the operations independently. It was cross-checked against the public executor
on all 64 programs and 48 private inputs per domain before evaluation. Accept
a selected library iff all four delivered programs agree with their respective
targets on all 48 inputs. Compare strings, typed counts and action dictionaries
exactly. Use absolute or relative tolerance 1e-9 for numerical results.
Equivalent programs can pass. Incomplete submissions fail. No final outcomes
or scores enter search or tie-breaking.

## Models and information

Use identical model parameters, visible inputs, action interface, two public
checks, and tariffs across arms within a paired block. Two lexical policies
fit separate eight-class softmax heads with word and bigram features on 64 or
128 examples per domain (file keys medium and large). A preliminary 32-example
fit was used for calibration only. The two published tiers are named Lex64
and Lex128. For Qwen3-0.6B use the frozen GGUF SHA-256 in `bench/score_qwen.py`.
Apply the same A–H next-token readout to **every** paraphrase of each operation,
independent of task membership. Cache the logits. The model sees the canonical
operation names as choices. The cache is fixed by the decoder, weight, prompt,
order and model protocol before test execution. Record its hash before the
Qwen block. Sum the two log-softmax scores to score all 64 programs. Report
grammar preparation separately and count actual lookups in each arm. The
compared models are bounded action scorers. The separate file-handling Freehand
reproduction uses direct text generation and is outside this comparison.

Use search seeds 31, 53, 89 for each task, model and cap. Common Gumbel draws
at scale 0.8 order programs within slots. Use the same draws for the first
attempt across stochastic arms and across budgets. Start repeated attempts
with distinct indexed streams. A candidate rejected for a slot is excluded
from later proposals for that slot in a trajectory. Accepted codes are reserved
for their slots. Search can pass program identities in notes. Only an explicit
receipt import or a copied checkpoint can avoid a new build across branches.
No scoring model, selector or tariff updates are permitted after the freeze.

## Arms and selection

| Key | Decision rule |
|---|---|
| native | One uninterrupted trajectory. Repair the current slot until accepted, going left to right. |
| freehand | Same policy in the actual pinned Freehand loop with a typed bridge for the same tool. This parity control should agree exactly with native. |
| repeated | Two fresh Freehand loops, half the cap each. Choose more publicly accepted slots, then the earlier attempt. No cross-run memory. |
| retry | Abort a branch at the first rejected build. Start again with all feedback and recompile prior successes. |
| adaptive | Recompute the exact highest-scoring injective assignment over remaining slots after every response, conditional on accepted programs and public rejections. Expand the least confident slot in the joint solution first. Deterministic. |
| branch | Probe all four slots before closing an incomplete branch. Restart at the base checkpoint and rebuild all previous successes from known program identities. |
| prefix | Apply the same sweep, checkpointing each affordable growth of the contiguous accepted prefix. Restart from the longest recorded prefix. |
| salvage | Same sweeps and proposals as branch. Use checked imports for accepted programs from failed branches. |
| choice | A model selects a route from visible confidence and cap. It may choose one uninterrupted attempt. |

The adaptive algorithm enumerates at most the top k available candidates per
slot when k slots remain. At most k-1 better codes can be occupied by others.
It returns the exact maximum of this restricted product posterior conditional
on existing acceptances. It is a strong search control for this language, with
no claim of global optimality under uncertain public checks.

Fit the optional route selector using the 720 corrected development jobs
(seed 17). Partition mean maximum slot probability at 0.20, 0.50 and 0.80
using strict greater-than comparisons. At each cap and stratum, maximize the
number of completed development libraries on 20 independent public development
probes per domain, then minimize units, then use the route order in
`analysis/select.py`. Empty cells choose native. No Qwen-specific fitting.
The selector and receipts are bundled. Deterministic duplicate trials count
for exactly their weight in a task average, never as independent replications.

Stop at the first publicly complete library. End a partial run when the
minimum cost of completing the remaining work exceeds the balance. An
uninterrupted run can export its partial selection if affordable. A failed
branch returns to the parent. Report the chosen submission only. Never take
the best privately graded alternative.

## Charges and isolation

Assign 48 or 96 units per task. Budget is a ceiling. A decision costs one unit.
A build reserves two additional units for executing two examples and one for
verification. Each imported or exported artifact reserves one check. An import
therefore costs two units, a build four and a full export five. Fork, checkpoint
and fail each cost one unit. No failed work is refunded. Report realized
spending, tool and model calls, checks, imports, failed branch charges, elapsed
and CPU time, human intervention and billed fees. The study matches logical
credits. Wall time, token use and actual utilization need not match. The
feature lookup is included in the first decision. The repeated arm also pays
for its second first decision. The only effect plans under study are local
values. No real external service is contacted by a candidate.

Primary contrast is salvage minus branch, paired on task, weight, seed and cap.
Code order, visibility, verification and initial sweep are shared. Log each
reuse and show the no-savings counterfactual by charging imports as builds
and reapplying the sweep admission rule. Compare branch against retry for the
effect of broader exploration, prefix against branch for copied progress,
and 96 against 48 within each arm for more compute. Report salvage against
native, retry, repeated and adaptive, and single-attempt wins and losses.
Report both occurrence of any checked reuse and verified completion. The
difference between public and hidden pass rates measures false acceptance.

## Analysis and recovery

The full grid has 120 tasks × 3 scorers × 3 seeds × 2 budgets × 9 arms.
Lock public selections and their digest before invoking the private grader.
No optional stopping on effect size. Aggregate paired differences first within
task, then equally across tasks and domains. Use 10,000 paired bootstrap draws
resampling tasks within domains (seed 16012) for 95% percentile intervals.
Show descriptive model, budget and domain breakdowns. Only the pooled primary
contrast is confirmatory. Report empirical any-of-three and all-three seed
rates separately from deployable selected completion. The task distribution
is conditional on this grammar and split.

Checkpoint each job and journal each action. Stop on infrastructure errors.
Verify previous effects and retain a cost record of any partial execution
before resuming. Reuse completed jobs only under the same fingerprint. If a
material policy change is essential, record the amendment and rerun the
affected comparison without using hidden outcomes to choose it. Track human
edits to candidate decisions as interventions. Log setup, development failures
and operational restarts separately. Actual paid fees are zero for local
execution. Electricity, depreciation and the host conversation are outside
the metered experiment.

### Prespecified consistency checks

The primary contrast has a one-sided structural restriction. If the plain
sweep completes in round r, it costs 1 + 18(r − 1) + 22. For identical
successful proposals, importing an earlier verified slot saves two units
each time. At cap 48 the additional reachable success pattern is a permutation
of first-acceptance rounds (1,1,1,3). At cap 96 the rebuild policy admits
five rounds and transfer can reach seven. Compare the actual shared prefixes
and counterfactually charge four units per imported slot before each sweep.
The resulting selections must match rebuild. Check this before opening the
grader. Investigate any reverse win. The primary estimate measures frequency
of an opportunity under these tariffs. It cannot by itself establish that
verification improves proposal quality or lowers real time.

Bind each row to a shared directory contract and verify its seal on resume.
Check input and policy digests against the freeze and require all 19,440 distinct
jobs before scoring. An exhausted or failed attempt submits no programs and
retains its charges. An interruption with no terminal record stops the worker
for cost reconciliation. No missing row is silently dropped. The workflow
runs the two lexical tiers and the grammar readout as separate blocks to
permit the deterministic readout to finish. Clock comparisons between
blocks are descriptive.
