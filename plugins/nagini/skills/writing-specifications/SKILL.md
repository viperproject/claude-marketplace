---
name: writing-specifications
description: Design and review Nagini specifications - the contracts of functions and methods, and the predicates and pure functions they are written in. Covers choosing an abstract model, abstraction functions, predicate design, permission amounts (read vs. write, fractions, framing), contract completeness, frame conditions, `old`, and termination measures, plus a review workflow. Use when writing or adding Nagini specifications, designing predicates or pure functions, deciding what a contract should say or how much permission it should take, and when reviewing, critiquing or cleaning up existing Nagini code and contracts.
---

# Writing Nagini specifications

A specification is the **contracts** (preconditions and postconditions) of functions and methods, together with the **vocabulary** they are written in: predicates and pure functions. Loop invariants, lemmas and intermediate assertions are not specification; they are the proof of the implementation (see the `handling-verification-errors` skill for writing them in response to failures).

A good specification has two parts:

- a **vocabulary** that makes reasoning easy: a mathematical model of each data structure, predicates that own its memory, and pure functions that state properties over the model;
- **strong, complete contracts** written in that vocabulary, which say everything a caller needs and demand nothing a caller cannot give.

The shape of the specification also decides most of the verification cost; the `improving-performance` skill lists the cheap shapes. Consult it while designing the vocabulary, not after verification has become slow.

## Workflow

1. **Choose the abstract model** of every data structure: the mathematical value (sequence, set, multiset, map, integer) the contracts will talk about.
2. **Define the footprint**: which predicate owns which memory, and the abstraction function that maps it to the model.
3. **State the properties** as pure functions over the model.
4. **Write each contract** in terms of that vocabulary, then check it against the [completeness checklist](#completeness-checklist).
5. **Verify.** Failures go to `handling-verification-errors`, slow or timed-out runs to `improving-performance`. Never weaken a contract to make verification pass; a correct-looking contract that fails usually lacks a proof step, not a weaker statement.

## Vocabulary

### Abstract model and abstraction functions

Reason about mathematical values, not heap structures. A linked list is specified as a sequence, a set-like container as a set or multiset, a counter as an integer.

- Map each heap structure to its model with an **abstraction function**: a pure function that takes the predicate owning the structure and returns the model. Use the built-in conversions where they exist (`ToSeq(xs)` for lists, sets and dicts); do not rewrite them.
- State every remaining property over the model, never over the heap. Contracts then read as mathematics, and proofs about the model need no permission reasoning.

### Pure functions over mathematical values take no permissions

The abstraction function is the **only** place where heap and model meet, so it is the only pure function that should require permissions. A property function whose arguments are already mathematical values (sequences, sets, integers, algebraic data types) must not take permissions: requiring them forces every caller, including other specifications and lemma statements, to hold and thread those resources.

```python
# Resource-free property over the model
@Ghost
@Pure
def is_sorted(s: PSeq[int]) -> bool:
    return Forall2(int, int, lambda i, j: (
        Implies(0 <= i and i < j and j < len(s), s[i] <= s[j]), [[s[i], s[j]]]))

# Contracts combine the two: the abstraction (ToSeq) at the boundary, the property over its result
def insert_sorted(xs: List[int], x: int) -> None:
    Requires(Acc(list_pred(xs)) and is_sorted(ToSeq(xs)))
    Ensures(Acc(list_pred(xs)) and is_sorted(ToSeq(xs)))
```

Other legitimate exceptions are getters that read a field, and functions that define properties of the representation itself (e.g. a structure invariant that must be stated over the heap).

### Predicates

A predicate bundles the permissions of a data structure, optionally with its structure invariant. Two designs:

- **Permissions only**, with every functional property stated over the model by pure functions. Usually the easier one.
- **Permissions plus invariant** (e.g. a sorted-list predicate that also contains sortedness). Use it when the invariant must hold at every call boundary and nobody should be able to break it.

Decide once where each structure invariant lives (in the predicate, or over the model) instead of repeating it in every contract. With built-in containers that come with their own predicates and abstractions, you usually need no predicate of your own.

Keep a structure's permissions behind **one** predicate and read it through pure **accessor** functions that take the predicate. Contracts then mention the predicate and accessors, never `Unfolding(P(x), e)`: an unfolding in a contract sends the reader into the predicate body to find out what the clause says, and it breaks as soon as the predicate's body changes.

### Prefer what exists

Use the built-in operations and their verified contracts (length, membership, sequence and set operations, and the built-in functions with verified contracts listed in `nagini-language`) instead of writing custom pure functions that duplicate them. When callers mostly need a few consequences of a large definition, make it `@Opaque` and state those consequences in its postcondition (see `improving-performance`).

## Permissions

### Permissions are conserved

Each heap location has exactly one full permission in the whole program, split among callers, callees, loop invariants and folded predicates. Design the flow explicitly: where each share sits before a call, during it, and after. Amounts must agree everywhere: a predicate body, the contracts that fold it, and the postconditions that return it. A design that needs more than one full permission to a location at some point cannot verify.

### Read-only code asks for a fraction

A full permission (`Acc(x.f)`, or a bare predicate instance) is only for code that writes. A function or method that only reads should take a **fraction** (`Acc(x.f, 1/2)`). Asking for everything costs the callers, not the author:

- **Callers holding only a fraction cannot call it at all**, so the read-only function is unreachable from exactly the read-only contexts it was meant for.
- **Callers lose framing.** A caller that keeps a positive share across the call knows, for free, that nothing under that share changed. A caller that handed over everything knows only what the postcondition spells out, which is why over-permissioned contracts grow clauses whose only job is to say "and nothing else changed".
- **No concurrent readers.** Two threads cannot both hold the full permission.

Flag a non-pure function or method that takes full permission but neither writes through it nor calls anything that does. Getters, length and size queries, lookups, comparisons and serialization are the usual suspects.

### Choosing the amount

- **A fixed, named amount** for the ordinary read-only API. Read-only functions then pass the same amount through to each other with no arithmetic. The caller must keep a positive remainder to frame: if it hands over everything it holds, it learns nothing about the location after the call. So a function that calls another read-only function must hold more than it passes on.
- **A permission parameter** (an `int` denominator parameter `d >= 1`, used as `Acc(x.f, 1/d)`) when the amount genuinely varies: splitting a share further (e.g. among threads), or an API that must return exactly the caller's own amount. It costs an extra argument at every call site.

### Pure functions ignore permission amounts

A pure function never modifies the heap and implicitly returns what it received, so the amount in its precondition carries no meaning: any positive amount behaves the same. Write the plain form (`Acc(x.f)`, or the bare predicate) in pure functions; a specific fraction there states a constraint that is not enforced and misleads readers.

## Contracts

### Completeness checklist

For every function or method:

- **Result**: fully characterized, not just bounded: `Result()` equals an expression over the inputs.
- **Functional property**: the key algorithmic property (see [references/patterns.md](references/patterns.md) for search, sort and container operations).
- **All outcomes**: every branch and early return is covered, not only the common path.
- **Frame**: everything the contract takes permission to is characterized afterwards (next section).
- **Permissions returned**: everything taken is given back, unless it is deliberately consumed.
- **Callable**: no precondition so strong that no caller can establish it. Check by verifying a call site.
- **Termination**: a measure where the frontend requires or the project expects one ([Termination measures](#termination-measures)).
- **Well-formed by construction**: every clause is defined under the clauses before it (permission before a field read, a bound before an index).

For larger programs, separate the contract into two layers: a **memory-safety layer** that makes calls admissible (permissions, structure predicates, lengths, index ranges, non-null references, non-zero divisors) and a **functional layer** that characterizes the result.

### Frame conditions

A call havocs every location the callee takes permission to, even the ones its body never touches. After the call, the caller knows only what the postcondition states. So the postcondition must characterize **every** location the contract takes, in particular what is preserved:

- a field: `Ensures(self.f == Old(self.f))`;
- reference identity: a reference-typed field can be re-pointed, so state `Ensures(self.child is Old(self.child))`, not only value equality;
- container contents: preserving permission preserves nothing about the values; state `Ensures(ToSeq(self.xs) == Old(ToSeq(self.xs)))` next to `Acc(list_pred(self.xs))`;
- predicate-owned state: preserve the abstraction, e.g. `Ensures(elems(self) == Old(elems(self)))`.

Better still, **do not take what you do not use**: a function or method that only increments one field should require permission to that field alone. And a location the caller passes only a fraction of is framed automatically: its value cannot change, so no `Old(e)` equality is needed. Facts about it may still need restating in the postcondition when another postcondition clause depends on them (e.g. a bound that a pure function in the postcondition requires).

### `Old(e)` applies to heap-dependent expressions only

`Old(e)` evaluates its argument in the pre-state, which only matters if the argument reads the heap: a field, a dereference, an element of a heap-allocated container, an unfolding, or a pure function that takes permissions. Around a parameter, a local, a ghost value or arithmetic over these it is inert, and it signals that the author believed something was changing when it was not. Treat it as a mistake.

### Keep contracts readable

- State postconditions through accessors and abstraction functions, not through unfoldings of predicate bodies.
- Do not restate a pure function's body as its postcondition; the verifier already knows the body, and the duplicate turns every refactoring of the body into a contract change.
- Every name a public contract mentions (predicates, pure functions, fields, constants) must be visible to the callers that have to establish or use it.

### Abstract types

For a base class whose methods are overridden, consider a `@Pure` abstraction method that describes the object's state, and state the other methods' contracts through it. Subclasses then specify what they compute by defining one function, and clients reason against a stable mathematical description.

Worth it when contracts leak implementation detail or different implementations got incompatible-looking contracts; not for a single method with an already crisp contract.

## Termination measures

`@Pure` functions take `Decreases(measure)`; methods and loops take `MustTerminate(measure)`, and ghost methods always need one. Every caller's `MustTerminate` measure must strictly exceed its callees', so plan measures top-down along the call chains and leave **generous slack**: a tight measure forces bumps through every caller as soon as a helper or lemma call is added. For a non-recursive method pick a comfortably large constant; for a recursive one, a large constant plus a multiple of the structural size (`10 + 2 * size`, not `1 + size`).

There is no tuple measure. To encode a lexicographic order `(a, b)`:

- if `b` has a proven bound `0 <= b < B` with `B` fixed across the recursion, use `a * B + b` (if `B` varies, the product becomes nonlinear and may not verify);
- often simpler: one "remaining work" measure that decreases on every recursive edge, e.g. the number of unprocessed nodes.

Avoid threading an explicit fuel parameter as the measure: it must decrease on every recursive edge and burdens every caller with fuel-sufficiency arithmetic, where a size-based measure gives the same power.

## Reviewing existing code

When asked to review, critique or clean up Nagini code:

1. **Read whole files**, not only diffs: a contract only makes sense next to its declaration and its callers.
2. **Work through [references/review-checklist.md](references/review-checklist.md)** in order; it is sorted by how much damage each problem does.
3. **Report only real findings.** An empty review is a fine outcome; do not pad it with generic verification advice.
4. **Propose minimal diffs.** Every change costs the author a re-verification, and proofs are brittle. If a rewrite is large, say why it is worth it.
5. **Do not flag proof structure** (assertions, fold/unfold placement, lemma calls) unless it is provably dead: whether a proof step is needed is for the verifier to decide.

Group findings into **Correctness / soundness** (wrong, unsound, unusable by callers, or will not verify) and **Style** (verifies, but reads badly or over-constrains callers), each as `file:line — what — why — fix`.

## References

- [references/review-checklist.md](references/review-checklist.md): the ordered review checks with ✗/✓ examples, Nagini conventions, and what not to flag. Read when reviewing.
- [references/patterns.md](references/patterns.md): complete contracts for common cases (search, sort, container operations). Read when specifying one of them.
