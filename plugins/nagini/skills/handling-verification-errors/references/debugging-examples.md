# Debugging examples in Nagini

Worked diagnose-probe-fix arcs. Each follows the method in `SKILL.md`: read the error, reason about the gap, probe, find the root cause, fix.

Contents:
- [Permission leak in a loop](#permission-leak-in-a-loop)
- [Weak loop invariant](#weak-loop-invariant)
- [Missing frame condition](#missing-frame-condition)
- [Bridging index facts and membership](#bridging-index-facts-and-membership)

The first arc uses this linked-list vocabulary:

```python
class Node:
    def __init__(self, value: int, next_node: Optional['Node']) -> None:
        self.value = value
        self.next = next_node
        Ensures(Acc(self.value) and self.value == value)
        Ensures(Acc(self.next) and self.next is next_node)

@Predicate
def lseg(node: Optional[Node]) -> bool:
    return Implies(node is not None, Acc(node.value) and Acc(node.next) and lseg(node.next))
```

## Permission leak in a loop

**Pattern**: a permission error after a loop that traverses a data structure.
**Quick checks**: does the invariant hold the permissions of the part already traversed? Does the body give back what it unfolds?

### The code

```python
def find(head: Optional[Node], target: int) -> bool:
    Requires(lseg(head))
    Ensures(lseg(head))

    Unfold(lseg(head))
    p: Optional[Node] = head
    while p is not None and p.value != target:
        Invariant(Implies(p is not None, Acc(p.value) and Acc(p.next)))
        Invariant(lseg(p.next) if p is not None else True)
        next_p: Optional[Node] = p.next
        Unfold(lseg(next_p))
        p = next_p          # the permissions to the node just left are dropped here
    result = p is not None and p.value == target
    Fold(lseg(head))        # Fold might fail: insufficient permission to access node.value
    return result
```

### Diagnosis

**Read the error.** The verifier cannot give back `lst(head)` at the end: folding it needs the permissions to `head`'s fields and `lseg(head.next)`.

**Reason about the gap.** Before the loop the whole list is owned. Each iteration unfolds the current node and moves `p` forward, but the loop invariant only talks about `p` and what follows it. The permissions of the nodes already visited are described by nothing, and a loop forgets everything its invariant does not state.

**Probe.** Ask whether the permission to the head node survives the loop:

```python
Assert(Acc(head.value))   # before the loop: passes
# ... loop ...
Assert(Acc(head.value))   # after the loop: fails
```

**Root cause.** The invariant does not hold the traversed prefix, so the permissions to visited nodes are leaked.

### Fix

Either strengthen the invariant with a list-segment predicate from `head` to `p` (and a lemma to append a node to a segment), or, usually simpler for linked structures, recurse instead of looping. The recursive version takes only a fraction of the list, since it only reads, and the caller keeps the rest:

```python
def find(head: Optional[Node], target: int) -> bool:
    Requires(Acc(lseg(head), 1/2))
    Ensures(Acc(lseg(head), 1/2))
    Ensures(Result() == lseg_contains(head, target))   # a @Pure function over lseg

    if head is None:
        return False
    Unfold(Acc(lseg(head), 1/2))
    if head.value == target:
        Fold(Acc(lseg(head), 1/2))
        return True
    result = find(head.next, target)
    Fold(Acc(lseg(head), 1/2))
    return result
```

## Weak loop invariant

**Pattern**: a postcondition fails after a loop whose body looks correct.
**Quick checks**: does the invariant say what the loop has computed so far? Does it relate the loop variables to the initial values? Assert the postcondition right after the loop to confirm.

### The code

```python
@Ghost
@Pure
def seq_sum(s: PSeq[int]) -> int:
    Decreases(len(s))
    if len(s) == 0:
        return 0
    return seq_sum(s.take(len(s) - 1)) + s[len(s) - 1]

@Ghost
def seq_sum_step(s: PSeq[int], i: int) -> None:
    Requires(MustTerminate(1))
    Requires(0 < i and i <= len(s))
    Ensures(seq_sum(s.take(i)) == seq_sum(s.take(i - 1)) + s[i - 1])
    Assert(s.take(i).take(len(s.take(i)) - 1) == s.take(i - 1))
    Assert(s.take(i)[len(s.take(i)) - 1] == s[i - 1])

def list_sum(a: List[int]) -> int:
    Requires(Acc(list_pred(a)))
    Ensures(Acc(list_pred(a)))
    Ensures(Result() == seq_sum(ToSeq(a)))

    total: int = 0
    i: int = 0
    while i < len(a):
        Invariant(Acc(list_pred(a)))
        Invariant(0 <= i and i <= len(a))
        seq_sum_step(ToSeq(a), i + 1)
        total = total + a[i]
        i = i + 1
    return total     # Postcondition of list_sum might not hold
```

### Diagnosis

**Read the error.** `total` is not known to be the sum at the end.

**Reason about the gap.** After the loop, the verifier knows only the invariant and the negated loop condition. The invariant bounds `i` but says nothing about `total`, so after the loop `total` could be anything.

**Probe** right after the loop:

```python
Assert(i == len(a))                          # passes: invariant + negated condition
Assert(total == seq_sum(ToSeq(a).take(i)))   # fails: total is unconstrained
```

**Root cause.** A variable updated in the loop and needed afterwards is not described by the invariant.

### Fix

State the progress in the invariant, and connect the prefix to the whole sequence after the loop:

```python
    while i < len(a):
        Invariant(Acc(list_pred(a)))
        Invariant(0 <= i and i <= len(a))
        Invariant(total == seq_sum(ToSeq(a).take(i)))   # added
        seq_sum_step(ToSeq(a), i + 1)
        total = total + a[i]
        i = i + 1
```

## Missing frame condition

**Pattern**: a fact holds before a call and fails right after it, although the callee "obviously" does not touch it.
**Quick checks**: does the callee take permission to the location? Does its postcondition say the value is unchanged?

### The code

```python
class Counter:
    def __init__(self) -> None:
        self.val = 0
        self.cnt = 0
        Ensures(Acc(self.val) and Acc(self.cnt) and self.val == 0 and self.cnt == 0)

def bump(c: Counter) -> None:
    Requires(Acc(c.val) and Acc(c.cnt))
    Ensures(Acc(c.val) and Acc(c.cnt) and c.cnt == Old(c.cnt) + 1)
    c.cnt = c.cnt + 1

def client(c: Counter) -> None:
    Requires(Acc(c.val) and Acc(c.cnt) and c.val == 5)
    bump(c)
    Assert(c.val == 5)   # fails
```

### Diagnosis

**Reason about the gap.** A call is verified against the callee's contract, not its body. `bump` takes the full permission to `val`, so after the call the verifier knows only what the postcondition says about `val`: nothing. That the body never writes `val` is invisible to the caller.

**Probe.** The same assertion just *before* the call passes, which confirms the call is where the fact is lost.

**Root cause.** The callee's contract, not the caller. Nothing the caller adds can recover the fact.

### Fix

Make the callee take only what it writes (best), or state what it preserves:

```python
def bump(c: Counter) -> None:
    Requires(Acc(c.cnt))
    Ensures(Acc(c.cnt) and c.cnt == Old(c.cnt) + 1)
    c.cnt = c.cnt + 1
```

The same applies to containers and predicates: a callee that takes a whole structure must state that its abstraction is unchanged, or take only a fraction of it.

## Bridging index facts and membership

**Pattern**: a loop establishes a fact about every index (no element equals `x`), but the goal is about membership (`not (x in s)`), or the other way round.
**Quick checks**: `s[i] == x` gives `x in s`. The reverse directions (`x in s` gives an index; "no index holds `x`" gives `not (x in s)`) need a lemma.

### The problem

```python
# After a loop whose invariants give: no index of old_seq holds x
Assert(not (x in old_seq))   # fails
```

The verifier relates indices to membership in one direction only, so an index-based fact cannot be turned into a membership fact without help.

### Fix: an inductive lemma pair

First, from membership to an index (structural induction on the sequence):

```python
@Ghost
@Pure
def seq_contains_idx(s: PSeq[int], x: int) -> int:
    Requires(x in s)
    Decreases(len(s))
    Ensures(0 <= Result() and Result() < len(s))
    Ensures(s[Result()] == x)
    if s[0] == x:
        return 0
    tail: PSeq[int] = s.drop(1)
    return seq_contains_idx(tail, x) + 1
```

Then, from "no index holds `x`" to non-membership, by contradiction with the first lemma:

```python
@Ghost
@Pure
def seq_not_contains(s: PSeq[int], x: int) -> int:
    Requires(Forall(int, lambda i: (Implies(0 <= i and i < len(s), s[i] != x), [[s[i]]])))
    Decreases(len(s))
    Ensures(not (x in s))
    if x in s:
        return seq_contains_idx(s, x)
    return 0
```

At the call site, the loop's index invariant satisfies the precondition directly:

```python
seq_not_contains(old_seq, x)   # now not (x in old_seq) holds
```
