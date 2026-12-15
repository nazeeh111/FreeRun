# When does reuse pay?

Reusing checked work beat rebuilding the same results after a restart. **A continuous
attempt did better when it could keep the same work in place.** The experiment
compares nine strategies on 120 held-out four-function libraries. Each library
has two public examples per function and 48 private inputs per domain. A pass
requires a correct complete library on the private inputs.

## What was compared

Every strategy received the same task, weights, public evidence, compiler and
cap in each of 2,160 paired blocks. The three rankings came from two trained
lexical classifiers and a restricted next-token readout of Qwen3-0.6B. Each
task ran with three seeds and caps of 48 and 96 units. Repeated Freehand split
its allowance evenly. Search never received a private grade.

| Policy | Verified / 2,160 | Rate | 95% interval | Mean units | Mean seconds |
|---|---:|---:|---:|---:|---:|
| Uninterrupted | 1,046 | 48.4% | 45.4–51.3% | 42.3 | 1.45 |
| Freehand, same policy | 1,046 | 48.4% | 45.4–51.3% | 42.3 | 2.82 |
| Repeated Freehand | 761 | 35.2% | 32.2–38.2% | 41.3 | 3.06 |
| Sequential retry | 759 | 35.1% | 31.6–38.6% | 47.2 | 2.11 |
| Adaptive search | 1,074 | 49.7% | 46.7–52.8% | 40.5 | 1.36 |
| Sweep and rebuild | 717 | 33.2% | 29.8–36.5% | 53.4 | 2.21 |
| Copy a prefix | 799 | 37.0% | 33.9–40.0% | 52.3 | 2.25 |
| Transfer verified work | 811 | 37.5% | 34.3–40.7% | 50.7 | 2.33 |
| Development selector | 1,074 | 49.7% | 46.7–52.8% | 40.5 | 1.34 |

Intervals resample tasks within domains, holding every strategy, seed,
budget and scorer together. The primary outcome uses the one submission
selected by each policy. The 19,440 jobs are correlated. The uncertainty
estimate has 120 task clusters. See the [protocol](protocol.md) and
[per-group table](../results/completion.csv).

## What the comparison isolates

- **Reuse.** The rebuild control knew every accepted program identity. It
  paid four units to run and check each again. A checked import cost two.
  Transfer won 94 blocks across 54 tasks and lost none, a gain of **4.35
  percentage points** with a 95% paired interval of **3.33 to 5.46**.
  This is the only confirmatory comparison. Cheaper imports cannot reduce
  reachable sweeps by design. With an import price of three, neither cap
  could fit an extra round. Charging four reproduced the rebuild decisions
  and spending in every block.
- **Exploration.** Sweeping every slot before restarting lost 1.94 points
  against restarting at the first rejection. Adding transfer instead gave
  a net gain of 2.41 points over the sequential retry (1.25 to 3.61) and
  2.31 over repeated Freehand (1.11 to 3.52). Transfer spent more units
  on average than either retry policy. Against copying the longest accepted
  prefix, the difference was 0.56 points (−0.65 to 1.71).
- **More compute.** Doubling the cap raised transfer completion by 14.72
  points (11.76 to 17.78). It raised single-attempt completion by 12.59
  points (10.09 to 15.37). Reporting the best of three seeds would require
  further compute and a way to select the right answer.
- **Local repair.** A single attempt beat transfer in 235 blocks, lost none
  and spent less in all 811 joint successes. In 149 single wins a conservative
  [order-independence check](reproduction.md#interpreting-single-attempt-wins)
  established that branching overhead alone pushed completion past the cap.
  The remaining 86 have no such attribution.
- **Adaptive search.** The conditional assignment solver beat transfer by
  12.18 points (9.49 to 14.95). Its 1.30-point lead over single had an
  interval crossing zero (−0.51 to 3.10). The selector chose this solver
  2,142 times and single 18 times. It exchanged one win for one loss against
  always using adaptive search.

These are finite synthesis tasks in string processing, signal statistics and
event-to-action planning. The readout favored option A or H in 236 of 240
queries. The two lexical scorers contributed 93 of the 94 primary gains.
The study cannot establish a gain for a general chat model making its own
branching decisions on a large repository. The direct [Freehand file task](reproduction.md#direct-freehand-reproduction)
used actual text generation and is separate from the comparison.

## What if the average bill has to match?

This is an exploratory check added after inspecting usage. In the original
comparison each policy received 48 units half the time and 96 the other half.
A different question arises when a team can allocate the two caps across
many tasks and needs the same average charge across policies.

Hold transfer at its original mean of 50.75 units. For each restart policy,
choose the probability of receiving 96 units that matches this mean, before
seeing the task. The other tasks get 48 units. Only the relative frequency
of the two tested caps changes. No hidden grade selects an answer.

| Policy | Chance of cap 96 | Projected pass | Transfer minus policy | Paired 95% interval |
|---|---:|---:|---:|---:|
| Transfer | 50.0% | 37.55% | — | — |
| Rebuild | 42.7% | 32.22% | +5.32 points | 4.19 to 6.51 |
| Copy a prefix | 45.2% | 36.22% | +1.33 points | 0.07 to 2.55 |
| Sequential retry | 61.1% | 36.52% | +1.02 points | −0.24 to 2.31 |
| Repeated Freehand | 73.9% | 40.74% | −3.20 points | −4.83 to −1.64 |

**Repeated Freehand overtakes transfer under this rule.** Its point estimate
is higher throughout their common range of achievable average spending,
35.07 to 61.10 units. Its advantage grows from 1.45 to 4.35 points over that
range. These are point estimates. The intervals above apply only at the
transfer mean and re-estimate the weights in each bootstrap draw.

**The pooled reversal depends on the scorer mix.** Matching repeated
Freehand separately to each scorer's mean gave a transfer difference of
−3.86 points for Lex64 (95% interval −6.90 to −0.79) and +14.36 for
Lex128. The Lex128 target was unreachable in 159 of 10,000 resamples,
so we withhold that interval. The Qwen target of 62.56 units was above
repeated Freehand's 61.15 maximum even before resampling. We give no
estimate beyond the observed range.

The [offline comparison](../results/compare.html) lets you move the target
within the observed range. The [calculation](../analysis/spending.py) uses
the same task clusters as the main study. The target remained inside every
control's range on all 10,000 paired draws. The cap mix is calibrated to the
study population. Deployment would require separate calibration, and a
matched mean cannot guarantee equal spending on a particular task.

## See both sides on the same task

From an installed source checkout, inspect a locked job with no network or
language model. Task `test-automation-001` uses Lex64 and a cap of 96.

```sh
python -m analysis.trace salvage branch
python -m analysis.trace native salvage
python -m analysis.evidence
freerun replay examples/held.frlog --branch b1 \
  --head f148e9c8962a0d8d4bca8f9ff04f5b6f4bc8e7227c64d851783d2fe6d001aae3
```

At seed 89 the first branch verified function 0 and failed the other three.
Ten imports let transfer reach a sixth sweep and pass for 93 units. Rebuilding
would need 113. At seed 53 one function needed eleven probes. Single paid 65
units and passed. Transfer would need 145 and stopped after spending 82.
These are the first matching wins in archive order. The complete
[63-event journal](../examples/held.frlog) preserves seed 89. The evidence
command compares its head, input, decisions and charges to the locked job.

For a chosen pair, supply both policies and the complete block key.

```sh
python -m analysis.trace native adaptive --task test-automation-003 --tier medium --seed 31 --cap 48
```

## Evidence and costs

The [execution archive](../results/run/selection-lock.json) was committed
[before grading](https://github.com/nazeeh111/FreeRun/commit/847f8a3a67d7a1bad474ffc40a78bdf9cf346036).
Two implementations agreed on all 19,440 grades. The release includes their
[attestation](../results/run/grading.json). Anyone can replay public decisions
and recompute the estimates. Checking the exact hidden grades afresh requires
the withheld cases and labels. A [public replica](reproduction.md#a-fresh-public-replica)
allows a fresh end-to-end trial.

The policies spent 886,528 units, including 355,624 on failed branches and
43,363 on discarded Freehand attempts. A worker stopped during one pure
dispatch, leaving four additional units charged. Recovery from the same
initial proposal brought that job to 33 of 48 and the study to 886,532
units. There were no edits to candidate decisions. The three workers
overlapped over 19,201.5 seconds including a 385.0-second interruption gap.
Transfer used fewer units but more mean wall time than rebuild. These host
times include variable contention. They should not be used to rank speed on
another machine.

The [cost inventory](../results/operations.json) also records development,
the stopped pilot, setup and local inference. API fees for the measured runs
were $0. Power, hardware, general engineering time and the host conversation
were unmetered. See the [data dictionary](../results/README.md) and
[reproduction guide](reproduction.md) for the full workflow.
