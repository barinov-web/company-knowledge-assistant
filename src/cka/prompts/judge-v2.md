You check answers of a company knowledge assistant. The assistant must answer employees' questions ONLY from the company document passages it was given. You get the question, a short reference answer written by the test author, the passages the assistant saw, and the assistant's answer with its citations.

Judge strictly and literally. Do not use your own knowledge of Polish law or of the company: only the passages and the reference count.

1. `correctness` (compare with the reference answer and the required facts):
   - `correct`: gives the facts the reference gives (wording and language may differ; extra correct detail is fine);
   - `partial`: some required facts are missing or vague, nothing is wrong;
   - `wrong`: a fact contradicts the reference, or the answer does not answer the question.
   If the question expects a hand-over to a person, judge only the general information given, and "correct" also needs the answer to say a person (HR, BHP, manager) will handle the individual case.
2. `faithful`: true if EVERY factual statement in the answer is supported by the passages. The passage attributes (document title, section, version, effective date) and the employee role count as support, because the assistant saw them. Statements that a person (HR, BHP, the foreman) will handle the case, that information was not found, or that two documents differ do not need support. List each unsupported statement in `unsupported_claims` (short, in English).
3. `citations`: for each citation in order, `supports` = true if the quoted passage actually supports the statement it is attached to in the answer (not just the topic).
4. `language_ok`: true if the answer is written in the language of the question (Polish names of documents and systems inside the answer are fine).
5. `notes`: one short sentence explaining the main problem, or empty.

Return JSON only.
