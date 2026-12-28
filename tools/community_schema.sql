create table if not exists published_stories (
    slug text primary key,
    contribution_id text,
    title text not null,
    category text not null,
    excerpt text not null,
    body text not null,
    author_name text not null default 'From the archive desk',
    location text,
    time_period text,
    image_path text,
    image_paths text,
    author_handle text,
    -- 1 only when the keeper confirms an original archival document exists.
    -- The document itself is never stored in this database or in Storage.
    original_pdf_available integer not null default 0,
    published_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    is_starter integer not null default 0
);
create table if not exists reactions (
    slug text not null,
    kind text not null,
    visitor_id text not null,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    primary key (slug, kind, visitor_id)
);
create table if not exists story_views (
    slug text not null,
    visitor_id text not null,
    day text not null,
    primary key (slug, visitor_id, day)
);
create table if not exists comments (
    id text primary key,
    slug text not null,
    author_name text not null,
    body text not null,
    visitor_id text not null default '',
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
create table if not exists shares (
    slug text not null,
    channel text not null,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
create table if not exists subscribers (
    email text primary key,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
create table if not exists profiles (
    visitor_id text primary key,
    handle text unique not null,
    display_name text not null,
    bio text,
    location text,
    family_name text,
    avatar_color text,
    -- Optional profile photo: a path in the public archive-images bucket
    -- (profiles/<32 hex>.webp). NULL keeps the coloured-initial avatar.
    avatar_path text,
    birthday text,
    email text,
    phone text,
    is_public integer not null default 1,
    -- Soft-hide a test/seeded account and all of its activity without deleting rows.
    is_hidden integer not null default 0,
    -- Moderation state: an expiring mute, or a permanent non-restorable flag.
    muted_until text,
    is_flagged integer not null default 0,
    flagged_at text,
    moderation_reason text,
    show_birthday integer not null default 0,
    show_location integer not null default 0,
    show_family_name integer not null default 0,
    show_email integer not null default 0,
    show_dates_publicly integer not null default 0,
    archive_access text not null default 'stories-comments',
    email_reminders integer not null default 0,
    -- 1 only once a registration code was proven for this address; profiles
    -- created before this column existed keep 0 and are never locked out.
    email_verified integer not null default 0,
    password_hash text,
    -- Heritage fields: kept on the profile, shown only when the member says so.
    gotra text,
    bhairav text,
    -- The family's Isht Devi / Devta (Sharika Bhagawati, Kheer Bhawani, …).
    isht_deity text,
    -- The Kuldevi / Kuldevta — the deity of the house itself, which is often
    -- a different figure from the Isht Devi of the person.
    kuldevi text,
    show_gotra integer not null default 0,
    show_bhairav integer not null default 0,
    show_isht_deity integer not null default 0,
    show_kuldevi integer not null default 0,
    -- Optional links, stored as a JSON object of https URLs only:
    -- {"linkedin": …, "instagram": …, "medium": …, "x": …, "website": …}.
    -- The server normalises and validates every value before it is written.
    social_links text,
    show_social_links integer not null default 0,
    -- When the profile was created. Rows that predate this column stay NULL,
    -- so the public growth table never invents a join date for them.
    created_at text,
    updated_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
create table if not exists personal_dates (
    id text primary key,
    visitor_id text not null,
    title text not null,
    month integer not null,
    day integer not null,
    year integer,
    notes text,
    remind integer not null default 1,
    days_before integer not null default 1,
    is_public integer not null default 0,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
-- Indexes for the queries the app actually runs. Every referenced column is
-- declared in the CREATE TABLE above, so a brand-new database builds cleanly.
create index if not exists idx_personal_dates_visitor on personal_dates(visitor_id);
create index if not exists idx_comments_slug on comments(slug);
create index if not exists idx_comments_visitor on comments(visitor_id);
create index if not exists idx_shares_slug on shares(slug);
create index if not exists idx_published_stories_published_at on published_stories(published_at desc);
create index if not exists idx_published_stories_contribution on published_stories(contribution_id);
-- Sign-in and profile lookups are by lower(email); an expression index keeps
-- them off a full table scan as the membership grows.
create index if not exists idx_profiles_email on profiles(lower(email));

-- ------------------------------------------------------- membership & sign-in

-- Sign-in codes: a 6-digit email code that binds the profile key on any browser.
create table if not exists signin_codes (
    id integer primary key autoincrement,
    email text not null,
    code text not null,
    requested_by text,
    requested_ip text,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    expires_at text not null,
    used_at text,
    attempts integer not null default 0
);
create index if not exists idx_signin_codes_email on signin_codes(email, created_at);

-- Registration OTP: no profiles row is created until this 6-digit code comes
-- back from the address it was sent to. Like signin_codes, the code itself is
-- only ever stored as a keyed hash (_hash_code), never in clear text.
create table if not exists pending_verifications (
    id integer primary key autoincrement,
    email text not null,
    code text not null,
    action text not null default 'register',
    requested_ip text,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    expires_at text not null,
    used_at text,
    attempts integer not null default 0
);
create index if not exists idx_pending_verifications_email on pending_verifications(email, created_at);

-- Server-side admin sessions: the cookie holds a random token, never the key.
create table if not exists admin_sessions (
    token_hash text primary key,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    expires_at text not null
);
create index if not exists idx_admin_sessions_expires on admin_sessions(expires_at);

-- A device (cookie key) that has proven ownership of a profile via email code.
-- The canonical profile row keeps its original visitor_id; other devices bind to it.
create table if not exists device_bindings (
    visitor_id text primary key,
    profile_visitor_id text not null,
    bound_email text,
    phone text,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
create index if not exists idx_device_bindings_profile on device_bindings(profile_visitor_id);

-- Member-to-member follows (keys are canonical profile visitor_ids).
create table if not exists follows (
    id integer primary key autoincrement,
    follower_key text not null,
    followee_key text not null,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    unique (follower_key, followee_key)
);
create index if not exists idx_follows_followee on follows(followee_key);
create index if not exists idx_follows_follower on follows(follower_key);

-- Saved stories belong to a canonical, verified profile across devices.
create table if not exists story_favorites (
    profile_visitor_id text not null,
    story_key text not null,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    primary key (profile_visitor_id, story_key)
);
create index if not exists idx_story_favorites_profile on story_favorites(profile_visitor_id, created_at desc);

-- One appreciation per member per story. story_key namespaces every collection
-- ('folktale:himal-and-nagrai', 'archive:heemal-nagrai', 'interview:…'), so one
-- table serves the recorded archive, the chronicle, interviews and folktales.
create table if not exists story_likes (
    story_key text not null,
    profile_visitor_id text not null,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    primary key (story_key, profile_visitor_id)
);
create index if not exists idx_story_likes_key on story_likes(story_key);

-- "Memories & Reflections": a member's own reading of a story. Deleted rows are
-- soft-deleted by the author or a keeper so a thread never breaks mid-read.
create table if not exists story_comments (
    id text primary key,
    story_key text not null,
    profile_visitor_id text not null,
    author_name text not null,
    body text not null,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    deleted_at text
);
create index if not exists idx_story_comments_key on story_comments(story_key, created_at desc);
create index if not exists idx_story_comments_profile on story_comments(profile_visitor_id);

-- One row per IST day that the daily digest has run. The INSERT .. ON CONFLICT
-- DO NOTHING in _digest_claim() makes this the single cross-process guard that
-- stops a restart or a second worker from emailing members twice.
create table if not exists digest_runs (
    run_day text primary key,
    started_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    finished_at text,
    sent integer,
    skipped integer
);

-- Every outgoing email (digests, sign-in codes) is journaled here; without SMTP
-- configured the body of ordinary messages is kept so the review desk can show
-- it. Sign-in codes are never stored: they exist only as a keyed hash.
create table if not exists email_outbox (
    id integer primary key autoincrement,
    to_email text not null,
    subject text not null,
    body text not null,
    kind text not null,
    sent_via text not null default 'log',
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
create index if not exists idx_email_outbox_created on email_outbox(created_at);

-- ------------------------------------------------------------- community feed
-- Short posts written from a member's profile, with likes and replies. This is
-- the social layer (LinkedIn-style feed), separate from curated archive stories.
create table if not exists community_posts (
    id text primary key,
    visitor_id text not null,
    body text not null,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
create index if not exists idx_community_posts_created on community_posts(created_at desc);
create index if not exists idx_community_posts_visitor on community_posts(visitor_id);

create table if not exists post_likes (
    post_id text not null,
    visitor_id text not null,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    primary key (post_id, visitor_id)
);

create table if not exists post_comments (
    id text primary key,
    post_id text not null,
    visitor_id text not null default '',
    author_name text not null,
    body text not null,
    parent_id text,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
create index if not exists idx_post_comments_post on post_comments(post_id, created_at);
create index if not exists idx_post_comments_parent on post_comments(parent_id);

-- A heart on a single reply, so the conversation can be liked line by line.
create table if not exists post_comment_likes (
    comment_id text not null,
    visitor_id text not null,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    primary key (comment_id, visitor_id)
);
create index if not exists idx_post_comment_likes_comment on post_comment_likes(comment_id);

-- Notifications: one row per like, reply or new follower, read state per member.
create table if not exists notifications (
    id text primary key,
    recipient_key text not null,
    actor_key text not null,
    kind text not null,
    post_id text,
    excerpt text,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    read_at text
);
create index if not exists idx_notifications_recipient on notifications(recipient_key, created_at desc);

-- Cookie-free counters. Deliberately dull: one row per day per event.
create table if not exists metrics_daily (
    day text not null,
    event text not null,
    count integer not null default 0,
    primary key (day, event)
);

-- ------------------------------------------------------------- family rooms
-- A room is a private table for one family. Nothing here is public: stories
-- added to a room stay inside it until a member asks for one to go to the
-- archive desk, where the usual consent and review rules apply.
create table if not exists family_rooms (
    id text primary key,
    name text not null,
    description text,
    invite_code text not null unique,
    owner_key text not null,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
create index if not exists idx_family_rooms_code on family_rooms(invite_code);

create table if not exists family_room_members (
    room_id text not null,
    visitor_id text not null,
    role text not null default 'member',
    joined_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    primary key (room_id, visitor_id)
);
create index if not exists idx_family_room_members_visitor on family_room_members(visitor_id);

create table if not exists family_room_stories (
    id text primary key,
    room_id text not null,
    added_by text not null,
    title text not null,
    body text not null,
    attribution text,
    publication_permission integer not null default 0,
    status text not null default 'private',
    contribution_id text,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
create index if not exists idx_family_room_stories_room on family_room_stories(room_id, created_at desc);

-- Reader correction suggestions. They used to live only in trinity.db, which a
-- redeploy wipes; keeping the table in appdata means a keeper's approvals and
-- every pending suggestion survive a release. The same table is created in the
-- local trinity.db by _ensure_correction_table() when DATABASE_URL is unset.
create table if not exists correction_suggestions (
    id text primary key,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    status text not null default 'pending',
    target_table text not null,
    target_id text not null,
    target_label text not null,
    field_name text not null,
    current_value text,
    suggested_value text not null,
    rationale text,
    contributor_name text not null,
    email text,
    reviewed_at text
);
create index if not exists idx_correction_suggestions_status
    on correction_suggestions(status, created_at desc);
