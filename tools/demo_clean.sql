-- Remove every demo member created by tools/demo_seed.sql.
-- Paste into the Supabase SQL editor and run.
begin;
delete from appdata.follows where follower_key like 'demo-%' or followee_key like 'demo-%';
delete from appdata.post_likes where post_id like 'demo-post-%' or visitor_id like 'demo-%';
delete from appdata.post_comments where post_id like 'demo-post-%' or visitor_id like 'demo-%';
delete from appdata.community_posts where id like 'demo-post-%' or visitor_id like 'demo-%';
delete from appdata.profiles where visitor_id like 'demo-%';
commit;
