# Diagnosing slow Nagini verification

The goal of diagnosis is to name **which member is slow** and **which factor explains it** (paths, context, instantiation or encoding), with measurements as evidence. Do not fix things while diagnosing: an unmeasured hypothesis is usually wrong.

Contents:
- [Reading a run](#reading-a-run)
- [Bisecting with a cut](#bisecting-with-a-cut)
- [Separating paths from context](#separating-paths-from-context)
- [Timeout or false property?](#timeout-or-false-property)
- [Ways to fool yourself](#ways-to-fool-yourself)
- [Query-level data](#query-level-data)
- [Instantiation profiling](#instantiation-profiling)
- [Divergence](#divergence)

## Reading a run

*Encoding or proving?* `timings` gives the seconds per pipeline phase (`typecheck`, `translate`, `chop`, `verify`). If `translate` or `chop` dominates `verify`, the cost is in the encoding: shrink or split the member.

*Whole-run timeouts.* A run ended by the whole-run budget carries a `TimeoutOccurred` diagnostic, and `members` says how far each member got: `passed` and `failed` ones finished (a failed one's errors are reported next to the timeout), the time went into the `inFlight` ones, and `notStarted` ones were never reached. The `TimeoutOccurred` diagnostic's `debug` payload carries:

- `inFlight`: member, source line, kind and running time of each unfinished check;
- `slowestChecks`: the longest completed checks, with line, answer, reason and instantiation count;
- `memberCheckTotals`: number of checks and milliseconds per member.

One long in-flight or slow check is a single expensive query at that line: context or instantiation. Many short checks adding up in `memberCheckTotals` is path explosion. Confirm by putting `Assert(False)` just before the named line: the run should then finish quickly.

*Budget-bound checks.* A check that hit the per-assert budget shows `reasonUnknown` `canceled` or `unknown`, with `rlimitDelta` at the cap. If the per-assert budget is low, a whole-run `TimeoutOccurred` almost certainly means paths, while a single budget-bound check means one expensive query: context or instantiation.

*Not a performance problem.* `reasonUnknown` `(incomplete quantifiers)` means the query did not close for lack of a fact. Go to `handling-verification-errors`.

*Out of memory.* A crash (`verifier.crashed`) saying the prover ran out of memory is a whole-run timeout by another limit: localize and fix it the same way. An identical re-run usually crashes again.

## Bisecting with a cut

`Assert(False)` is the cheapest profiler there is. Everything after it is not checked, so a run measures the cost and reports the errors of the **prefix alone**.

- **Cost profile.** Move the cut through the body and compare durations. The region where the time jumps is often not the one you would have guessed. Bisect rather than scan: each position costs one run.
- **Which obligations already hold.** A cut at the top of a loop body checks every loop-free path on its own: early returns and their postconditions, establishing the invariant, the loop exit.
- **Failure or slowdown?** If the prefix is fast and correct, whatever you are chasing is after the cut.

Remember that a variant that cuts earlier finishes sooner for a trivial reason. Remove every cut before finishing.

## Separating paths from context

Two backend probes, each on the isolated member (add `--disableCaching` so a cached result is not served back):

- passes, or gets much faster, with `--moreJoins 1` (join paths after impure conditionals) → **paths**;
- passes, or gets much faster, with `--exhaleMode 0` (greedy heap reasoning) → **heap context**, usually quantified permissions;
- neither → look at instantiation and term-level causes.

Use them as probes. Whether to keep one is a separate decision, see `backend-options.md`.

Path explosion has recognizable sources: branches, `Implies(c, e)` guarding permissions, conditional expressions over the heap, and every unfold of a predicate with guarded conjuncts (2^N paths for N guards, at each unfold site). Count them in the member *and* in the predicates it unfolds.

## Timeout or false property?

With a per-assert budget set, a query that exceeds it can be reported like a refuted assertion.
Two tells that a failure is a timeout rather than a false property:

- the step is trivial (linear arithmetic over the invariant, or congruence from the fact asserted just above);
- it is the *last* obligation of a long member, where the context is largest.

Confirm by re-running that member with a much larger `--assertTimeout`. If it now passes, the property holds and the problem is the context at that point. If Z3 instead runs out of memory, more budget is not the answer.

## Ways to fool yourself

- **Reading an isolated success as a whole-run success.** An isolated run carries less context than a whole-module run. A member close to the budget can pass alone and fail in the full run, at an assertion the isolated run discharged in milliseconds. Iterate isolated; decide on the full run.
- **Comparing runs that stop at different places.** Silicon stops a path at its first failure. A variant that fails earlier finishes sooner; that is not a speed-up. Compare only runs that both succeed, or that fail at the same place.
- **Treating noise as signal.** Re-run every suspicious measurement. Differences below ~10% are noise.
- **Measuring a cache hit.** A cached result returns instantly and carries a `[note: result served from the verification cache …]` marker. Edit the file or add `--disableCaching`.

## Query-level data

The classifying question is: **many cheap queries, or a few expensive ones, and of what kind?**
`slowestChecks` and `memberCheckTotals` answer it for timed-out runs (see above).
The techniques below need a standalone Silicon (`silicon` on the `PATH`) and the Viper program, which `include_viper: true` on the verify call returns. Save it to a `.vpr` file. Skip this section if no standalone Silicon is available.

If your Silicon has `--recordProofQueries` (check `silicon --help`), it logs every solver query with member, source position, category, duration and outcome:

```bash
silicon --numberOfParallelVerifiers 1 --assertTimeout <ms> --recordProofQueries queries.csv file.vpr
```

Readings: `PathInfeasibility` dominating the count → path explosion; `Heap` dominating the time → heap obligations, very likely quantified permissions; a few slow `FunctionalCorrectness` queries at one position → one hard goal, at exactly that position.

Without it, count from the prover log:

```bash
silicon --numberOfParallelVerifiers 1 --proverLogFile query file.vpr   # writes query-00.smt2
grep -c '(check-sat)' query-00.smt2   # ≈ number of SMT queries
grep -c '(push' query-00.smt2         # ≈ scopes opened: branches and scoped operations
```

## Instantiation profiling

Use this when the classification points at quantifiers: divergence, out of memory, timings that swing between runs, huge instantiation counts.

[SMTScope](https://github.com/viperproject/smt-scope) (`cargo install smt-scope`) analyses a Z3 trace. Bound the *producer*: a badly instantiating query writes tens of gigabytes of trace within minutes.

```bash
silicon --numberOfParallelVerifiers 1 --proverLogFile query file.vpr       # SMT-LIB log
timeout 40 z3 trace=true proof=true trace-file-name=tr.log query-00.smt2  # 40 s of trace is plenty
smt-scope stats tr.log -k 12      # instantiation counts per quantifier
smt-scope redundancy tr.log       # duplicate ratios; flags multiplicative patterns
```

Tens of thousands of instantiations for a small member are normal; tens of millions are a blow-up. `redundancy` is the higher-signal command: it marks multiplicative patterns per quantifier and shows whether the blow-up comes from your quantifiers or from quantified permissions. A matching loop shows up in the first part of a trace, so a truncated trace is enough.

Note **whose** quantifier loops. A user-written quantifier is fixable: change its trigger. A loop inside Z3's datatype theory or Silicon's built-in axiomatizations cannot be fixed from the source; recognize it and restructure around it.

## Divergence

A member that never finishes gives no output. Do not wait it out:

1. Isolate the member.
2. Bisect with `Assert(False)`; the half that still hangs contains the cause.
3. Move the suspect region into a lemma or helper method with its own contract. It is then verified against that contract alone, which often turns endless spinning into a precise error.
4. Check for the frequent causes: a quantifier with a missing or overly broad trigger, a body that creates new trigger terms (matching loop), a sequence slice, an `Exists(...)`.
5. If the cause is still not visible, profile instantiations (above).
