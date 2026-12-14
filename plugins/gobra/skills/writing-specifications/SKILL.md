---
name: writing-specifications
description: Design and review Gobra specifications - the contracts of functions and methods, and the predicates and pure functions they are written in. Covers choosing an abstract model, abstraction functions, predicate design, permission amounts (read vs. write, fractions, framing), contract completeness, frame conditions, `old`, and termination measures, plus a review workflow. Use when writing or adding Gobra specifications, designing predicates or pure functions, deciding what a contract should say or how much permission it should take, and when reviewing, critiquing or cleaning up existing Gobra code and contracts.
---

# Writing Gobra specifications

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

- Map each heap structure to its model with an **abstraction function**: a pure function that takes the predicate owning the structure and returns the model. Use the built-in conversions where they exist (`seq(s)` for slices); do not rewrite them.
- State every remaining property over the model, never over the heap. Contracts then read as mathematics, and proofs about the model need no permission reasoning.

### Pure functions over mathematical values take no permissions

The abstraction function is the **only** place where heap and model meet, so it is the only pure function that should require permissions. A property function whose arguments are already mathematical values (sequences, sets, integers, algebraic data types) must not take permissions: requiring them forces every caller, including other specifications and lemma statements, to hold and thread those resources.

```go
// ✗ the property function takes the resources itself, so every caller must thread them
ghost
requires forall i int :: {&b[i]} 0 <= i && i < len(b) ==> acc(&b[i])
decreases
pure func SortedSlice(b []int) bool

// ✓ abstraction at the boundary (seq(b)), the property over the model
ghost
decreases
pure func Sorted(s seq[int]) bool {
	return forall i, j int :: {s[i], s[j]} 0 <= i && i < j && j < len(s) ==> s[i] <= s[j]
}

preserves acc(b)
requires  Sorted(seq(b))
ensures   Sorted(seq(b))
func Insert(b []int, x int)
```

Other legitimate exceptions are getters that read a field, and functions that define properties of the representation itself (e.g. a structure invariant that must be stated over the heap).

### Predicates

A predicate bundles the permissions of a data structure, optionally with its structure invariant. Two designs:

- **Permissions only**, with every functional property stated over the model by pure functions. Usually the easier one.
- **Permissions plus invariant** (e.g. a sorted-list predicate that also contains sortedness). Use it when the invariant must hold at every call boundary and nobody should be able to break it.

Decide once where each structure invariant lives (in the predicate, or over the model) instead of repeating it in every contract. With built-in containers that come with their own predicates and abstractions, you usually need no predicate of your own.

Keep a structure's permissions behind **one** predicate and read it through pure **accessor** functions that take the predicate. Contracts then mention the predicate and accessors, never `unfolding P(x) in e`: an unfolding in a contract sends the reader into the predicate body to find out what the clause says, and it breaks as soon as the predicate's body changes.

### Prefer what exists

Use the built-in operations and their verified contracts (length, membership, sequence and set operations) instead of writing custom pure functions that duplicate them. When callers mostly need a few consequences of a large definition, make it `opaque` and state those consequences in its postcondition (see `improving-performance`).

## Permissions

### Permissions are conserved

Each heap location has exactly one full permission in the whole program, split among callers, callees, loop invariants and folded predicates. Design the flow explicitly: where each share sits before a call, during it, and after. Amounts must agree everywhere: a predicate body, the contracts that fold it, and the postconditions that return it. A design that needs more than one full permission to a location at some point cannot verify.

### Read-only code asks for a fraction

A full permission (`acc(&x.f)`, or a bare predicate instance) is only for code that writes. A function or method that only reads should take a **fraction** (`acc(&x.f, 1/2)`). Asking for everything costs the callers, not the author:

- **Callers holding only a fraction cannot call it at all**, so the read-only function is unreachable from exactly the read-only contexts it was meant for.
- **Callers lose framing.** A caller that keeps a positive share across the call knows, for free, that nothing under that share changed. A caller that handed over everything knows only what the postcondition spells out, which is why over-permissioned contracts grow clauses whose only job is to say "and nothing else changed".
- **No concurrent readers.** Two threads cannot both hold the full permission.

Flag a non-pure function or method that takes full permission but neither writes through it nor calls anything that does. Getters, length and size queries, lookups, comparisons and serialization are the usual suspects.

### Choosing the amount

- **A fixed, named amount** for the ordinary read-only API (e.g. a package-level `ghost const R perm = 1/1000`, used as `acc(l.Mem(), R)`). Read-only functions then pass the same amount through to each other with no arithmetic. The caller must keep a positive remainder to frame: if it hands over everything it holds, it learns nothing about the location after the call. So a function that calls another read-only function must hold more than it passes on.
- **A permission parameter** (a `ghost p perm` parameter with `requires p > 0`) when the amount genuinely varies: splitting a share further (e.g. among threads), or an API that must return exactly the caller's own amount. It costs an extra argument at every call site.
- **Not a wildcard** (`acc(&x.f, _)`). The amount returned is *some* positive amount, not the one handed over, so a caller can never reassemble its full permission and write again:

```go
preserves acc(p, _)
ensures   s == p.left + p.right
func (p *pair) sum() (s int)

func client() {
	p := &pair{3, 5}
	res := p.sum()
	p.left = res // Permission to p.left might not suffice.
}
```

### Pure functions ignore permission amounts

A pure function never modifies the heap and implicitly returns what it received, so the amount in its precondition carries no meaning: any positive amount behaves the same. Write the plain form (`acc(&x.f)`, or the bare predicate) in pure functions, including inside `unfolding P(x) in e`; a specific fraction there states a constraint that is not enforced and misleads readers.

## Contracts

### Completeness checklist

For every function or method:

- **Result**: fully characterized, not just bounded: the named result (e.g. `res`) equals an expression over the inputs.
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

- a field: `ensures c.val == old(c.val)`;
- slice contents: `ensures seq(s) == old(seq(s))`;
- predicate-owned state: preserve the abstraction, e.g. `ensures l.View() == old(l.View())`.

Better still, **do not take what you do not use**: a function or method that only increments one field should require permission to that field alone. And a location the caller passes only a fraction of is framed automatically: its value cannot change, so no `old(e)` equality is needed. Facts about it may still need restating in the postcondition when another postcondition clause depends on them (e.g. a bound that a pure function in the postcondition requires).

### `old(e)` applies to heap-dependent expressions only

`old(e)` evaluates its argument in the pre-state, which only matters if the argument reads the heap: a field, a dereference, an element of a heap-allocated container, an unfolding, or a pure function that takes permissions. Around a parameter, a local, a ghost value or arithmetic over these it is inert, and it signals that the author believed something was changing when it was not. Treat it as a mistake.

### Keep contracts readable

- State postconditions through accessors and abstraction functions, not through unfoldings of predicate bodies.
- Do not restate a pure function's body as its postcondition; the verifier already knows the body, and the duplicate turns every refactoring of the body into a contract change.
- Use `preserves P` for a resource that is borrowed, rather than the same `P` in both `requires` and `ensures`.
- Every name a public contract mentions (predicates, pure functions, fields, constants) must be visible to the callers that have to establish or use it.

### Sized integers

When a contract states a mathematical property of sized integers (`int32`, `uint64`, ...), state it over the unbounded `integer` type: `ensures integer(res) == 2 * integer(x)`. Convert the **operands**, not the expression: `integer(a + b)` still computes `a + b` at the sized type, `integer(a) + integer(b)` does not. With `--overflow`, the body may still need bounds for its own arithmetic; the contract should not be the reason they exist.

### Abstract types

For an interface with non-ghost methods, consider a pure ghost method that describes the interface's state, and state every other method's contract through it. Implementations then specify what they compute by defining one function, and clients reason against a stable mathematical description:

```go
type Buffer interface {
	pred Mem()

	ghost
	requires Mem()
	decreases
	pure Abs() (ghost res seq[byte])

	requires Mem()
	ensures  Mem() && Abs() == old(Abs()) ++ seq[byte]{b}
	Write(b byte)
}
```

Worth it when contracts leak implementation detail or different implementations got incompatible-looking contracts; not for a single method with an already crisp contract.

## Termination measures

Pure and ghost functions need `decreases`; give methods and loops a measure too where termination is required. Use a predicate instance (`decreases lst(n)`) for recursion over a data structure, and a tuple (`decreases a, b`) for a lexicographic order. Prefer one simple measure, such as the size of the structure or the remaining work, over a large arithmetic expression.

Avoid threading an explicit fuel parameter as the measure: it must decrease on every recursive edge and burdens every caller with fuel-sufficiency arithmetic, where a size-based measure gives the same power.

## Reviewing existing code

When asked to review, critique or clean up Gobra code:

1. **Read whole files**, not only diffs: a contract only makes sense next to its declaration and its callers.
2. **Work through [references/review-checklist.md](references/review-checklist.md)** in order; it is sorted by how much damage each problem does.
3. **Report only real findings.** An empty review is a fine outcome; do not pad it with generic verification advice.
4. **Propose minimal diffs.** Every change costs the author a re-verification, and proofs are brittle. If a rewrite is large, say why it is worth it.
5. **Do not flag proof structure** (assertions, fold/unfold placement, lemma calls) unless it is provably dead: whether a proof step is needed is for the verifier to decide.

Group findings into **Correctness / soundness** (wrong, unsound, unusable by callers, or will not verify) and **Style** (verifies, but reads badly or over-constrains callers), each as `file:line — what — why — fix`.

## References

- [references/review-checklist.md](references/review-checklist.md): the ordered review checks with ✗/✓ examples, Gobra conventions, and what not to flag. Read when reviewing.
- [references/patterns.md](references/patterns.md): complete contracts for common cases (search, sort, container operations). Read when specifying one of them.
