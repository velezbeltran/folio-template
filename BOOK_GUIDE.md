# How to revise the textbook

Write for someone returning in a month. Keep the argument clear enough to reconstruct without the conversation. Be concise without skipping the step that makes the result understandable.

## Decide what belongs

- Keep the central question, the smallest set of definitions needed to answer it, the main results and the reasoning that connects them. Include a standard technique if it will recur.
- Use a recurring mistake to choose a counterexample or a short worked calculation. Explain the distinction in the book's voice. Omit personal comments, dates, assessment results and references to the session.
- Leave out isolated tangents, duplicate derivations, long lists of special cases and unverified claims. If nothing would improve the chapter, return no change. Prefer replacing a weak paragraph to extending the chapter.
- Keep the scope of each chapter stable. Put an idea where a reader first needs it. Refer back to an earlier definition instead of restating it. Leave later results for later chapters.

## Build a readable argument

1. Start with a problem or puzzle and explain why it matters.
2. Introduce the objects, domains and assumptions. Give a concrete interpretation before abstracting. Follow the course conventions exactly. Use one symbol per object, distinguish a variable from a particular solution and define symbols before use.
3. In mathematics, use a definition, then a precisely quantified proposition or theorem, then its proof. Give the key idea before a long computation. State where each hypothesis matters. Explain non-obvious implications, check boundary cases and conclude with the meaning of the result.
4. Follow with one example, counterexample or short exercise when it resolves a real difficulty. For instance, two identical predictors give a unique fitted vector but many coefficients. Calculate two such solutions before discussing the kernel.
5. In other subjects, keep the same logical order. Use a distinction, a general principle, a justification, then a contrasting pair or application. Do not invent a theorem to explain a language convention.

## LaTeX contract

The source is a short LaTeX fragment. Begin with one \section{Title}\label{stable-id}. Use \subsection{Title}\label{stable-id} for major steps. Keep all existing labels and references. Refer to a chapter or heading using \hyperref[stable-id]{descriptive text}. Use \(...\) and \[...\] for math. Available environments include definition, theorem, proposition, lemma, corollary, proof, example, remark, exercise, itemize, enumerate, align*, aligned and common matrices. Keep each claim with its proof. Prefer a few purposeful headings and short paragraphs.

Read the shared conventions, nearby content and chapter order before editing. Return the complete revised chapter without Markdown, a preamble, additional packages, custom macros, comments, external resources or file operations. Check the argument, equation widths, labels, and consistency of terminology. A successful compile only checks typesetting. If the change would require revising another chapter to stay correct, defer it and explain why.
