# Proof techniques in Viper

Templates for lemma bodies, and a catalog of the lemma kinds that come up most. A lemma is a method whose contract states the lemma: its preconditions are the assumptions, its postcondition the conclusion, its body the proof.

Contents:
- [Structural induction](#structural-induction)
- [Case analysis](#case-analysis)
- [Proof chaining](#proof-chaining)
- [Loop-based universal proofs](#loop-based-universal-proofs)
- [Lemma catalog](#lemma-catalog)

Lemmas that take a predicate below take a **fraction** of it and give it back. The caller keeps the rest, so everything it knew about the structure (its abstraction, its length) survives the call. A lemma that takes the whole predicate must instead state that the abstraction is unchanged, or the caller loses those facts.

The examples use this vocabulary:

```viper
field elem: Int
field next: Ref

predicate lst(n: Ref) {
  n != null ==> acc(n.elem) && acc(n.next) && lst(n.next)
}

function elems(n: Ref): Seq[Int]
  requires lst(n)
{ n == null ? Seq[Int]() : unfolding lst(n) in Seq(n.elem) ++ elems(n.next) }

// length(n), lengthTr(n, a) and contains(n, v) are defined the same way.
```

## Structural induction

Unfold to expose the structure, recurse on the substructure, and let the verifier combine the results. Each recursive call works on a strictly smaller predicate instance; the base case needs no recursion.

```viper
method lemmaLengthNonneg(n: Ref)
  requires acc(lst(n), 1/2)
  ensures  acc(lst(n), 1/2) && length(n) >= 0
{
  if (n != null) {
    unfold acc(lst(n), 1/2)
    lemmaLengthNonneg(n.next)
    fold acc(lst(n), 1/2)
  }
}
```

Common uses: membership, invariant preservation, equivalence of two functions, size bounds. A goal that relates a recursive function at different arguments (e.g. at a list and at its tail) needs exactly one such recursive call; the verifier does not discover induction on its own.

## Case analysis

Split the proof into cases and prove each separately; each case can be empty (the verifier closes it), a few assertions, or a call to a more general lemma. Branch on the condition that distinguishes the cases, so each goal is proved on its own path rather than as one disjunction.

```viper
method lemmaByCases(x: Int, y: Int)
  requires precondition(x, y)
  ensures  conclusion(x, y)
{
  if (condition1) {
    // closes on its own
  } elseif (condition2) {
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

```viper
method allP(s: Seq[Int])
  ensures forall j: Int :: {P(s, j)} 0 <= j && j < |s| ==> P(s, j)
{
  var k: Int := 0
  while (k < |s|)
    invariant 0 <= k && k <= |s|
    invariant forall j: Int :: {P(s, j)} 0 <= j && j < k ==> P(s, j)
  {
    lemmaP(s, k)
    k := k + 1
  }
}
```

Triggering the quantifier on `P` itself, a function application, makes it fire exactly where the property is mentioned.

## Lemma catalog

The kind of fact you are proving suggests the lemma's shape.

### Content lemma

**Proves** that a structure contains or represents certain values. **Needed** when relating two recursively defined functions of the same structure (here: a membership function and the abstraction).

```viper
method lemmaContainsInElems(n: Ref, v: Int)
  requires acc(lst(n), 1/2) && contains(n, v)
  ensures  acc(lst(n), 1/2) && v in elems(n)
{
  if (n != null) {
    unfold acc(lst(n), 1/2)
    if (n.elem != v) {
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

```viper
method lemmaLengthTr(n: Ref, a: Int)
  requires acc(lst(n), 1/2)
  ensures  acc(lst(n), 1/2) && lengthTr(n, a) == length(n) + a
{
  if (n != null) {
    unfold acc(lst(n), 1/2)
    lemmaLengthTr(n.next, a + 1)
    fold acc(lst(n), 1/2)
  }
}
```

### Bound lemma

**Proves** that a value is within a range: a length is non-negative, a height is at most the size, an index stays below a length. Shape: structural induction (see the first example), with arithmetic combining the recursive results.
