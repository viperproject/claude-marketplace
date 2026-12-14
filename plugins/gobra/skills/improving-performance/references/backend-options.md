# Silicon backend options in Gobra

These options change how Silicon generates proof obligations. They cost no annotations and are quick to try, but **no setting is universally better**: the same option that gives one member a 3.5x speed-up makes another 10x slower or causes spurious errors. Treat each one as an experiment on the isolated member, measured and kept only if it wins.

## Setting them

Set them **per member** with `#backend[...]` next to the member's specification. That keeps the knowledge attached to the code that needs it:

```go
requires acc(x) && acc(y)
ensures  acc(z)
#backend[moreJoins(impure), exhaleMode(1)]
func f(x, y, z *int) { ... }
```

`#backend` also works on `outline` blocks and closures. The same options exist as command-line flags for the project-wide default: `--moreJoins off|impure|all`, `--mceMode off|od|on` (`on` = `exhaleMode(1)`, `od` = `exhaleMode(2)`, `off` = `exhaleMode(0)`), and `--conditionalizePermissions`. Use annotations for exceptions and flags only for the default.

## The options

| Option | Effect | When it helps |
|---|---|---|
| `--moreJoins impure` / `moreJoins(impure)` | Joins paths right after impure conditionals and implications | The first thing to try on branchy members. Measured: one function went from 118 paths / 71 s to 16 paths / 20 s |
| `--moreJoins all` / `moreJoins(all)` | Also joins after every `if` | Only for extreme path counts. Frequently much worse (one function: 20 s → 194 s) and can cause spurious errors |
| `--moreJoins off` / `moreJoins(off)` | No extra joining | Restore when joining hurts |
| `--mceMode off` / `exhaleMode(0)` | Greedy heap reasoning: cheaper, but incomplete under disjunctive aliasing | Members without disjunctive aliasing, and only **after** the member verifies with a complete mode, or you cannot tell a spurious failure from a real one |
| `--mceMode on` / `exhaleMode(1)` | Complete heap reasoning (more-complete exhale); more expensive | Needed when a reference may alias one of several others. Gobra's default |
| `--mceMode od` / `exhaleMode(2)` | Greedy first, complete retry on failure | Sounds ideal, measured badly: heap queries nearly tripled and a project went from ~2650 s to ~3800 s with timeouts. Not as a default |
| `--conditionalizePermissions` | Rewrites `c ==> acc(e, p)` to `acc(e, c ? p : none)`, so the path does not split | Mixed per member, often good globally. Does not apply when the resource mentions a heap location (e.g. `P(x.f)`) |

These interact. When one member dominates, a small grid over {more-joins mode} × {conditionalize on/off} on the isolated member is a good use of time. A global default that worked well on a large project: join after impure conditionals plus permission conditionalization, with per-member overrides for the stragglers.

## Cautions

- Path joining is not applied when verifying predicates and pure functions; members dominated by those will not respond to it.
- Greedy heap reasoning and joining after every `if` affect completeness. List every member that depends on them in the final report, so a later spurious error is easy to trace.
- `--parallelizeBranches` speeds verification up, but renames SMT variables between runs, which surfaces instability and spurious errors. Treat its speed-up as unavailable unless stability is measurably fine.
