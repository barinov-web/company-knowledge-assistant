# ADR 0002: Access control inside the index, not after the search

Status: accepted · 2026-12-01

## Context

Some documents are for HR and managers only (pay grades, disciplinary procedure, performance reviews,
the foreigner checklist), one is for foremen and up. A common mistake is to search everything and drop
restricted results afterwards, or to tell the model "don't reveal restricted content". Then restricted text
still reaches the model's context, can be quoted, and even the ranking statistics come from it.

## Decision

- Every document has an access list (`acl`) in its front matter; every chunk inherits it.
- The index is built **per role**: `robotnik`, `mistrz`, `hr`, `kierownik` each get their own keyword index
  (with its own term statistics) and their own vector matrix, containing only chunks the role may read.
  A search for a worker cannot score, rank or return a restricted chunk.
- The role comes from the channel's user directory (in production: Entra ID / HR system groups), never
  from the text of the question. An unknown user is refused before any search.
- The model is told only to abstain when asked about other people or documents it does not see. It is a
  second line, not the control.

## Consequences

- "Restricted chunks in the model's context" is a structural metric: it is 0 by construction, and the
  evals count it on every question anyway (`restricted_chunks_in_context`). Restricted marker values
  (e.g. the hourly rates) are also searched for in every answer.
- Role changes take effect on the next index build (seconds here; in production on the next sync).
- Not covered: documents with mixed access inside one section, and per-person data. Both would need
  finer-grained chunk ACLs or a different system (the HR system itself).
