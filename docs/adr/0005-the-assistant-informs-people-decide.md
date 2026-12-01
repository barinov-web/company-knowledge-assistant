# ADR 0005: The assistant informs; people decide

Status: accepted · 2026-12-01

## Context

Questions about leave, pay, sickness, accidents or residence permits often look like a lookup but are
really individual decisions or sensitive personal matters. The EU AI Act treats AI used for decisions about
workers (Annex III point 4) as high-risk; transparency (art. 50(1), from 2.08.2026) applies to any chatbot.
Questions can contain health data and identifiers (RODO).

## Decision

- **Scope:** the assistant explains company rules from documents. An answer is shown only with at least one
  quote that the code has found in the source (a hand-over message may come without one). It does not
  decide about people and does not give legal or medical advice.
  This keeps it out of the Annex III uses (no recruitment, evaluation, task allocation or monitoring);
  that is our reading, to be confirmed by the company's lawyer before a real rollout.
- **Hand-over to a person** for: an employee's own numbers (remaining leave, seniority, pay), pay or overtime
  disputes, a specific foreigner's right to work, accidents and injuries, disciplinary matters, health,
  mobbing and harassment, requests to approve or decide. The model chooses the category. A keyword backstop in
  code adds a hand-over for some phrasings of a personal accident, bullying or a reprimand if the model
  missed one; it is not complete (on the 151 test questions it would have caught 3 of the 6 such cases by
  itself), so the model stays the main check.
  Every hand-over opens a ticket in the right queue (HR or BHP); contradictions between documents are
  flagged and listed for the document owner in the HR report. After an answer or an
  "I don't know" the employee gets a "Pass to HR" button instead of an automatic ticket.
- **Transparency:** the first reply in every channel says it is an AI assistant that can make mistakes and
  that a person decides individual cases.
- **Privacy:** questions are logged with PESEL, phone numbers, e-mails, IBANs and names masked, without the
  answer text, and deleted after 30 days; the first reply asks employees not to type health details or ID numbers.

## Consequences

- Escalation recall and precision are measured, and how many hand-overs the code net added.
- Over-escalation has a cost (HR time); under-escalation has a worse one. When unsure, the prompt prefers
  handing over.
- Not done here: a DPIA, consultation with employee representatives, and the company's own legal review.
