# Reviewing Nagini code: checklist

Work through the checks in order: they are sorted by how much damage the problem does. Each refers to the principle in `SKILL.md`; this file is the scan list. Report only what you find.

Contents:
- [Correctness and soundness](#correctness-and-soundness)
- [Contract design](#contract-design)
- [Style and conventions](#style-and-conventions)
- [What not to flag](#what-not-to-flag)

## Correctness and soundness

**1. Trusted code and assumptions.** Trusted code (`@ContractOnly` bodies) is taken on faith. Every one must be deliberate and easy to find, and its contract must be checked as carefully as any proof, since nothing else checks it. A change that adds one deserves an explicit note in the review. A cut left over from debugging (`Assert(False)`) is a finding.

**2. Contracts callers cannot use.** Every name a public contract mentions must be visible to the callers that establish or use it. The same holds for a contract that unfolds a predicate whose body mentions private fields, and for a precondition no caller can establish. The fix for a clause that names a private field is a visible pure function that says the same thing, **not** deleting the clause: a fact invisible to clients can still be one the verifier needs.

**3. Missing frame conditions.** The contract takes permission to a location and says nothing about its value afterwards, so callers lose everything they knew about it.

```python
# ✗ takes c.val but does not say it is unchanged
def bump(c: Counter) -> None:
    Requires(Acc(c.val) and Acc(c.cnt))
    Ensures(Acc(c.val) and Acc(c.cnt) and c.cnt == Old(c.cnt) + 1)

# ✓ takes only what it writes
def bump(c: Counter) -> None:
    Requires(Acc(c.cnt))
    Ensures(Acc(c.cnt) and c.cnt == Old(c.cnt) + 1)
```

**4. Incomplete postconditions.** A result that is only bounded (`>= 0`) where it could be characterized; a branch or early return whose outcome is not described; a sort that is not also a permutation. See `references/patterns.md`.

## Contract design

**5. Read-only code that takes full permission.** A non-pure function or method that takes the full permission but never writes through it, and calls nothing that does. Suggest a fraction (a named amount for ordinary APIs, a parameter when the amount must vary). Be honest about the cost: the amount then appears at every fold, unfold and unfolding in the body, so propose it for functions that are part of an API, not for a private helper with one caller. When the fix also removes a now-redundant "nothing changed" postcondition, check that no other clause relied on it for well-formedness (e.g. a postcondition indexing the post-state abstraction at a pre-state position should index the pre-state one instead).

**6. Permission amounts in pure functions.** Any positive amount behaves the same, so a specific fraction misleads readers.

```python
# ✗
@Pure
def has_next(c: Counter) -> bool:
    Requires(Acc(c.f, 1/2) and Acc(c.max, 1/2))
    return c.f < c.max

# ✓
@Pure
def has_next(c: Counter) -> bool:
    Requires(Acc(c.f) and Acc(c.max))
    return c.f < c.max
```

**7. Property functions that take permissions.** A pure function whose arguments are already mathematical values requires permissions, or a property function works on the heap where it could work on the abstraction. Only abstraction functions, getters and representation invariants should touch the heap.

**8. Inert `Old(e)`.** Around a parameter, a local, a ghost value, a length of an immutable value or arithmetic over these, `Old(e)` changes nothing and signals a misunderstanding. Its argument must reach through the heap: a field, a dereference, an element of a heap container, an unfolding, or a pure function that takes permissions.

```python
Ensures(Result() == Old(n) + 1)              # ✗ n is a parameter
Ensures(self.count == Old(self.count) + n)   # ✓ reads the heap
```

**9. Readability.**
- `Unfolding(P(x), e)` in a contract where an accessor would say the same thing.
- A postcondition that restates a pure function's body.
- A termination measure that is a large arithmetic expression where a structure size or predicate instance would do.

## Style and conventions

Follow the project's existing conventions where they exist; the points below are the common defaults.

- **Contract block** at the start of the body, in the order `Requires`, `Decreases`, `Ensures`, `Exsures`; in `__init__`, field assignments come before the `Ensures` clauses.
- **Type annotations** on every parameter and return value; Nagini relies on them.
- **Ghost code is marked**: lemmas and functions over ghost values carry `@Ghost`; a lemma is a `@Ghost` function, not an ordinary one.
- **Lemmas named after the fact they establish** (`lemma_sorted_insert`), and kept together where the project keeps its proof code.

Raise a cosmetic point once per file, not once per occurrence, and not at all while the author is mid-proof: re-verifying to land a whitespace change is a bad trade.

## What not to flag

- **Proof structure**: assertions, fold/unfold placement, lemma calls, ghost variables. Whether a step is needed is for the verifier to decide; guessing wrong costs the author a re-verification cycle.
- **A precondition that looks like it belongs in the body.** Check first whether it makes a later clause well-defined (gives the permission or the bound another clause reads). A contract is checked independently of the body, so an assertion inside the body would come too late.
- **Working termination measures** that are merely unusual.
- **Generic verification advice** that does not point at a concrete line.
