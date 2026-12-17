-- Auto-publish approved community contributions into appdata.published_stories.
--
-- Apply once per database, as the owner of the appdata schema:
--   psql "$DATABASE_URL" -f tools/publish_approved_contributions.sql
-- or paste this whole file into the Supabase SQL editor. The script is
-- idempotent: it adds missing columns, replaces the functions, recreates the
-- trigger, and only backfills approved rows missing from published_stories.
--
-- Behaviour:
--   * status becomes 'approved' -> insert or refresh the published row;
--   * status leaves 'approved'  -> delete the published row;
--   * slug and published_at are kept when an existing row is refreshed;
--   * author_name and author_handle follow include_name / include_handle;
--   * original_pdf_available follows the keeper's manual flag, while the
--     private source_doc_name and source_doc_url never leave this table.

alter table appdata.story_contributions
  add column if not exists include_name integer not null default 1;
alter table appdata.story_contributions
  add column if not exists include_handle integer not null default 0;
alter table appdata.story_contributions
  add column if not exists contributor_handle text;
-- Private document references: the original file lives in the archive desk's
-- Drive, never in this database or in Supabase Storage.
alter table appdata.story_contributions
  add column if not exists source_doc_name text;
alter table appdata.story_contributions
  add column if not exists source_doc_url text;
alter table appdata.story_contributions
  add column if not exists original_pdf_available integer not null default 0;

alter table appdata.published_stories
  add column if not exists original_pdf_available integer not null default 0;

create or replace function appdata.sync_published_story(p_contribution_id text)
returns void
language plpgsql
security definer
set search_path = appdata, pg_temp
as $$
declare
  c appdata.story_contributions%rowtype;
  body_text text;
  first_para text;
  flat text;
  excerpt_text text;
  include_name boolean;
  include_handle boolean;
  resolved_handle text;
  publish_name text;
  base_slug text;
  candidate text;
  n integer := 2;
begin
  select * into c
    from appdata.story_contributions
   where id = p_contribution_id;

  if not found then
    return;
  end if;

  -- A row that is no longer approved must not stay on the public shelf.
  if lower(trim(coalesce(c.status, ''))) <> 'approved' then
    delete from appdata.published_stories
     where contribution_id = p_contribution_id;
    return;
  end if;

  -- Match the app's plain-text excerpt: first paragraph, whitespace
  -- collapsed, 190 characters, cut on a word boundary with an ellipsis.
  body_text := coalesce(nullif(trim(c.public_text), ''), c.story_text, '');
  first_para := (regexp_split_to_array(trim(body_text), '\r?\n\s*\r?\n'))[1];
  flat := regexp_replace(coalesce(first_para, ''), '\s+', ' ', 'g');
  excerpt_text := left(flat, 190);
  if length(flat) > 190 then
    excerpt_text := rtrim(regexp_replace(excerpt_text, '\s+\S*$', ''), ',;:');
    excerpt_text := excerpt_text || '…';
  end if;

  include_name := coalesce(c.include_name, 1) = 1;
  include_handle := coalesce(c.include_handle, 0) = 1;

  -- The stored handle wins; otherwise fall back to the profile with that email.
  resolved_handle := lower(trim(both '@' from coalesce(c.contributor_handle, '')));
  if resolved_handle = '' then
    select lower(trim(both '@' from p.handle)) into resolved_handle
      from appdata.profiles p
     where c.email is not null
       and trim(c.email) <> ''
       and lower(trim(p.email)) = lower(trim(c.email))
     limit 1;
  end if;
  if resolved_handle is null or resolved_handle = '' then
    include_handle := false;
  end if;

  if include_name then
    publish_name := coalesce(nullif(trim(c.credited_as), ''), c.contributor_name);
  end if;

  if include_name and include_handle then
    publish_name := coalesce(publish_name, 'Anonymous');
  elsif include_name then
    resolved_handle := null;
  elsif include_handle then
    publish_name := '@' || resolved_handle;
  else
    publish_name := 'Anonymous';
    resolved_handle := null;
  end if;

  if exists (
    select 1 from appdata.published_stories ps
     where ps.contribution_id = p_contribution_id
  ) then
    -- Keep the original slug and published_at so shared links stay valid.
    update appdata.published_stories ps
       set title = c.story_title,
           category = c.category,
           excerpt = excerpt_text,
           body = body_text,
           author_name = publish_name,
           location = c.location,
           time_period = c.time_period,
           image_path = c.image_path,
           image_paths = c.image_paths,
           author_handle = resolved_handle,
           -- Only the manual availability flag is public. The private source
           -- document name and URL are never copied to this table.
           original_pdf_available = coalesce(c.original_pdf_available, 0)
     where ps.contribution_id = p_contribution_id;
    return;
  end if;

  base_slug := lower(regexp_replace(c.story_title, '[^a-zA-Z0-9]+', '-', 'g'));
  base_slug := trim(both '-' from base_slug);
  base_slug := left(base_slug, 80);
  if base_slug = '' then
    base_slug := 'story';
  end if;

  candidate := base_slug;
  while exists (
    select 1 from appdata.published_stories ps where ps.slug = candidate
  ) loop
    candidate := base_slug || '-' || n;
    n := n + 1;
  end loop;

  insert into appdata.published_stories
    (slug, contribution_id, title, category, excerpt, body, author_name,
     location, time_period, image_path, image_paths, author_handle,
     original_pdf_available, published_at, is_starter)
  values
    (candidate, c.id, c.story_title, c.category, excerpt_text, body_text, publish_name,
     c.location, c.time_period, c.image_path, c.image_paths, resolved_handle,
     coalesce(c.original_pdf_available, 0),
     to_char(clock_timestamp() at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
     0);
end;
$$;

create or replace function appdata.story_contributions_publish()
returns trigger
language plpgsql
security definer
set search_path = appdata, pg_temp
as $$
begin
  perform appdata.sync_published_story(new.id);
  return new;
end;
$$;

drop trigger if exists story_contributions_publish on appdata.story_contributions;
create trigger story_contributions_publish
after insert or update on appdata.story_contributions
for each row execute function appdata.story_contributions_publish();

revoke all on function appdata.sync_published_story(text)
  from public, anon, authenticated;

-- Backfill approved contributions that are missing from the public shelf.
do $$
declare
  r record;
begin
  for r in
    select c.id
      from appdata.story_contributions c
     where lower(trim(coalesce(c.status, ''))) = 'approved'
       and not exists (
         select 1 from appdata.published_stories ps
          where ps.contribution_id = c.id
       )
  loop
    perform appdata.sync_published_story(r.id);
  end loop;
end;
$$;
