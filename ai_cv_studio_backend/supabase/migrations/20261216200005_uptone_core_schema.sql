-- Schéma initial Uptone CV Studio (PostgreSQL / Supabase).
-- Le backend FastAPI se connecte avec DATABASE_URL (rôle postgres Supabase) et
-- filtre chaque requête par user_id. La RLS et la révocation des privilèges
-- bloquent tout accès direct via la Data API (anon / authenticated).

create table if not exists public.cv_drafts (
  user_id varchar(160) primary key,
  cv_id varchar(64) not null unique,
  content json not null,
  version integer not null,
  created_at timestamptz not null,
  updated_at timestamptz not null
);

create table if not exists public.assets (
  id varchar(64) primary key,
  user_id varchar(160) not null,
  path text not null,
  mime_type varchar(80) not null,
  kind varchar(32) not null,
  is_attached boolean not null,
  created_at timestamptz not null
);
create index if not exists ix_assets_user_id on public.assets (user_id);

create table if not exists public.cv_previews (
  id varchar(64) primary key,
  user_id varchar(160) not null,
  draft_version integer not null,
  template_id varchar(40) not null,
  path text not null,
  created_at timestamptz not null
);
create index if not exists ix_cv_previews_user_id on public.cv_previews (user_id);

create table if not exists public.cv_exports (
  id varchar(64) primary key,
  user_id varchar(160) not null,
  draft_version integer not null,
  path text not null,
  created_at timestamptz not null
);
create index if not exists ix_cv_exports_user_id on public.cv_exports (user_id);

create table if not exists public.cv_suggestions (
  id varchar(64) primary key,
  user_id varchar(160) not null,
  payload json not null,
  status varchar(48) not null,
  created_at timestamptz not null
);
create index if not exists ix_cv_suggestions_user_id on public.cv_suggestions (user_id);

create table if not exists public.job_analyses (
  id varchar(64) primary key,
  user_id varchar(160) not null,
  payload json not null,
  created_at timestamptz not null
);
create index if not exists ix_job_analyses_user_id on public.job_analyses (user_id);

create table if not exists public.tailoring_proposals (
  id varchar(64) primary key,
  user_id varchar(160) not null,
  analysis_id varchar(64) not null,
  payload json not null,
  status varchar(48) not null,
  created_at timestamptz not null
);
create index if not exists ix_tailoring_proposals_user_id on public.tailoring_proposals (user_id);

create table if not exists public.tool_confirmations (
  id varchar(64) primary key,
  user_id varchar(160) not null,
  tool_name varchar(100) not null,
  args_hash varchar(64) not null,
  resource_ref varchar(64),
  consumed boolean not null,
  expires_at timestamptz not null,
  created_at timestamptz not null
);
create index if not exists ix_tool_confirmations_user_id on public.tool_confirmations (user_id);

create table if not exists public.audit_events (
  id varchar(64) primary key,
  user_id varchar(160) not null,
  action varchar(100) not null,
  details json not null,
  created_at timestamptz not null
);
create index if not exists ix_audit_events_user_id on public.audit_events (user_id);

create table if not exists public.conversations (
  id varchar(64) primary key,
  user_id varchar(160) not null,
  title varchar(200),
  created_at timestamptz not null,
  updated_at timestamptz not null
);
create index if not exists ix_conversations_user_id on public.conversations (user_id);

create table if not exists public.chat_messages (
  id serial primary key,
  conversation_id varchar(64) not null references public.conversations (id) on delete cascade,
  user_id varchar(160) not null,
  role varchar(16) not null,
  content text not null,
  tool_name varchar(100),
  tool_arguments json,
  created_at timestamptz not null
);
create index if not exists ix_chat_messages_user_id on public.chat_messages (user_id);
create index if not exists ix_chat_messages_conversation_id on public.chat_messages (conversation_id);

create table if not exists public.pending_actions (
  id varchar(64) primary key,
  user_id varchar(160) not null,
  conversation_id varchar(64) not null references public.conversations (id) on delete cascade,
  tool_name varchar(100) not null,
  arguments json not null,
  args_hash varchar(64) not null,
  summary text not null,
  status varchar(16) not null,
  expires_at timestamptz not null,
  created_at timestamptz not null,
  resolved_at timestamptz
);
create index if not exists ix_pending_actions_user_id on public.pending_actions (user_id);
create index if not exists ix_pending_actions_conversation_id on public.pending_actions (conversation_id);

-- RLS : aucune politique = accès refusé pour anon et authenticated.
alter table public.cv_drafts enable row level security;
alter table public.assets enable row level security;
alter table public.cv_previews enable row level security;
alter table public.cv_exports enable row level security;
alter table public.cv_suggestions enable row level security;
alter table public.job_analyses enable row level security;
alter table public.tailoring_proposals enable row level security;
alter table public.tool_confirmations enable row level security;
alter table public.audit_events enable row level security;
alter table public.conversations enable row level security;
alter table public.chat_messages enable row level security;
alter table public.pending_actions enable row level security;

-- Défense en profondeur : la Data API ne reçoit aucun privilège sur les tables.
revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
revoke create on schema public from anon, authenticated;
alter default privileges for role postgres in schema public revoke all on tables from anon, authenticated;
alter default privileges for role postgres in schema public revoke all on sequences from anon, authenticated;
