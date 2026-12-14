# Reviewing Viper code: checklist

Work through the checks in order: they are sorted by how much damage the problem does. Each refers to the principle in `SKILL.md`; this file is the scan list. Report only what you find.

Contents:
- [Correctness and soundness](#correctness-and-soundness)
- [Contract design](#contract-design)
- [Style and conventions](#style-and-conventions)
- [What not to flag](#what-not-to-flag)

## Correctness and soundness

**1. Trusted code and assumptions.** Trusted code (body-less methods, `assume` and `inhale`) is taken on faith. Every one must be deliberate and easy to find, and its contract must be checked as carefully as any proof, since nothing else checks it. A change that adds one deserves an explicit note in the review. A cut left over from debugging (`assume false`) is a finding.

**2. Contracts callers cannot use.** Every name a public contract mentions must be visible to the callers that establish or use it. The same holds for a contract that unfolds a predicate whose body mentions private fields, and for a precondition no caller can establish. The fix for a clause that names a private field is a visible pure function that says the same thing, **not** deleting the clause: a fact invisible to clients can still be one the verifier needs.

**3. Missing frame conditions.** The contract takes permission to a location and says nothing about its value afterwards, so callers lose everything they knew about it.

```viper
// ✗ takes c.val but does not say it is unchanged
method bump(c: Ref)
  requires acc(c.val) && acc(c.cnt)
  ensures  acc(c.val) && acc(c.cnt) && c.cnt == old(c.cnt) + 1

// ✓ takes only what it writes
method bump(c: Ref)
  requires acc(c.cnt)
  ensures  acc(c.cnt) && c.cnt == old(c.cnt) + 1
```

**4. Incomplete postconditions.** A result that is only bounded (`>= 0`) where it could be characterized; a branch or early return whose outcome is not described; a sort that is not also a permutation. See `references/patterns.md`.

## Contract design

**5. Read-only code that takes full permission.** A non-pure method, function or predicate that takes the full permission but never writes through it, and calls nothing that does. Suggest a fraction (a named amount for ordinary APIs, a parameter when the amount must vary). Be honest about the cost: the amount then appears at every fold, unfold and unfolding in the body, so propose it for functions that are part of an API, not for a private helper with one caller. When the fix also removes a now-redundant "nothing changed" postcondition, check that no other clause relied on it for well-formedness (e.g. a postcondition indexing the post-state abstraction at a pre-state position should index the pre-state one instead).

**6. Permission amounts in pure functions.** Any positive amount behaves the same, so a specific fraction misleads readers.

```viper
// ✗ (Viper warns: the amount is treated like a wildcard)
function get(x: Ref): Int
  requires acc(x.f, 1/2)
{ x.f }

// ✓
function get(x: Ref): Int
  requires acc(x.f)
{ x.f }
```

**7. Property functions that take permissions.** A pure function whose arguments are already mathematical values requires permissions, or a property function works on the heap where it could work on the abstraction. Only abstraction functions, getters and representation invariants should touch the heap.

**8. Inert `old(e)`.** Around a parameter, a local, a ghost value, a length of an immutable value or arithmetic over these, `old(e)` changes nothing and signals a misunderstanding. Its argument must reach through the heap: a field, a dereference, an element of a heap container, an unfolding, or a pure function that takes permissions.

```viper
ensures res == old(n) + 1          // ✗ n is a parameter
ensures c.val == old(c.val) + n    // ✓ reads the heap
```

**9. Readability.**
- `unfolding P(x) in e` in a contract where an accessor would say the same thing.
- A postcondition that restates a pure function's body.
- A termination measure that is a large arithmetic expression where a structure size or predicate instance would do.

## Style and conventions

Follow the project's existing conventions where they exist; the points below are the common defaults.

- **One concern per declaration**: a predicate per data structure, an abstraction function per predicate, property functions over values.
- **Lemmas named after the fact they establish** (`lemmaSortedInsert`), and kept together where the project keeps its proof code.
- **Explicit triggers** on every quantifier, so instantiation does not depend on the verifier's choice.

Raise a cosmetic point once per file, not once per occurrence, and not at all while the author is mid-proof: re-verifying to land a whitespace change is a bad trade.

## What not to flag

- **Proof structure**: assertions, fold/unfold placement, lemma calls, ghost variables. Whether a step is needed is for the verifier to decide; guessing wrong costs the author a re-verification cycle.
- **A precondition that looks like it belongs in the body.** Check first whether it makes a later clause well-defined (gives the permission or the bound another clause reads). A contract is checked independently of the body, so an assertion inside the body would come too late.
- **Working termination measures** that are merely unusual.
- **Generic verification advice** that does not point at a concrete line.
