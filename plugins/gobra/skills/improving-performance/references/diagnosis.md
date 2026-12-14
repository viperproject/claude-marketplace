# Diagnosing slow Gobra verification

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
- [Invalid triggers](#invalid-triggers)

## Reading a run

*Rank the members.* `stats.json` (written by `--gobraDirectory`) lists every Gobra member with its Viper members and their verification times in milliseconds, plus each member's `dependencies`. Sum the times per Gobra member, skip imported members, and sort. Expect a very skewed distribution. If it is not skewed (everything moderately slow, no outlier), suspect the shared context and compare against `--chop N`, which splits the package into at most N Viper programs, each with only the context its members can depend on. If the parts together are much faster than the whole, irrelevant context is the bottleneck.

*Inherited cost.* A member that is slow despite a tiny body usually pays for a predicate it unfolds or a function whose definition it pulls in. Follow `dependencies` in `stats.json` and verify the dependency in isolation.

*Not terminated.* Members that never finished have no successful entry in `stats.json`, and Gobra reports `did not terminate` for them on exit.

*Out of memory.* `ProverInteractionFailed: Interaction with prover yielded null` after a long run is usually Z3 being killed for lack of memory. More time will not help: the proof (and possibly the spec) must change.

## Bisecting with a cut

`assume false` is the cheapest profiler there is. Everything after it is not checked, so a run measures the cost and reports the errors of the **prefix alone**.

- **Cost profile.** Move the cut through the body and compare durations. The region where the time jumps is often not the one you would have guessed. Bisect rather than scan: each position costs one run.
- **Which obligations already hold.** A cut at the top of a loop body checks every loop-free path on its own: early returns and their postconditions, establishing the invariant, the loop exit.
- **Failure or slowdown?** If the prefix is fast and correct, whatever you are chasing is after the cut.

Remember that a variant that cuts earlier finishes sooner for a trivial reason. Remove every cut before finishing.

## Separating paths from context

Two backend probes, each on the isolated member:

- passes, or gets much faster, with `--moreJoins impure` (join paths after impure conditionals) → **paths**;
- passes, or gets much faster, with `--mceMode off` (greedy heap reasoning) → **heap context**, usually quantified permissions;
- neither → look at instantiation and term-level causes.

Use them as probes. Whether to keep one is a separate decision, see `backend-options.md`.

Path explosion has recognizable sources: branches, `c ==> e` guarding permissions, conditional expressions over the heap, and every unfold of a predicate with guarded conjuncts (2^N paths for N guards, at each unfold site). Count them in the member *and* in the predicates it unfolds.

## Timeout or false property?

If a per-query budget (`--assertTimeout`) is set, including `assert_timeout` in the package's `gobra.json`, a query that exceeds it is reported exactly like a refuted assertion.
Two tells that a failure is a timeout rather than a false property:

- the step is trivial (linear arithmetic over the invariant, or congruence from the fact asserted just above);
- it is the *last* obligation of a long member, where the context is largest.

Confirm by re-running that member with a much larger `--assertTimeout`. If it now passes, the property holds and the problem is the context at that point. If Z3 instead runs out of memory, more budget is not the answer.

## Ways to fool yourself

- **Reading an isolated success as a whole-run success.** `-i file@line` verifies the chopper's slice, whose context is smaller than the package's. A member close to the budget can pass alone and fail in the full run, at an assertion the isolated run discharged in milliseconds. Iterate isolated; decide on the full run.
- **Comparing runs that stop at different places.** Silicon stops a path at its first failure. A variant that fails earlier finishes sooner; that is not a speed-up. Compare only runs that both succeed, or that fail at the same place.
- **Treating noise as signal.** Re-run every suspicious measurement. Differences below ~10% are noise.
- **Measuring with `--parallelizeBranches`.** It changes SMT variable names between runs, which makes timings unstable and can cause spurious errors.
- **Comparing standalone Silicon with Gobra.** Gobra passes the package's assert budget and verifies members in parallel; standalone Silicon defaults to no per-query budget, and profiling wants `--numberOfParallelVerifiers 1`. Pass `--assertTimeout <same value>` to Silicon when the numbers must correspond, and never read a standalone duration as "how long Gobra spends here".

## Query-level data

The classifying question is: **many cheap queries, or a few expensive ones, and of what kind?**
Dump the Viper program of the isolated member and run Silicon on it directly:

```bash
# writes the slices as <file>.chopped<i>.vpr; do not add --noVerify, which skips chopping
gobra -i pkg/b.go@412 --printVpr
```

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
2. Bisect with `assume false`; the half that still hangs contains the cause.
3. Wrap the suspect region in an `outline` block with a contract. The region is then verified against its own contract, which often turns endless spinning into a precise error.
4. Check for the frequent causes: a quantifier with a missing or overly broad trigger, a body that creates new trigger terms (matching loop), a sequence slice, a reslicing `x[a:b]` (see the catalog reference).
5. If the cause is still not visible, profile instantiations (above).

## Invalid triggers

Gobra does not run Viper's consistency check, so a quantifier can carry a trigger that Silicon rejects. Z3 then effectively gets an untriggered quantifier, a classic cause of blow-ups, and nothing in Gobra's output says so. `--checkConsistency` exists but conflicts with `--config`. Instead, run Silicon on the dumped program; restricting it to a method that does not exist makes this a seconds-long check, since consistency is checked before anything is verified:

```bash
gobra -i <all package files> --printVpr --noVerify
silicon --numberOfParallelVerifiers 1 --logLevel ERROR --includeMethods 'NoSuchMethod' pkg/file.go.vpr
# "{ ... } is not a valid Trigger (file.vpr@811.17--813.58)"
```

Worth running once on any package with hand-written triggers. The usual cause is **interpreted arithmetic anywhere in the pattern**: `{&s[i-n:i][k]}` is rejected (subtraction in a slice bound), and so is `{seq(s)[lo+k]}`. Accepted: `{&s[:n][k]}`, `{&s[lo:hi][k]}`, and applications of program functions. The catalog reference shows the fix.

Deleting a rejected trigger from the dumped `.vpr` to get past the consistency check does not distort the measurement much: a rejected pattern was never usable in the first place. Fix it in the source before drawing conclusions about that quantifier.
