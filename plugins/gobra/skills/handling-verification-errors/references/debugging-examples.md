# Debugging examples in Gobra

Worked diagnose-probe-fix arcs. Each follows the method in `SKILL.md`: read the error, reason about the gap, probe, find the root cause, fix.

Contents:
- [Permission leak in a loop](#permission-leak-in-a-loop)
- [Weak loop invariant](#weak-loop-invariant)
- [Missing frame condition](#missing-frame-condition)

The first arc uses this linked-list vocabulary:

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
pure func contains(n *node, v int) bool {
	return n == nil ? false : unfolding lst(n) in (n.val == v || contains(n.next, v))
}
```

## Permission leak in a loop

**Pattern**: a permission error after a loop that traverses a data structure.
**Quick checks**: does the invariant hold the permissions of the part already traversed? Does the body give back what it unfolds?

### The code

```go
requires lst(head)
ensures  lst(head)
func findLoop(head *node, v int) (res bool) {
	p := head
	invariant lst(p)
	for p != nil && !res {
		unfold lst(p)
		res = p.val == v
		p = p.next // the permissions to the node just left are dropped here
	}
	return res
}
```

```
Postcondition might not hold.
Permission to lst(head) might not suffice.
```

### Diagnosis

**Read the error.** The verifier cannot give back `lst(head)` at the end: the predicate for the whole list is not held.

**Reason about the gap.** Before the loop the whole list is owned. Each iteration unfolds the current node and moves `p` forward, but the loop invariant only talks about `p` and what follows it. The permissions of the nodes already visited are described by nothing, and a loop forgets everything its invariant does not state.

**Probe.** Ask whether the permission to the head node survives the loop:

```go
assert lst(head)   // before the loop: passes
// ... loop ...
assert lst(head)   // after the loop: fails
```

**Root cause.** The invariant does not hold the traversed prefix, so the permissions to visited nodes are leaked.

### Fix

Either strengthen the invariant with a list-segment predicate from `head` to `p` (and a lemma to append a node to a segment), or, usually simpler for linked structures, recurse instead of looping. The recursive version takes only a fraction of the list, since it only reads, and the caller keeps the rest:

```go
requires acc(lst(n), 1/2)
ensures  acc(lst(n), 1/2) && res == contains(n, v)
decreases lst(n)
func find(n *node, v int) (res bool) {
	if n == nil {
		return false
	}
	unfold acc(lst(n), 1/2)
	if n.val == v {
		res = true
	} else {
		res = find(n.next, v)
	}
	fold acc(lst(n), 1/2)
	return res
}
```

## Weak loop invariant

**Pattern**: a postcondition fails after a loop whose body looks correct.
**Quick checks**: does the invariant say what the loop has computed so far? Does it relate the loop variables to the initial values? Assert the postcondition right after the loop to confirm.

### The code

```go
ghost
decreases len(s)
pure func sum(s seq[int]) int {
	return len(s) == 0 ? 0 : sum(s[:len(s)-1]) + s[len(s)-1]
}

ghost
requires 0 < i && i <= len(s)
ensures  sum(s[:i]) == sum(s[:i-1]) + s[i-1]
decreases
func sumStep(s seq[int], i int) {
	assert s[:i][:i-1] == s[:i-1]
}

preserves acc(a, 1/2)
ensures   total == sum(seq(a))
func sumSlice(a []int) (total int) {
	i := 0
	invariant acc(a, 1/2)
	invariant 0 <= i && i <= len(a)
	for i < len(a) {
		sumStep(seq(a), i+1)
		total = total + a[i]
		i = i + 1
	}
	return total
}
```

```
Postcondition might not hold.
Assertion total == sum(seq(a)) might not hold.
```

### Diagnosis

**Read the error.** `total` is not known to be the sum at the end.

**Reason about the gap.** After the loop, the verifier knows only the invariant and the negated loop condition. The invariant bounds `i` but says nothing about `total`, so after the loop `total` could be anything.

**Probe** right after the loop:

```go
assert i == len(a)                  // passes: invariant + negated condition
assert total == sum(seq(a)[:i])     // fails: total is unconstrained
```

**Root cause.** A variable updated in the loop and needed afterwards is not described by the invariant.

### Fix

State the progress in the invariant, and connect the prefix to the whole sequence after the loop:

```go
	invariant acc(a, 1/2)
	invariant 0 <= i && i <= len(a)
	invariant total == sum(seq(a)[:i]) // added
	for i < len(a) {
		sumStep(seq(a), i+1)
		total = total + a[i]
		i = i + 1
	}
	assert seq(a)[:i] == seq(a) // added: the prefix is now the whole sequence
	return total
```

## Missing frame condition

**Pattern**: a fact holds before a call and fails right after it, although the callee "obviously" does not touch it.
**Quick checks**: does the callee take permission to the location? Does its postcondition say the value is unchanged?

### The code

```go
type counter struct {
	val int
	cnt int
}

requires acc(&c.val) && acc(&c.cnt)
ensures  acc(&c.val) && acc(&c.cnt) && c.cnt == old(c.cnt)+1
func bump(c *counter) {
	c.cnt = c.cnt + 1
}

requires acc(&c.val) && acc(&c.cnt) && c.val == 5
func client(c *counter) {
	bump(c)
	assert c.val == 5 // Assert might fail. Assertion c.val == 5 might not hold.
}
```

### Diagnosis

**Reason about the gap.** A call is verified against the callee's contract, not its body. `bump` takes the full permission to `val`, so after the call the verifier knows only what the postcondition says about `val`: nothing. That the body never writes `val` is invisible to the caller.

**Probe.** The same assertion just *before* the call passes, which confirms the call is where the fact is lost.

**Root cause.** The callee's contract, not the caller. Nothing the caller adds can recover the fact.

### Fix

Make the callee take only what it writes (best), or state what it preserves:

```go
requires acc(&c.cnt)
ensures  acc(&c.cnt) && c.cnt == old(c.cnt)+1
func bump(c *counter) {
	c.cnt = c.cnt + 1
}
```

The same applies to containers and predicates: a callee that takes a whole structure must state that its abstraction is unchanged, or take only a fraction of it.
