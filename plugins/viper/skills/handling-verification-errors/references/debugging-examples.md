# Debugging examples in Viper

Worked diagnose-probe-fix arcs. Each follows the method in `SKILL.md`: read the error, reason about the gap, probe, find the root cause, fix.

Contents:
- [Permission leak in a loop](#permission-leak-in-a-loop)
- [Weak loop invariant](#weak-loop-invariant)
- [Missing frame condition](#missing-frame-condition)

The first arc uses this linked-list vocabulary:

```viper
field elem: Int
field next: Ref

predicate lst(n: Ref) {
  n != null ==> acc(n.elem) && acc(n.next) && lst(n.next)
}

function contains(n: Ref, v: Int): Bool
  requires lst(n)
{ n == null ? false : unfolding lst(n) in (n.elem == v || contains(n.next, v)) }
```

## Permission leak in a loop

**Pattern**: a permission error after a loop that traverses a data structure.
**Quick checks**: does the invariant hold the permissions of the part already traversed? Does the body give back what it unfolds?

### The code

```viper
method findLoop(head: Ref, v: Int) returns (res: Bool)
  requires lst(head)
  ensures  lst(head)
{
  var p: Ref := head
  res := false
  while (p != null && !res)
    invariant lst(p)
  {
    unfold lst(p)
    res := p.elem == v
    p := p.next          // the permissions to the node just left are dropped here
  }
}
```

```
Postcondition of findLoop might not hold. There might be insufficient permission to access lst(head)
```

### Diagnosis

**Read the error.** The verifier cannot give back `lst(head)` at the end: the predicate for the whole list is not held.

**Reason about the gap.** Before the loop the whole list is owned. Each iteration unfolds the current node and moves `p` forward, but the loop invariant only talks about `p` and what follows it. The permissions of the nodes already visited are described by nothing, and a loop forgets everything its invariant does not state.

**Probe.** Ask whether the permission to the head node survives the loop:

```viper
assert lst(head)   // before the loop: passes
// ... loop ...
assert lst(head)   // after the loop: fails
```

**Root cause.** The invariant does not hold the traversed prefix, so the permissions to visited nodes are leaked.

### Fix

Either strengthen the invariant with a list-segment predicate from `head` to `p` (and a lemma to append a node to a segment), or, usually simpler for linked structures, recurse instead of looping. The recursive version takes only a fraction of the list, since it only reads, and the caller keeps the rest:

```viper
method find(n: Ref, v: Int) returns (res: Bool)
  requires acc(lst(n), 1/2)
  ensures  acc(lst(n), 1/2) && res == contains(n, v)
{
  if (n == null) { res := false }
  else {
    unfold acc(lst(n), 1/2)
    if (n.elem == v) { res := true }
    else { res := find(n.next, v) }
    fold acc(lst(n), 1/2)
  }
}
```

## Weak loop invariant

**Pattern**: a postcondition fails after a loop whose body looks correct.
**Quick checks**: does the invariant say what the loop has computed so far? Does it relate the loop variables to the initial values? Assert the postcondition right after the loop to confirm.

### The code

```viper
function sum(s: Seq[Int]): Int
  decreases |s|
{ |s| == 0 ? 0 : sum(s[..|s| - 1]) + s[|s| - 1] }

method sumStep(s: Seq[Int], i: Int)
  requires 0 < i && i <= |s|
  ensures  sum(s[..i]) == sum(s[..i - 1]) + s[i - 1]
{ assert s[..i][..i - 1] == s[..i - 1] }

method seqSum(s: Seq[Int]) returns (total: Int)
  ensures total == sum(s)
{
  total := 0
  var i: Int := 0
  while (i < |s|)
    invariant 0 <= i && i <= |s|
  {
    sumStep(s, i + 1)
    total := total + s[i]
    i := i + 1
  }
}
```

```
Postcondition of seqSum might not hold. Assertion total == sum(s) might not hold.
```

### Diagnosis

**Read the error.** `total` is not known to be the sum at the end.

**Reason about the gap.** After the loop, the verifier knows only the invariant and the negated loop condition. The invariant bounds `i` but says nothing about `total`, so after the loop `total` could be anything.

**Probe** right after the loop:

```viper
assert i == |s|                     // passes: invariant + negated condition
assert total == sum(s[..i])         // fails: total is unconstrained
```

**Root cause.** A variable updated in the loop and needed afterwards is not described by the invariant.

### Fix

State the progress in the invariant, and connect the prefix to the whole sequence after the loop:

```viper
  while (i < |s|)
    invariant 0 <= i && i <= |s|
    invariant total == sum(s[..i])   // added
  {
    sumStep(s, i + 1)
    total := total + s[i]
    i := i + 1
  }
  assert s[..i] == s                 // added: the prefix is now the whole sequence
```

## Missing frame condition

**Pattern**: a fact holds before a call and fails right after it, although the callee "obviously" does not touch it.
**Quick checks**: does the callee take permission to the location? Does its postcondition say the value is unchanged?

### The code

```viper
field val: Int
field cnt: Int

method bump(c: Ref)
  requires acc(c.val) && acc(c.cnt)
  ensures  acc(c.val) && acc(c.cnt) && c.cnt == old(c.cnt) + 1
{ c.cnt := c.cnt + 1 }

method client(c: Ref)
  requires acc(c.val) && acc(c.cnt) && c.val == 5
{
  bump(c)
  assert c.val == 5   // Assert might fail. Assertion c.val == 5 might not hold.
}
```

### Diagnosis

**Reason about the gap.** A call is verified against the callee's contract, not its body. `bump` takes the full permission to `val`, so after the call the verifier knows only what the postcondition says about `val`: nothing. That the body never writes `val` is invisible to the caller.

**Probe.** The same assertion just *before* the call passes, which confirms the call is where the fact is lost.

**Root cause.** The callee's contract, not the caller. Nothing the caller adds can recover the fact.

### Fix

Make the callee take only what it writes (best), or state what it preserves:

```viper
method bump(c: Ref)
  requires acc(c.cnt)
  ensures  acc(c.cnt) && c.cnt == old(c.cnt) + 1
{ c.cnt := c.cnt + 1 }
```

The same applies to containers and predicates: a callee that takes a whole structure must state that its abstraction is unchanged, or take only a fraction of it.
