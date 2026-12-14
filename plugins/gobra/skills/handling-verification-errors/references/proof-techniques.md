# Proof techniques in Gobra

Templates for lemma bodies, and a catalog of the lemma kinds that come up most. A lemma is a `ghost` function with `requires`/`ensures` and `decreases`: its preconditions are the assumptions, its postcondition the conclusion, its body the proof.

Contents:
- [Structural induction](#structural-induction)
- [Case analysis](#case-analysis)
- [Proof chaining](#proof-chaining)
- [Loop-based universal proofs](#loop-based-universal-proofs)
- [Lemma catalog](#lemma-catalog)

Lemmas that take a predicate below take a **fraction** of it and give it back. The caller keeps the rest, so everything it knew about the structure (its abstraction, its length) survives the call. A lemma that takes the whole predicate must instead state that the abstraction is unchanged, or the caller loses those facts.

The examples use this vocabulary:

```go
type node struct {
	val  int
	next *node
}

pred lst(n *node) {
	n != nil ==> acc(&n.val) && acc(&n.next) && lst(n.next)
}

ghost
requires lst(n)
decreases lst(n)
pure func elems(n *node) seq[int] {
	return n == nil ? seq[int]{} : unfolding lst(n) in seq[int]{n.val} ++ elems(n.next)
}

// length(n), lengthTr(n, a) and contains(n, v) are defined the same way.
```

## Structural induction

Unfold to expose the structure, recurse on the substructure, and let the verifier combine the results. Each recursive call works on a strictly smaller predicate instance; the base case needs no recursion.

```go
ghost
requires acc(lst(n), 1/2)
ensures  acc(lst(n), 1/2) && length(n) >= 0
decreases lst(n)
func lemmaLengthNonneg(n *node) {
	if n != nil {
		unfold acc(lst(n), 1/2)
		lemmaLengthNonneg(n.next)
		fold acc(lst(n), 1/2)
	}
}
```

Common uses: membership, invariant preservation, equivalence of two functions, size bounds. A goal that relates a recursive function at different arguments (e.g. at a list and at its tail) needs exactly one such recursive call; the verifier does not discover induction on its own.

## Case analysis

Split the proof into cases and prove each separately; each case can be empty (the verifier closes it), a few assertions, or a call to a more general lemma. Branch on the condition that distinguishes the cases, so each goal is proved on its own path rather than as one disjunction.

```go
ghost
requires precondition(x, y)
ensures  conclusion(x, y)
decreases
func lemmaByCases(x, y int) {
	if condition1 {
		// closes on its own
	} else if condition2 {
		assert intermediateFact(x, y)
	} else {
		lemmaGeneral(x, y)
	}
}
```

## Proof chaining

Call several lemmas in sequence, each establishing what the next one needs. Keep each lemma small and about one fact; the chain is then easy to debug, since each link can be verified alone.

## Loop-based universal proofs

To prove a property for every index, loop over the indices and call a per-element lemma; the invariant accumulates the property for the indices done so far.

```go
ghost
ensures forall j int :: {P(s, j)} 0 <= j && j < len(s) ==> P(s, j)
decreases
func allP(s seq[int]) {
	k := 0
	invariant 0 <= k && k <= len(s)
	invariant forall j int :: {P(s, j)} 0 <= j && j < k ==> P(s, j)
	decreases len(s) - k
	for k < len(s) {
		lemmaP(s, k)
		k = k + 1
	}
}
```

Triggering the quantifier on `P` itself, a function application, makes it fire exactly where the property is mentioned.

## Lemma catalog

The kind of fact you are proving suggests the lemma's shape.

### Content lemma

**Proves** that a structure contains or represents certain values. **Needed** when relating two recursively defined functions of the same structure (here: a membership function and the abstraction).

```go
ghost
requires acc(lst(n), 1/2) && contains(n, v)
ensures  acc(lst(n), 1/2) && v elem elems(n)
decreases lst(n)
func lemmaContainsInElems(n *node, v int) {
	if n != nil {
		unfold acc(lst(n), 1/2)
		if n.val != v {
			lemmaContainsInElems(n.next, v)
		}
		fold acc(lst(n), 1/2)
	}
}
```

### Preservation lemma

**Proves** that a local structural invariant entails a global property: e.g. a list whose predicate orders each node before its successor has every element at least as large as the head. **Needed** when the predicate states the invariant node by node and a contract needs its consequence for the whole structure. Shape: structural induction that unfolds one node, recurses on the rest, and combines the node's local fact with the recursive result.

### Equivalence lemma

**Proves** that two expressions compute the same value, e.g. a tail-recursive and a plain definition. **Pitfall**: the statement must be generalized over the accumulator; the inductive step needs the general form.

```go
ghost
requires acc(lst(n), 1/2)
ensures  acc(lst(n), 1/2) && lengthTr(n, a) == length(n)+a
decreases lst(n)
func lemmaLengthTr(n *node, a int) {
	if n != nil {
		unfold acc(lst(n), 1/2)
		lemmaLengthTr(n.next, a+1)
		fold acc(lst(n), 1/2)
	}
}
```

### Bound lemma

**Proves** that a value is within a range: a length is non-negative, a height is at most the size, an index stays below a length. Shape: structural induction (see the first example), with arithmetic combining the recursive results.
