-- Voice recorder: shared family store
-- Paste this whole file into Supabase → SQL Editor → New query → Run.
-- Safe to run again: it only creates what is missing.
-- At the end it prints your FAMILY CODE. Share that code only with family.

-- ---------- tables ----------
create table if not exists public.family_settings (
  id int primary key default 1 check (id = 1),
  join_code text not null
);

create table if not exists public.members (
  user_id uuid primary key references auth.users on delete cascade,
  name text not null,
  joined_at timestamptz not null default now()
);

create table if not exists public.phrases (
  id text primary key,
  text text not null,
  cat text not null default 'custom',
  sort int not null default 0,
  active boolean not null default true,
  created_by uuid default auth.uid(),
  updated_at timestamptz not null default now()
);

create table if not exists public.clips (
  id text primary key,
  phrase_id text,
  text text not null,
  mode text not null,              -- 'prompt' | 'prompt-edited' | 'free'
  cat text,
  speaker text,
  recorded_by uuid default auth.uid(),
  recorder_name text,
  created_at timestamptz not null,
  dur real,
  peak real,
  path text not null,              -- file name inside the 'clips' storage bucket
  status text not null default 'ok' check (status in ('ok', 'bad')),
  uploaded_at timestamptz not null default now()
);
create index if not exists clips_phrase_idx on public.clips (phrase_id);

-- ---------- membership ----------
create or replace function public.is_member() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.members where user_id = auth.uid());
$$;

create or replace function public.join_family(code text, display_name text) returns boolean
language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null or coalesce(trim(display_name), '') = '' then return false; end if;
  if not exists (
    select 1 from public.family_settings
    where join_code = lower(regexp_replace(coalesce(code, ''), '[^a-zA-Z0-9]', '', 'g'))
  ) then
    perform pg_sleep(1);  -- slows down guessing
    return false;
  end if;
  insert into public.members (user_id, name) values (auth.uid(), left(trim(display_name), 60))
  on conflict (user_id) do update set name = excluded.name;
  return true;
end $$;

revoke all on function public.join_family(text, text) from public, anon;
grant execute on function public.join_family(text, text) to authenticated;
grant execute on function public.is_member() to authenticated;

-- ---------- table access for signed-in app users (row security below still decides what they see) ----------
revoke all on public.family_settings from anon, authenticated;
revoke all on public.members, public.phrases, public.clips from anon;
grant select on public.members to authenticated;
grant select, insert, update on public.phrases to authenticated;
grant select, insert, update, delete on public.clips to authenticated;

-- ---------- row security: only family members can read or write ----------
alter table public.family_settings enable row level security;   -- no policies: never readable through the app
alter table public.members enable row level security;
alter table public.phrases enable row level security;
alter table public.clips enable row level security;

drop policy if exists "members read members" on public.members;
create policy "members read members" on public.members for select to authenticated using (public.is_member());

drop policy if exists "members read phrases" on public.phrases;
drop policy if exists "members add phrases" on public.phrases;
drop policy if exists "members edit phrases" on public.phrases;
create policy "members read phrases" on public.phrases for select to authenticated using (public.is_member());
create policy "members add phrases" on public.phrases for insert to authenticated with check (public.is_member());
create policy "members edit phrases" on public.phrases for update to authenticated using (public.is_member()) with check (public.is_member());

drop policy if exists "members read clips" on public.clips;
drop policy if exists "members add clips" on public.clips;
drop policy if exists "members edit clips" on public.clips;
drop policy if exists "members delete clips" on public.clips;
create policy "members read clips" on public.clips for select to authenticated using (public.is_member());
create policy "members add clips" on public.clips for insert to authenticated with check (public.is_member());
create policy "members edit clips" on public.clips for update to authenticated using (public.is_member()) with check (public.is_member());
create policy "members delete clips" on public.clips for delete to authenticated using (public.is_member());

-- ---------- private audio bucket ----------
insert into storage.buckets (id, name, public)
values ('clips', 'clips', false)
on conflict (id) do nothing;

drop policy if exists "members read audio" on storage.objects;
drop policy if exists "members add audio" on storage.objects;
drop policy if exists "members replace audio" on storage.objects;
drop policy if exists "members delete audio" on storage.objects;
create policy "members read audio" on storage.objects for select to authenticated using (bucket_id = 'clips' and public.is_member());
create policy "members add audio" on storage.objects for insert to authenticated with check (bucket_id = 'clips' and public.is_member());
create policy "members replace audio" on storage.objects for update to authenticated using (bucket_id = 'clips' and public.is_member()) with check (bucket_id = 'clips' and public.is_member());
create policy "members delete audio" on storage.objects for delete to authenticated using (bucket_id = 'clips' and public.is_member());

-- ---------- private bucket for the generated Filipino voice clips ----------
insert into storage.buckets (id, name, public)
values ('voice', 'voice', false)
on conflict (id) do nothing;

drop policy if exists "members read voice" on storage.objects;
drop policy if exists "members add voice" on storage.objects;
drop policy if exists "members replace voice" on storage.objects;
create policy "members read voice" on storage.objects for select to authenticated using (bucket_id = 'voice' and public.is_member());
create policy "members add voice" on storage.objects for insert to authenticated with check (bucket_id = 'voice' and public.is_member());
create policy "members replace voice" on storage.objects for update to authenticated using (bucket_id = 'voice' and public.is_member()) with check (bucket_id = 'voice' and public.is_member());

-- ---------- family code ----------
insert into public.family_settings (id, join_code)
values (1, substr(md5(random()::text || clock_timestamp()::text), 1, 8))
on conflict (id) do nothing;

select join_code as "Your family code (share only with family)" from public.family_settings;
