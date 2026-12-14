# Proof techniques in Nagini

Templates for lemma bodies, and a catalog of the lemma kinds that come up most. A lemma is a `@Ghost` function with `Requires(MustTerminate(...))`: its preconditions are the assumptions, its postcondition the conclusion, its body the proof.
The templates show the proof structure only; a real lemma also carries `@Ghost` and a termination measure (`Requires(MustTerminate(...))`, or `Decreases(...)` for a `@Ghost @Pure` lemma).

Contents:
- [Structural induction](#structural-induction)
- [Case analysis](#case-analysis)
- [Proof chaining](#proof-chaining)
- [Loop-based universal proofs](#loop-based-universal-proofs)
- [Lemma catalog](#lemma-catalog)

Lemmas that take a predicate below take a **fraction** of it and give it back. The caller keeps the rest, so everything it knew about the structure (its abstraction, its length) survives the call. A lemma that takes the whole predicate must instead state that the abstraction is unchanged, or the caller loses those facts.

The examples use this vocabulary:

```python
@Predicate
def lst(head: Optional[Node]) -> bool:
    return Implies(head is not None,
                   Acc(head.elem) and Acc(head.next) and lst(head.next))

# elems(head) -> PSeq[int], length(head) -> int, length_tr(head, acc) -> int and
# list_contains(head, v) -> bool are @Pure functions over lst, defined by recursion
# through Unfolding(lst(head), ...).
```

## Structural induction

Unfold to expose the structure, recurse on the substructure, and let the verifier combine the results. Each recursive call works on a strictly smaller predicate instance; the base case needs no recursion.

```python
def lemma_length_nonneg(head: Optional[Node]) -> None:
    Requires(Acc(lst(head), 1/2))
    Ensures(Acc(lst(head), 1/2))
    Ensures(length(head) >= 0)

    if head is not None:
        Unfold(Acc(lst(head), 1/2))
        lemma_length_nonneg(head.next)
        Fold(Acc(lst(head), 1/2))
```

Common uses: membership, invariant preservation, equivalence of two functions, size bounds. A goal that relates a recursive function at different arguments (e.g. at a list and at its tail) needs exactly one such recursive call; the verifier does not discover induction on its own.

## Case analysis

Split the proof into cases and prove each separately; each case can be empty (the verifier closes it), a few assertions, or a call to a more general lemma. Branch on the condition that distinguishes the cases, so each goal is proved on its own path rather than as one disjunction.

```python
def lemma_by_cases(x: int, y: int) -> None:
    Requires(precondition(x, y))
    Ensures(conclusion(x, y))

    if condition1:
        pass
    elif condition2:
        Assert(intermediate_fact(x, y))
    else:
        lemma_general(x, y)
```

## Proof chaining

Call several lemmas in sequence, each establishing what the next one needs. Keep each lemma small and about one fact; the chain is then easy to debug, since each link can be verified alone.

## Loop-based universal proofs

To prove a property for every index, loop over the indices and call a per-element lemma; the invariant accumulates the property for the indices done so far.

```python
k: int = 0
while k < size:
    Invariant(0 <= k and k <= size)
    Invariant(Forall(int, lambda j: (Implies(0 <= j and j < k, P(data, j)), [[P(data, j)]])))
    lemma_p(data, k)
    k += 1
```

Triggering the quantifier on `P` itself, a function application, makes it fire exactly where the property is mentioned.

## Lemma catalog

The kind of fact you are proving suggests the lemma's shape.

### Content lemma

**Proves** that a structure contains or represents certain values. **Needed** when relating two recursively defined functions of the same structure (here: a membership function and the abstraction).

```python
def lemma_contains_in_elems(head: Optional[Node], v: int) -> None:
    Requires(Acc(lst(head), 1/2))
    Requires(list_contains(head, v))
    Ensures(Acc(lst(head), 1/2))
    Ensures(v in elems(head))

    if head is not None:
        Unfold(Acc(lst(head), 1/2))
        if head.elem != v:
            lemma_contains_in_elems(head.next, v)
        Fold(Acc(lst(head), 1/2))
```

### Preservation lemma

**Proves** that a local structural invariant entails a global property: e.g. a list whose predicate orders each node before its successor has every element at least as large as the head. **Needed** when the predicate states the invariant node by node and a contract needs its consequence for the whole structure. Shape: structural induction that unfolds one node, recurses on the rest, and combines the node's local fact with the recursive result.

```python
def lemma_sorted_all_geq_head(head: Node, v: int) -> None:
    Requires(Acc(sorted_list(head), 1/2) and head is not None)
    Requires(v in sorted_elems(head))
    Ensures(Acc(sorted_list(head), 1/2))
    Ensures(Unfolding(Acc(sorted_list(head), 1/2), v >= head.elem))

    Unfold(Acc(sorted_list(head), 1/2))
    if v != head.elem and head.next is not None:
        lemma_sorted_all_geq_head(head.next, v)
    Fold(Acc(sorted_list(head), 1/2))
```

### Equivalence lemma

**Proves** that two expressions compute the same value, e.g. a tail-recursive and a plain definition. **Pitfall**: the statement must be generalized over the accumulator; the inductive step needs the general form.

```python
def lemma_length_equiv(head: Optional[Node], acc: int) -> None:
    Requires(Acc(lst(head), 1/2))
    Ensures(Acc(lst(head), 1/2))
    Ensures(length_tr(head, acc) == length(head) + acc)

    if head is not None:
        Unfold(Acc(lst(head), 1/2))
        lemma_length_equiv(head.next, acc + 1)
        Fold(Acc(lst(head), 1/2))
```

### Bound lemma

**Proves** that a value is within a range: a length is non-negative, a height is at most the size, an index stays below a length. Shape: structural induction (see the first example), with arithmetic combining the recursive results.
