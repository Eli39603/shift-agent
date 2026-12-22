-- All-or-nothing writes for ShiftPlanner. Run once in the SQL editor, after schema.sql and BEFORE
-- deploying the code that uses it. It only adds things, so the previous version of the app keeps
-- working with it. Safe to run again. To undo: atomic_writes_down.sql.
--
-- Why: the app used to DELETE a week and then POST the new rows, in two requests. If the second one
-- failed, the week was gone. Each function below is one transaction: everything is saved, or nothing.
-- Writers of the same week take the same advisory lock, so they run one after the other, and each one
-- checks what is stored *after* it got the lock.

create table if not exists publications (       -- one row per publish; op_id makes a retry harmless
  op_id        uuid primary key,                -- made once per draft by the app
  week         date not null,
  note         text,
  published_at timestamptz not null default now()
);
alter table publications enable row level security;
grant select, insert on publications to service_role;
grant update on requests to service_role;


create or replace function lock_week(p_week date) returns void
language sql set search_path = pg_catalog, public as $$
  select pg_advisory_xact_lock(20261220, p_week - date '2000-01-01');
$$;


-- Publish one whole week: its 42 cells and its X's, and the answer to a change request if there is one.
-- p_base / p_x_base: what was stored when the draft was built. If it is different now, nothing is saved.
-- Returns {"status": ...}: ok, duplicate, stale_schedule, stale_x, locked, rest, request_answered.
create or replace function publish_week(
  p_op uuid, p_week date, p_base jsonb, p_x_base jsonb, p_rows jsonb, p_x_rows jsonb,
  p_now timestamp, p_lock_hours integer, p_note text default '',
  p_request_id text default null, p_answer_note text default ''
) returns jsonb
language plpgsql set search_path = pg_catalog, public as $$
declare
  hit record;
begin
  -- The rest rule crosses weeks, so the neighbours must not change meanwhile. Always in date order,
  -- so two publishes cannot wait for each other.
  perform lock_week(p_week - 7);
  perform lock_week(p_week);
  perform lock_week(p_week + 7);

  if exists (select 1 from publications where op_id = p_op) then
    return jsonb_build_object('status', 'duplicate');
  end if;

  if exists (
    (select date, shift, post, employee_id from schedules where date >= p_week and date < p_week + 7
     except select * from jsonb_to_recordset(p_base) as b(date date, shift text, post text, employee_id integer))
    union all
    (select * from jsonb_to_recordset(p_base) as b(date date, shift text, post text, employee_id integer)
     except select date, shift, post, employee_id from schedules where date >= p_week and date < p_week + 7)
  ) then
    return jsonb_build_object('status', 'stale_schedule');
  end if;

  if exists (
    (select employee_id, date, shift from availability where date >= p_week and date < p_week + 7
     except select * from jsonb_to_recordset(p_x_base) as b(employee_id integer, date date, shift text))
    union all
    (select * from jsonb_to_recordset(p_x_base) as b(employee_id integer, date date, shift text)
     except select employee_id, date, shift from availability where date >= p_week and date < p_week + 7)
  ) then
    return jsonb_build_object('status', 'stale_x');
  end if;

  -- A published shift that starts too soon cannot change any more.
  select s.date, s.shift, s.post into hit
  from schedules s
  left join jsonb_to_recordset(p_rows) as n(date date, shift text, post text, employee_id integer)
    on n.date = s.date and n.shift = s.shift and n.post = s.post
  where s.date >= p_week and s.date < p_week + 7
    and n.employee_id is distinct from s.employee_id
    and s.date + case s.shift when 'morning' then interval '6 hours' when 'evening' then interval '14 hours'
                 else interval '22 hours' end < p_now + make_interval(hours => p_lock_hours)
  order by s.date, s.shift limit 1;
  if found then
    return jsonb_build_object('status', 'locked', 'date', hit.date, 'shift', hit.shift, 'post', hit.post);
  end if;

  -- 8 hours rest over the week's edges: Saturday night, then Sunday morning.
  if exists (
    select 1 from jsonb_to_recordset(p_rows) as n(date date, shift text, employee_id integer)
    join schedules s on s.employee_id = n.employee_id
    where (n.date = p_week and n.shift = 'morning' and s.date = p_week - 1 and s.shift = 'night')
       or (n.date = p_week + 6 and n.shift = 'night' and s.date = p_week + 7 and s.shift = 'morning')
  ) then
    return jsonb_build_object('status', 'rest');
  end if;

  if p_request_id is not null then
    update requests set status = 'approved', answer_note = p_answer_note, seen = '0',
                        answered_at = to_char(p_now, 'YYYY-MM-DD"T"HH24:MI:SS')
    where request_id = p_request_id and status = 'pending';
    if not found then
      return jsonb_build_object('status', 'request_answered');
    end if;
  end if;

  delete from schedules where date >= p_week and date < p_week + 7;
  insert into schedules (date, shift, post, employee_id)
  select date, shift, post, employee_id
  from jsonb_to_recordset(p_rows) as n(date date, shift text, post text, employee_id integer);
  delete from availability where date >= p_week and date < p_week + 7;
  insert into availability (employee_id, date, shift)
  select employee_id, date, shift
  from jsonb_to_recordset(p_x_rows) as n(employee_id integer, date date, shift text);

  -- 7 days x 3 shifts x 2 posts. Raising undoes everything above, so a partial week is never saved.
  if (select count(*) from schedules where date >= p_week and date < p_week + 7) <> 42 then
    raise exception 'a published week must have 42 cells';
  end if;
  insert into publications (op_id, week, note) values (p_op, p_week, p_note);
  return jsonb_build_object('status', 'ok');
end $$;


-- One employee's X sheet of one week. Refused (status: published) once the week is out.
create or replace function save_x_sheet(p_employee integer, p_week date, p_rows jsonb, p_submitted_at text)
returns jsonb
language plpgsql set search_path = pg_catalog, public as $$
begin
  perform lock_week(p_week);
  if exists (select 1 from schedules where date >= p_week and date < p_week + 7) then
    return jsonb_build_object('status', 'published');
  end if;
  delete from availability where employee_id = p_employee and date >= p_week and date < p_week + 7;
  insert into availability (employee_id, date, shift)
  select p_employee, date, shift from jsonb_to_recordset(p_rows) as n(date date, shift text);
  insert into submissions (employee_id, week, submitted_at) values (p_employee, p_week, p_submitted_at)
  on conflict (employee_id, week) do update set submitted_at = excluded.submitted_at;
  return jsonb_build_object('status', 'ok');
end $$;
grant update on submissions to service_role;


-- A change request. p_expected null: a new one. Otherwise: change it only if its status is still
-- p_expected, so two answers to one request cannot both be saved (status: changed).
create or replace function save_request(p_row jsonb, p_expected text default null) returns jsonb
language plpgsql set search_path = pg_catalog, public as $$
begin
  if p_expected is null then
    insert into requests select * from jsonb_populate_record(null::requests, p_row)
    on conflict (request_id) do nothing;
    return jsonb_build_object('status', 'ok');
  end if;
  update requests set status = p_row ->> 'status', answered_at = p_row ->> 'answered_at',
                      answer_note = p_row ->> 'answer_note', seen = p_row ->> 'seen'
  where request_id = p_row ->> 'request_id' and status = p_expected;
  return jsonb_build_object('status', case when found then 'ok' else 'changed' end);
end $$;


-- Postgres lets everyone run a new function: keep these for the server-side key only.
revoke execute on function lock_week(date), save_x_sheet(integer, date, jsonb, text), save_request(jsonb, text),
  publish_week(uuid, date, jsonb, jsonb, jsonb, jsonb, timestamp, integer, text, text, text)
  from public, anon, authenticated;
grant execute on function lock_week(date), save_x_sheet(integer, date, jsonb, text), save_request(jsonb, text),
  publish_week(uuid, date, jsonb, jsonb, jsonb, jsonb, timestamp, integer, text, text, text)
  to service_role;

notify pgrst, 'reload schema';   -- the REST API sees the new functions right away
