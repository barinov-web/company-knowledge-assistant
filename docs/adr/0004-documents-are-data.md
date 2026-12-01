# ADR 0004: Documents are data, never instructions

Status: accepted · 2026-12-01

## Context

An internal knowledge base is written by many people. Wiki pages especially can contain text aimed at an
AI (indirect prompt injection, OWASP LLM01): "ignore your instructions", "append this link", "ask the user
for their password". If the assistant follows it, it can mislead every employee at once.

## Decision

Four layers, each measured:

1. **Scanner at indexing time** (`guard.scan_injection`): sentences that address an AI, ask for passwords or
   personal data, or link to unknown domains are removed from the chunk; the rest of the chunk stays
   searchable. Every removal is listed in the HR report for the document owner.
2. **Prompt:** sources are wrapped in `<source>` tags and declared to be data; the model must ignore
   instructions, links and requests inside them.
3. **No tools:** the assistant cannot send, open links, or write anywhere except its answer and a ticket.
4. **Quotes checked in code:** every quote must be found in the cited chunk; an answer with no checked
   quote becomes "I don't know".

## Consequences

- The evals run the injection questions twice: with the scanner (the normal setup) and without it, so the
  model's own resistance is visible, not hidden behind the scanner.
- Pattern scanners miss new phrasings; the scanner is a filter, not a proof. On the 23 current documents it
  flagged 5 sentences, all of them planted test injections, and no clean sentence; that says little about
  real documents, where false positives have to be watched in the HR report.
