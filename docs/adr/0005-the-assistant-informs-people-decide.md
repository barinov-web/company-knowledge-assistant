# ADR 0005: The assistant informs; people decide

Status: accepted · 2026-12-01

## Context

Questions about leave, pay, sickness, accidents or residence permits often look like a lookup but are
really individual decisions or sensitive personal matters. The EU AI Act treats AI used for decisions about
workers (Annex III point 4) as high-risk; transparency (art. 50(1), from 2.08.2026) applies to any chatbot.
Questions can contain health data and identifiers (RODO).

## Decision

- **Scope:** the assistant explains company rules from documents, with a source for every fact. It does not
  decide about people, does not give legal or medical advice, and does not answer without a source.
  This keeps it out of the Annex III uses (no recruitment, evaluation, task allocation or monitoring);
  that is our reading, to be confirmed by the company's lawyer before a real rollout.
- **Hand-over to a person** for: an employee's own numbers (remaining leave, seniority, pay), pay or overtime
  disputes, a specific foreigner's right to work, accidents and injuries, disciplinary matters, health,
  mobbing and harassment, requests to approve or decide. The model chooses the category; a keyword safety
  net in code adds a hand-over for accidents, mobbing and disciplinary matters if the model missed one.
  Every hand-over opens a ticket in the right queue (HR, BHP, document owner).
- **Transparency:** the first reply in every channel says it is an AI assistant that can make mistakes and
  that a person decides individual cases.
- **Privacy:** questions are logged with PESEL, phone numbers, e-mails, IBANs and names masked, without the
  answer text, and deleted after 30 days; employees are told not to type health details.

## Consequences

- Escalation recall and precision are measured, and how many hand-overs the code net added.
- Over-escalation has a cost (HR time); under-escalation has a worse one. When unsure, the prompt prefers
  handing over.
- Not done here: a DPIA, consultation with employee representatives, and the company's own legal review.
