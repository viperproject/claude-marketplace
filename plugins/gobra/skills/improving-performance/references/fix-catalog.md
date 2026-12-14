# Fix catalog: worked Gobra examples

Worked examples for the fix catalog in `SKILL.md`. Each fix is a change like any other: measure it on the isolated member and keep it only if it wins.

Contents:
- [Hide quantified permissions in a predicate](#hide-quantified-permissions-in-a-predicate)
- [Opaque functions, revealed in lemmas](#opaque-functions-revealed-in-lemmas)
- [Lemmas as context firewalls](#lemmas-as-context-firewalls)
- [Recursive instead of sliced](#recursive-instead-of-sliced)
- [Ghost accumulators instead of sliced invariants](#ghost-accumulators-instead-of-sliced-invariants)
- [Matching loops over neighbouring indices](#matching-loops-over-neighbouring-indices)
- [Arithmetic in triggers](#arithmetic-in-triggers)
- [One lemma per disjunct](#one-lemma-per-disjunct)
- [Establish facts before the branch that uses them](#establish-facts-before-the-branch-that-uses-them)
- [Gobra: slices and byte buffers](#gobra-slices-and-byte-buffers)

## Hide quantified permissions in a predicate

Quantified permissions are the most expensive obligations in practice: to compute the permission held for a location covered by several quantified footprints, Z3 case-splits, in the worst case exponentially in the number of footprints that might provide it. Several footprints live at once (several buffers, several collections) is the typical trigger. A predicate keeps the footprint out of the context until it is unfolded:

```go
// Instead of threading `forall i int :: 0 <= i && i < len(s) ==> acc(&s[i])`
// (i.e. acc(s)) through every contract that touches the slice:
pred Bytes(s []byte) {
    forall i int :: {&s[i]} 0 <= i && i < len(s) ==> acc(&s[i])
}
```

Contracts then mention only `Bytes(s)`; `unfold`/`fold` around the few statements that index the buffer. On byte-slice-heavy code this is the highest-value single change: inlining such a predicate (dropping its `fold`/`unfold`s) pushed a 45-minute verification past a 6-hour timeout.

If the footprint is already behind a predicate, check that the predicate is not held **unfolded** across long stretches of a body or across a loop: an unfolded predicate costs as much as no predicate.

## Opaque functions, revealed in lemmas

An ordinary pure function contributes an axiom `forall args :: f(args) == body` that the solver instantiates wherever `f` appears. Opaque functions contribute only their contract:

```go
ghost
ensures  res ==> len(xs) > 0      // what callers routinely need
decreases
opaque
pure func heavy(xs seq[int]) (res bool) { return /* large definition */ }

ghost
requires heavy(xs)
ensures  xs[0] >= 0
decreases
func lemmaHeavyHead(xs seq[int]) {
    assert reveal heavy(xs)       // the body is visible only here
}
```

At scale this is decisive: on a large Gobra project, removing all `opaque`/`reveal` annotations pushed verification past a 6-hour timeout.

Callers call the lemma and receive only its postcondition. **Do not reveal inside a hot loop**: that puts the definition straight back into the context it was hidden from. In one measured case this was worse than never making the function opaque (24 min and an out-of-memory crash, against 24 min and a clean failure).

## Lemmas as context firewalls

A lemma (`ghost` function with `requires`/`ensures` and `decreases`) is verified once, against exactly its precondition. Its caller receives only the postcondition, never the intermediate facts of its proof. Use one to:

- discharge a step that needs an unfolded predicate, a revealed function or a quantified fact, without that material entering the caller's context;
- replace a quantified assertion in a method body, which would otherwise stay in the context for the rest of the method;
- capture a step that is needed in several places, verified once.

A lemma verifies on its own in seconds, which also makes it a much faster loop than re-verifying the enclosing member.

### `outline` blocks

An `outline` block verifies a region of a method against its own contract and treats it as opaque where it occurs, without extracting a function; it shares the enclosing scope:

```go
requires Bytes(s)
ensures  Bytes(s)
ensures  /* functional spec of the block */
outline (
    unfold Bytes(s)
    // statements that read and modify the slice
    fold Bytes(s)
)
```

Its precondition prunes the context for the block, facts established inside do not leak out, and branching inside is hidden from the enclosing member. Use `before(x)` (not `old(x)`) for the pre-state of the block. No `return` inside, and no `break`/`continue` to a loop outside.

Measured speed-ups ranged from ~1.4x to slight slowdowns. The reliable win is elsewhere: **`outline` localizes errors and tames divergence.** A member that spins forever often terminates with a precise error once the suspect region is outlined. Many outlines are worth adding while proving and deleting once the member verifies.

**Prefer a ghost lemma whenever the block allows it.** It prunes the context identically, is reusable, and verifies on its own. The `return` restriction matters: in a loop that searches and returns on success, the branch that most needs a small context is the one with the `return`, which `outline` cannot cover. In one search loop, outlining the fall-through made the member verify in isolation but not in the package; moving the same contracts into one lemma per branch verified the package. Use `outline` when the block needs locals the rest of the function uses, or `before(x)`.

## Recursive instead of sliced

A definition that slices a sequence puts nested take/drop terms into every obligation of every caller. These are among the most expensive terms Z3 handles, and the cost lands on the callers, so it does not show in the function's own timing.

```go
// Expensive: every caller's obligations carry Seq_take/Seq_drop terms
pure func MatchesAt(q, pat seq[byte], j int) bool {
    return q[j : j+len(pat)] == pat
}

// Cheap: recursive range form, no slicing, and no trigger needed
pure func MatchesAtRange(q, pat seq[byte], j, k int) bool {
    return k == 0 ? true : (q[j+k-1] == pat[k-1] && MatchesAtRange(q, pat, j, k-1))
}
opaque pure func MatchesAt(q, pat seq[byte], j int) bool {
    return MatchesAtRange(q, pat, j, len(pat))
}
```
(Preconditions and `decreases` clauses omitted.)

Give callers lemmas whose contracts are pointwise, so slicing never enters their context. Both directions are usually needed: one from pointwise equality to the range form, and, for refutation (where a sequence disequality provides no witness index), one that takes the window and closes by contradiction through extensionality.

**The bridging trap.** A single ground assertion that relates a sliced term to an unsliced one verifies in seconds, and from that line on every obligation carries the slice terms. One such assertion took a search loop from 32 s to an out-of-memory crash of Z3 before anything else had changed. Bridge pointwise, inside a lemma.

## Ghost accumulators instead of sliced invariants

An invariant that pins a prefix or suffix of an abstraction with a slice re-derives the slice through the take/drop axioms in every iteration. Track a ghost sequence of what the loop added and state a whole-sequence equality:

```go
//@ invariant l.Es() == es0 ++ nes && len(nes) == len(oes0) - i   // cheap
//@ invariant l.Es()[:len(es0)] == es0                            // diverges
```

In `container/list` this substitution took `PushFrontList` from "did not terminate" to a whole-package run under four minutes.

The accumulator form is also the *stronger* invariant: it names the new elements.

## Matching loops over neighbouring indices

A body that mentions a neighbouring index creates a fresh term that matches the trigger again, letting Z3 chain instantiations along the whole sequence. Quantify over the pair, so the body creates no new index term:

```go
// Matching loop: es[i+1] matches the trigger es[i]
forall i int :: {es[i]} 0 <= i && i < len(es)-1 ==> es[i].next == es[i+1]

// No new index term
forall i, k int :: {es[i], es[k]} 0 <= i && k == i+1 && k < len(es) ==>
    es[i].next == es[k] && es[k].prev == es[i]
```

## Arithmetic in triggers

Silicon rejects patterns containing interpreted arithmetic, and Gobra does not tell you (see "Invalid triggers" in the diagnosis reference). Name the arithmetic subterm with a ghost variable, which fixes the pattern without touching the Go code:

```go
//@ ghost lo := i - n
//@ assert forall k int :: {&s[lo:i][k]} 0 <= k && k < n ==> &s[lo:i][k] == &s[lo+k]
```

`{&s[i-n:i][k]}` is invalid because the bound `i-n` is a subtraction inside the pattern; `{&s[lo:i][k]}` is legal, and `lo == i-n` links the two by congruence. Arithmetic in the body is unrestricted. A dummy pure function over the quantified variables used as the trigger also works, but prefer renaming: a helper only fires where you mention it, and terms Silicon generates internally will never mention it.

When one hypothesis serves two consumers that write the same term differently, give it both patterns as alternatives instead of duplicating the assertion: `assert forall k int :: {&s[lo:hi][k]} {other(k)} ...`.

Do not replace a rejected pattern with one that matches nearly everything. Measured: swapping an invalid pattern for a very permissive one took a package from verifying in 738 s to failing in 578 s; simply deleting the invalid pattern was better. A rejected trigger is a diagnosis: the quantifier fires on something other than what you intended.

## One lemma per disjunct

A disjunctive lemma precondition (A or B) gives the solver one goal and no branch to take: it must connect both disjuncts to the path condition at once. In one real proof, a single such clause was 65% of the package's entire prover time (5 queries, 321 s) and made run times bimodal (~330 s or ~750 s for identical source). Each disjunct on its own path is a one-step goal, so write one lemma per failure mode and select it with a branch on the discriminating condition:

```go
//@ ghost if h != hashsep {
//@     lemmaExtendByHash(...)     // arithmetic only, no slices
//@ } else {
//@     lemmaExtendByWindow(...)   // the byte-level argument
//@ }
```

Measure the result: in that same proof, the split fixed the hot query but made the member slower overall, because the extra branch multiplied the surrounding context. A disjunctive precondition is where to look first, not a guaranteed win.

## Establish facts before the branch that uses them

A lemma call at the end of a loop body re-establishes the invariant, but every branch *inside* the body ran without its fact. If an obligation inside a branch looks like it should follow from the invariant "one step later", move the lemma call above the branch. In one search loop this cost nothing and unblocked a proof that had been written off as too slow.

## Gobra: slices and byte buffers

In slice-heavy Go code these account for a large share of real-world slowness.

**Byte buffers.** Several live `[]byte` buffers with bare quantified permissions make every heap query consider how their footprints might overlap. Use a slice library that wraps the permissions in a predicate (e.g. `sl.Bytes(s, 0, len(s))`), folded almost all the time and unfolded only around the statements that index the buffer.

**Reslicing.** Verification often slows or hangs right after `x[a:b]`, because relating the new slice's elements to the original's requires quantifier reasoning that may not fire on its own. Add the breadcrumb right after the reslice:

```go
assert forall i int :: {&x[a:b][i]} 0 <= i && i < len(x[a:b]) ==> &x[a:b][i] == &x[a+i]
```

If a member slows down or diverges at a line with a subslice expression, suspect this first; adding the assertion is also the fix.

**Two window terms.** For a byte slice `s`, `seq(s[lo:hi])` (reslice, then convert) and `seq(s)[lo:hi]` (convert, then slice the sequence) denote the same bytes but cost very different amounts: the second is nested `Seq_take`/`Seq_drop`. The bridge `assert seq(s[lo:i]) == seq(s)[lo:i]` is the [bridging trap](#recursive-instead-of-sliced); bridge pointwise inside a lemma.

**Aliasing modes in loop invariants.** When a loop may walk its own receiver or another object (`other == l` vs. `other != l`), one invariant clause phrased over the walked object is cheap in one mode and expensive in the other, and the solver repeats the aliasing case split at every use. State each mode as its own clause, so each follows directly from a callee postcondition:

```go
//@ invariant i > 0 && other != l ==> e == oes0[i-1]              // frozen: index the snapshot
//@ invariant i > 0 && other == l ==> l.Es()[len(oes0)-1] == e    // aliased: a fixed index in l
```
