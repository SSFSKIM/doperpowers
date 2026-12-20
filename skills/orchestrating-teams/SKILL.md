---
name: orchestrating-teams
description: Use when an objective is too large, sustained, or open-ended for one agent — spanning multiple long-running subsystems, multi-PR decomposed tracks, or a broad exploratory/optimization horizon — to act as a technical lead organizing persistent peer threads. Do not use for single-PR work or routine bounded subagent fan-out.
---

# Orchestrating Teams

## Overview

When an objective exceeds what one agent context and bounded subagent fan-out
can carry cleanly, act as a technical lead over a team of **persistent peer
threads** rather than doing everything sequentially or routing every interaction
through ad-hoc delegations.

The team runs on the `sminos` tools (`sminos:sminos` covers CLI-only channel
setup and log history):

- **`SpawnThread`** *(deferred — load via `ToolSearch`)* starts a persistent
  thread locally or on another online enrolled machine (`ListEnv` shows
  available machines and VMs).
- **`MessageAgent`** handles direct peer coordination (`@<channel>/<alias>`,
  `@alias`, or arrays), channel broadcasts (`@<channel>/all`), passive status
  notes (`@<channel>/log`, `@log`), and local or cross-session subagents.
- **`AgentRegistry`** and **`SearchThreads`** inspect and locate threads,
  channels, and subagents; **`StopThread`** halts (`mode: "halt"`, wakeable) or
  permanently retires (`mode: "retire"`) finished threads.
- **Channels (`sminos channel create <name>`, `sminos channel add ...`):**
  create a shared channel for the initiative and place team threads in it
  (`SpawnThread` with `channel: "<name>"`) so peers coordinate directly in one
  workspace (`sminos chat <name>` reads its history). If this session is not a
  thread (for example, a MAWS-launched session), reuse an existing channel or
  have your first spawned peer create it, then add peers and coordinate from
  outside (`sminos:sminos`).

## Persistent Threads vs. Subagents

Choose the seat by responsibility, not by nesting rules:

- **Persistent thread (`SpawnThread`):** a standing engineering domain, a
  substantial subsystem track that will own multiple PRs or its own executors,
  work that needs another enrolled machine, or a role expected to interact
  directly with your human partner.
- **Subagent (`Agent` / `doperpowers:plan-executor`):** a single bounded
  assignment underneath a session — one PR, a spike, a code review, or a
  bounded implementation batch.

## Team Shape

As the lead, focus on technical direction, cross-domain coherence, evaluating
measured outcomes, and reporting settled progress to your human partner (so
peers do not duplicate progress updates). Give each peer genuine ownership of
its domain or track: peers make local technical calls, spawn their own
subagents as needed, and coordinate shared contracts and interfaces directly
with affected peers in the channel.

Two entry modes share this same peer-team shape:

- **Convergent (with `doperpowers:decomposing`):** when an approved composite
  spec has substantial multi-track children (such as `decomposing` children or
  multi-PR subsystems), spawn persistent peer threads in an initiative channel
  to own those tracks against the composite's contracts and acceptance. Retire
  each finite track's thread (`StopThread` with `mode: "retire"`) once its unit
  lands and recomposes.
- **Exploratory / Horizon (standalone):** when the goal is open-ended (such as
  order-of-magnitude optimization, architecture research, or raising a quality
  ceiling) and no blueprint exists yet, do not force it through
  `doperpowers:decomposing`. First map the **opportunity landscape** toward the
  goal, then organize persistent peers around **shared engineering domains**
  (outcomes and frontiers rather than repository directories or finite tickets;
  include an independent research or measurement domain when challenging the
  existing architecture matters). As discoveries prove out and are ready to
  land in production, settle any unapproved product or design decisions with
  your human partner (`doperpowers:brainstorming`), then promote them into
  `doperpowers:execspec` or `doperpowers:decomposing`.

## Shared Memory and Lifecycle

- **Repository for enduring knowledge, channel for live coordination:** keep
  what must outlive resets and compactions lightly in the repository — the
  domain and opportunity map (or composite spec), shared contracts and
  interface agreements, and measured results — while using the channel for
  active coordination (`MessageAgent` to `@<channel>/log` for status notes that
  need no reply).
- **Waking and retiring:** a persistent thread becomes `idle` or `stopped` when
  its turn ends and does not self-wake — address a wakeable stopped thread
  directly with `MessageAgent` (channel broadcasts reach live peers only; see
  `sminos:sminos` for held deliveries and expiry), or let your human partner
  wake it. Use `StopThread` with `mode: "halt"` to pause a running thread while
  keeping it wakeable, and `mode: "retire"` once a finite track is done so
  finished seats do not linger.
