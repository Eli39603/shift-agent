-- ShiftPlanner tables in Supabase (run once in the project's SQL editor).
-- Same columns as data/availability.csv, submissions.csv, schedules.csv and requests.csv.
-- Row Level Security is on with no policies: only the server-side secret key
-- (Streamlit Secrets, never in git) can read or write.

create table if not exists availability (      -- the X's: this employee cannot work this shift
  employee_id integer not null,
  date        date    not null,
  shift       text    not null check (shift in ('morning', 'evening', 'night')),
  primary key (employee_id, date, shift)
);

create table if not exists submissions (       -- who sent their X sheet for a week, and when
  employee_id  integer not null,
  week         date    not null,               -- the Sunday the week starts
  submitted_at text    not null,               -- ISO time, as in submissions.csv
  primary key (employee_id, week)
);

create table if not exists schedules (         -- published schedules, one row per cell
  date        date    not null,
  shift       text    not null check (shift in ('morning', 'evening', 'night')),
  post        text    not null check (post in ('control', 'patrol')),
  employee_id integer not null,
  primary key (date, shift, post)
);

create table if not exists requests (          -- an employee asks to be let off a published shift
  request_id  text primary key,
  week        date    not null,
  employee_id integer not null,
  day         text    not null,
  shift       text    not null check (shift in ('morning', 'evening', 'night')),
  post        text    not null check (post in ('control', 'patrol')),
  reason      text,
  status      text    not null check (status in ('pending', 'approved', 'rejected')),
  created_at  text    not null,
  answered_at text,
  answer_note text,
  seen        text    not null default '0'          -- '1' once the employee saw the answer
);

alter table availability enable row level security;
alter table submissions  enable row level security;
alter table schedules    enable row level security;
alter table requests     enable row level security;

-- Only the server-side secret key (service_role) gets API access; anon and authenticated get none.
grant select, insert, delete on availability, submissions, schedules, requests to service_role;
