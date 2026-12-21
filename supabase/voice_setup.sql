-- Adds the storage for the natural Filipino voice used by the Speak tab.
-- Paste into Supabase → SQL Editor → New query → Run. Safe to run again.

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

select 'Voice storage ready' as status;
