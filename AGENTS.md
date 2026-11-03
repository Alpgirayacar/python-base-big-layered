# AGENTS.md — Project Rules

**python-base-big-layered**: a layered starter template for content websites. It is one repo with
three apps:
- `backend/`: FastAPI, JSON API at `/api/v1`. The only app that touches the database.
- `site/`: FastAPI + Jinja2, the public pages. Reads the API only.
- `admin/`: Flask panel. Talks to the API only.

Stack: Python 3.14 · uv · PostgreSQL · SQLAlchemy 2 · Alembic · an S3-compatible file store ·
Docker. Every app is strictly object-oriented and layered.

## Operating mode

**Mode: solo.** One developer, one session.

Flow: **mini-spec → short plan → "tamam" → code → `scripts/check` green → PR/merge.**
- Mini-spec: `specs/active/NNNN-<slug>.md`, made from `specs/TEMPLATE-mini.md`. A few acceptance
  criteria are enough.
- Plan: 3–10 lines under the spec. The human says "tamam", then coding starts.
- Small fix or a one-file change: no spec needed. Make the change and run `scripts/check`.

**Language: chat=tr · docs=tr.**
- Code is English only: no Turkish in Python, the database, the API or comments.
- Turkish UI text lives only in Jinja templates.

## Invariant rules

1. **Tests are protected.** Never weaken asserts, or delete or skip tests, to get to green.
2. **Evidence over claims.** "Done" means `scripts/check` is green. Say so only after running it.
3. **Surface uncertainty.** On ambiguity, or when docs and code disagree, ask the human one short
   question with a recommendation instead of guessing.
4. **Proposal rule.** Options come with a recommendation; the human decides.
5. **Layers are law.** `api → service → repositories | integrations → models → core`.
   - Enforced by import-linter.
   - New code follows the existing class patterns (see `docs/extending.md`).
   - Never put a business rule in `api/` or `repositories/`.
6. **Security defaults stay on** (`docs/security.md`):
   - The permission table is closed by default.
   - Inputs forbid unknown fields.
   - Uploads are checked from their content.
   - HTML is sanitized with an allow-list.
   - No secret appears in code or logs.

## Where things live

| What | Where |
|---|---|
| Architecture & boundaries | `docs/architecture.md` |
| How to add a module (step by step) | `docs/extending.md` |
| Domain language & business rules | `docs/domain.md` |
| Coding conventions | `docs/conventions.md` |
| Testing rules | `docs/testing.md` |
| Security rules | `docs/security.md` |
| Deployment | `docs/deployment.md` |
| Decisions (ADRs) | `docs/decisions/` |
| Specs | `specs/active/` · shipped → `specs/done/` |
| The single verification command | `scripts/check` |
