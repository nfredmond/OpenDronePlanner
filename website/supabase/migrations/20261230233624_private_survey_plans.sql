-- OpenDronePlanner stores one bounded survey sketch per slot. No media or files.
create schema odp_private;
revoke all on schema odp_private from public, anon, authenticated;
grant usage on schema odp_private to authenticated, supabase_auth_admin;

-- Supabase password identities use a non-deliverable internal address. This
-- project doesn't accept mailboxes or treat an alias as proof of identity.
create function odp_private.check_signup(event jsonb)
returns jsonb language plpgsql stable security invoker set search_path = ''
as $$
begin
  if coalesce(event #>> '{user,email}', '') !~ '^[a-z][a-z0-9_-]{3,29}@opendroneplanner[.]invalid$'
     or coalesce(event #>> '{user,phone}', '') <> '' then
    return '{"error":{"http_code":403,"message":"Choose an OpenDronePlanner username."}}'::jsonb;
  end if;
  return '{}'::jsonb;
end
$$;
revoke all on function odp_private.check_signup(jsonb) from public, anon, authenticated;
grant execute on function odp_private.check_signup(jsonb) to supabase_auth_admin;

create function odp_private.valid_plan(p jsonb)
returns boolean language plpgsql immutable strict security invoker set search_path = ''
as $$
declare
  allowed constant text[] := array[
    'name','camera','height','front','side','speed','interval','shutter','target',
    'angle','crosshatch','width','depth','sensorWidth','sensorHeight','focalLength',
    'imageWidth','boundary'
  ];
  field text;
  pt jsonb;
begin
  if jsonb_typeof(p) <> 'object' or octet_length(p::text) > 24576 then return false; end if;
  if not (p ?& allowed) or p - allowed <> '{}'::jsonb then return false; end if;
  if jsonb_typeof(p->'name') <> 'string' or char_length(btrim(p->>'name')) not between 1 and 80
     or (p->>'name') ~ '[[:cntrl:]]'
     or jsonb_typeof(p->'camera') <> 'string' or p->>'camera' not in ('mini12','mini48','m4e','custom')
     or jsonb_typeof(p->'crosshatch') <> 'boolean' or jsonb_typeof(p->'boundary') <> 'array'
     then return false; end if;
  foreach field in array allowed loop
    if field not in ('name','camera','crosshatch','boundary') and jsonb_typeof(p->field) <> 'number'
       then return false; end if;
  end loop;
  if jsonb_array_length(p->'boundary') not between 3 and 200 and p->'boundary' <> '[]'::jsonb
     then return false; end if;
  for pt in select value from jsonb_array_elements(p->'boundary') loop
    if jsonb_typeof(pt) <> 'array' then return false; end if;
    if jsonb_array_length(pt) <> 2 or jsonb_typeof(pt->0) <> 'number' or jsonb_typeof(pt->1) <> 'number'
       then return false; end if;
    if abs((pt->>0)::numeric) > 180 or abs((pt->>1)::numeric) > 85 then return false; end if;
  end loop;
  return (p->>'height')::numeric between 5 and 500
    and (p->>'front')::numeric between 10 and 95
    and (p->>'side')::numeric between 10 and 95
    and (p->>'speed')::numeric between 0.1 and 20
    and (p->>'interval')::numeric between 0.5 and 60
    and (p->>'shutter')::numeric between 1 and 64000
    and (p->>'target')::numeric between 1 and 1000
    and (p->>'angle')::numeric between 0 and 180
    and (p->>'width')::numeric between 5 and 5000
    and (p->>'depth')::numeric between 5 and 5000
    and (p->>'sensorWidth')::numeric between 1 and 60
    and (p->>'sensorHeight')::numeric between 1 and 60
    and (p->>'focalLength')::numeric between 1 and 200
    and (p->>'imageWidth')::numeric between 100 and 30000
    and (p->>'imageWidth')::numeric = trunc((p->>'imageWidth')::numeric);
end
$$;
revoke all on function odp_private.valid_plan(jsonb) from public, anon, authenticated;
grant execute on function odp_private.valid_plan(jsonb) to authenticated;

create table public.survey_plans (
  owner_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  slot smallint not null check (slot between 1 and 50),
  id uuid not null unique default gen_random_uuid(),
  revision integer not null default 1,
  updated_at timestamptz not null default now(),
  plan jsonb not null check (odp_private.valid_plan(plan)),
  primary key (owner_id, slot)
);
alter table public.survey_plans enable row level security;
revoke all on public.survey_plans from public, anon, authenticated;
grant select, delete on public.survey_plans to authenticated;
grant insert (slot, plan), update (plan) on public.survey_plans to authenticated;
create policy own_plans on public.survey_plans for all to authenticated
  using ((select auth.uid()) = owner_id)
  with check ((select auth.uid()) = owner_id);

-- A fresh UUID on slot reuse keeps old clients from changing a replacement.
-- Clients match both id and revision on update/delete. Only this trigger can
-- advance the revision or stamp an edit time.
create function odp_private.bump_revision()
returns trigger language plpgsql security invoker set search_path = ''
as $$
begin
  new.revision := old.revision + 1;
  new.updated_at := now();
  return new;
end
$$;
revoke all on function odp_private.bump_revision() from public, anon, authenticated;
create trigger bump_revision before update on public.survey_plans
  for each row execute function odp_private.bump_revision();

-- Account closure needs authority to remove an Auth record. Confine it to
-- the current user after a fresh password sign-in. No caller-supplied ID.
create function odp_private.close_account()
returns void language plpgsql security definer set search_path = ''
as $$
declare
  caller uuid := auth.uid();
begin
  if caller is null or not exists (
    select 1 from auth.sessions s
    where s.user_id = caller and s.id = (auth.jwt()->>'session_id')::uuid
      and s.created_at >= now() - interval '2 minutes'
      and (s.not_after is null or s.not_after > now())
  ) then raise exception 'Sign in again to delete your account.'; end if;
  delete from auth.users where id = caller;
  if not found then raise exception 'Account unavailable.'; end if;
end
$$;
revoke all on function odp_private.close_account() from public, anon, authenticated;
grant execute on function odp_private.close_account() to authenticated;
create function public.delete_my_account()
returns void language sql security invoker set search_path = ''
as $$ select odp_private.close_account() $$;
revoke all on function public.delete_my_account() from public, anon, authenticated;
grant execute on function public.delete_my_account() to authenticated;
