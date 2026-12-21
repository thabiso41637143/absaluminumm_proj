-- ============================================================================
-- Item Catalogue — price list for products such as Staple Doors, Sliding
-- Doors, Windows, Casements, Folding Doors, etc.
--
-- NOTE: the existing public."Items" table stores LINE ITEMS that belong to
-- a specific quotation/invoice (inv_numb, item_description, unit_price, ...).
-- The catalogue below is a separate, reusable product list and must not be
-- merged with it.
--
-- Run this file in the Supabase SQL Editor (or sync it with
-- `supabase migration fetch` once the CLI is linked to the project).
-- ============================================================================

-- ── Groups lookup (Windows, Doors, Sliding Doors, Folding Doors, ...) ──────
create table if not exists public."ItemGroups" (
    group_id    bigint generated always as identity primary key,
    group_name  text        not null unique,
    sort_order  int         not null default 0,
    created_at  timestamptz not null default now()
);

-- ── Catalogue rows (one row per sellable item) ────────────────────────────
create table if not exists public."ItemCatalogue" (
    item_id     uuid        primary key default gen_random_uuid(),
    group_id    bigint      not null references public."ItemGroups" (group_id) on delete restrict,
    code        text        not null unique,
    description text        not null,
    length_mm   integer,
    width_mm    integer,
    price       numeric(12, 2) not null check (price >= 0),
    quantity    int         not null default 0 check (quantity >= 0),
    system      text,
    casement    text,
    sketch      text,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now()
);

create index if not exists idx_item_catalogue_group
    on public."ItemCatalogue" (group_id);

-- Keep updated_at current on every UPDATE.
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

drop trigger if exists trg_item_catalogue_updated_at on public."ItemCatalogue";
create trigger trg_item_catalogue_updated_at
    before update on public."ItemCatalogue"
    for each row execute function public.set_updated_at();

-- ── Seed the default groups ────────────────────────────────────────────────
insert into public."ItemGroups" (group_name, sort_order) values
    ('Windows',       1),
    ('Doors',         2),
    ('Sliding Doors', 3),
    ('Folding Doors', 4)
on conflict (group_name) do nothing;

-- ============================================================================
-- Row Level Security
--
-- The application talks to PostgREST with the key stored in .env
-- (SUPABASE_KEY) and reads/writes the existing business tables directly, so
-- this migration intentionally leaves RLS DISABLED to stay consistent with
-- the rest of the schema.
--
-- If the project later enforces RLS, replace the anon/authenticated access
-- with explicit policies, e.g.:
--
-- alter table public."ItemGroups"     enable row level security;
-- alter table public."ItemCatalogue"  enable row level security;
--
-- create policy "catalogue_read"  on public."ItemCatalogue"
--   for select to anon, authenticated using (true);
-- create policy "catalogue_write" on public."ItemCatalogue"
--   for all to authenticated using (true) with check (true);
-- ============================================================================
