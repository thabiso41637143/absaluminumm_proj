-- ============================================================================
-- Systems master table + ItemSystems refactor
--
-- Changes:
--   1. Create public."Systems"  — one row per brand (Conways, Genex, AGW …)
--   2. Migrate existing system_name + spec from ItemSystems → Systems
--   3. Add systems_ref_id FK column to ItemSystems
--   4. Populate FK, make it NOT NULL, swap unique constraint
--   5. Drop system_name + spec from ItemSystems (they now live in Systems)
--   6. RLS policy (open — matches the rest of the schema)
-- ============================================================================


-- ── 1. Systems master ────────────────────────────────────────────────────────
create table if not exists public."Systems" (
    systems_ref_id  uuid        primary key default gen_random_uuid(),
    system_name     text        not null unique,
    spec            text,
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now()
);

drop trigger if exists trg_systems_updated_at on public."Systems";
create trigger trg_systems_updated_at
    before update on public."Systems"
    for each row execute function public.set_updated_at();


-- ── 2. Migrate existing names + specs → Systems ──────────────────────────────
insert into public."Systems" (system_name, spec)
select distinct system_name, spec
from   public."ItemSystems"
where  system_name is not null
on conflict (system_name) do nothing;


-- ── 3. Add FK column to ItemSystems ─────────────────────────────────────────
alter table public."ItemSystems"
    add column if not exists systems_ref_id uuid
        references public."Systems" (systems_ref_id) on delete restrict;


-- ── 4. Populate FK ───────────────────────────────────────────────────────────
update public."ItemSystems" isys
set    systems_ref_id = s.systems_ref_id
from   public."Systems" s
where  s.system_name = isys.system_name;


-- ── 5. Enforce NOT NULL, swap unique constraint, drop old columns ─────────────
alter table public."ItemSystems"
    alter column systems_ref_id set not null;

alter table public."ItemSystems"
    drop constraint if exists "ItemSystems_item_id_system_name_key";

alter table public."ItemSystems"
    add constraint if not exists "ItemSystems_item_id_systems_ref_id_key"
    unique (item_id, systems_ref_id);

alter table public."ItemSystems"
    drop column if exists system_name,
    drop column if exists spec;

create index if not exists idx_item_systems_ref
    on public."ItemSystems" (systems_ref_id);


-- ── 6. RLS — open to match rest of schema ────────────────────────────────────
create policy "allow_all_systems" on public."Systems"
    for all using (true) with check (true);
