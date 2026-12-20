-- ShiftPlanner tables in Supabase (run once in the project's SQL editor).
-- Same columns as data/availability.csv, data/submissions.csv and data/schedules.csv.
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

alter table availability enable row level security;
alter table submissions  enable row level security;
alter table schedules    enable row level security;

-- Only the server-side secret key (service_role) gets API access; anon and authenticated get none.
grant select, insert, delete on availability, submissions, schedules to service_role;
