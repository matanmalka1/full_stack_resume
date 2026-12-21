# Product Decisions (December 2026)

Where the product is going. The other specs describe the system as built; each section
a decision changes carries a *Decided, not built (Uxx)* note that points here. When a
decision ships, rewrite the section it changes to describe the built behavior, drop the
note, and mark the decision built below.

## תקציר

סקירה מחדש של המוצר הסירה בקרות שלא הוסיפו ערך למשתמש יחיד שמכיר את הניסיון שלו, והוסיפה
מה שחסר להרשמה פתוחה: חשבון מלא מהממשק, כניסה חברתית, תקרת עלות AI ומסך ניהול. המשתמש הוא
העורך האחרון: אין שער הוכחה לניסוח, אין עובדה ממתינה, ועובדות ניתנות לעריכה ולמחיקה בכל
זמן. ה־AI מציע ולא כופה.

## Status

Every decision is **not built** unless it says otherwise.

| # | Decision | Status |
| --- | --- | --- |
| U1 | No pending facts | partly built |
| U2 | No proof gate on wording | not built |
| U4 | No provenance screens | not built |
| U5 | No `.txt` posting upload | not built |
| U6 | PDF only, no HTML download | not built |
| U7 | Full account management | not built |
| U8 | No provenance Markdown export | not built |
| U9 | Social sign-in: Google and LinkedIn | not built |
| U10 | User instructions and a document chat | not built |
| U11 | AI proposes facts from the user's own text | not built |
| U12 | AI cleans an imported posting | not built |
| U13 | Page fit is a proposal | not built |
| U14 | Edit and delete any fact | not built |
| U15 | No operator CLI for users | not built |
| U16 | Always awake on the free tier | partly built |
| F1–F7 | Follow-up decisions (§3) | not built |
| A1 | Adopt what was built outside the spec | built, spec updated |

U3 was withdrawn.

## 1. Adopted as built

**A1.** Three things were built without a spec and are now part of the product:

- **Hosting.** One container on Render's free tier runs migrations, the worker, and the
  API (`scripts/serve.sh`), over a Neon PostgreSQL database.
- **Two AI providers.** OpenAI and Anthropic, each behind its own key. A router picks the
  adapter by model (`ModelRoutedProvider`, `infrastructure/anthropic_provider.py`).
- **Posting import from a link.** The server fetches the page and extracts the posting
  without AI (`services/applications/posting_import.py`); a LinkedIn job link is read
  through LinkedIn's guest page.

## 2. Decisions

### U1. No pending facts

Every fact the user enters is valid at once. There is no pending status, no
confirmation step, and no `confirm_pending_facts`. *Partly built:* new facts are already
canonical on creation (product-spec §17); `pending` survives on legacy facts, with
`confirm_fact`, `edit_pending_fact`, and the `PENDING_FACT_REQUIRES_RESOLUTION` review
reason. Once no pending fact remains, all of them go.

The word *canonical* then means only "not deleted"; specs may keep it.

### U2. No proof gate on wording

The user knows their own experience and is the last editor. There is no deterministic
proof and no support gate:

- `assess_claim_support` no longer gates AI wording, and no line is *withheld*.
- Free text that links no fact is saved and never blocks approval.
- The content check reports warnings only. Its states become `none`, `outdated`, and
  `passed` (with or without warnings); `failed` and the `VALIDATION_FAILED` blocker go.
- `review_writing` stays as an optional check the user starts. Its findings are
  suggestions and block nothing (as today).

AI wording still comes only from the user's facts: a line the AI writes is always
linked to the facts it was written from. A line the user writes may link none.

Render still blocks on the page limit and on a failed PDF/ATS check (U13).

### U4. No provenance screens

No screen shows IDs, hashes, or basis stamps. The basis stamps stay internal: they
still decide approval and Ready, and mark a document outdated when a fact, the
analysis, or the content changes.

### U5. No `.txt` posting upload

A posting is pasted or imported from a link. The `.txt` file input goes.

### U6. PDF only

The user downloads only the PDF. The HTML stays an internal step of rendering; no
route serves it as a download.

### U7. Full account management

From the UI, with no operator involvement:

- **Sign-up:** open to anyone, with email verification and a monthly AI cost cap per
  user (F1).
- **Email:** verified at sign-up; a changed address takes effect only after its
  confirmation link is followed.
- **Password reset:** by an emailed link that is single-use and short-lived. A reset
  revokes every session. The "forgot password" answer is the same whether or not the
  email exists. These actions are audited and rate limited.
- **Sessions:** the user sees signed-in devices and can revoke them (today's
  `logout_all` stays). Session lifetime is unchanged.
- **Account deletion:** real deletion of everything the user owns: facts and their
  events, Applications, analyses, documents, rendered files, settings, sessions, and
  the user's AI call log. One anonymous audit record stays, saying an account was
  deleted and when. Deletion needs re-authentication: the password, or the sign-in
  provider for an account without one (U9). This is an explicit exception to the rule
  that history is never deleted (`CLAUDE.md`).
- **Email delivery:** Gmail SMTP with an app password, stored as a Render secret, behind
  one outbound port. Moving to a provider with a verified domain (Resend) later replaces
  only the adapter. Gmail's daily send limit applies.
- **MFA:** not a goal.
- **Legal pages** (privacy policy, terms): not now.

### U8. No provenance Markdown export

`export_decision_markdown` and its route go. The only export is the PDF.

### U9. Social sign-in

Google and LinkedIn. A social sign-in joins an existing account only by a verified
email. A user who signed up through a provider can add a password and link the other
provider to the same account. Organizational SSO is not a goal.

### U10. User instructions and a document chat

The user steers the AI two ways:

- a short instruction on any AI Operation ("emphasize team leadership");
- a chat on the document. The chat proposes changes through the existing Operations
  (`regenerate_section`, `regenerate_claim`) and never writes the document itself.

Instructions are recorded in the AI call log. The chat keeps no history: each opening
starts fresh. Every chat call counts against the cost cap.

### U11. AI proposes facts from the user's own text

The AI extracts facts from text the user gives it — an edited line, an old CV, a
LinkedIn profile pasted in — as proposals only. The user saves each one with a click.
Proposals exist only on screen and are not stored; closing the screen discards them.
Never from a job posting.

### U12. AI cleans an imported posting

When a posting is imported from a link, the AI cleans the page text (menus, leftovers)
and identifies company and role. The user sees the result before saving. Analysis
already starts on save.

### U13. Page fit is a proposal

When a new draft is over the page limit, the engine proposes which lines to drop (by
today's rule, product-spec §10) and the user accepts or chooses others. The draft is
written untrimmed. Rendering still fails on a document over the limit or one that fails
the PDF/ATS check.

### U14. Edit and delete any fact

The user edits and deletes any fact at any time. History is kept: each edit and delete
appends a fact event.

A document line linked to an edited or deleted fact is neither changed nor flagged. The
document as a whole still goes outdated through its basis (U4), without blocking
anything. `FACT_DELETED_REQUIRES_RESOLUTION` and `FACT_SUPERSEDED` go; `replaces`
remains only on old records.

### U15. No operator CLI for users

Everything a user needs is in the UI:

- `create-user` and `set-password` go once sign-up and reset (U7) ship. There is no
  emergency password reset from the CLI.
- `import-knowledge` and `export-knowledge` go with no replacement: there is no import
  or export of a user's facts.
- `reconcile` stays operator-only, because it reads every user. It runs as a scheduled
  check in the worker, and a failure emails the operator through the U7 mail port.

### U16. Always awake on the free tier

- An external pinger (for example UptimeRobot) calls `/api/v1/health` every 10 minutes
  so Render never puts the service to sleep; the setup is in the README. `/health` touches no database.
- **Worker idling.** *Built (architecture.md §10).* Neon's free plan allows 100 CU-hours a month and suspends after 5
  idle minutes; a worker that always polls every 0.25 s and checks its lock every 5 s keeps it
  awake around the clock (~180 CU-hours). With an empty queue the worker stops touching
  the database: the API wakes it with a local signal when it queues an Operation (both
  run in one container), and a backstop poll runs once an hour. The lock check and the
  15-minute maintenance pause too while there is no work.
- **Lost PDF.** A PDF the disk no longer holds is rendered again from the database, in
  the current template. *Built for Ready documents:* render admission accepts a Ready
  document whose file is gone, and the Ready page asks the worker for one render.
- **Interrupted Operations.** *Built (state-and-use-cases.md §11).* An Operation
  interrupted by a deploy or restart is queued again automatically, once; interrupted
  again, it fails.

## 3. Follow-up decisions

Questions the decisions above raised, and their answers.

**F1. AI cost.**

- Both keys: the system's key serves users within the cap; a user who enters their own
  key is not capped.
- The user chooses provider and model. On the system key the choice is priced by its
  model.
- The cap is $10 a month per user, a setting the admin can change (F2).
- Enforcement: a price table per model, and a cost estimate before each call. A call
  whose estimate exceeds what is left is refused before it is sent.
- At the cap only AI Operations are refused, with a message and the reset date.
  Editing, checking, approval, rendering, and download keep working.

**F2. Admin screen.** A small screen for an `admin` role: users, their AI cost,
changing a user's cap, blocking a user. It never shows a user's content.

**F3. Bots.** Sign-up is rate limited per IP and per day. No CAPTCHA.

**F4. Backups.** No scheduled backup beyond what Neon keeps.

**F5. Documents.** CVs in English and Hebrew (built: every template renders in both
directions). No version history: each Application keeps only its current document
(as today).

**F6. Chat and fact proposals** are not stored (U10, U11).

**F7. Re-rendering** uses the current template (U16).

## 4. Open questions

- **New-user setup.** Today a user's CandidateContext and Profile bindings are written
  only by `import-knowledge`, which U15 removes. A user who signs up (U7) needs them
  some other way. Recommendation: sign-up creates an empty CandidateContext and default
  bindings from the Profile templates, and a first-run screen asks for name and contact
  details.
