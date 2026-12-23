# Roadmaps

For long-horizon work whose route is still open (raising a performance or
quality ceiling, reworking an architecture, work where each step depends on
what the last one found): use a living spec ([living-spec.md](living-spec.md))
with the root objective in `Purpose`, representative evidence in `Acceptance`,
and a `## Roadmap` where a settled spec has its design.

Keep the roadmap light enough to read whole; put detailed records (attempts,
results, rejections, measurements, reasoning, engineering opportunities for the
root goal) in linked ledgers under
`docs/doperpowers/ledgers/`, split however fits the work. Binding architecture
keeps a `## Design` section (or links to its spec); items whose design settles
can graduate into their own spec or `doperpowers:decomposing`. When parallel
work outgrows one agent, see [orchestrating-teams.md](orchestrating-teams.md).

## Patterns

Choose, combine, or invent whatever fits the work:

- **Critical path:** the few items blocking the objective, who owns each, and
  whose answer releases anything on hold.
- **Opportunity map:** directions toward the objective and what each might buy,
  started or not.
- **Open questions:** what must be learned, ordered by what unlocks what.
- **Ladder:** usable intermediate states of the real system leading toward the
  objective.
- **Domains:** standing areas per owner in a team, with current work.

## Traps observed in long runs

- **Stranded records:** a roadmap or ledger kept only on an experiment branch
  is lost when work moves on or a failed branch is dropped — keep shared
  records on a branch every participant reads.
- **Temporary limits becoming the goal:** an operational limit without an end
  condition (e.g. no hardware yet, private experiments only) survives
  compactions after its reason fades and starts reading as the objective.
- **Proxy drift:** attempts drift toward what is easiest to measure unless
  tied to a real-system decision they would actually change.
