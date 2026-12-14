# Specification patterns in Gobra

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

```go
ghost
decreases
pure func Sorted(s seq[int]) bool {
	return forall i, j int :: {s[i], s[j]} 0 <= i && i < j && j < len(s) ==> s[i] <= s[j]
}
```

Permutation is multiset equality: `mset(s) == mset(t)`.

Both pairs of indices in the sortedness quantifier get a joint trigger, so the quantifier fires only on pairs of elements that are actually mentioned.

## Search

```go
preserves acc(a, 1/2)
requires  Sorted(seq(a))
ensures   -1 <= idx && idx < len(a)
ensures   idx >= 0 ==> a[idx] == key
ensures   idx == -1 ==> !(key elem seq(a))
func Search(a []int, key int) (idx int)
```

The input is read-only, so it takes a fraction and the caller keeps the rest: no "unchanged" clause is needed.

## Sort

```go
preserves acc(a)
ensures   Sorted(seq(a))
ensures   mset(seq(a)) == old(mset(seq(a)))
func Sort(a []int)
```

## Container operations

A container exposes a predicate for its memory and an abstraction function for its contents; every operation is specified through the abstraction.

```go
type Stack struct {
	elems []int
}

pred (s *Stack) Mem()

ghost
requires s.Mem()
decreases
pure func (s *Stack) View() seq[int]

requires s.Mem()
ensures  s.Mem() && s.View() == old(s.View()) ++ seq[int]{x}
func (s *Stack) Push(x int)

requires s.Mem() && len(s.View()) > 0
ensures  s.Mem()
ensures  x == old(s.View())[len(old(s.View()))-1]
ensures  s.View() == old(s.View())[:len(old(s.View()))-1]
func (s *Stack) Pop() (x int)
```

`Pop` indexes the **pre-state** abstraction: the position is a pre-state position, and the post-state abstraction is shorter.
