# Silicon backend options in Viper

These options change how Silicon generates proof obligations. They cost no annotations and are quick to try, but **no setting is universally better**: the same option that gives one member a 3.5x speed-up makes another 10x slower or causes spurious errors. Treat each one as an experiment on the isolated member, measured and kept only if it wins.

## Setting them

Pass them as Silicon command-line flags:

```bash
silicon --moreJoins 1 --exhaleMode 0 file.vpr
```

Flags apply to every method of the run, so verify only the method they are meant for (`--includeMethods`) while experimenting, and record which methods need which options.

## The options

| Option | Effect | When it helps |
|---|---|---|
| `--moreJoins 1` | Joins paths right after impure conditionals and implications | The first thing to try on branchy members. Measured: one function went from 118 paths / 71 s to 16 paths / 20 s |
| `--moreJoins 2` | Also joins after every `if` | Only for extreme path counts. Frequently much worse (one function: 20 s → 194 s) and can cause spurious errors |
| `--moreJoins 0` | No extra joining | Restore when joining hurts |
| `--exhaleMode 0` | Greedy heap reasoning: cheaper, but incomplete under disjunctive aliasing | Members without disjunctive aliasing, and only **after** the member verifies with a complete mode, or you cannot tell a spurious failure from a real one |
| `--exhaleMode 1` | Complete heap reasoning (more-complete exhale); more expensive | Needed when a reference may alias one of several others |
| `--exhaleMode 2` | Greedy first, complete retry on failure | Sounds ideal, measured badly: heap queries nearly tripled and a project went from ~2650 s to ~3800 s with timeouts. Not as a default |
| `--conditionalizePermissions` | Rewrites `c ==> acc(e, p)` to `acc(e, c ? p : none)`, so the path does not split | Mixed per member, often good globally. Does not apply when the resource mentions a heap location (e.g. `P(x.f)`) |

These interact. When one member dominates, a small grid over {more-joins mode} × {conditionalize on/off} on the isolated member is a good use of time. A global default that worked well on a large project: join after impure conditionals plus permission conditionalization, with per-member overrides for the stragglers.

## Cautions

- Path joining is not applied when verifying predicates and pure functions; members dominated by those will not respond to it.
- Greedy heap reasoning and joining after every `if` affect completeness. List every member that depends on them in the final report, so a later spurious error is easy to trace.
