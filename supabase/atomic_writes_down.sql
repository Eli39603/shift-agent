-- Undo atomic_writes.sql. First deploy the previous version of the app, then run this: the current
-- version cannot save without these functions. Schedules, X's and requests are not touched; only the
-- list of publish operations is dropped.
drop function if exists publish_week(uuid, date, jsonb, jsonb, jsonb, jsonb, timestamp, integer, text, text, text);
drop function if exists save_x_sheet(integer, date, jsonb, text);
drop function if exists save_request(jsonb, text);
drop function if exists lock_week(date);
drop table if exists publications;
revoke update on requests, submissions from service_role;
notify pgrst, 'reload schema';
