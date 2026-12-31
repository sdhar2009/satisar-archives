# Satisar Archives — Workflow and Mechanism Brief

**Scope.** This document describes how Satisar Archives works: who uses it, what each surface does, how content moves through moderation, who can see or change what, and which operational limits apply.

**Time.** All times in this brief are India Standard Time (IST, UTC+05:30) unless marked UTC. The daily digest runs at 09:00 IST (03:30 UTC).

**Status labels.** Behavior described in plain text is current in `app.py`. Items marked `[Planned]` are agreed policy or intended UI behavior that is not yet implemented in the codebase.

---

## 1. What Satisar Archives Is and Who It Is For

Satisar Archives is a free digital archive of Kashmiri heritage. It keeps folktales, elder interviews, songs and chants, historic places, Rajatarangini material, the Panchang calendar and related cultural knowledge in one readable, searchable place. It also provides light community features so readers, families and researchers can share memories, follow updates and connect around that heritage.

It is for:

- Kashmiri families and diaspora communities who want to preserve stories, language, recipes and memories.
- Elders and tradition-bearers whose interviews, songs and recollections are recorded and credited.
- Students, teachers, writers and researchers who need a citable, curated reference.
- General readers and well-wishers who want to learn about Kashmiri culture and contribute corrections or memories.

### Non-Goals

Satisar Archives is explicitly **not**:

- **Not a chat app.** There are no dedicated chat boxes, live direct messages or chat rooms. Members can send only short, one-way Private Notes (for example, “let’s connect elsewhere”) through a public profile.
- **Not a news or live current-affairs forum.** Heritage-related uploads are welcome within the archive’s subject areas, but the site is not a place for breaking news, live political debate or current-affairs commentary.
- **Not an unmoderated social network or a paid/commercial directory.** Contributions wait for Archive Keeper approval, profiles and community surfaces are moderated, and the archive does not sell listings or run a commercial directory.

---

## 2. Roles

| Role | How the person gets it | What the role can do |
| --- | --- | --- |
| **Guest** | Any logged-out visitor. The site issues a signed `satisar_vid` browser cookie so guest actions and preferences stay tied to the browser. | Read all public archive pages and published stories; browse public profiles and the community feed; submit a contribution through `/contribute`; submit a correction or removal suggestion through `/suggest`. Guests do not have a profile, cannot create or edit a profile, cannot post community items, cannot send Private Notes and cannot enter Family Rooms. |
| **Signed-In Member** | Registers through `/profile` by confirming a 6-digit email OTP; the account is bound to the browser. A member may also set an optional password of 12–128 characters. | Everything a Guest can do, plus: manage a profile, privacy switches, dates, saved stories and notifications; post and reply in the community; send and receive Private Notes; create or join Family Rooms; and choose whether a contribution shows their display name and/or `@handle`. |
| **Room Owner & Room Member** | A Signed-In Member creates a Family Room at `/rooms` and becomes its `owner`; another Signed-In Member joins with the room’s 6-character invite code and becomes a `member`. | Both roles can read the room, add room stories and, when a story’s family has given publication permission, send that room story to the public `/contribute` review queue. Rooms are invite-only and private. Current routes check room membership, not a separate owner-only power; the `owner` value records who opened the room and is shown beside that member. |
| **Archive Keeper (Admin)** | Signs in at `/admin/login` with the keeper key. A successful sign-in creates a server-side admin session that lasts 12 hours. Admin routes are not available through a normal member account. | Accesses `/review` and `/admin/*`: reviews and edits contributions, approves/archives/deletes them, applies or rejects correction suggestions, removes comments and story reflections, sends prompts and digest mail, inspects operational status, and moderates members with temporary mutes or permanent flags. |

---

## 3. Core Surfaces & Rules

### 3.1 Contributions — `/contribute`

- Both **Guests** and **Signed-In Members** can submit a contribution.
- Guests choose whether to show a display name. Signed-In Members can additionally choose to hide their display name and/or their `@handle`; when both are hidden the entry is credited as anonymous.
- Every contribution starts in status **`submitted`** and waits for Archive Keeper approval. Nothing reaches the public `/stories` surface automatically.
- The submission keeps private source details (including the contributor email and the raw text) separate from the public text and credit that the Archive Keeper selects for publication.
- A submission can include one optional document (`.pdf`, `.docx` or `.txt`, up to 25 MiB, and a PDF may have at most 50 pages), up to five images, and one cover photograph. A signed-in member can also include their `@handle` as a credit if the submission has publication permission. The attached document is processed in memory and forwarded to the archive desk; its text is not written to local disk.
- A matching title and story text sent again within 15 minutes is treated as the same memory and is not stored twice.
- **`[Planned]` Edit or withdraw while pending.** A Signed-In Member who submitted an item will be able to edit or withdraw it while it is still `submitted`. Until that is implemented, submitters cannot edit or withdraw a pending item themselves.
- Guests have no member session, so they use `/suggest` for corrections or takedown requests rather than editing a submission.

### 3.2 Corrections & Takedowns — `/suggest`

- Elders, families and readers can submit a correction or removal suggestion through `/suggest`.
- Every suggestion is stored with status **`pending`** and does not change public content by itself.
- An Archive Keeper verifies the request before taking action. Verification can lead to an edit to the cited archive field, anonymization, correction of attribution, or unpublishing/archiving/removing the affected contribution or public copy.
- Applying or rejecting a suggestion is recorded with a review timestamp. Approved suggestions apply the proposed field change only if the target entry still exists; otherwise the change is rolled back and the suggestion stays pending for the Keeper.

### 3.3 Community, Profiles & Private Notes — `/community`, `/people`, `/profile`, `/u/<handle>`

**Community posts and replies.**

- Community posting and replying are member features. New posts and replies publish immediately (post-moderated), subject to rate limits and length limits.
- A member can delete their own post or reply. A post’s author can also remove replies on their own post. Archive Keepers have separate review tools for removing comments and story reflections.
- A member in **`MUTED`** or **`FLAGGED`** moderation state can still read the archive, sign out and delete their own account. Their writes to community posts, replies, likes, story reflections, story likes, legacy story comments, Private Notes and Family Rooms return HTTP `403` with a clear message.
- The community feed shows up to 40 items at a time.

**Profiles.**

- `/profile` is the member’s own dashboard and settings page. `/people` is the member directory. `/u/<handle>` is the public profile page.
- Profiles are **public by default**.
- The first option in the Privacy Options card is the **Public/Private toggle** (an Instagram-style top-level setting). When it is on, the profile page is visible to others and the member can appear in `/people`; when it is off, details are hidden from other viewers and the profile is kept out of the directory, although the member’s name can still appear on content they publish.
- The remaining privacy switches control individual fields: public email, location, family name, gotra, bhairav, Isht Devi/Devta, kuldevi, social links, birthday and personal dates. Each switch saves on toggle; a no-script fallback form saves all switches together.
- For a private profile, another viewer sees only a minimal private profile card (name, handle and avatar) with the message that the member keeps their profile private. Public posts and dates are not shown there.
- A hidden profile (`is_hidden`) is not shown in public surfaces; `/u/<handle>` returns `404` for hidden handles.
- Members can change their profile and privacy settings at `/profile`; changes to a new or changed email require email verification. A member’s password is optional and must be 12–128 characters.

**Email visibility.**

- A member’s email address is visible only to the member themselves and to the Archive Keeper/Admin.
- Email becomes viewable by other people only if the member explicitly turns on **Show email publicly** in Privacy Options, and then only while the profile is public.
- The email address attached to a contribution is private to the review desk and is never published by the public archive surface.

**Private Notes.**

- Private Notes are short, one-way notifications, not chat or a mailbox.
- A Signed-In Member can send a note from another member’s public profile. Notes are limited to 400 characters and stored as notification rows with `kind='note'`.
- Notes are blocked for a **private** profile with HTTP `403` and are unavailable for a **hidden** profile (`404`). Members cannot send a note to their own profile.
- Only the recipient can read the note in their notification bell; the sender sees their own sent-note confirmations, not the recipient’s notification list. A recipient can open the sender’s page to reply through normal public surfaces. The note text is kept only in the recipient’s notification entry.

### 3.4 Family Rooms — `/rooms`

- Family Rooms are private, invite-only spaces for a family or trusted group. Creating or joining a room requires a Signed-In Member profile.
- The owner creates the room at `/rooms`; each room gets a unique 6-character invite code drawn from `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`. Another member joins by entering that code. Sharing the code is the invite mechanism.
- Non-members cannot read or write a room; room routes return `404` to them.
- Room stories are **`private`** by default. Each story has a title, body and optional attribution. A family can tick the publication-permission box when adding a story.
- A room story that has publication permission can be sent to the public archive desk from the room page. This creates a contribution in status **`submitted`** in the `/contribute` review queue, sets the room story’s status to **`submitted`**, and sets the source reference to `Family room: <room name>`. The contribution is not public until the Archive Keeper approves it and publication permission is honoured.
- Room content stays private unless a story is explicitly sent to the queue and later approved. The current routes record the owner and members, but do not provide kick, remove-member or delete-room controls.

---

## 4. Workflows, States & Transitions

### 4.1 Contribution Lifecycle

Initial state: **`submitted`**.

| State | How it is entered | Visibility and effects | Allowed next states / actions |
| --- | --- | --- | --- |
| **`submitted`** | Created through `/contribute`, or created when a member sends a permitted Family Room story to the archive desk. | Stored in the review database; not in public `/stories`. The submission keeps the raw text, email, source reference and any uploaded media for the Keeper. | Keeper can edit public text and credit, set **`approved`**, set **`archived`**, or delete. `[Planned]` Signed-In Member submitter can edit or withdraw while pending. |
| **`approved`** | Keeper sets status to `approved` from `/review`. | If the contribution has `publication_permission`, the Keeper’s chosen public text and credit are copied to the public `published_stories` surface and the contributor receives a publication notification on the first approval. If permission is not granted, the row stays approved internally and is not published publicly. | Keeper can re-edit fields (an already-public copy is refreshed if approved and permitted), move back to **`submitted`**, move to **`archived`**, or delete. Moving away from `approved` removes the public copy. |
| **`archived`** | Keeper sets status to `archived` from `submitted` or `approved`. | Any public copy is removed from `published_stories`; the original review row and its private source remain for record. | Keeper can restore to **`submitted`** or **`approved`**, or delete. |
| **`deleted`** | Keeper submits the delete action for a submission. | The contribution row is removed, its public copy (if any) is unpublished, and stored media is deleted unless another row still references it. | Terminal; cannot be restored. |

Transition summary: `submitted → approved → archived` (and back again); any non-deleted state `→ deleted`. Publishing to `/stories` happens only when status is `approved` **and** `publication_permission` is true. Removing approval, archiving, or deleting withdraws the public copy.

### 4.2 Correction Lifecycle

Initial state: **`pending`**.

| State | How it is entered | Effect | Allowed next states |
| --- | --- | --- | --- |
| **`pending`** | A reader submits a correction or removal request through `/suggest`. | No public text changes. The suggestion waits in the Keeper’s correction list. | Keeper approves or rejects. |
| **`approved`** | Keeper approves the suggestion. | The proposed value is applied to the editorial target in the archive database and `reviewed_at` is recorded. If the target has disappeared, the archive write rolls back and the suggestion stays pending. For takedown/removal requests, the Keeper separately unpublishes, archives or deletes the affected content. | Terminal for the suggestion row (reviewed); content changes follow the contribution workflow. |
| **`rejected`** | Keeper rejects the suggestion. | `reviewed_at` is recorded; the target content is unchanged. | Terminal. |

### 4.3 Account & Moderation Lifecycle

Both enforcement tiers are live. Each profile carries `muted_until`, `is_flagged`, `flagged_at` and `moderation_reason` (maximum 300 characters). The state is derived from those columns: a permanent flag takes precedence over any mute, and a mute expires automatically when `muted_until` is in the past.

| State | Status | Meaning and transitions |
| --- | --- | --- |
| **`ACTIVE`** | Live (default) | Normal account state. A member can use all surfaces allowed by their role and privacy settings. A mute automatically returns to this state once `muted_until` has passed. |
| **Tier 1: `MUTED`** | Live | Temporary restriction for a minor or first offense, with optional reason and `muted_until` in the future. The Keeper chooses **24h**, **72h** or **7d** from `/review`, or clears an active mute early while the account is not flagged. A muted member can read, sign out and delete their account, but interactive writes return HTTP `403` with the mute expiry shown in IST. Offending content is removed separately by the Keeper through the review tools. |
| **Tier 2: `FLAGGED`** | Live | Permanent, non-restorable suspension set by admin judgment for spam, harassment, exploitation or similarly serious or repeated abuse. The Keeper must tick a confirmation checkbox and may add a reason; `is_flagged` becomes `1` and `flagged_at` is recorded. A flag cannot be removed or overwritten back to `ACTIVE` or `MUTED`; there is no unflag endpoint or button. Flagged accounts remain permanently blocked from interactive writes while reading, sign-out and account deletion stay available. |
| **Deleted** | Live | The member triggers `POST /profile/delete` (CSRF-protected, POST-only) by holding the delete button on `/profile` for 2.5 seconds. Releasing early, moving the pointer away or cancelling touch resets the hold. A no-script submit button is shown inside `<noscript>`. The profile row is removed and the browser is given a fresh visitor cookie. This action is immediate and cannot be undone. |

**Keeper moderation endpoints (all under `/review`, gated by `_gate_admin` and CSRF-protected).**

- `POST /review/profiles/<visitor_id>/mute` with `duration` of `24h`, `72h` or `7d` and optional `reason`; adds or replaces an active mute on a non-flagged account.
- `POST /review/profiles/<visitor_id>/clear-mute` (or the mute endpoint with `action=clear`); clears an active mute early if the account is not flagged.
- `POST /review/profiles/<visitor_id>/flag` with `confirm_flag=1` and optional `reason`; permanently flags the account and clears `muted_until`.
- `/review` shows each profile’s moderation badge: **`ACTIVE`**, **`MUTED until <IST time>`**, or **`FLAGGED`**. Flagged accounts show no mute or flag controls and have no unflag route. Attempts to mute, clear or re-flag a flagged account are rejected with HTTP `409`.

**What `POST /profile/delete` removes and preserves (current behavior).**

- Removes: the profile row; device bindings for that profile/browser; personal dates; follows (both directions); saved stories; notifications where the profile is recipient or actor; story likes, reflections, reactions and views; legacy comments; community posts; post likes and comment likes; community replies; family-room memberships; matching newsletter subscribers and email-outbox rows; matching sign-in codes and pending registration verification codes. The profile avatar is deleted from storage when no other row references it.
- Preserves: approved and published archive stories. Their `author_handle` is set to `NULL` so the deleted handle is no longer advertised, but the story remains online. The route does not delete `story_contributions` source rows or family-room stories; it removes the profile’s room memberships.
- Resets: old legacy visitor cookies are cleared and a fresh `satisar_vid` identity is issued, landing the browser back on the guest profile card.

---

## 5. What Each Person Sees (Role × State table)

| Content or state | Guest | Signed-In Member (Self/Author) | Other Member | Archive Keeper |
| --- | --- | --- | --- | --- |
| Curated archive, public pages, RSS/sitemap, approved public stories | Reads public content | Reads public content plus own dashboard tools | Reads public content | Reads public content plus admin/review views |
| Own profile — public | No own profile | Sees and edits full profile, settings and privacy switches | Not applicable | Can view profile for administration; password hash is stripped |
| Own profile — private | No own profile | Sees private preview with hidden-field explanation and can edit | Not applicable | Can view via admin session; public directory excludes it |
| Another member’s public profile | Sees public fields allowed by that member’s privacy switches | Sees public fields, follow/note controls when signed in | Sees public fields and profile content | Can view for administration |
| Another member’s private profile | Sees minimal private card (name, handle, avatar); no details, posts or dates | Same minimal card; cannot send a note (`403`) | Same minimal card; cannot send a note (`403`) | Can view profile details through admin session |
| Profile with `is_hidden` | Not listed; `/u/<handle>` returns `404` | Not available through public route | Not available through public route | Public `/u/<handle>` also does not expose hidden handles |
| Contribution `submitted` | Not visible | Not visible as an editable item; no self-service edit/withdraw yet (`[Planned]`) | Not visible | Full review row, private fields, edit/status/delete controls |
| Contribution `approved` with `publication_permission` | Public story appears in `/stories` once published | Public story appears; first approval sends a publication notification | Public story appears | Full review row and public copy controls |
| Contribution `approved` without `publication_permission` | Not public | No publication notification or public copy | Not public | Review row visible; can edit or change status |
| Contribution `archived` | Not public; public copy is withdrawn | No public copy | Not public | Source row visible in review; can restore or delete |
| Contribution `deleted` | Gone | Gone | Gone | Gone; media removed if unreferenced |
| Correction `pending` | Not shown on public pages | Not shown | Not shown | Visible in Keeper correction list; approve/reject controls |
| Correction `approved` / `rejected` | Public content reflects the change only if the Keeper approved and applied it | Same | Same | Reviewed suggestion with timestamp; applied change is live |
| Community posts and replies | Reads published items; cannot post | Reads, posts and replies; deletes own items and replies on own posts | Reads, posts and replies; deletes own items only | Reads public items; review tools remove comments/reflections |
| Private Notes / notifications | No profile, so no notes or recipient bell | Reads own notes and notifications; can send notes to public profiles | Reads own notes/notifications only; sender cannot read the recipient’s list | No special access to another member’s notification contents |
| Family Room — member | No room access | If member or owner: reads room, adds stories, sends permitted story to archive queue | If member or owner: same member abilities; otherwise `404` | No automatic bypass; rooms are membership-only |
| Family Room — non-member | `404` | `404` | `404` | `404` |
| Account state `ACTIVE` | Public profile follows privacy setting | Full account use | Public profile follows privacy setting | Standard administration; sees `ACTIVE` badge |
| Account state `MUTED` | Reads archive and public profiles; cannot post or send notes | Reads archive; sees muted banner and IST expiry; interactive writes return `403`; can sign out and delete account | Reads public content and public profile; this member cannot write | Sees `MUTED until ...` badge and reason; can clear early, change mute or permanently flag |
| Account state `FLAGGED` | Reads archive and public profiles; cannot post or send notes | Reads archive; sees flagged banner; interactive writes return `403`; can sign out and delete account | Reads public content and public profile; this member cannot write | Sees `FLAGGED` badge with reason and date; no mute/flag controls and no unflag route |

---

## 6. Permissions Matrix

Legend: **Yes** = allowed; **No** = not allowed; **Self** = only the owner/author; **Public only** = only when the profile is public and the relevant privacy switch allows it; **Room member** = only for a member of that room.

| Capability | Guest | Signed-In Member (Self/Author) | Other Member | Archive Keeper |
| --- | --- | --- | --- | --- |
| Read curated archive, public stories and public pages | Yes | Yes | Yes | Yes |
| Submit a contribution at `/contribute` | Yes | Yes | Yes | Yes (public route) |
| Edit public text, credit, notes or source reference of a contribution | No | No | No | Yes |
| Approve, archive, restore or delete a contribution | No | No | No | Yes |
| Edit or withdraw own pending contribution | No (use `/suggest`) | No; `[Planned]` | No | Yes (status/fields/delete) |
| Submit a correction or takedown request at `/suggest` | Yes | Yes | Yes | Yes (public route) |
| Apply or reject a correction suggestion | No | No | No | Yes |
| View another member’s public profile fields | Public only | Public only | Public only | Yes (admin session) |
| View a private profile’s details | No (minimal card only) | Self only | No (minimal card only) | Yes (admin session) |
| Edit own profile, privacy switches and dates | No | Self | No | No (keeper uses admin views) |
| View a member’s profile email address | No | Self | Only if profile is public and **Show email publicly** is on | Yes |
| View a contribution’s email address | No | No (not displayed back) | No | Yes |
| Create a profile, post or reply in community | No (create profile to post) | Yes | Yes | Yes (as own account) |
| Delete own community post/reply | No | Self | Self | No special member delete route; review tools cover comments/reflections |
| Delete another member’s post or reply | No | Only replies on the author’s own post | No | No community-post delete route; review tools cover comments/reflections |
| Send a Private Note | No | Yes, to public profiles only | Yes, to public profiles only | No special route |
| Read Private Notes and notifications | No (no recipient bell) | Own inbox only | Own inbox only | Own inbox only |
| Mark a note/notification read | No | Own only | Own only | Own only |
| Create or join a Family Room | No (profile required) | Yes | Yes | Yes (as own account) |
| Read or add stories in a Family Room | No | Room member | Room member | Room member only |
| Send a permitted room story to the archive queue | No | Room member | Room member | Room member only |
| Post, reply, like, send notes or use room writes while `ACTIVE` | No (except public contribution/suggestion forms) | Yes when `ACTIVE` | Yes when `ACTIVE` | Yes (as own account when `ACTIVE`) |
| Perform interactive writes while `MUTED` or `FLAGGED` | No | No (`403` with reason; reading, sign-out and self-deletion stay open) | No (`403`) | No bypass; keeper moderates rather than posting as the member |
| Moderate accounts with `MUTED`/`FLAGGED` | No | No | No | Yes: mute (24h/72h/7d), clear early, or permanently flag with confirmation; no unflag route |

---

## 7. Rules Against Abuse & Moderation Policy

Satisar Archives exists to hold family and community memory with care. Members, guests and contributors must respect the people whose stories are shared.

### Prohibited behavior

- Spam, repetitive posting, mass Private Notes, or using the correction queue to harass or overwhelm the Keeper.
- Harassment, threats, intimidation, hate speech or targeted abuse against any person or community.
- Impersonation of an elder, family member, contributor, Archive Keeper or another member.
- Publishing another person’s private information — such as email, phone number, home address, live location or family details — without consent.
- Sexual exploitation, grooming, child sexual abuse material, or any content that exploits a minor or vulnerable person.
- Commercial advertising, paid listings, scams, phishing or soliciting money through the archive.
- Uploading content that infringes another person’s copyright or privacy rights, or that the contributor has no permission to share.
- Uploading malware, malicious links, deceptive files, or content that attacks the site, other users or automated systems.
- Evading rate limits, creating multiple accounts to bypass restrictions, or scraping/automating the service in a way that harms availability.
- Removing or altering attribution, credits or cultural context to misrepresent a source.

### Moderation principles

- Heritage contributions are reviewed before public display; community posts and replies are post-moderated and can be removed afterward.
- Families and elders can ask for correction or removal through `/suggest`. The Keeper verifies before editing, anonymizing or unpublishing.
- Moderation decisions respect the privacy switches a member has set and keep contributor emails and private source material out of public view.
- Keepers act on the side of safety and source integrity; repeated or serious abuse can lead to live account-level enforcement under the two tiers below.

### Two-tier enforcement policy (live)

| Tier | Trigger | Live action |
| --- | --- | --- |
| **Tier 1 — `MUTED`** | Minor or first offense, such as low-level spam, a single abusive reply or an easily corrected rule break. | Temporary restriction plus removal of the offending content by the Keeper. The Keeper chooses 24h, 72h or 7d and may give a reason. The account returns to `ACTIVE` automatically when `muted_until` passes, or the Keeper can clear the mute early if the account is not flagged. Restricted write routes return `403` with the IST expiry. |
| **Tier 2 — `FLAGGED`** | Spam, harassment, exploitation or similarly serious or repeated abuse, applied at admin judgment. | Permanent, non-restorable suspension; the Keeper must confirm it and may add a reason. `is_flagged` becomes `1`, `flagged_at` is recorded, and the flag takes precedence over any mute. There is no unflag endpoint or button, and flagged accounts cannot be muted or cleared back to active. Offending content is removed separately through the review tools. |

Both tiers are live in `/review` with CSRF-protected keeper controls. Restricted members keep read access, sign-out and self-deletion; all interactive writes covered by the system return `403` (JSON for `/api/*`, a clean error page for HTML routes).

---

## 8. When Things Go Wrong

| Situation | What happens in the current system | What to do |
| --- | --- | --- |
| **Expired OTP** | Registration and sign-in codes are 6 digits and expire after 10 minutes. An expired code returns HTTP `400` with a request for a fresh code. A new code invalidates an older live code for that address; after 5 failed tries the code cannot be reused and the user gets `429` on further tries. | Request a fresh code from `/profile`; leave the Profile page open only for the 10-minute validity window. |
| **Rate limits** | Repeated actions receive HTTP `429` once the rolling-window limit is reached. Admin login also sends `Retry-After: 900`. Most limiter windows are 10 or 15 minutes; see Section 9 for each action. | Wait for the window to pass, then retry. Do not open extra tabs or retry in a tight loop. Admin gate errors clear after 15 minutes. |
| **Elder or family takedown request** | A request through `/suggest` is stored as `pending`; it does not automatically remove content. The Archive Keeper verifies the request and then applies an edit, anonymization, unpublishing, archiving or deletion as appropriate. | Submit a clear `/suggest` request naming the entry, field or story and the reason. The Keeper must verify before action; there is no instant automated takedown path. |
| **Oversized or over-50-page upload** | Requests larger than 32 MiB (33,554,432 bytes) get HTTP `413` at the app/Caddy ceiling. A document over 25 MiB gets `413`; a PDF over 50 pages gets `400` with an error asking the user to split it. Unsupported document types get `400`. More than five images, an image over 2 MiB, or a cover photograph over 4 MiB is rejected before storage. | Compress or resize images (JPG/PNG/WebP; max edge 1600 px for submission images), keep a document under 25 MiB, split a PDF to 50 pages or fewer and use `.pdf`, `.docx` or `.txt`. |
| **Private-note spam against private profiles** | Notes to a private profile are refused with HTTP `403` and the message that the member keeps their profile private. Hidden profiles return `404`. A public profile accepts notes only from a signed-in member, with at most 5 notes per 10 minutes per sender and 400 characters per note. | Do not attempt to bypass privacy switches. Offenders can be reported through `/suggest`; use existing content-removal routes where applicable. |
| **Unauthorized delete attempt** | Deletion is owner-scoped. Community post deletion returns `403` to a non-owner and `404` if the item is already gone; reply deletion is allowed only for the reply author or the post author. Review/admin delete routes require an admin session. A missing or stale CSRF token returns `400` and asks the user to reload. | Sign in as the author, or ask the Archive Keeper to review the item. Reload the page to refresh the CSRF token; never share the admin key. |
| **Render cold starts** | On the free Render plan the service may sleep. The first request can be slow or briefly fail while the instance wakes. Data and sessions persist in Supabase; the app health endpoint is `/healthz` and production requires `DATABASE_URL`, `APP_SECRET_KEY` and `ADMIN_KEY`. | Wait and retry once after the instance wakes. A duplicate contribution sent again within 15 minutes with the same title and text is de-duplicated. Do not submit the same content repeatedly while waking the service. |
| **Postgres backoff** | When Supabase Postgres fails, the app tries twice, drops stale pooled connections, and then backs off for 60 seconds before attempting Postgres again instead of retrying on every request. Routes that can only answer from the database return HTTP `503` with `Retry-After: 3600`; static/archive pages may fall back to the local store where the route allows it. Corrections require Postgres when `DATABASE_URL` is configured, so a failed suggestion save is not silently written to ephemeral local storage. | Wait for the backoff and retry; check `/healthz` and Render logs, and verify `DATABASE_URL` uses the Session pooler user `postgres.<project-ref>` with the current database password. |
| **Account deletion** | `POST /profile/delete` immediately removes the profile and the personal data listed in Section 4.3, unlinks the handle from published stories (preserving the stories), and issues a fresh browser identity. On `/profile` the delete control is a hold-to-delete button: keep it pressed (or hold `Space` / `Enter`) for 2.5 seconds, and release early, move off the button or cancel touch to abort. Without scripts, the `<noscript>` submit button posts the same CSRF-protected form. It does not wait for email confirmation and cannot be undone. A `MUTED` or `FLAGGED` member can still delete their own account. | Use the delete control on `/profile` only when sure; for content removal without closing the account, use `/suggest` or contact the Archive Keeper. |
| **Muted or flagged write attempt** | Interactive member writes return HTTP `403`: a mute message includes the IST expiry time, and a flag message says the account is permanently flagged. Reading, sign-out and self-deletion are not blocked. A permanent flag cannot be changed to active or muted and has no unflag route. | Wait for a mute to expire (it clears automatically) or ask the Keeper to clear it early. A permanent flag is final; the member may still delete the account. |

---

## 9. Operational Settings

All values below are the current defaults in `app.py` unless an environment variable overrides them. Rolling-window limits are per key (IP, email address, handle, member or visitor) and run in process memory, so they reset when a process restarts and are not shared across separate worker processes.

### 9.1 Request, Cookie & Infrastructure Limits

| Setting | Current value |
| --- | --- |
| Maximum HTTP request body (`MAX_CONTENT_LENGTH`) | `33,554,432` bytes = 32 MiB |
| Caddy request body ceiling (`deploy/Caddyfile`) | `max_size 32MB` |
| Oversized request response | HTTP `413` |
| Visitor cookie | `satisar_vid`, signed, `HttpOnly`, `SameSite=Lax`, `Secure` on HTTPS/Render, max-age 365 days |
| CSRF cookie / token lifetime | `satisar_csrf`, 12 hours (`43,200` seconds) |
| Admin session lifetime | 12 hours (`ADMIN_SESSION_HOURS`, default `12`) |
| SQLite busy timeout | 15 seconds (`SQLITE_TIMEOUT_SECONDS`, default `15`) |
| Database health cache TTL | 30 seconds (`DB_HEALTH_TTL_SECONDS`, default `30`) |
| Postgres connection timeout | 10 seconds |
| Postgres idle probe | 30 seconds |
| Postgres connection pool | Enabled (`PG_POOL=1`), maximum 1 connection per thread (`PG_POOL_MAX=1`) |
| Postgres reconnect attempts | 2 attempts per connection call, then a 60-second backoff window |
| SMTP timeout | 20 seconds (`SMTP_TIMEOUT_SECONDS`, default `20`) |
| Archive query row cap | 300 rows (`ARCHIVE_MAX_ROWS=300`, where a list query is capped) |
| Rate-limit scope | In-process rolling window; not persistent across restarts; IP extraction reads `X-Forwarded-For` only when `TRUST_PROXY=1` and is trusted |

### 9.2 Registration, Sign-In & Admin Authentication

| Action | Limit / lifetime |
| --- | --- |
| OTP format | 6 digits; one live code per email; single use |
| Registration and sign-in code TTL | 10 minutes (`SIGNIN_CODE_TTL_MINUTES=10`, `VERIFY_CODE_TTL_MINUTES=10`) |
| Failed tries per code | 5 (`SIGNIN_MAX_ATTEMPTS=5`, `VERIFY_MAX_ATTEMPTS=5`) |
| Registration code sends | 3 per email per 15 minutes; 9 per IP per 15 minutes |
| Registration code verification | 10 per email per 15 minutes; 30 per IP per 15 minutes |
| Sign-in code sends | 3 per email per 15 minutes; 9 per IP per 15 minutes |
| Sign-in code verification | 10 per email per 15 minutes; 30 per IP per 15 minutes |
| Password login | 20 per IP per 15 minutes; 10 per handle per 15 minutes |
| Password change wrong-current-password attempts | 10 per member per 15 minutes |
| Password length | 12–128 characters; optional |
| Admin login (`/admin/login`) | 10 attempts per IP per 15 minutes; returns `429` with `Retry-After: 900` |
| Admin sign-in path / session | `/admin/login` with keeper key; 12-hour server-side session |

### 9.3 Contributions, Suggestions, Documents & Media

| Setting | Current value |
| --- | --- |
| Contribution submissions | 5 per IP per hour (`CONTRIBUTION_RATE_LIMIT=5`, window 60 minutes) |
| Duplicate contribution guard | Same title + story text within 15 minutes returns duplicate-success and is not stored twice |
| Story text | 30–50,000 characters; minimum 1 character when a document is attached |
| Song lyrics | 10–50,000 characters; meaning notes up to 20,000 characters |
| Title | 3–120 characters |
| Contributor name | 1–120 characters |
| Email | Up to 254 characters, validated format |
| Occasion | Up to 160 characters |
| Attribution | Up to 200 characters |
| Photo caption | Up to 200 characters |
| Keeper public text cap (`MAX_PUBLIC_TEXT`) | 20,000 characters |
| Document formats | `.pdf`, `.docx`, `.txt` |
| Document size | 25 MiB (`26,214,400` bytes) |
| PDF page limit | `PDF_PAGE_LIMIT=50`; over 50 pages returns `400` asking to split the PDF |
| Document extraction | 20 per IP per hour (`DOCUMENT_RATE_LIMIT=20`) |
| Submission images | Up to 5 images, each up to 2 MiB (`IMAGE_MAX_BYTES=2,097,152`), resized to max edge 1600 px and stored as WebP |
| Cover photograph | Up to 4 MiB (`CONTRIBUTION_PHOTO_MAX_BYTES=4,194,304`) |
| Suggestion length | Up to 4,000 characters |
| Suggestion submissions | 10 per IP per hour (`SUGGESTION_RATE_LIMIT=10`, window 60 minutes) |
| Newsletter subscribe | 10 per IP per hour (`SUBSCRIBE_RATE_LIMIT=10`) |

### 9.4 Community, Profiles, Notes & Dates

| Setting | Current value |
| --- | --- |
| Community post length | 2–1,200 characters (`POST_MAX_CHARS=1200`) |
| Community post rate | 8 per member per 10 minutes |
| Community reply length | 2–600 characters (`POST_COMMENT_MAX_CHARS=600`) |
| Community reply rate | 12 per member per 10 minutes |
| Community feed size | 40 items (`FEED_LIMIT=40`) |
| Story reflection length | 2–1,500 characters (`STORY_COMMENT_MAX=1500`) |
| Story reflection rate | 8 per member per 10 minutes |
| Story likes | 40 per member per 5 minutes |
| Story reactions | 60 per visitor per 10 minutes |
| Story shares | 30 per visitor per 10 minutes |
| Legacy/guest story comments | 5 per visitor per 10 minutes |
| Private Note length | 2–400 characters (`NOTE_MAX_CHARS=400`) |
| Private Note rate | 5 per sender per 10 minutes (`NOTE_RATE_LIMIT=5`, window 10 minutes); stored as `kind='note'` notification |
| Private Note privacy checks | Private profile → `403`; hidden profile → `404`; own profile → `400`; guest sender → `403` |
| Display name length | 2–60 characters |
| Handle | Slug; maximum 24 characters |
| Bio | Up to 400 characters |
| Location / family name | Up to 160 characters each |
| Heritage fields (gotra, bhairav, Isht Devi/Devta, kuldevi) | Up to 80 characters each |
| Social links | Up to 300 characters |
| Profile photo | Up to 2 MiB (`IMAGE_MAX_BYTES=2,097,152`), resized to 512 px (`PROFILE_AVATAR_EDGE=512`), stored as WebP |
| Profile photo uploads | 12 per member per hour (`IMAGE_UPLOAD_LIMIT=12`) across both `/profile` and `/api/profile/photo` |
| Digest preview (`/api/profile/digest-test`) | 3 per member per hour |
| Personal date title | 2–80 characters |
| Personal date notes | Up to 300 characters |
| Date reminder lead time | 0–30 days (`days_before`, clamped) |

### 9.5 Family Rooms

| Setting | Current value |
| --- | --- |
| Room name | 2–60 characters (`ROOM_NAME_MAX=60`) |
| Room description | Up to 300 characters (`ROOM_DESCRIPTION_MAX=300`) |
| Invite code | 6 characters from `ABCDEFGHJKLMNPQRSTUVWXYZ23456789` |
| Room story title | 2–120 characters |
| Room story body | 20–12,000 characters (`ROOM_STORY_MAX=12000`) |
| Room story attribution | Up to 120 characters |
| Room creation rate | 10 per member per 15 minutes (`ROOM_CREATE_RATE_LIMIT=10`) |
| Room join rate | 10 per member per 15 minutes (`ROOM_JOIN_RATE_LIMIT=10`) |
| Room story default status | `private` |
| Story sent to archive queue | Room story status becomes `submitted`; creates a contribution with status `submitted`; contributor email is the publisher’s email; category is `Family & home`; source reference is `Family room: <room name>` |

### 9.6 Digest Schedule & Production Guardrails

| Setting | Current value |
| --- | --- |
| Daily digest time | **09:00 IST** every day = **03:30 UTC** (`DIGEST_HOUR_UTC=3`, `DIGEST_MINUTE_UTC=30`, `IST_OFFSET=+05:30`) |
| Digest scheduler | Separate process `tools/run_digest.py --loop` in production, or opt-in in-process thread with `START_DIGEST_SCHEDULER=1`; per-day claim in the database prevents duplicate sends |
| Digest preview | `/api/profile/digest-test`: 3 per member per hour |
| Render required environment | `DATABASE_URL`, `APP_SECRET_KEY`, `ADMIN_KEY` required when `RENDER=true` |
| Render debug refusal | `FLASK_DEBUG` is ignored/refused when `RENDER=true`; `app.debug` stays false |
| Render cookies | Always `Secure` when `RENDER=true`; session cookie is `HttpOnly` and `SameSite=Lax` |
| Render trusted hosts | Built from `BASE_URL` / `SITE_URL` and Render’s `RENDER_EXTERNAL_HOSTNAME` / `RENDER_EXTERNAL_URL`, plus the canonical Render hostname; unknown hosts such as `localhost`, `127.0.0.1` or `evil.example` get `400` |
| Production canonical host | Derived from `BASE_URL` / `SITE_URL`, or Render’s external HTTPS URL; never taken from an untrusted request or forwarded host on Render |
| Health endpoints | `/healthz` and `/api/health/panchang` are cookieless machine-readable health probes |
| Error-page behavior | Strict database routes return `503` with `Retry-After: 3600` when the database is unavailable; error pages are marked `noindex` and `no-store` |

### 9.7 Moderation Controls

| Setting | Current value |
| --- | --- |
| Moderation columns | `muted_until text`, `is_flagged integer not null default 0`, `flagged_at text`, `moderation_reason text` added to `profiles` on SQLite and Postgres with idempotent startup migrations |
| Mute durations | `24h`, `72h`, `7d` (`MODERATION_MUTE_DURATIONS`) |
| Moderation reason | Optional; trimmed and capped at 300 characters (`MODERATION_REASON_MAX=300`) |
| State precedence | `FLAGGED` (`is_flagged=1`) takes precedence; otherwise `MUTED` while `muted_until` is in the future; otherwise `ACTIVE` |
| Mute expiry | Automatic; no background job is needed because the state is checked against the current UTC time on every request |
| Keeper endpoints | `POST /review/profiles/<visitor_id>/mute`, `POST /review/profiles/<visitor_id>/clear-mute`, `POST /review/profiles/<visitor_id>/flag`; all under `_gate_admin` and double-submit CSRF protection |
| Flag confirmation | `confirm_flag=1` required; missing confirmation returns `400`; no unflag endpoint exists |
| Flagged-account guard | Mute, clear-mute, clear action and repeat flag attempts return `409` and leave `is_flagged=1` untouched |
| Member write response | HTTP `403`, JSON `{error, moderation, muted_until}` for `/api/*` (and fetch), clean error page for HTML routes |
| Exempt from moderation blocks | Reading public pages, signing out, and `POST /profile/delete` |
