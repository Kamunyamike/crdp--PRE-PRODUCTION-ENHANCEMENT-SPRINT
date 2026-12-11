-- =============================================================================
-- Client Requirements Discovery Portal (CRDP) — Supabase / PostgreSQL schema
-- Run once in Supabase → SQL Editor. Safe to re-run (idempotent).
-- =============================================================================

create extension if not exists pgcrypto;

-- ----------------------------------------------------------------------------- helpers
create or replace function crdp_touch_updated_at() returns trigger
language plpgsql as $$
begin
  new.updated_at := now();
  return new;
end $$;

-- ----------------------------------------------------------------------------- questionnaire_definitions
-- Immutable snapshot of every questionnaire version used by a submission.
create table if not exists questionnaire_definitions (
  id                 uuid primary key default gen_random_uuid(),
  questionnaire_key  text        not null,
  version            integer     not null check (version > 0),
  title              text        not null,
  project_type       text,
  definition         jsonb       not null,
  checksum           text        not null,
  source_file        text,
  created_at         timestamptz not null default now(),
  unique (questionnaire_key, version)
);

-- ----------------------------------------------------------------------------- submissions
create table if not exists submissions (
  id                     uuid primary key default gen_random_uuid(),
  reference_code         text        not null unique,
  idempotency_key        text        not null unique,
  project_type           text        not null,
  project_type_label     text,
  questionnaire_key      text        not null,
  questionnaire_version  integer     not null,
  definition_id          uuid        references questionnaire_definitions(id),
  client_definition_id   uuid        references questionnaire_definitions(id),
  client_info            jsonb       not null default '[]'::jsonb,
  business_name          text,
  contact_person         text,
  contact_email          text,
  contact_phone          text,
  status                 text        not null default 'New',
  session_id             text,
  submitted_at           timestamptz not null default now(),
  updated_at             timestamptz not null default now(),
  metadata               jsonb       not null default '{}'::jsonb
);
create index if not exists submissions_status_idx        on submissions (status);
create index if not exists submissions_project_type_idx  on submissions (project_type);
create index if not exists submissions_submitted_at_idx  on submissions (submitted_at desc);
create index if not exists submissions_business_name_idx on submissions (lower(business_name));
create index if not exists submissions_contact_email_idx on submissions (contact_email, submitted_at desc);

drop trigger if exists submissions_touch on submissions;
create trigger submissions_touch before update on submissions
  for each row execute function crdp_touch_updated_at();

-- ----------------------------------------------------------------------------- submission_answers
-- Flexible answer store: one row per answered question, with snapshots of the label/section
-- as shown to the client. No column per question.
create table if not exists submission_answers (
  id              bigint generated always as identity primary key,
  submission_id   uuid    not null references submissions(id) on delete cascade,
  question_id     text    not null,
  question_label  text    not null,
  question_type   text    not null,
  section_id      text,
  section_title   text,
  position        integer not null default 0,
  answer_value    jsonb,
  answer_text     text,
  details         jsonb   not null default '{}'::jsonb,
  created_at      timestamptz not null default now(),
  unique (submission_id, question_id)
);
create index if not exists submission_answers_submission_idx on submission_answers (submission_id, position);
create index if not exists submission_answers_question_idx   on submission_answers (question_id);

-- ----------------------------------------------------------------------------- uploaded_files
create table if not exists uploaded_files (
  id              uuid primary key default gen_random_uuid(),
  submission_id   uuid   not null references submissions(id) on delete cascade,
  question_id     text,
  original_name   text   not null,
  storage_path    text   not null unique,
  content_type    text,
  size_bytes      bigint,
  uploaded_at     timestamptz not null default now()
);
create index if not exists uploaded_files_submission_idx on uploaded_files (submission_id);

-- ----------------------------------------------------------------------------- generated_reports
-- report_type: pdf | csv | xlsx  (future: analysis | proposal | estimate | architecture | risk)
create table if not exists generated_reports (
  id              uuid primary key default gen_random_uuid(),
  submission_id   uuid   references submissions(id) on delete cascade,
  report_type     text   not null,
  file_name       text   not null,
  storage_path    text,
  size_bytes      bigint,
  generated_by    text,
  metadata        jsonb  not null default '{}'::jsonb,
  generated_at    timestamptz not null default now()
);
create index if not exists generated_reports_submission_idx on generated_reports (submission_id, generated_at desc);

-- ----------------------------------------------------------------------------- submission_status_history
create table if not exists submission_status_history (
  id              bigint generated always as identity primary key,
  submission_id   uuid not null references submissions(id) on delete cascade,
  from_status     text,
  to_status       text not null,
  note            text,
  changed_by      text,
  changed_at      timestamptz not null default now()
);
create index if not exists status_history_submission_idx on submission_status_history (submission_id, changed_at);

-- ----------------------------------------------------------------------------- audit_logs
create table if not exists audit_logs (
  id              bigint generated always as identity primary key,
  event_type      text not null,
  entity_type     text,
  entity_id       text,
  actor           text,
  payload         jsonb not null default '{}'::jsonb,
  created_at      timestamptz not null default now()
);
create index if not exists audit_logs_entity_idx  on audit_logs (entity_type, entity_id);
create index if not exists audit_logs_created_idx on audit_logs (created_at desc);

-- ----------------------------------------------------------------------------- submission_drafts
-- Save & resume (added in v1.1). A client's in-progress answers, keyed by the SHA-256 hash of the
-- random resume token held only in the client's browser URL. Rows expire (default 30 days) and
-- are deleted when the submission is made.
create table if not exists submission_drafts (
  id                     uuid primary key default gen_random_uuid(),
  token_hash             text        not null unique check (length(token_hash) = 64),
  project_type           text,
  questionnaire_key      text,
  questionnaire_version  integer,
  payload                jsonb       not null,
  created_at             timestamptz not null default now(),
  updated_at             timestamptz not null default now(),
  expires_at             timestamptz not null
);
create index if not exists submission_drafts_expires_idx on submission_drafts (expires_at);

-- ----------------------------------------------------------------------------- RPC: atomic submission
-- Inserts submission + answers + initial status in ONE transaction. Idempotent on idempotency_key.
create or replace function crdp_create_submission(payload jsonb)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  existing submissions%rowtype;
  created  submissions%rowtype;
begin
  select * into existing from submissions where idempotency_key = payload->>'idempotency_key';
  if found then
    return to_jsonb(existing) || jsonb_build_object('duplicate', true);
  end if;

  insert into submissions (
    id, reference_code, idempotency_key, project_type, project_type_label,
    questionnaire_key, questionnaire_version, definition_id, client_definition_id,
    client_info, business_name, contact_person, contact_email, contact_phone,
    status, session_id, submitted_at, metadata
  ) values (
    coalesce((payload->>'id')::uuid, gen_random_uuid()),
    payload->>'reference_code',
    payload->>'idempotency_key',
    payload->>'project_type',
    payload->>'project_type_label',
    payload->>'questionnaire_key',
    (payload->>'questionnaire_version')::int,
    nullif(payload->>'definition_id', '')::uuid,
    nullif(payload->>'client_definition_id', '')::uuid,
    coalesce(payload->'client_info', '[]'::jsonb),
    payload->>'business_name',
    payload->>'contact_person',
    payload->>'contact_email',
    payload->>'contact_phone',
    coalesce(payload->>'status', 'New'),
    payload->>'session_id',
    coalesce((payload->>'submitted_at')::timestamptz, now()),
    coalesce(payload->'metadata', '{}'::jsonb)
  ) returning * into created;

  insert into submission_answers (
    submission_id, question_id, question_label, question_type, section_id, section_title,
    position, answer_value, answer_text, details
  )
  select created.id,
         a->>'question_id', a->>'question_label', a->>'question_type',
         a->>'section_id', a->>'section_title',
         coalesce((a->>'position')::int, 0),
         a->'answer_value', a->>'answer_text', coalesce(a->'details', '{}'::jsonb)
  from jsonb_array_elements(coalesce(payload->'answers', '[]'::jsonb)) as a;

  insert into submission_status_history (submission_id, from_status, to_status, note, changed_by)
  values (created.id, null, created.status, 'Submission received', coalesce(payload->>'actor', 'client'));

  return to_jsonb(created) || jsonb_build_object('duplicate', false);
end $$;

-- ----------------------------------------------------------------------------- RPC: status change
-- Optimistic concurrency: fails if the status changed since the admin loaded the page.
create or replace function crdp_change_status(
  p_submission_id uuid, p_expected_from text, p_to text, p_note text, p_actor text
) returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  current_status text;
  updated submissions%rowtype;
begin
  select status into current_status from submissions where id = p_submission_id for update;
  if not found then
    raise exception 'Submission % not found', p_submission_id;
  end if;
  if p_expected_from is not null and current_status <> p_expected_from then
    raise exception 'STATUS_CONFLICT: status is now %', current_status;
  end if;
  update submissions set status = p_to where id = p_submission_id returning * into updated;
  insert into submission_status_history (submission_id, from_status, to_status, note, changed_by)
  values (p_submission_id, current_status, p_to, p_note, p_actor);
  return to_jsonb(updated);
end $$;

-- ----------------------------------------------------------------------------- Row Level Security
-- RLS on, NO policies for anon/authenticated: only the service-role key (server-side, held in
-- Streamlit Secrets) can read or write. The browser never talks to Supabase directly.
alter table questionnaire_definitions  enable row level security;
alter table submissions                enable row level security;
alter table submission_answers         enable row level security;
alter table uploaded_files             enable row level security;
alter table generated_reports          enable row level security;
alter table submission_status_history  enable row level security;
alter table audit_logs                 enable row level security;
alter table submission_drafts          enable row level security;

revoke all on function crdp_create_submission(jsonb) from public, anon, authenticated;
revoke all on function crdp_change_status(uuid, text, text, text, text) from public, anon, authenticated;
grant execute on function crdp_create_submission(jsonb) to service_role;
grant execute on function crdp_change_status(uuid, text, text, text, text) to service_role;

-- ----------------------------------------------------------------------------- Storage bucket
-- Private bucket for client uploads and generated reports.
insert into storage.buckets (id, name, public, file_size_limit)
values ('crdp-files', 'crdp-files', false, 52428800)
on conflict (id) do nothing;

-- ----------------------------------------------------------------------------- Reporting view
create or replace view submission_summary as
select s.id, s.reference_code, s.business_name, s.contact_person, s.contact_email,
       s.project_type, s.project_type_label, s.questionnaire_key, s.questionnaire_version,
       s.status, s.submitted_at, s.updated_at,
       (select count(*) from submission_answers a where a.submission_id = s.id) as answer_count,
       (select count(*) from uploaded_files f where f.submission_id = s.id)     as file_count
from submissions s;
-- Views run with the owner's rights unless security_invoker is set; keep it invoker-only.
alter view submission_summary set (security_invoker = true);
