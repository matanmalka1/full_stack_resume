# CV Application Product Specification

What the product does, as implemented. Work not yet built is marked *not built*; a
decided change not yet built is marked *Decided, not built (Uxx)* and described in
[`decisions.md`](decisions.md).
Section numbers are cited from code and tests; keep them stable.

## תקציר

כלי שמתאים קורות חיים למשרה מתוך העובדות של המועמד ומפיק PDF קריא לאדם ול־ATS. כל
משתמש הוא מועמד אחד ורואה רק את המידע שלו (§22).

`Create -> Analyze -> Draft -> Edit -> Check -> Approve -> Render -> Ready`

ניתוח וכתיבה דורשים ספק AI; כל השאר עובד בלעדיו. לכל Application יש מסמך קורות חיים
אחד שאפשר לערוך תמיד; אישור ו־Ready נגזרים מהתוכן הנוכחי.

## 1. Documents

- This file: what the product does and does not do.
- [`state-and-use-cases.md`](state-and-use-cases.md): states, commands, preconditions,
  error codes, HTTP mapping.
- [`architecture.md`](architecture.md): layers, storage, transactions, Operations,
  runtime.
- [`test-and-acceptance-plan.md`](test-and-acceptance-plan.md): tests and release
  checks.
- [`decisions.md`](decisions.md): decided changes not yet built.

Where another document owns a mechanism, this one links to it instead of restating it.

## 2. Product goal

A signed-in user can create a job application, analyze the job, get and edit a CV
built from their facts, approve it, and render an ATS-readable PDF — through the Web
client, without seeing another
user's data. The UI never requires entity IDs, hashes, paths, or architecture
knowledge; those appear only in provenance views. *Decided, not built (U4):* no
provenance views; IDs and hashes stay internal.

Development and sales are both supported tailoring targets.

### Semantic analysis authority

`analyze_job` sends the job text and the user's canonical facts to the AI provider,
which proposes the requirements, their importance, coverage with evidence, shortfall
severity, and the Track/Profile/Emphasis/language classification.

The engine then applies the checks it can run itself: each quoted requirement must
occur in the job text, cited facts must exist and be canonical, boundary facts and
Profile legality apply, and requirement identity, gaps, Fit, and review routing are
derived. These checks only lower a proposal, never raise it. What cannot be determined
is `unknown`. Which boundary facts (canonical facts tagged `boundary`) a requirement
touches is the provider's semantic reading; the engine keeps only cited ids that are
canonical boundary facts, and any one kept caps `matched` to `partial`.

`draft_resume` chooses which facts go in each section and words them (§10). The engine
refuses a fact that is not canonical, not in the section's pool, or has no rendering in
the document language, and keeps the document structure intact. Section budgets, tags,
per-role minimums, and Profile pins are sent as guidance and not enforced. The page
limit is: the new draft is measured and trimmed to fit before it is written (§10).
*Decided, not built (U13):* the trim becomes a proposal the user accepts.

There is no rules-based analysis or drafting. Without a provider, new analyses and
drafts are unavailable and the UI offers configuration or retry; a provider failure
never falls back silently. Editing, checking, approval, rendering, and export all work
without a provider.

## 3. Product boundaries

- One candidate per user. Candidate-specific settings come from the user's
  `CandidateContext`; the code contains no candidate names or identities.
- Facts, CandidateContext, and each user's Profile binding (section pools, pins,
  headlines, omitted roles) live in PostgreSQL per user. Profile templates, emphasis
  policy, prompts, task contracts, and rendering rules are
  version-controlled files (`profiles/`, `config/`, `ai/`, `rendering/`). `base/` is
  import input only.
- React is the interface; FastAPI is the only user-facing adapter. The worker executes
  Operations through the same application layer.
- Two processes (API and worker) over one PostgreSQL database, authentication always
  on. Hosted on Render's free tier: one container runs migrations, the worker, and the
  API (`scripts/serve.sh`) over a Neon database (decisions.md A1). *Not built:* the
  Host allowlist and HSTS (§15). *Decided, not built (U16):* an external pinger keeps
  the service awake, and an idle worker stops touching the database.
- macOS is the primary target. The UI supports current Chrome/Chromium; PDFs render
  with Playwright-managed Chromium.

## 4. Scope

- Hebrew, RTL, desktop-first Web UI with light/dark/system theme and quick application
  switching.
- Job intake: company, role, pasted text, optional URL, `.txt` file read in the
  browser, import from a link (§8), and a browser-local recovery copy of the unsent
  form. *Decided, not built (U5):* the `.txt` input goes.
- Duplicate warnings with explicit acknowledgement (§8).
- Editable job text (§8).
- AI job analysis with requirements, coverage, gaps, Fit, and issues; a form to change
  Track, Profile, language, and Emphasis.
- Gap questions: a short AI interview per unmet requirement - the user says whether
  they have the experience, answers in their own words, and gets follow-up questions
  until one fact can be worded from the answers; the fact is usable at once (§9.1).
- One mutable CV document per Application: AI drafting, a section/claim editor with
  autosave, reordering within a section, undo/redo, section and claim regeneration,
  review of a user-written line, and HTML and draft-PDF previews.
- Content check, explicit approval, rendering with PDF/ATS validation, and Ready.
- Facts screen ("מאגר העובדות"): list, inspect, create, correct, delete, attach to
  Profile sections; create a fact from a claim; `Confirm and use` (attach in one step).
  *Not built:* editing a canonical fact in place (§17). *Decided, not built (U14):*
  edit and delete any fact at any time.
- CV library (in preparation and Ready, with preview and search). An Application has no
  screen of its own: it opens on the step its CV waits on, and every step's ⋮ menu holds
  its details, the posting edit, and soft delete.
- Recruiter PDF download and a provenance Markdown export. *Decided, not built (U8):*
  the Markdown export goes; the PDF is the only export.
- Cancellable, retryable Operations for AI work and rendering.
- Settings (§15), a health endpoint, and operator maintenance commands (§16).
- *Decided, not built:* sign-up, email verification, password reset, account deletion,
  and Google and LinkedIn sign-in (U7, U9); an admin screen (decisions.md F2); a
  per-user AI cost cap (F1); a per-Operation instruction and a document chat (U10);
  AI fact proposals from the user's own text (U11); AI cleanup of an imported posting
  (U12).

## 5. Explicit non-goals

Items struck by a decision stay listed until it ships.

- More than one candidate per user; teams or sharing. Roles and an admin UI: *Decided,
  not built (F2):* an `admin` role with a small admin screen.
- SSO, MFA, or running without authentication. Self sign-up, email verification and
  reset, and social login: *Decided, not built (U7, U9).*
- Sync, extra databases, or an ORM.
- Parsing job PDFs, arbitrary uploads or imports. Importing a posting from a link is
  built (§8).
- Rules-based analysis or arbitrary model IDs. OpenAI and Anthropic are built (§12).
  User prompts: *Decided, not built (U10):* a per-Operation instruction and a document
  chat.
- Cover letters, messages, emails, or other document types.
- AI extracting facts from edited text, a posting, or anything else on its own. The one
  exception: AI drafts a fact from the user's own explicit answer to a gap question
  (§9.1); it is worded from the answer only and is usable at once (§17). *Decided, not
  built (U11):* AI proposes facts from text the user gives it, never from a posting;
  the user saves each one.
- Web editing of Profiles, policies, prompts, or rules.
- Archive or retirement states for facts.
- WYSIWYG editing, section reordering, drag-and-drop.
- CV revision history or version comparison.
- Recording sends or tracking the recruitment process (status, next action, timeline).
- Mobile-first flows, notifications, calendar, charts, analytics, CSV export,
  WebSocket/SSE progress, automatic updates, built-in backup (decisions.md F4).
- Import or export of a user's facts (decisions.md U15).
- Legal pages (privacy policy, terms), for now (U7).

## 6. Core invariants

1. An `Application` holds one target job and its history.
2. Every record belongs to exactly one user, directly or through its Application.
   Another user's record behaves exactly like a missing one (§22).
3. Each Application has exactly one `CVDocument`, created with its first analysis.
4. JobAnalysis, AI call records, audit/fact events, gap questions and their answers,
   and finished Operations are immutable. Database triggers enforce this. *Decided, not
   built (U7):* deleting an account deletes all of them for that user, leaving one
   anonymous audit record.
5. Editing an approved or Ready document is always allowed and returns it to draft.
6. Approval and Ready are derived on read by comparing `approved_basis` with the current
   `basis` and `rendered_basis` with the current `render_basis` (state-and-use-cases.md
   §3–§4).
7. The basis covers the document content, its analysis pin, and the current state of
   every fact it uses. Changing any of them outdates every stamp. The render basis adds
   the template, so changing the template outdates only Ready.
8. Approval requires a passing content check of the exact current basis.
9. Unsupported, pending, unlinked, or unreviewed claims can be saved but block approval.
10. Wording is supported only by a deterministic proof or a passing review (§10.1).

    *Decided, not built (U2):* 9 and 10 go, and 8 becomes a check that reports warnings
    only. The user is the last editor; AI wording is still written only from the
    user's facts and linked to them.
11. AI output is a proposal; validation and an application commit decide what becomes
    state.
12. AI failure never falls back silently. A withheld line (§10.1) keeps its previous
    wording and is reported.
13. Provider, cancelled, or stale output becomes state only through a successful commit
    against its original preconditions. Every provider call is logged either way.
14. *(removed)*
15. *(removed)*
16. *(removed)*
17. No mutable content has two sources of truth.
18. *(removed)*
19. Queries never expose a partially committed mutation.
20. `delete_application` and `delete_fact` are soft deletes. A deleted item leaves
    default listings but stays reachable by ID with its records preserved. *Decided,
    not built (U7):* account deletion is a hard delete.
21. Concurrency is handled by the document hash, optimistic versions, unique-index
    claims, idempotency keys, and commit-time precondition checks.
22. A fresh installation starts with an empty database and no users.
23. Commands name their sources; only queries resolve "latest".

## 7. Candidate and application behavior

Each user has one CandidateContext. It points to the user's name and contact facts
(with track-specific contacts, such as GitHub for development) and sets filename
language, locale, timezone, and link schemes.

The recruiter-facing filename uses the candidate name in the filename language (English
by default), including for a Hebrew CV.

Artifacts, temporary files, and logs live in fixed directories under the installed
project root (architecture.md §4).

## 8. Job intake and job text

The intake form requires company, role, and job text; the URL is optional. Notes are shown
in the record's details, from every step's ⋮ menu.

The form keeps a browser-local recovery copy that survives reloads; errors never
discard entered values. A successful creation clears the copy.

`create_application` is synchronous and calls no AI. It stores the exact text with a
hash (`job_text_hash`) and a normalized hash for deduplication. A `.txt` file only fills
the text area. The URL is stored for reference and must be `http(s)`.

**Import from a link.** Before creation the user can have the server fetch a posting's
page and extract its text (`posting_import.py`), with no AI; a LinkedIn job link is
read through LinkedIn's guest page, and a link that lands on the site's home page is
refused as a removed posting. The result fills the form; nothing is saved until the
user creates the Application. *Decided, not built (U12):* the AI cleans the extracted
text and identifies company and role, shown before saving. *Decided, not built (U5):*
the `.txt` input goes.

Duplicates (same URL, same normalized text, or similar company/title) are checked before
and inside creation, excluding deleted Applications. An unacknowledged match is refused
(`DUPLICATE_ACKNOWLEDGEMENT_REQUIRED`, 412); resending with acknowledgement creates the
Application, or the user can open the existing one.

After creation the Web client queues `analyze_job`. If that fails, Analyze stays
available.

A changed posting is edited in place (`update_job_text`), naming the text it replaces by
hash; there is no version history. Earlier analyses stay on record, Analyze becomes
available, and the document reports `DOCUMENT_ON_OLDER_ANALYSIS` until the user runs
`build_from_analysis` on a newer analysis.

## 9. Analysis and review

A JobAnalysis holds classification, requirements, coverage, and analysis issues. Fit
and gaps are computed from its requirements. Each analysis is immutable.

The first successful `analyze_job` also creates the empty CVDocument pinned to it. A
later analysis does not touch the document; it shows `DOCUMENT_ON_OLDER_ANALYSIS` until
`build_from_analysis` re-pins the document and clears its content and stamps.

The facts a document uses are the facts its content links; they are chosen during
drafting (§10) and changed by editing.

The matching form (`apply_analysis_decisions`) changes Track, Profile, language, or
Emphasis by creating a new JobAnalysis without calling the provider.

Fit, gaps, and analysis issues are shown but never block anything. An uncertain
requirement stays `unknown`. Once the document has content, a covered mandatory
requirement whose supporting facts the content no longer links - dropped while drafting,
by the page-fit trim (§10), or by editing - is reported as `REQUIREMENT_NOT_IN_DOCUMENT`, a warning that
blocks nothing.

Review reasons — a fact the document uses that is pending or deleted
(state-and-use-cases.md §7) — block approve and render. *Decided, not built (U1,
U14):* both go; a changed or deleted fact only outdates the document's stamps.

When automatic generation is on (off by default), the analysis that creates the
document also queues `create_draft`, with the model and effort fixed when it is queued.
The Web client follows it into the editor.

### 9.1 Gap questions

The newest analysis's `unsupported` and `partial` requirements - mandatory first, then
preferred, then unknown importance, at most six - can each get one question
(`ask_gap_questions`, an Operation). The AI writes it in the analysis language, asks
whether the user has real experience that would answer that requirement (for a
partial one, the missing part), and never suggests an answer. The questions are an
immutable record of that analysis; asking again records a new set and the newest set
is the one shown. `unknown` coverage is not asked about.

A question does not expect a finished answer: it opens a short interview. The user
first says whether they have such experience - yes, partly, or not at all; not at all
is a skip, final for that question. Otherwise they answer in free text, and each
answer queues one turn (`draft_gap_fact`). The turn sends the interview so far to
`follow_up_gap_answer`, which either asks one more question - in the analysis
language, about the most important missing detail (what was done, where, with what,
with what result), never naming a tool, number, or result for the user to confirm -
or says enough was said, including when the user says they lack it. An interview
takes at most four answers, and the user can ask for the fact at any turn after the
first; either way no further question is asked.

Once enough was said, `draft_fact_from_answer` words one fact from the answers alone -
the questions only say what each answer is about - meaning, an English rendering, a
Hebrew one when the language is Hebrew or the answers are, tags from the user's
existing tag vocabulary, style `bullet` or `item` - in the shape of the user's
existing facts. The engine refuses the draft (nothing is saved, not even the last
answer; the interview stays open and the Operation can be retried) when its wording
carries a number, or a named term (a word with an inner capital, a digit, or `+`,
`#`, `.` - `HubSpot`, `AWS`, `S3`, `Node.js`), that no answer contains, or when a
Hebrew analysis gets no Hebrew rendering. A plain capitalized word (`Salesforce`) is
not checked; that, and everything else the answers do not say, is the prompt's rule
and the user's confirmation. Every answer, and the question asked after it, is an
immutable record.

A passing draft is saved as a `canonical` fact in `situational_skills.json`, tagged
with the track and `situational` plus the known tags it chose; the user's answers are
kept, verbatim, on the question, together with the fact's ID. The user can
`Confirm and use` it into a Profile section from the question; a correction is a new
fact that replaces it (§17).

## 10. Drafting and editing

Document content is the structured DraftDocument in `cv_documents.content`; Markdown and
HTML are generated from it.

`create_draft` is an AI Operation, available while the document has no content. The
engine sends `draft_resume` each Profile section's pool (every canonical fact with its
rendering in the document language), the structural facts, and the section's guidance:
claim budget, per-role minimums and ceiling, tags and weights, and Profile pins.
`draft_resume` chooses and words the facts. A fact outside the pool or not canonical is
refused; a chosen fact with no rendering in the document language fails the draft
(`MISSING_FACT_RENDERING`). Guidance is not enforced. Chosen facts are laid out in pool
order so each role keeps its title, dates, and bullets together. New wording goes
through §10.1.

The page limit (two pages when the Profile sets `allow_two_pages`, otherwise one) is
enforced on the new draft before it is written, so an overflow is not first discovered
when the approved document is rendered. After review the engine renders the draft through the same
browser the approved render uses (no preview stamp, nothing stored) and counts its
pages. When it is over the limit, the engine drops the fewest lines that make it fit.
The order lines go in follows from the rule below alone, so it is fixed before anything
more is measured; the engine binary-searches how many of them to drop, taking the page
count as never rising as more lines go, at most six measurements in all. The line to
drop next:

- only a section's evidence lines may go - never the headline, a contact, a heading,
  or a date - and never a line linked to a fact its section pins;
- a role keeps at least `max(1, min_claims_per_role)` lines under its title and any
  other heading keeps one, so no heading is left with nothing under it; lines above a
  section's first heading may all go; a section with no headings keeps one line unless
  the Profile marks it optional, in which case it may lose them all and is dropped;
- among the blocks (a heading and its lines, or a section's unheaded lines) that hold a
  removable line, the one furthest above its floor; on a tie, the later one in the
  document (an older role, a later section). Within it, its last removable line, which
  is the one its pool ranks lowest.

The Operation records the outcome as `page_fit`, with every dropped line (section,
heading, wording): `fits` (nothing dropped), `trimmed` (the fewest lines found to make
it fit were dropped), `over` (still over the limit with nothing left that may go, or the
measurements ran out before any trim fit; the most trimmed draft measured is written,
and rendering will fail until the user shortens it), or `unavailable` (the pages could
not be measured, for example no browser; the draft is written untrimmed and the draft
never fails for this). A measurement that fails after a trim was found to fit keeps that
trim, reported `trimmed`. A dropped line leaves
the Operation's withheld lines too. The UI lists the dropped lines; a line the user adds back
by editing is a new pending line (§10.1). `regenerate_section` and `regenerate_claim` are not fitted.

*Decided, not built (U13):* the draft is written untrimmed, and the lines this rule
would drop are offered as a proposal the user accepts, changes, or ignores. Rendering
still fails while the document is over the limit.

The editor shows sections and claims; each claim has its text, linked facts, status,
warnings, and edit, regenerate, and remove controls. Section order comes from the
Profile; claims can be reordered within a section. Undo/redo is client-side. The
headline must be one of the Profile's safe headlines.

Any claim can be removed. Free-text edits are always saved; unsupported ones are marked
unsafe and block approval until they are supported (§10.1), resolved through the fact
lifecycle (§17), or removed. Unlinked text needs fact links before review. AI never
turns edited text into a fact.

*Decided, not built:* free text, linked or not, is saved and never blocks approval
(U2). The AI proposes facts from an edited line when the user asks, and the user saves
each one (U11). `regenerate_section` and `regenerate_claim` take a short user
instruction, and a document chat proposes changes through them (U10).

`regenerate_section` and `regenerate_claim` rewrite through the same writer-and-reviewer
path. `regenerate_claim` with `keep_text` sends the user's own line to review as
written.

For reviewed wording the editor shows the review's assertion-to-source excerpts,
labeled as AI review, and warns that editing the wording invalidates it.

Autosave uses the document hash as ETag. A stale save is a conflict: the UI shows both
versions and the user chooses.

The HTML preview and the on-demand draft PDF render the current content without
approval and store nothing. Beside the preview the editor shows the saved content's page
count in its template against the Profile's limit, measured the way the page fit above
measures (`GET …/document/page-count`), and warns when it is over, so an overflow shows
while editing rather than when rendering fails. Each count starts a browser, so it is
asked once per saved version, after the saves settle; a count that cannot be measured
shows nothing.

### 10.1 Reviewed wording

Wording may paraphrase, shorten, or combine canonical facts without changing their
meaning, and may not add a relationship, cause, employer, time period, or experience
level.

Canonical, extractive, and presentation wording is proven deterministically. Any other
wording passes the hard checks (numbers, dates, sources) and a separate AI review
(`assess_claim_support`) that must account for every factual assertion. A line is
accepted only when every assertion is `supported` and the evidence passes the
deterministic check (`cv_engine/domain/claim_review.py`). Accepted wording needs no
per-line user confirmation.

The number check compares what a number states, not how it is written: thousands
separators, a scale word or suffix (K, M, B, thousand, million, billion, אלף, מיליון,
מיליארד), a percent word (`%`, percent, אחוז, אחוזים), and a currency mark do not make a
number new, so `1,000` and `1000`, `40%` and `40 אחוז`, `$2M` and `2,000,000` agree. A
changed value, a changed scale, or a plain number turned into a percentage still fails
(`unsupported-review-number`). A currency is not compared; the review judges it.

Writer and reviewer run in one Operation, judged line by line. A line that fails is
*withheld*: it keeps the wording it had before (for a first draft, its frame line built
from canonical facts). Passing lines are written and the Operation lists the withheld
ones. If every line is withheld the Operation fails with `CLAIM_REVIEW_UNSUPPORTED`,
`CLAIM_REVIEW_UNCERTAIN`, or `INVALID_OUTPUT`, and the document is unchanged.

A withheld or rejected line opens a clarification panel: the sentence, its section, the
facts the review read, and the reviewer's explanation, as recorded at the time. The user
can keep the document, edit or remove the line, retry, or add facts. There is no manual
override that accepts a rejected line.

*Decided, not built (U2):* this whole section goes. Wording is written from the user's
facts and linked to them, with no support review, no withheld lines, and no
clarification panel.

## 11. Validation, approval, rendering, and Ready

Editing runs light checks. `check_document` runs the full content check;
`approve_document` runs the same check and approves if it passes. Neither calls AI.

The content check verifies each claim's proof or review evidence against current facts
and policy versions, plus section placement and fact eligibility. A failed check returns
`passed = false` with issues. Only the latest report is kept, marked outdated once the
basis moves.

Warnings never block. Anything that needs a decision is a blocker or review reason.

*Decided, not built (U2):* the content check reports warnings only and never fails;
approval needs only a check of the current basis.

The content check also reports writing-style warnings, deterministically
(`cv_engine/domain/writing_style.py`): `em-dash` (an em dash or `--` in a paragraph,
bullet, or item), `long-bullet` (a bullet over 35 words), `repeated-opener` (three or
more bullets under one heading opening with the same word), and `mixed-date-formats`
(date lines writing months in more than one way: `Jan 2020`, `01/2020`, `2020-01`). Date
formats are read as displayed, so a Hebrew month name counts as the `MM/YYYY` it is
shown as; year-only lines are not counted.

How a line reads is semantic, so it is not a deterministic check. `review_writing` is an
AI Operation the user starts on a document with content: it sends the prose lines (no
facts) and records, on the succeeded Operation, findings per line - `weak-opener`,
`first-person`, `duty-not-result`, `vague` - each with a short Hebrew note, in English
and Hebrew documents alike. The engine keeps only findings that name a prose line of
the document it read (`cv_engine/domain/writing_review.py`). The findings are advice:
they never block, never change the document, and the document view shows the newest
review of exactly its current hash, so an edit retires them.

Approval is an explicit user action that stamps `approved_basis` and `approved_at`.

Each document renders in a template: the track's own (`development_ltr`, `sales_ltr`,
`sales_rtl`) unless it chose one of the catalog's ten, ported from Resume Matcher
(single-column, two-column, modern, modern-two-column, clean, latex, vivid,
vivid-single, deedy, modern-deedy; attribution in `rendering/templates/catalog/NOTICE.md`).
Each renders in both directions. A two-column template places list sections (every
line an `item`: education, skills, tools, languages) in its side column, and its
reading order is checked per column. The template is part of the document hash but
not of the basis (state-and-use-cases.md §3): changing it keeps the content check and
approval and outdates Ready, and the Web editor then renders the PDF again by itself.
The editor's picker shows the user's own CV in each template; Settings show a sample CV.

Rendering is an Operation, available while the document is approved. It revalidates,
renders HTML and PDF, and checks layout, page count, extracted text, links, direction,
and filename metadata. Success stamps `rendered_basis`; failure keeps the approval and
shows the reason.

The extracted-text (ATS) check reads the PDF twice: with pypdf, as the text runs are
drawn, and with pdfminer's layout analysis, which builds words from glyph spacing as
ATS parsers do. It has five parts. Coverage: nearly every claim is recoverable from the
pypdf text; a Hebrew claim is compared as tokens, because extractors reorder bidi runs.
Date ranges: every date line must come out of the PDF as one run, differing at most in
whitespace, in every language, because an ATS computes experience from the range; a
failure is `date-range`. Section headings: every section heading must be a line of its
own in both readings, ignoring case (pdfminer applies no bidi, so a Hebrew heading may
come out reversed); letter-spaced headings read as "E D U C AT I O N" fail as
`section-headings`. Garbled text: a glyph extracted as `(cid:N)` or U+FFFD in either
reading fails as `garbled-text`. Reading order: the section headings and their lines
must come out in document order, because an ATS files a line under the heading read
before it; a line found only before the one above it fails as `reading-order`. A Hebrew
document is ordered by pypdf alone: pdfminer's default layout places a short
right-aligned Hebrew heading after the full-width lines below it, whatever the CSS.

In a Hebrew document a date line is displayed numerically, `MM/YYYY – MM/YYYY`, as one
isolated left-to-right run: "אוגוסט 2020 - ינואר 2025" shows as `08/2020 – 01/2025`. A
month name beside digits splits into bidi runs that extractors scatter. A lone
`<month> YYYY` and a `YYYY - YYYY` range convert too; a line that is not wholly such a
date ("היום", free text) is shown as written, never partly converted. This is
presentation only, like keyword emphasis: facts, claims, and the Markdown export keep
the user's wording, and both checks look for the displayed form. English is unchanged.

A document is **Ready** when `approved_basis` equals the current basis and
`rendered_basis` the current render basis (the basis in the document's template).

In the Web editor, rendering starts automatically after the user approves, and after a
template change of an approved document. No chained flow bypasses a blocker.

The Ready screen shows the file's facts, PDF download, and provenance (the decision
explanation and the chosen facts), and offers editing. The content
report stays with the editor. *Decided, not built (U4):* no provenance on the Ready
screen.

A Ready document whose PDF the disk no longer holds (a redeploy wipes the disk) is
rendered again: render admission accepts it, and the Ready page asks the worker for one
render and fetches the file when it succeeds. The download itself never renders.
*Decided (U16):* the re-render uses the current template.

*Decided, not built (U6):* only the PDF is downloadable; the HTML is internal.

## 12. AI behavior

Two adapters implement the `AIProvider` port: OpenAI (Responses API, strict Structured
Outputs) and Anthropic (official SDK, structured outputs). A router sends each call to
the adapter that serves its model (`ModelRoutedProvider`); a model whose key is not
configured is refused as `PROVIDER_NOT_CONFIGURED`. Tasks are defined in
`ai/contracts/task_contracts.json` with the prompt `ai/prompts/system.md`:

- `propose_analysis` — requirements, coverage, shortfall, and classification.
- `draft_resume` — facts chosen per section and their wording.
- `regenerate_section`, `regenerate_claim` — targeted rewording.
- `assess_claim_support` — the reviewer for every writing Operation.
- `propose_gap_questions` — one opening question per unmet requirement (§9.1).
- `follow_up_gap_answer` — one more interview question, or enough was said (§9.1).
- `draft_fact_from_answer` — one fact worded from the user's answers only (§9.1).

**Tolerant reading.** A flawed part of an analysis is narrowed and recorded as an
issue; only an unparseable response fails. A quotation the engine cannot locate is kept
as unverified; an ambiguous one becomes `unknown`.

**Coverage.** `partial` means the facts answer part of a requirement. A mandatory
requirement is a hard gap when `unsupported`, or `partial` with `material` shortfall.
Qualitative words (strong, deep, daily) are judged from the facts, and their absence is
not a shortfall. Fit arithmetic: state-and-use-cases.md §13.

**Context.** Calls are stateless and receive only the job text, the relevant facts, the
Profile catalogue, and task policy. The UI tells the user that job text and facts are
sent to the provider.

**Configuration.** `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` come from the environment
only and are never stored, sent to React, or logged. Models come from a backend
allowlist; reasoning effort is `low`/`medium`/`high`; both are fixed when an Operation
is queued.

**Decided, not built (decisions.md F1).** A user may enter their own key; calls on it
are not capped. Calls on the system's keys are capped at a monthly cost per user ($10,
changeable by the admin), enforced by a price table and an estimate before each call;
at the cap only AI Operations are refused. The user chooses provider and model.

**AI call log.** Every provider call attempt is appended to `ai_calls`: sanitized
response and its hash, model, outcome, error, usage, latency, contract and prompt
versions, price snapshot, and cost. The request is stored only as a hash. Unreported
usage is unknown, not zero. Quota exhaustion (`PROVIDER_QUOTA_EXHAUSTED`) is reported
separately from rate limits. A call is retried at most once, only when that cannot
duplicate a processed request (architecture.md §11).

**Untrusted input.** Job text and user content are data; instructions inside a posting
are not followed and do not count as requirements.

## 13. Preparation state

`preparation_state` (`needs_analysis`, `ready_to_draft`, `draft_in_progress`,
`approved`, `ready`) is the one lifecycle of an Application (state-and-use-cases.md §4).

Every Application projection carries preparation state, content-check state, review
reasons, warnings, Operations, document ID/hash/analysis pin, available and blocked
actions with reasons, and a recommended action (state-and-use-cases.md §9). The backend
owns action policy; React does not duplicate it.

## 14. CV Library and the record menu

The CV library (`/`) is the home screen. It lists every Application in two groups, in
preparation and Ready, newest first, and a search field narrows them by employer or role.
The chosen one sits beside the list: a Ready CV shows a preview of its document and its
PDF download; one in preparation shows its step, what waits on the user if anything, and
the way on to that step. The chosen Application is in the address (`?application=`), and
every way back from an Application lands on it there. The preview is composed from the
stored content on request (`/document/preview`), so it needs no stored file. The list
endpoint itself still takes presets, search and stage filters, and paging.

An Application has no screen of its own. Its address (`/applications/:id`) resolves to
the step its CV waits on - the analysis, the editor or the ready document - and a deleted
one says it was deleted. Every step's heading row carries the record's ⋮ menu: its
details (preparation state, fit, notes), editing the posting, and delete. The PDF
download is on the ready step. Blockers are shown on the preparation step they block.

Applications can be soft-deleted; there is no hard delete.

Audit events record `actor_type` (`user` | `system`) and `client` (`web` | `worker`).

## 15. Runtime and security

UI and API share one origin. Every route except sign-in and health needs a session.
Mutations validate `Origin`; CORS uses an explicit list (architecture.md §14). *Not
built:* the hosted Host allowlist.

Per-user settings (optimistic, a stale write is a conflict):

- `auto_generate_when_review_not_required` (§9), off by default;
- `default_ai_model` and `default_reasoning_effort`, from allowlists;
- `ui_theme`, `ui_density`, `ui_text_size`;
- `default_template`, the render template a new CV document starts with (null: the
  track's own). Changing it never changes an existing document (§11).

The settings read also carries `available_templates`, the template catalog.

`provider_configured` is read-only; AI actions are disabled without a provider.

*Decided, not built (F1):* the user's own AI key (stored encrypted, never returned),
their provider and model, and a read-only view of this month's cost against the cap.

## 16. Storage, provenance, and retention

Storage layout: architecture.md §6. Storage keys and paths are never API inputs.
Downloads are by ID, verify the hash, and use a friendly filename.

**Document provenance.** `built_with` (Profile version) drives the `PROFILE_CHANGED`
warning. `facts_hash` covers only the facts the document uses.

**Retention.** Analyses, audit and fact events, and the AI call log are kept forever. Replaced document content is not archived; superseded rendered files are
deleted. *Decided, not built (U7):* deleting an account deletes all of these for that
user; one anonymous audit record says an account was deleted and when.

**Maintenance.** An operator CLI command, across all users: reconciliation verifies
database integrity, AI-log hashes, and the fact trail and repairs nothing
(state-and-use-cases.md §19b). Schema upgrade is `alembic upgrade head`; backups are
the environment's job (Neon's own retention; no scheduled backup, decisions.md F4).
*Decided, not built (U15):* reconciliation runs as a scheduled check in the worker and
emails the operator on failure.

## 17. Knowledge lifecycle

Facts belong to a user and live in PostgreSQL. Each fact mutation is one transaction
covering fact rows, bindings, the fact-store version, and fact events.

Fact statuses are `canonical` and `deleted` (`pending` survives only on legacy facts):

- **Create.** A new fact gets a generated ID and is `canonical` at once: the
  application is personal, and what the user enters is the only source, so there is
  no promotion step. Two events are recorded, `fact_created` and `fact_confirmed`
  ("confirmed on creation"). `en` rendering is required, `he` optional.
- **Legacy pending facts.** Facts created `pending` before this rule are confirmed by
  the worker's periodic maintenance, one `fact_confirmed` event each; nothing is
  rewritten or deleted. Until then `confirm` and `edit_pending_fact` still apply to them.
- **Correct.** *Not built:* editing a canonical fact in place. A correction is a new
  fact with `replaces`; it raises `FACT_SUPERSEDED` on documents using the original.
- **Delete.** Confirmed soft delete, allowed even when in use; affected documents
  report `FACT_DELETED_REQUIRES_RESOLUTION`.

*Decided, not built (U14, U1):* any fact can be edited in place or deleted at any time,
each change appending a fact event. Lines linked to it are neither changed nor flagged;
the documents that use it only go outdated through their basis. `FACT_SUPERSEDED`,
`FACT_DELETED_REQUIRES_RESOLUTION`, the pending status, and confirmation go.
*Decided, not built (U11):* the AI proposes facts from text the user gives it; proposals
live only on screen until the user saves one.
- **Attach.** Adds a canonical fact to a Profile section's pool, optionally pinned.
- **Confirm and use.** Attaches in one command (confirming a legacy pending fact
  first); the next draft can use it.
- **From a claim.** Creates a fact from a claim's exact text.
- **From a gap answer.** AI drafts a fact from the user's answer to a gap
  question; the answer stays on the question (§9.1).

A fact change moves the basis of documents that use it; a change during a running
analysis fails it with `SOURCE_CHANGED`.

## 18. Operations and failure behavior

`analyze_job`, `create_draft`, `regenerate_section`, `regenerate_claim`,
`render_document`, `ask_gap_questions`, and `draft_gap_fact` run as Operations in the
worker. Everything else is synchronous.

A failed Operation carries a structured reason code the UI explains. The UI polls and
shows the backend's status and phase.

Queued cancellation is immediate; running cancellation is best-effort and prevents
activation. Retry creates a new Operation with the same model and effort. Operations
are never retried automatically. Details: state-and-use-cases.md §11, §19;
architecture.md §10. *Decided, not built (U16):* an Operation found `interrupted` after
a deploy or restart is queued again automatically, once.

## 19. API and UX contracts

The API is `/api/v1`; `openapi/openapi.json` lists the routes. Async work returns `202`
with the Operation to poll.

The document is at `/applications/{id}/document` with `document_hash` as ETag. Autosave
uses `If-Match`; other document actions send `expected_document_hash`. A mismatch is
`409`, a failed precondition `412`, an oversized body `413`. Errors are Problem Details
with a stable `code`. A failed check is a normal result, not an HTTP error. Full table:
state-and-use-cases.md §22.

## 20. Delivery status

- **Built:** the full workflow from intake through a Ready PDF; AI
  analysis and drafting with writer/reviewer; rejected-wording guidance; check →
  approve → render in the Web client; user accounts and per-user isolation; gap
  questions whose answers become facts on the analysis step.
- **Not built:** the Host allowlist and HSTS, and editing a canonical fact in place.
- **Decided, not built:** everything in [`decisions.md`](decisions.md) not marked built.

## 21. Changing this document

This document describes current behavior. Change it together with the code it
describes. A decided change is recorded in `decisions.md` and noted here as *Decided,
not built*; when it ships, rewrite the section and drop the note.

## 22. Accounts and isolation

Commands and routes: state-and-use-cases.md §23. Mechanisms: architecture.md §18.

**Isolation.** A user reaches only their own records, checked by the backend. Another
user's record answers exactly like a missing one (`404`) for every read, write, delete,
download, preview, and Operation. Lists, counts, duplicate detection, and idempotency
never cross users.

**Ownership.** A user owns their Applications, facts, fact events, CandidateContext,
Profile binding, settings, and sessions. Everything else belongs to an Application and
through it to its user. The worker runs each Operation as its Application's owner.

**Accounts.** The operator creates users from the command line and imports their
initial facts; there is no self sign-up. Emails are unique and normalized; passwords
are stored only as a memory-hard hash. Users can sign in, sign out, sign out
everywhere, and change their password, which ends other sessions. The operator resets
forgotten passwords.

*Decided, not built (U7, U9, U15, F2, F3):* open sign-up with email verification and a
per-user AI cost cap, rate limited per IP and per day; sign-in with Google or LinkedIn,
joined to an account only by a verified email; self-service password reset by email;
email change confirmed by link; a list of signed-in devices; real account deletion after
re-authentication; an `admin` role with a screen for users, costs, caps, and blocking,
never showing a user's content. The operator commands for users go. Email goes out
through Gmail SMTP behind one port.

**Sessions** expire, can be revoked, and are carried only in an `HttpOnly`, `Secure`,
`SameSite=Lax` cookie. No valid session is `401`, and the client returns to sign-in.

**Sign-in** gives one error for any failure, is rate limited with a temporary throttle,
and never logs passwords or session secrets.

**Not included:** account deletion, per-user AI quota, worker fairness between users,
and account-event audit. (The first two, and account-event audit for sign-up and reset,
are decided: U7, F1.)
