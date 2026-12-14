# Specification patterns in Nagini

Complete contracts for operations that come up again and again. Each states the whole functional property, not just a bound, and reads only through the abstraction. Adapt the vocabulary to the data structure at hand.

Contents:
- [What each operation must state](#what-each-operation-must-state)
- [Sortedness and permutation](#sortedness-and-permutation)
- [Search](#search)
- [Sort](#sort)
- [Container operations](#container-operations)

## What each operation must state

| Operation | The contract must say |
|---|---|
| **Search** | the returned index holds the key when found; the key is absent when "not found" is returned; the input is unchanged |
| **Sort** | the output is sorted **and** is a permutation of the input (same multiset); sortedness alone is satisfied by returning an empty or constant sequence |
| **Insert / push** | the new abstraction is the old one plus the element, at the right position; size grows by exactly one |
| **Remove / pop** | the returned element is the right one; the new abstraction is the old one without it; size shrinks by exactly one |
| **Lookup / getter** | the result in terms of the abstraction; the structure is unchanged (best: take only a fraction, so it is framed for free) |
| **Any mutation** | everything else is unchanged: other fields, other elements, the identity of referenced objects |

Prefer one equality on the whole abstraction (`new == old ++ [x]`) over a list of partial properties ("contains `x`", "size grew by one", "the other elements are still there"): it is stronger, shorter, and cheaper to verify.

## Sortedness and permutation

```python
@Ghost
@Pure
def is_sorted(s: PSeq[int]) -> bool:
    return Forall2(int, int, lambda i, j: (
        Implies(0 <= i and i < j and j < len(s), s[i] <= s[j]), [[s[i], s[j]]]))
```

Permutation is multiset equality: `ToMS(s) == ToMS(t)`. `ToMS` is defined through how a sequence is built, not through indexing, so proofs of permutation reason about concatenations and updates rather than about individual indices.

Both pairs of indices in the sortedness quantifier get a joint trigger, so the quantifier fires only on pairs of elements that are actually mentioned.

## Search

```python
@ContractOnly
def search(xs: List[int], key: int) -> int:
    Requires(Acc(list_pred(xs), 1/2) and is_sorted(ToSeq(xs)))
    Ensures(Acc(list_pred(xs), 1/2))
    Ensures(-1 <= Result() and Result() < len(xs))
    Ensures(Implies(Result() >= 0, xs[Result()] == key))
    Ensures(Implies(Result() == -1, Forall(int, lambda i: (
        Implies(0 <= i and i < len(xs), xs[i] != key), [[xs[i]]]))))
```

Absence is stated over indices: it is the form a loop invariant establishes directly, and turning it into a membership fact needs a lemma (see `handling-verification-errors`).

The input is read-only, so it takes a fraction and the caller keeps the rest: no "unchanged" clause is needed.

## Sort

```python
@ContractOnly
def sort(xs: List[int]) -> None:
    Requires(Acc(list_pred(xs)))
    Ensures(Acc(list_pred(xs)))
    Ensures(is_sorted(ToSeq(xs)))
    Ensures(ToMS(ToSeq(xs)) == Old(ToMS(ToSeq(xs))))
```

## Container operations

A container exposes a predicate for its memory and an abstraction function for its contents; every operation is specified through the abstraction.

```python
class Stack:
    def __init__(self) -> None:
        self.items: List[int] = []

@Predicate
def stack(st: Stack) -> bool:
    return Acc(st.items) and list_pred(st.items)

@Pure
def view(st: Stack) -> PSeq[int]:
    Requires(stack(st))
    return Unfolding(stack(st), ToSeq(st.items))

@ContractOnly
def push(st: Stack, x: int) -> None:
    Requires(stack(st))
    Ensures(stack(st) and view(st) == Old(view(st)) + PSeq(x))

@ContractOnly
def pop(st: Stack) -> int:
    Requires(stack(st) and len(view(st)) > 0)
    Ensures(stack(st))
    Ensures(Result() == Old(view(st))[len(Old(view(st))) - 1])
    Ensures(view(st) == Old(view(st)).take(len(Old(view(st))) - 1))
```

`Pop` indexes the **pre-state** abstraction: the position is a pre-state position, and the post-state abstraction is shorter.
