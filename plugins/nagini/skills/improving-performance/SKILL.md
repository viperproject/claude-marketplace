---
name: improving-performance
description: Diagnose and fix slow Nagini verification. Covers the verification cost model, what healthy run times look like, how to isolate and classify a slow member, and a catalog of contract, predicate, proof and backend-option changes that make verification faster. Use when Nagini verification is slow, times out, runs out of memory or never finishes; when asked why verification is slow or how to make it faster; and when designing predicates, pure functions and contracts that many proofs will depend on.
---

# Improving Nagini verification performance

Nagini translates annotated Python into the Viper intermediate language and verifies it with Silicon, a symbolic-execution verifier backed by the Z3 SMT solver.
Almost all of the time is spent in Z3, so

    verification time ≈ (number of symbolic-execution paths) × (cost of each SMT query)

The cost of a query is dominated by its **proof context**: every axiom, pure-function definition, path condition, quantifier, and heap chunk in scope next to the goal. Slow verification means too many paths, too much context, or both, and the two multiply. When one query alone is expensive, the cause is almost always quantifier instantiation or non-linear arithmetic.

The shapes of contracts, predicates and pure functions decide most of this cost before any proof is written, and proof effort cannot turn an expensive shape into a cheap one. Use this skill at both ends:

- **When designing** specifications: pick the cheap shapes from the [fix catalog](#fix-catalog).
- **When repairing** a slow verification: follow the [workflow](#workflow): measure, classify, change one thing, re-measure.

## Ground rules

- **Measure, never guess.** An unmeasured hypothesis about what is slow is usually wrong, and unmeasured "optimizations" often make things slower. No change is universally good: the same option or rewrite that gives a 3x speed-up on one member makes another 10x slower.
- **One change at a time, kept only if it wins.** Differences under ~10% between runs are noise. Revert a change that does not win and say so. Every annotation is maintained forever, so a 3% gain rarely pays for one.
- **Never buy speed with unsoundness.** Trusted code (`@ContractOnly` bodies), assumptions, and deleted or weakened contracts are holes in the proof, not optimizations. A cut such as `Assert(False)` used for bisecting must be removed before you finish. A stronger specification is not necessarily slower: removing a fact the solver was using usually makes verification *slower*.
- **A missing fact is not a performance problem.** If a check fails fast, or the solver gives up for lack of a fact rather than for lack of time, use the `handling-verification-errors` skill. This skill is for checks that run out of time or memory.

## What healthy looks like

- A single function or method verifies in seconds to low tens of seconds. Predicates, `@ContractOnly` stubs and small pure functions take a few seconds at most. In a large, fully verified Gobra project, 95% of methods took under 9 s, 95% of pure functions under 2 s, and almost all predicates under 1 s.
- A complex method with many paths can legitimately take minutes. A predicate, stub or small pure function that takes minutes has a structural cause.
- Time concentrates in a handful of members. If everything is evenly slow, suspect the shared context rather than any single member.
- Slow runs are usually **many cheap queries** (paths × obligations), not a few hard ones. A single query that takes seconds is a sign that something is wrong.
- The cost of a predicate or pure function is paid again at **every** unfold or call site. A slow predicate or small pure function is often the real culprit behind a slow method: check them before tuning the method.

The **vocabulary** (predicates, pure functions, stubs) is the biggest lever: every proof pays for it. Fix the vocabulary first, and never carry an expensive vocabulary forward on the promise that proof effort will cope.

## Workflow

### 1. Isolate the slow member and get a baseline

Verify only the member you are working on: `mcp__nagini__verify_method(path, methods)` with just that member. Never iterate on whole-module runs: they carry the whole module's context and cost far more than its members one by one. Run twice and record `duration` and `timings`.

Cached results come back instantly and do not measure anything. Editing a file invalidates its cache entries; to re-measure *unchanged* content, add `--disableCaching` to `viper_args`. Pure functions and predicates are never cached.

An isolated run is for iteration speed, never for the verdict: its context is smaller than a whole-module run's, so a member close to the budget can pass alone and still time out in the full run. Step 5 re-runs everything.

If the member never finishes, do not wait for it: bisect with `Assert(False)` as described in [references/diagnosis.md](references/diagnosis.md#divergence).

### 2. Classify the bottleneck

| Symptom | Likely cause | How to confirm |
|---|---|---|
| Many short queries; time grows with branching | **Path explosion**: branches, `Implies(c, e)` with permissions, impure conditionals, unfolds of branchy predicates | Count branch sources in the member *and in every predicate it unfolds*. Passes with `--moreJoins 1` |
| Heap obligations dominate; several quantified-permission footprints live at once | **Quantified-permission cost** | Passes with `--exhaleMode 0` |
| Slow despite a small body and short contract | **Inherited cost** from a predicate it unfolds or a pure function it calls | Verify that dependency alone |
| Everything moderately slow, no outlier | **Context size**: axioms of all pure functions, quantified facts, imported specs | Verify members one by one vs. together |
| One assertion slow, often the last one in a long member | **Context at that point** | Cut just before it (`Assert(False)`): fast now? Probe with a larger `--assertTimeout` |
| Diverges, out of memory, or times swing wildly between runs | **Quantifier blow-up / matching loop** | Look for a trigger whose body creates a new matching term; instantiation profile (see diagnosis reference) |
| Results change after unrelated edits | **Instability**, same root causes | Reducing context usually helps |
| Fails fast with a counterexample, or the solver reports incomplete quantifiers | **A missing fact**, not performance | Switch to `handling-verification-errors` |

Detailed measurement techniques (including how to read the verifier's timing and timeout payloads), the probes, and ways to fool yourself are in [references/diagnosis.md](references/diagnosis.md).

### 3. Pick fixes for the diagnosis

Start with the first entry; move on only if it does not win.

| Diagnosis | Try, in order |
|---|---|
| Path explosion | `--moreJoins 1` → split branchy predicates → move branches into lemmas → split the method |
| Quantified-permission cost | Wrap the footprints in predicates and keep them folded → do the unfold/fold work in a lemma → `--exhaleMode 0`, but only once the member verifies |
| Context size | Make heavy pure functions `@Opaque` → hide quantifiers in predicates → move proof steps into lemmas |
| Inherited cost | Fix the predicate or function itself; tuning the caller will not help |
| Matching loop / blow-up | Fix the triggers first; nothing else matters until the loop is gone |
| Expensive terms (sequence slicing, `Old(e)`, non-linear arithmetic) | The spec rewrites in [Avoid expensive terms](#avoid-expensive-terms) |

### 4. Re-measure, then keep or revert

Measure exactly as for the baseline, twice. Only compare runs that **both succeed or fail at the same place**: Silicon stops a path at its first failure, so a variant that fails earlier finishes sooner and looks like a speed-up.

### 5. Re-verify everything and report

Per-member wins can slow down or break other members, and some backend options trade completeness for speed. Re-run the whole module with the final configuration before you stop, then report:

- per member: baseline time, change, new time, kept or reverted (record failed attempts too, so nobody repeats them);
- whole-module time before and after, and confirmation that it verifies with zero errors;
- every member that now relies on a completeness-affecting option (`--exhaleMode 0`, `--moreJoins 2`) or a raised budget.

## Raising budgets

A raised budget is a probe, not a fix.

- On a whole-run timeout, one re-run with 2x `--timeout` is a fair probe; beyond 2x, more time rarely helps.
- For a single check that hits the per-query budget (`--assertTimeout`), up to 10x the default is acceptable if the check then closes. Beyond that, decompose instead.
- A query that runs for a long time and then crashes the prover out of memory will not be fixed by any budget: the proof (and possibly the spec) has to change.

Keep escalations temporary. A member that only verifies under a raised budget slows down every later run of itself and of its module. Early in a project, while shapes are cheap to change, restructuring is almost always the better trade. Only in large programs (more than ~1,000 lines of code and specification), after the fix catalog has been applied, may a member stay at up to 2x the whole-run and 100x the per-query budget; record which members and which budgets.

## Fix catalog

Each entry names the cheap shape. Worked Nagini examples are in [references/fix-catalog.md](references/fix-catalog.md); backend options are in [references/backend-options.md](references/backend-options.md).

### Shrink the proof context

- **Hide quantifiers in predicates.** Every quantifier in a contract, invariant or assertion joins the context of every later query. Wrapped in a predicate it is invisible until unfolded. This holds for quantified permissions (the most expensive obligations in practice, especially when several footprints might overlap) and for pure quantified facts alike.
- **Keep predicates folded.** Hold them folded in contracts and loop invariants; unfold briefly around the statements that need the contents, and read values with `Unfolding(P(x), e)`. An unfolded predicate costs as much as no predicate.
- **Heap facts behind one predicate, read through accessors.** Keep a structure's permissions and invariants in one predicate, and read them through pure accessor functions that take the predicate. State contracts as relations over the accessors rather than as quantifiers over fields: the predicate is one heap chunk, while a quantified field access is re-justified on every path of every check that mentions it.
- **Make heavy pure functions `@Opaque`.** Every ordinary pure function body becomes a global axiom that the solver chases wherever the function appears, so wrapping a heavy condition in a pure function hides nothing. Mark large or widely used definitions `@Opaque`, put what callers routinely need in the postcondition, and `Reveal(f(x))` only inside the few lemmas that need the body. Revealing inside a hot loop puts the expensive definition straight back into the context it was hidden from.
- **Quantified proof steps persist.** A quantified assertion or invariant stays in the context for the rest of the method. Establish such facts inside a lemma and let only its postcondition reach the caller.
- **Move proof steps into lemmas.** A lemma (`@Ghost` function with `Requires(MustTerminate(...))`) is verified once, with exactly its precondition as context, and the caller receives only its postcondition.
- **Split large methods**; extract inner loops into helper methods with their own contracts.

### Avoid expensive terms

- **Recursive or pointwise instead of sliced.** A pure function whose body slices a sequence (`s.take(i)`, `s.drop(i)`) puts nested take/drop terms into every obligation of every caller; these are among the most expensive terms Z3 handles. Define the property recursively or pointwise over indices, and derive slice equalities inside lemmas where a caller needs them. A recursive definition also needs no trigger, unlike a quantified one.
- **Terms persist, assertions do not.** A cheap-looking assertion that introduces a single expensive term (one slice, one `Old(e)` over a container) makes every later obligation more expensive, even though the assertion itself verifies in milliseconds.
- **One heap per contract.** Phrase postconditions against the current state. Every `Old(e)` equality over a container or abstraction puts two families of terms plus the bridge between them into each obligation. Read-only state framed by a fractional permission needs no `Old(e)` clause at all.
- **Ghost accumulators in loop invariants.** An invariant that pins part of a sequence with a slice re-derives the slice in every iteration. Track a ghost sequence of what was added and state a whole-sequence equality instead; it is also the stronger invariant.
- **Keep non-linear arithmetic in small lemmas**, away from the main proof.

### Triggers

Every instantiation adds terms to every later query. These rules keep quantifiers from instantiating more than the goal needs. (A quantifier that instantiates *too little* is a missing fact: `handling-verification-errors`.)

- Give every quantifier an explicit trigger: the most restrictive terms that still fire (trigger rules in the `nagini-language` skill). Collapse nested quantifiers over independent variables into one (`Forall2(...)`…`Forall6(...)`) with a joint trigger.
- **Matching loops consume any budget.** If instantiating the body creates a new term that matches the trigger again (typically `a[i + 1]` in a body triggered on `a[i]`), the solver chains instantiations forever. Quantify over the pair instead, so the body creates no new index term. More budget never helps.
- **Keep arithmetic out of triggers.** Name the arithmetic subterm with a ghost variable and trigger on the name; arithmetic in the body is fine.
- **Do not "repair" a bad trigger with a permissive one.** A pattern that matches nearly everything was measured slower than the broken one it replaced. A trigger the verifier rejects is a diagnosis: the quantifier fires on something other than what you intended.

### Cut symbolic paths

- **Split branchy predicates.** A predicate body with N conditional conjuncts (`Implies(c, e)` guarding permissions) forks up to 2^N paths at *every* unfold site, however fast the predicate verifies on its own. Move each guarded part into its own predicate, unfolded on demand.
- **Split long `elif` chains** across helper functions; a many-branch body can fail its postcondition as a hard incompleteness, not only as a timeout.
- **One lemma per disjunct.** A disjunctive precondition (A or B) forces the solver to connect both disjuncts to the path condition at once, with no branch to take. Split it into one lemma per disjunct, selected at the call site by a branch on the discriminating condition. Measure it: the extra branch can cost more elsewhere than it saves.
- **No existential quantifiers in specifications.** Replace `Exists(...)` with an explicit witness: a ghost variable or a pure function that returns it.

### Backend options

Silicon's path-joining and heap algorithms can be changed via `viper_args` on the verify call. They are cheap to try, but their effect differs from member to member and some trade completeness for speed. Read [references/backend-options.md](references/backend-options.md) before using them.

## Things that do not work

- **Adding assertions to "help" a solver that is out of time.** Each intermediate assertion is one more query against the same budget. Decomposition helps when a fact is missing, and hurts when the budget is.
- **Restating the whole state as breadcrumb assertions.** Useful breadcrumbs name one small fact (a neighbour, an index). Wholesale restatements of an abstraction cost more than they save.
- **Reordering heap-independent ghost code.** Moving assertions that mention no heap location before or after field writes changes neither their goal nor (measurably) their cost. Order ghost code for readability. Placement does matter across loops, calls and unfolds, and for heap-dependent facts.
- **Choosing a cheaper heap algorithm before the member verifies.** Greedy heap reasoning is incomplete under disjunctive aliasing, so you cannot tell a spurious failure from a real one.
- **Weakening a contract to save time.** Measured several times: the stronger, well-shaped specification verified faster than the weaker one.

## While iterating

- **Termination last.** Comment out termination measures (`Decreases(...)`/`MustTerminate(...)`) and get partial correctness first; restore them once the functional proof passes.
- **Re-measure after every change** and revert what did not win.

## References

- [references/diagnosis.md](references/diagnosis.md): measuring and isolating, reading timing and timeout payloads, bisecting with `Assert(False)`, separating paths from context, timeouts vs. false properties, divergence, and instantiation profiling. Read when step 2 is not obvious.
- [references/fix-catalog.md](references/fix-catalog.md): worked Nagini examples for the fix catalog. Read before applying a fix you have not used before.
- [references/backend-options.md](references/backend-options.md): Silicon path-joining and heap options, how to set them in Nagini, measured effects and pitfalls.
