# Aero-Assistant

A crew scheduling system for UAV operations: employees submit weekly constraints and preferences, the coordinator enters client demands, and the system builds a weekly roster that respects hard constraints (availability, certifications, mandatory roles) and tries to honor preferences.

**Status:** design phase. The spec and a clickable UI demo exist; implementation starts with the scaffold.

## Docs

- [`docs/spec.md`](docs/spec.md): product spec (Hebrew)
- [`docs/decisions.md`](docs/decisions.md): technical decisions
- [`CLAUDE.md`](CLAUDE.md): working rules for coding agents

## Planned stack

Python, FastAPI, SQLAlchemy, PostgreSQL (Neon), OR-Tools CP-SAT, React, PWA.
