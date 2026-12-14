# Specification patterns in Viper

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

```viper
function sorted(s: Seq[Int]): Bool
{ forall i: Int, j: Int :: {s[i], s[j]} 0 <= i && i < j && j < |s| ==> s[i] <= s[j] }

// Viper has no built-in sequence-to-multiset conversion; define one
function toMS(s: Seq[Int]): Multiset[Int]
  decreases |s|
{ |s| == 0 ? Multiset[Int]() : toMS(s[..|s| - 1]) union Multiset(s[|s| - 1]) }
```

Permutation is multiset equality: `toMS(s) == toMS(t)`.

Both pairs of indices in the sortedness quantifier get a joint trigger, so the quantifier fires only on pairs of elements that are actually mentioned.

## Search

```viper
method search(s: Seq[Int], key: Int) returns (idx: Int)
  requires sorted(s)
  ensures  -1 <= idx && idx < |s|
  ensures  idx >= 0 ==> s[idx] == key
  ensures  idx == -1 ==> !(key in s)
```

The input is read-only, so it takes a fraction and the caller keeps the rest: no "unchanged" clause is needed.

## Sort

```viper
method sort(s: Seq[Int]) returns (r: Seq[Int])
  ensures sorted(r)
  ensures toMS(r) == toMS(s)
```

## Container operations

A container exposes a predicate for its memory and an abstraction function for its contents; every operation is specified through the abstraction.

```viper
field items: Seq[Int]
predicate Stack(st: Ref) { acc(st.items) }

function view(st: Ref): Seq[Int]
  requires Stack(st)
{ unfolding Stack(st) in st.items }

method push(st: Ref, x: Int)
  requires Stack(st)
  ensures  Stack(st) && view(st) == old(view(st)) ++ Seq(x)

method pop(st: Ref) returns (x: Int)
  requires Stack(st) && |view(st)| > 0
  ensures  Stack(st)
  ensures  x == old(view(st))[|old(view(st))| - 1]
  ensures  view(st) == old(view(st))[..|old(view(st))| - 1]
```

`Pop` indexes the **pre-state** abstraction: the position is a pre-state position, and the post-state abstraction is shorter.
