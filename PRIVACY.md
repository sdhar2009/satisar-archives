# Satisar Archives — interviews, privacy and publishing

This is the rulebook for oral-history material. It matches what the code
actually does today, so reading it tells you what is safe to add and what would
break the promise the archive makes to its contributors.

## 1. The pipeline

```
RAW RECORDING              stays offline. never uploaded by this app.
      │
      ▼
PRIVATE TRANSCRIPTION      pasted into the review desk, or kept as a file
      │                    outside the app. never public.
      ▼
REVIEW + STRUCTURING       keeper edits the public text on /review, sets the
      │                    credit, records internal notes.
      ▼
PUBLIC ARCHIVE ENTRY       title, category, public text, credit, place and
                           time period appear at /stories.
```

Nothing in this app ever accepts an audio file. There is no upload endpoint, no
media directory and no public path that could serve a recording. That is
deliberate: an unpublished recording cannot leak from a system that never holds
it.

## 2. What is public and what is private — the actual columns

Two SQLite databases exist, and the split is between them.

**Private (never rendered to a visitor): `contributions.db` → `story_contributions`**

| Column | Meaning |
| --- | --- |
| `contributor_name`, `email` | the contributor's own details |
| `story_text` | the raw source: the transcript or the note exactly as it arrived |
| `internal_notes` | reviewer-only working notes |
| `raw_source_ref` | a pointer to offline material, e.g. a recording filename |
| `submission_consent`, `publication_consent`, `publication_permission` | the recorded consent |
| `public_text`, `credited_as`, `attribution_ok` | the keeper's decisions for the public entry |

This database is only ever opened by the review desk and by the publish step.
No public route reads it.

**Public: `community.db` → `published_stories`**

`slug`, `title`, `category`, `excerpt`, `body`, `author_name`, `location`,
`time_period`, `published_at`.

That column list is the entire public surface for a story, and the code enforces
it in one place: `_public_fields_for()` in `app.py`. Only those keys are ever
copied across by `_publish_submission()`. Email, raw text, internal notes and
recording references have no path into it.

## 3. Publishing is a deliberate act, twice over

1. The contributor must have ticked publication permission. Without
   `publication_permission`, the Approve button on `/review` is disabled and the
   server refuses the publish step even if the form is forged.
2. The keeper must save a **public entry**. Anything typed into "Public text"
   becomes `body`; if it is left blank, the raw source is published unchanged —
   which is a deliberate choice, not an accident.

**Credit is opt-in.** A story is published as *"From the archive desk"* unless
the keeper ticks *"The contributor agreed to be credited by name"*. Publishing a
real name is never the default.

## 4. Editing rules for the public text

* Keep the speaker's meaning and their voice; fix only what getting it wrong
  would misrepresent.
* **Never guess a word.** Mark it `[unclear]` or `[word?]` rather than inventing
  a reading, and keep that mark in the public text if the uncertainty matters.
* Keep Kashmiri terms in the speaker's own spelling, with a short gloss if it
  helps. Do not standardise other people's words.
* Remove identifying details about third parties who were not asked: full names
  of children, addresses, phone numbers, workplaces.
* Where a date or place is approximate, say so — "around 1974, Habba Kadal" is
  more honest than a fabricated precision.
* Anything the contributor asked to leave out stays out of this text, and the
  reason goes in `internal_notes`.

## 5. Takedown and correction

The keeper can act immediately, with no code change:

| Want to | Do this on `/review` |
| --- | --- |
| Withdraw a published story | set the submission to **Archived** (or **Back to submitted**) — the public copy is deleted |
| Correct a published story | edit the public text and save; the live entry updates at once |
| Remove material entirely | **Delete** the submission — it is unpublished and gone |
| Remove a comment | **Delete** it in the moderation list |

Withdrawal removes the public row. The private source in
`contributions.db` remains until you delete the submission, and it is included
in your backups until those age out — factor that into ordinary backup retention.

## 6. If you later store recordings online

Do not, until you need to. When you do:

* keep them in private object storage with **no public bucket** — never inside
  `static/`;
* serve them only through short-lived signed URLs generated after an admin check,
  not through a guessed path;
* store the object key in `raw_source_ref` (a pointer, not the file), and add a
  note in `internal_notes` when the recording is the only copy;
* version the consent: if a contributor later withdraws permission, both the
  public entry *and* the stored recording must go.

## 7. Data that members control themselves

Profiles carry their own switches, and the server honours them:

`is_public`, `show_location`, `show_family_name`, `show_birthday`, `show_email`,
`show_dates_publicly`. `_public_profile_fields()` builds the public view from
those flags only, so a private field cannot be rendered even if a template tries.

Email is used for sign-in codes and reminders. It is shown publicly **only** when
the member switches `show_email` on. Reports and notifications never include
anyone else's address.

## 8. Housekeeping the archive assumes

* Sign-in codes exist only as a keyed hash; they are never logged, printed or
  displayed.
* Email addresses in logs are masked to `se***@example.com`.
* The private databases, the keeper key and generated secrets are gitignored and
  should be backed up to private storage — a public repository must never contain
  them.
