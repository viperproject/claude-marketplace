# Fix catalog: worked Nagini examples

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

## Hide quantified permissions in a predicate

Quantified permissions are the most expensive obligations in practice: to compute the permission held for a location covered by several quantified footprints, Z3 case-splits, in the worst case exponentially in the number of footprints that might provide it. Several footprints live at once (several buffers, several collections) is the typical trigger. A predicate keeps the footprint out of the context until it is unfolded:

```python
# Instead of repeating this in every contract and invariant:
#   Requires(Forall(items, lambda i: Acc(i.weight) and Acc(i.value) and i.weight > 0))
@Predicate
def items_ok(items: List[Item]) -> bool:
    return (list_pred(items) and
            Forall(items, lambda i: Acc(i.weight) and Acc(i.value) and i.weight > 0))
```

Contracts then mention only `items_ok(items)`. Read values through `Unfolding(items_ok(items), ...)` or through `@Pure` accessors that take the predicate, and `Unfold`/`Fold` only around the statements that write.

If the footprint is already behind a predicate, check that the predicate is not held **unfolded** across long stretches of a body or across a loop: an unfolded predicate costs as much as no predicate.

## Opaque functions, revealed in lemmas

An ordinary pure function contributes an axiom `forall args :: f(args) == body` that the solver instantiates wherever `f` appears. Opaque functions contribute only their contract:

```python
@Pure
@Opaque
def heavy(xs: PSeq[int]) -> bool:
    Ensures(Implies(Result(), len(xs) > 0))   # what callers routinely need
    return ...                                # large definition

@Ghost
def lemma_heavy_head(xs: PSeq[int]) -> None:
    Requires(MustTerminate(1))
    Requires(heavy(xs))
    Ensures(xs[0] >= 0)
    Assert(Reveal(heavy(xs)))                 # the body is visible only here
```

`Reveal` is per application and unrolls one step: for a recursive function, each further level needs its own `Reveal`.

Callers call the lemma and receive only its postcondition. **Do not reveal inside a hot loop**: that puts the definition straight back into the context it was hidden from. In one measured case this was worse than never making the function opaque (24 min and an out-of-memory crash, against 24 min and a clean failure).

## Lemmas as context firewalls

A lemma (`@Ghost` function with `Requires(MustTerminate(...))`) is verified once, against exactly its precondition. Its caller receives only the postcondition, never the intermediate facts of its proof. Use one to:

- discharge a step that needs an unfolded predicate, a revealed function or a quantified fact, without that material entering the caller's context;
- replace a quantified assertion in a method body, which would otherwise stay in the context for the rest of the method;
- capture a step that is needed in several places, verified once.

A lemma verifies on its own in seconds, which also makes it a much faster loop than re-verifying the enclosing member.

## Recursive instead of sliced

A definition that slices a sequence puts nested take/drop terms into every obligation of every caller. These are among the most expensive terms Z3 handles, and the cost lands on the callers, so it does not show in the function's own timing.

```python
# Expensive: every caller's obligations carry take/drop terms
@Ghost
@Pure
def matches_at(q: PSeq[int], pat: PSeq[int], j: int) -> bool:
    Requires(0 <= j and j + len(pat) <= len(q))
    return q.drop(j).take(len(pat)) == pat

# Cheap: recursive range form, no slicing, and no trigger needed
@Ghost
@Pure
def matches_range(q: PSeq[int], pat: PSeq[int], j: int, k: int) -> bool:
    Requires(0 <= j and 0 <= k and k <= len(pat) and j + len(pat) <= len(q))
    Decreases(k)
    return k == 0 or (q[j + k - 1] == pat[k - 1] and matches_range(q, pat, j, k - 1))
```

Give callers lemmas whose contracts are pointwise, so slicing never enters their context. Both directions are usually needed: one from pointwise equality to the range form, and, for refutation (where a sequence disequality provides no witness index), one that takes the window and closes by contradiction through extensionality.

**The bridging trap.** A single ground assertion that relates a sliced term to an unsliced one verifies in seconds, and from that line on every obligation carries the slice terms. One such assertion took a search loop from 32 s to an out-of-memory crash of Z3 before anything else had changed. Bridge pointwise, inside a lemma.

## Ghost accumulators instead of sliced invariants

An invariant that pins a prefix or suffix of an abstraction with a slice re-derives the slice through the take/drop axioms in every iteration. Track a ghost sequence of what the loop added and state a whole-sequence equality:

```python
Invariant(elems(l) == es0 + added and len(added) == i)   # cheap
Invariant(elems(l).take(len(es0)) == es0)                # expensive
```

The accumulator form is also the *stronger* invariant: it names the new elements.

## Matching loops over neighbouring indices

A body that mentions a neighbouring index creates a fresh term that matches the trigger again, letting Z3 chain instantiations along the whole sequence. Quantify over the pair, so the body creates no new index term:

```python
# Matching loop: s[i + 1] matches the trigger s[i]
Forall(int, lambda i: (Implies(0 <= i and i < len(s) - 1, s[i] <= s[i + 1]), [[s[i]]]))

# No new index term
Forall2(int, int, lambda i, k: (Implies(0 <= i and k == i + 1 and k < len(s), s[i] <= s[k]), [[s[i], s[k]]]))
```

## Arithmetic in triggers

Arithmetic and boolean operators in trigger terms lead to unpredictable instantiation. Trigger on a term without arithmetic, such as the element of the other sequence, and keep the arithmetic in the body:

```python
# Arithmetic in the trigger
Forall(int, lambda k: (Implies(0 <= k and k < len(w), w[k] == s[lo + k]), [[s[lo + k]]]))

# Arithmetic only in the body
Forall(int, lambda k: (Implies(0 <= k and k < len(w), w[k] == s[lo + k]), [[w[k]]]))
```

`debug.viperExcerpt` on a failing diagnostic shows the trigger each quantifier actually ended up with.

Do not replace a rejected pattern with one that matches nearly everything. Measured: swapping an invalid pattern for a very permissive one took a package from verifying in 738 s to failing in 578 s; simply deleting the invalid pattern was better. A rejected trigger is a diagnosis: the quantifier fires on something other than what you intended.

## One lemma per disjunct

A disjunctive lemma precondition (A or B) gives the solver one goal and no branch to take: it must connect both disjuncts to the path condition at once. In one real proof, a single such clause was 65% of the package's entire prover time (5 queries, 321 s) and made run times bimodal (~330 s or ~750 s for identical source). Each disjunct on its own path is a one-step goal, so write one lemma per failure mode and select it with a branch on the discriminating condition:

```python
if h != expected_hash:
    lemma_extend_by_hash(...)     # arithmetic only
else:
    lemma_extend_by_window(...)   # the element-level argument
```

A branch added only for the proof must follow the ghost-code rules in the `nagini-language` skill.

Measure the result: in that same proof, the split fixed the hot query but made the member slower overall, because the extra branch multiplied the surrounding context. A disjunctive precondition is where to look first, not a guaranteed win.

## Establish facts before the branch that uses them

A lemma call at the end of a loop body re-establishes the invariant, but every branch *inside* the body ran without its fact. If an obligation inside a branch looks like it should follow from the invariant "one step later", move the lemma call above the branch. In one search loop this cost nothing and unblocked a proof that had been written off as too slow.
