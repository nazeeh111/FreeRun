# Acceptance criteria

The unit of completion is the final selected output of one budgeted job. A public
check may guide selection. An independent grader sees the locked output only
after selection. Keep failed calls, expired jobs and abandoned trajectories in
the denominator. Charge every model invocation, validation and tool dispatch.
Fix arms, seeds, task partitions, selection, exclusions and paired statistics
before generating held-out responses. Record interventions and elapsed time.

The engine must pass these checks on a new install and after restart.

* A model can finish on turn one. One budget covers the whole tree and all
  delegates. A single run requires no plan, judge or supervisor.
* Branches copy only validated JSON state. Protected instructions, tool grants,
  credentials, limits, receipts and history stay outside editable state.
* A failed child can contribute a checked result. Changing a source invalidates
  direct and transitive results across all previous snapshots. Recompute to recover.
* A lost acknowledgement, overlapping attempts and restart cannot trigger a
  second dispatch of the same authorized intent. Resolve uncertainty by lookup.
* Replay a failed branch offline, with no model, provider, or effect dispatch.
  Detect a broken record chain. Keep backend error details and private files out
  of the published examples.
* Compare equal budgets across native single, repeated Freehand, sequential
  retry, adaptive search and reuse. Separate the effect of extra budget and test
  both wins and losses. Report the actual scope of any reproduction.
