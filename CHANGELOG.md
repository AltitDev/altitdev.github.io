# Altit change record

## 2026-12-17 • Discovery release

Published [e7ca650](https://github.com/AltitDev/altitdev.github.io/commit/e7ca65025df9605f9fd366c8280ccc719981450c) over 71594a348a3c5f9a19c19ef86d688a25eed1e65e. Retained GitHub Pages, CNAME, layout, mobile navigation, themes and export of older local ideas. No DNS or mailbox settings changed.

- Created a separate free Altit Supabase project. Enabled automatic row security and disabled automatic grants to new tables. Applied the migration below once with the dashboard SQL editor.
- Replaced local-only intake and email drafts with private database submissions. Added optional frequency and time estimates, launch signups, and a direct fallback to sahil@altit.dev.
- Replaced demonstration counts with aggregate votes. A random browser ID enables repeat clicks to undo a vote. Clearing storage can allow another vote.
- Added daily page-load totals, basic rate limits, a hidden spam field, privacy and use notices, and updated the public build log.
- Verified anonymous access restrictions, valid and invalid submissions, duplicate signup prevention and reversible votes with the verification script below. The transaction rolls back its fixtures.

### Operating notes

Open the Altit Supabase Table Editor as a project administrator. Filter inbox by kind (idea, contact or waitlist). Update status from new to reviewed or archived. Process removals manually. Daily counts measure loads, not unique people. Ballots are research signals, not verified identities. Limits are approximate and expired entries are cleaned on subsequent writes.

Check the inbox directly. No automated emails or launch campaigns are enabled. Only send launch updates to opted-in addresses. For a future release, configure a verified transactional sender and notifications. Review the public notices before expanding collection.

### Recovery

Restore index.html from the base revision if necessary. Leave existing records intact. Revoke execute on public.discovery(text,jsonb) from anon to pause new public writes. Never commit admin credentials. Append a dated entry for each subsequent release with its files, migration, verification and any remaining steps.

### discovery.sql

```sql
begin;
create table public.inbox(
 id bigint generated always as identity primary key,
 received timestamptz default now(), kind text not null,
 title text not null, detail text, email text,
 status text default 'new' check(status in ('new','reviewed','archived'))
);
create unique index waitlist_once on public.inbox(lower(email)) where kind='waitlist';
create table public.ballots(
 topic text check(topic in ('pdf','secrets','certs')),
 voter uuid, primary key(topic,voter)
);
create table public.daily(day date primary key, views bigint default 0);
create table public.limits(bucket text primary key, expires timestamptz, hits int);
alter table public.inbox enable row level security;
alter table public.ballots enable row level security;
alter table public.daily enable row level security;
alter table public.limits enable row level security;
revoke all on public.inbox, public.ballots, public.daily, public.limits from public,anon,authenticated;

create function public.discovery(op text, data jsonb default '{}')
returns jsonb language plpgsql security definer set search_path='' as $$
declare
 headers jsonb := current_setting('request.headers',true)::jsonb;
 ip text := coalesce(headers->>'cf-connecting-ip',headers->>'x-real-ip',split_part(headers->>'x-forwarded-for',',',1),'unknown');
 k text;
 n int;
 v uuid;
 t text := btrim(coalesce(data->>'title',''));
 d text := btrim(coalesce(data->>'detail',''));
 e text := btrim(coalesce(data->>'email',''));
begin
 if op is null or op not in ('view','counts','vote','contact','idea','waitlist')
 or data is null or jsonb_typeof(data)<>'object' or octet_length(data::text)>18000 or coalesce(data->>'website','')<>'' then
   return '{"error":"invalid"}';
 end if;
 if op <> 'counts' then
   k:=md5(ip||date_trunc('hour',now())::text||op);
   delete from public.limits where expires<now();
   insert into public.limits values(k,now()+interval '1 hour',1)
     on conflict(bucket) do update set hits=public.limits.hits+1 returning hits into n;
   if n > (case op when 'view' then 500 when 'vote' then 60 else 12 end) then
     return '{"error":"limit"}';
   end if;
 end if;
 if op in ('idea','contact','waitlist') then
   if (op<>'idea' and e='') or length(e)>200 or (e<>'' and e !~ '^[^[:space:]@]+@[^[:space:]@]+[.][^[:space:]@]+$')
     or (op<>'waitlist' and (t !~ '[^[:space:]]' or d !~ '[^[:space:]]' or length(t)>100 or length(d)>3000)) then
     return '{"error":"invalid"}';
   end if;
   insert into public.inbox(kind,title,detail,email) values(op,case when op='waitlist' then 'Launch updates' else t end,
     case when op='waitlist' then null else d end,nullif(e,'')) on conflict do nothing;
   return '{"ok":true}';
 end if;
 v:=nullif(data->>'voter','')::uuid;
 if op='view' then
   insert into public.daily values(current_date,1) on conflict(day) do update set views=public.daily.views+1;
 elsif op='vote' then
   if v is null or t not in ('pdf','secrets','certs') or jsonb_typeof(data->'active') is distinct from 'boolean' then return '{"error":"invalid"}'; end if;
   if (data->>'active')::boolean then
     insert into public.ballots values(t,v) on conflict do nothing;
   else
     delete from public.ballots where topic=t and voter=v;
   end if;
 end if;
 return (select coalesce(jsonb_object_agg(topic,jsonb_build_object('count',total,'active',mine)),'{}') from
   (select topic,count(*) total,bool_or(voter=v) mine from public.ballots group by topic) a);
end;
$$;
revoke all on function public.discovery(text,jsonb) from public,authenticated;
grant execute on function public.discovery(text,jsonb) to anon;
commit;
```

### verify.sql

```sql
begin;
set local role anon;
do $$
declare
 a jsonb := '{"voter":"3c0234bb-d8c9-49d3-a18d-145690dedb13","title":"pdf","active":true}';
 b jsonb;
 c jsonb;
begin
 assert not has_table_privilege('anon','public.inbox','SELECT');
 assert not has_table_privilege('authenticated','public.inbox','SELECT');
 assert not has_table_privilege('anon','public.ballots','INSERT');
 assert public.discovery('idea','{"title":"   ","detail":"x"}')->>'error'='invalid';
 assert public.discovery('contact','{"email":"bad"}')->>'error'='invalid';
 assert public.discovery('contact','{"email":"test@example.org","title":"Demo","detail":"Test"}')->>'ok'='true';
 assert public.discovery('idea','{"title":"Demo","detail":"Test"}')->>'ok'='true';
 assert public.discovery('waitlist','{"email":"test@example.org"}')->>'ok'='true';
 assert public.discovery('waitlist','{"email":"test@example.org"}')->>'ok'='true';
 b:=public.discovery('view',a);
 c:=public.discovery('vote',a);
 assert c#>>'{pdf,active}'='true';
 assert public.discovery('vote',a)=c;
 assert public.discovery('vote',a||'{"active":false}'::jsonb)=b;
end $$;
reset role;
do $$ begin
 assert (select count(*) from public.inbox where email='test@example.org' and kind='waitlist')=1;
end $$;
rollback;
```
