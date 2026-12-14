---
name: handling-verification-errors
description: Diagnose and fix Gobra verification failures. A systematic method - reduce the error to one failing assertion, probe which facts the verifier knows, find the missing step, and supply it with assertions or a lemma - plus recurring causes (missing frame conditions, weak loop invariants, permissions inside folded predicates, function unrolling, nonlinear arithmetic) and proof-technique templates. Use when Gobra reports a verification error (postcondition, precondition, assertion, loop invariant, permission, fold/unfold or well-formedness failure), when a proof will not go through, or when deciding how to prove a fact the verifier does not derive on its own.
---

# Handling Gobra verification errors

## Principles

- **Never act on a failure you do not understand.** Gather evidence with the techniques below first; a fix based on a guess is usually wrong and often makes the proof larger and slower.
- **Add only what the evidence shows is missing.** Each addition answers a located missing step; each new failure gets the same treatment.
- **Do not plan a whole proof up front** ("this needs induction, three cases and two lemmas"): that produces proof bloat. Let the verifier fail, then supply what it actually needs.
- **Never weaken or delete a contract to make verification pass.** If the specification is wrong, say so and fix it deliberately.

The verifier is strong: correct code with the right specification can practically always be verified. A correct-looking specification that fails usually lacks an intermediate assertion or lemma, not expressiveness. Sometimes, though, the state genuinely does not entail the fact: then no proof step helps, and the contracts or loop invariants have to change.

## Triage

Before debugging, check what kind of failure it is:

- **Timeout, out of memory, or verification that never finishes** → a performance problem: use the `improving-performance` skill first.
- **Syntax, type or translation error** → a language problem: the message names the construct; see `gobra-language`.
- **A verification error** (postcondition, precondition, assertion, invariant, permission, fold/unfold, well-formedness) → continue here.

## 1. Reduce the error to one failing assertion

- **Call fails**: assert each precondition of the callee separately, just before the call.
- **Loop invariant fails**: assert each invariant clause before the loop (not established) or at the end of the body (not preserved).
- **Postcondition fails**: assert it at the end of **each** branch and before **each** return. Do not assume which path is the problem.
- **Conjunctions**: split them. Several postconditions, invariant clauses or preconditions become one assertion each; `A && B` becomes two assertions.

Re-verify only the member you are working on (`gobra -i <package files> file.gobra@<line>`), not the whole package.

## 2. Find what the verifier is missing

Insert several probe assertions before the failing one and re-run. Each probe that passes is a fact the verifier knows; the first that fails pinpoints the missing step. **Often the probes are the fix**: an intermediate assertion gives the verifier the fact, or the term a quantifier needs to fire. Keep the ones that make the proof go through and stop there.

### Move the failing assertion backwards

Compute the weakest precondition over the preceding statement and assert that instead; repeat until the assertion passes (the problem is between the two positions) or reaches the start of the function or method (the precondition is too weak).

| Failing pattern | Assert instead, before the statement |
|---|---|
| `x = E` then `assert P` | `assert P[x := E]` |
| `if B {` … `assert P` | `assert B ==> P` before the `if` |
| `else {` … `assert P` | `assert !B ==> P` before the `if` |
| `assert P` after an `if`/`else` | `assert P` at the end of **each** branch |
| `assert A == C` across a call | `assert A == B`, the call, then `assert B == C` |
| `assert A ==> B` | `if A { assert B }` |
| `assert A && B` | `assert A` and `assert B` |
| `assert forall i :: 0 <= i && i <= m ==> P(i)` | the range `i < m`, plus `assert P(m)` separately |

### Probe specific facts

| Question | Probe |
|---|---|
| Field permission held? | `assert acc(&x.f)`, or `assert acc(&x.f, 1/2)` for a read share |
| Predicate held? | `assert P(x)` or `assert x.Mem()` |
| Value, bound, non-nil | `assert x.f == 42`, `assert x.f > 0`, `assert x != nil` |
| Aliasing | `assert x != y` |
| Sequence facts | `assert len(s) == n`, `assert s[i] == v`, `assert s[:i] == t`, `assert s[i:] == t`, `assert s ++ t == u`, `assert v elem s` |
| Slices | `assert seq(b) == s`, `assert len(b) == n` |

To probe a predicate's contents, unfold it, assert the individual parts and nested predicates, and fold it back. When a fold fails, assert each part of the predicate body separately (without unfolding) to find the missing one.

**Trace permissions** when a permission error is not obvious: list what the path acquires (preconditions, unfolds, allocations), what it gives away (folds, calls), and what it still needs (postconditions, remaining folds). Acquired minus given away must cover what is needed, for every location.

### How the verifier sees loops and calls

Most "obviously true" failures come from these two abstractions:

- **After a loop**, the verifier knows only the loop invariant and the negated loop condition. Everything else about variables and locations the loop modifies is forgotten. A variable updated in the loop and needed afterwards must be described by the invariant.
- **After a call**, the verifier knows only the callee's postcondition about every location the callee had permission to. A value not stated in the postcondition is unknown, even if the callee never touched it.

## 3. Recurring causes

- **Missing frame condition.** A fact about a field or container holds before a call and not after. The callee takes permission to it without saying it is unchanged. Fix the callee's contract: take only what it writes, or state what it preserves. This cannot be repaired at the call site.
- **Weak loop invariant.** The postcondition fails after a loop that looks right. The invariant does not describe the progress made so far (a partial sum, the processed prefix, the relation to the initial values). Assert the postcondition right after the loop, then strengthen the invariant until it passes.
- **Permission inside a folded predicate.** An access fails although "the permission is there": it is inside a predicate that has not been unfolded on this path, or it was given away by a fold or a call. Unfold, read through `unfolding P(x) in e`, or fix the contract that took it.
- **A quantifier that never fires.** A quantified fact is in scope, but the goal mentions no term that matches its trigger. Assert a fact that mentions the trigger terms, or state the needed instance as a ground fact.
- **Function unrolling.** The verifier unfolds a recursive pure function only once per application, so a concrete-value fact such as the value of a function at a specific argument fails. Assert the chain from the innermost value outwards, one unfolding per step:

```go
assert digits(1) == seq[int]{1}
assert digits(12) == seq[int]{2, 1}
assert digits(123) == seq[int]{3, 2, 1}
assert digits(1234) == seq[int]{4, 3, 2, 1}
```

  A long or repeated chain belongs in a lemma. Alternatively, a quantified assertion whose trigger is the function application and whose body applies the function (e.g. its own postcondition) lets the verifier unroll repeatedly; use it sparingly, because applied to unconstrained arguments it can unroll forever.
- **Nonlinear arithmetic.** A goal with products, `/` or `%` of variables is often not decided at all; more time never helps. Restate the proof with stepping stones: the division identity (`a == (a / d) * d + a % d`), polynomial identities (which the solver normalizes), and the bounded-multiple inference (`0 <= m * d < d` implies `m == 0`). Facts like `(k * d) / d == k` usually have to be derived through that chain, preferably in a small lemma.
- **Facts about a reslice.** After `x[a:b]`, the elements of the new slice are not immediately related to those of the original. Assert the correspondence right after the reslice: `assert forall i int :: {&x[a:b][i]} 0 <= i && i < len(x[a:b]) ==> &x[a:b][i] == &x[a+i]`.
- **Overflow checks** (with `--overflow`): each arithmetic operation on a sized integer must stay in range. Add the bounds as preconditions or invariants, and state mathematical properties over `integer` (see `writing-specifications`).

## 4. Minimal reproduction and lemmas

When inline probes do not close the gap, isolate the missing step:

1. **Build a candidate lemma** next to the failing function or method: a `ghost` function with `requires`/`ensures` and `decreases`. Its postcondition is the failing assertion; its preconditions are a **minimal** subset of the probes that pass at the failure site; its parameters are exactly the variables those mention; its body starts empty. Only use facts that you have asserted successfully at the failure site: if a fact you want fails there, it does not hold and is not a valid precondition.
2. **Verify the candidate alone** (`gobra -i <package files> file.gobra@<line>`). Its context is only its precondition, so it is a fast, focused loop. Probes apply to it exactly as to the original. When it needs real proof machinery, use `references/proof-techniques.md`.
3. **Read the outcome:**
   - *Verifies with an empty body*: the original context was missing nothing but a nudge, or was too large. Call the lemma at the failure site.
   - *Verifies with a few assertions*: try those assertions inline at the failure site. If that works, delete the lemma; otherwise keep it and call it.
   - *Needs induction, case analysis or unfolding*: keep it as a lemma and call it.

Design the lemma's contract for its call site. Take the caller's terms as parameters rather than baking in constants, so the postcondition lands on the caller's exact goal terms. A lemma that takes a predicate should take a **fraction** of it (or state that the abstraction is unchanged); otherwise the caller loses every fact about that structure across the call. Every heavy term the contract mentions is re-imported at each call site.

Before declaring a lemma unprovable, try at least two structurally different formulations: change the induction variable, generalize the statement (e.g. with an accumulator), or state it over one combined value instead of relating two.

## Dead ends

Report a dead end only when the steps above stop producing new evidence. Show the minimal failing snippet with everything you learned about what fails and why, and say whether the specification needs redesign, a proof technique is missing, or it looks like a Gobra limitation or bug.

## Symptom table

Assumes the failure is already reduced to one assertion.

| Symptom | Common causes | Fix |
|---|---|---|
| Postcondition might not hold | Invariant too weak after a loop; missing fold before returning; a callee's missing frame condition; an uncovered branch | Strengthen the invariant; fold; fix the callee's contract; assert per branch |
| Insufficient permission | Permission inside a folded predicate; given away by a fold or call; dropped by a loop invariant; never required | Unfold; fix the callee or the invariant; add it to the precondition |
| Fold might fail | A part of the predicate body (permission, nested predicate, value constraint) is not established | Assert each part of the body to find which |
| Unfold might fail | The predicate instance is not held here (never acquired, or already given away) | Trace where it went |
| Contract or predicate not well-formed | A clause reads a location before the clause that grants permission to it, or indexes without a bound | Reorder; add the permission or bound first |
| Invariant not established | False, or permissions absent, before the loop | Fix initialization, or the invariant |
| Invariant not preserved | The body does not re-establish it; the inductive step needs a lemma | Probe at the end of the body; add the step |
| Precondition of a call might not hold | The caller does not establish what the callee requires | Probe each precondition before the call |
| Method verifies, its caller fails | The postcondition is too weak for what callers need | Strengthen the postcondition |
| A fact holds before a call and not after | Missing frame condition in the callee | Fix the callee's contract |
| A goal relates a recursive function at different arguments | The verifier does not do induction | One recursive lemma call on the smaller structure |

## References

- [references/debugging-examples.md](references/debugging-examples.md): worked diagnose-probe-fix arcs in Gobra: a permission leak in a loop, a weak loop invariant, a missing frame condition.
- [references/proof-techniques.md](references/proof-techniques.md): templates for lemma bodies (structural induction, case analysis, chaining, loop-based universal proofs) and a catalog of common lemma kinds. Read when a lemma needs real proof machinery.
