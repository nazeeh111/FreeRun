# Run records

Use the [findings](../docs/study.md) to interpret the measurements. This
directory preserves the selected outcome of every planned job. The independent
grader and its inputs remain private. The public analysis uses only the
released pass bits.

## What is bound to what

1. The [protocol freeze](https://github.com/nazeeh111/FreeRun/commit/fef6f963d7b171e35c9d5e39b0fa0d10f69e9151)
   pins the tested code, visible tasks, lexical weights, selector, split
   commitments, upstream revision and study rules. The [Qwen pin](https://github.com/nazeeh111/FreeRun/commit/aa0d773e54fd7b5365cf4c3f3120b3191bed7675)
   fixes the materialized eight-way readout before that block began.
2. [selection-lock.json](run/selection-lock.json) includes worker contracts
   and the SHA-256 of [selections.jsonl.gz](run/selections.jsonl.gz). This
   [pre-grade commit](https://github.com/nazeeh111/FreeRun/commit/847f8a3a67d7a1bad474ffc40a78bdf9cf346036)
   preserves all 19,440 submissions. Each compressed JSON line contains the
   complete compact action trace for each attempt, selected programs, timer
   readings, terminal state, journal head and row seal. Runtime timestamps
   and the private filesystem stay out of the compact action log.
3. [grades.json](run/grades.json) maps a submission digest to 0 or 1.
   Hash the canonical JSON list `[task,tier,arm,seed,cap,programs]` using
   SHA-256, sorted keys and comma and colon separators without spaces.
   The [grading receipt](run/grading.json) binds the grade file, commitments
   and lock. The two implementations used the same committed cases and labels.
   Agreement guards against implementation errors. It cannot detect a shared
   mistake in the specification or cases.
4. [jobs.csv](jobs.csv) joins these records. [completion.csv](completion.csv)
   contains 135 group-by-strategy summaries. [contrasts.csv](contrasts.csv)
   contains 333 paired contrasts. [summary.json](summary.json) includes
   pooled results, timing by phase, route counts and examples.
   [alignment.json](alignment.json) contains the supplementary probe-order
   check. Omitted counter keys have count zero.
5. [spending.json](spending.json) uses the locked jobs for an exploratory
   reweighting of the two budget levels. The [comparison](compare.html)
   is a standalone document with no network requests. Open it locally to
   vary the mean charge or switch controls. Changing the slider projects
   a new allocation across tasks and never selects an alternative answer.
   The pooled comparison uses a common target across all scorers. The
   separate analysis by scorer reports null for an unreachable point and
   omits an interval if even one resample would require extrapolation.

The [journal audit](run/journals.json) comes from a separate readback of
all 21,600 original attempt journals. We compared the starting task, grants,
budget, terminal state, chosen programs, actions and charges. We also checked
the 6,480 upstream sessions against the model and tool counters in their
runtime records. The readback covers 508,560 events and took 444.6 wall
seconds of task checks, including 53.6 seconds of CPU time. This work took
place after the campaign and incurred no inference fees. The public command
below recomputes the aggregate and the digest of the ordered journal heads
from the archive. Full original readback requires the worker files.

## Read the columns

| Column | Meaning |
|---|---|
| `task, tier, seed, cap` | Matched block. `medium` is Lex64, `large` is Lex128, `qwen` is the cached Qwen3-0.6B readout. |
| `arm, route` | Assigned policy and actual route. `branch` means rebuild, `salvage` means transfer. |
| `complete, passed` | All four programs exported and independently accepted, respectively. Private evaluation rejected 813 of 8,900 complete exports. |
| `spent, interrupted_units, charged_units` | Canonical action debits, extra reservation, and their sum. The operational charge never exceeds the cap. |
| `turns, builds, checks` | `spent = turns + 2 * builds + checks`. A rejected build is charged in full. Imports and exports pay for validation. |
| `failed_spend, unselected_spend` | Units on failed branches including their creation, and units of discarded attempts. Both are included in `spent`. |
| `elapsed_ns, cpu_ns` | Job elapsed and summed attempt CPU nanoseconds. Concurrent elapsed times cannot be summed to infer campaign duration. |
| `lookups, assignments` | Initial rankings and calls to the adaptive assignment solver. The first decision pays for ranking. |
| `price3` | Counterfactual pass bit for the transfer arm with imports at three units. Other rows carry zero. |
| `human, fees_usd` | Human edits to the candidate trajectory and billed execution fees. |
| `any3, all3` | Fraction of task, tier and cap groups with any or all three seeds passing. The main outcome uses the chosen submission. |
| `delta_pp, lo_pp, hi_pp` | Left minus right, in percentage points. For budget contrasts the policy appears under `contrast`. |

[operations.json](operations.json) reconciles the worker clocks, pilot costs
and preparation time. The [interruption receipt](interruption.json) pins a
[partial journal](partial.frlog) with no recorded response. It adds one
decision, one build reservation and one check to the completed-job totals.
Its CPU time is unknown. The [development manifest](development-manifest.json)
and [costs](development-costs.json) include the 720 corrected jobs and account
for the earlier stopped fit separately. [Freehand traces](freehand/),
[readouts](qwen-readouts.jsonl), [position checks](position-checks.jsonl)
and [calibration](calibration.json) document the model inputs and limitations.

[reproduction.json](reproduction.json) keeps release verification costs
outside the study. The 720-job development replay used 28,130 units, the
486-job public replica used 20,093 and an earlier nine-job smoke check used
362. Reopening the complete public campaign cost no additional model turns.
The decoder setup check includes a failed backend load with unrecorded
duration and a CPU probe. None of these results entered held-out selection.

The [direct model receipt](direct-engine.json) is a separate demonstration
of 12 prepaid decisions. Its 11 completed calls account for 6,976 prompt
tokens including 3,980 cached, 704 generated tokens and 21,531.5 decode
seconds. The fifth call was interrupted and its token use is unknown.
Elapsed time was 22,772.5 seconds, including the interruption. The agent
made no accepted action and returned no answer. Run `python -m analysis.direct`
to [check this record](../docs/reproduction.md#direct-model-decisions-in-freerun).
The interruption required one operational restart and no candidate edits.

## Check the published results

Start at the repository root with Python 3.12 and [install the engine](../README.md#run-the-recovery). The selection and policy
audits use the standard library and the installed engine. The second audit
includes the first and checks all 282,365 decisions. It can take several
minutes on a CPU.

```sh
python -m analysis.audit results/run
python -m analysis.decisions results/run
python -m analysis.evidence
python -m analysis.journals
python -m analysis.recount
mkdir -p work
python -m analysis.alignment results/run > work/alignment.json
cmp work/alignment.json results/alignment.json
```

The independent recount imports no experiment code. It recomputes the
submission digest, every grade join and debit, all published pass rates and
paired counts, then draws 50,000 task resamples with the Python standard
library. It reproduced 54 tasks with at least one primary gain and both
interval endpoints. This check is separate from the planned analysis.

For the exact bootstrap analysis use NumPy 2.3.5. The report regenerates
the public checks, counters, paired estimates and intervals. Printed decimals
at machine precision can differ across math libraries. The typeset tables
are rounded.

```sh
python -m pip install numpy==2.3.5
python -m analysis.report results/run work/analysis
python -m analysis.spending work/analysis/jobs.csv > work/analysis/spending.json
python -m analysis.tex work/analysis work/analysis
cmp work/analysis/jobs.csv results/jobs.csv
for table in overall paired strata budgets costs mixtures; do
  cmp "work/analysis/$table.tex" "paper/$table.tex"
done
```

A fresh, independently gradable replica uses different cases. See
[the full procedure](../docs/reproduction.md).
