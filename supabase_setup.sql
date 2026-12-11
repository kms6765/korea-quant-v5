-- Run once in a dedicated Supabase project's SQL Editor.
-- No browser/anon/authenticated client access. Server secret only.
create table if not exists public.quant_paper_ledger (
  id text primary key,
  revision bigint not null check (revision > 0),
  state jsonb not null check (jsonb_typeof(state) = 'object')
);
alter table public.quant_paper_ledger enable row level security;
revoke all on table public.quant_paper_ledger from anon, authenticated, public;
grant select, insert, update on table public.quant_paper_ledger to service_role;
