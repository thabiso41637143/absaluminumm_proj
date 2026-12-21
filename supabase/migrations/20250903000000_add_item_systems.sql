-- ============================================================================
-- ItemSystems — per-system variant (spec + price) for each physical product.
--
-- Migration steps
-- ───────────────
-- 1. Create ItemSystems table
-- 2. Migrate existing price/system/spec into ItemSystems as "Conways" rows
-- 3. Drop price, system columns from ItemCatalogue
--    (quantity stays on ItemCatalogue — total stock regardless of system)
--
-- Run AFTER:
--   20250901000000_create_item_catalogue.sql
--   20250902000000_create_item_sales.sql
-- ============================================================================


-- ── 1. ItemSystems ────────────────────────────────────────────────────────
create table if not exists public."ItemSystems" (
    system_id   uuid            primary key default gen_random_uuid(),
    item_id     uuid            not null
                    references public."ItemCatalogue" (item_id) on delete cascade,
    system_name text            not null,
    spec        text,                          -- e.g. "Conways aluminum profile, 6.38 shatter proof glass"
    price       numeric(12, 2)  not null check (price >= 0),
    created_at  timestamptz     not null default now(),
    updated_at  timestamptz     not null default now(),

    -- One system_name per physical product
    unique (item_id, system_name)
);

create index if not exists idx_item_systems_item
    on public."ItemSystems" (item_id);

create index if not exists idx_item_systems_name
    on public."ItemSystems" (system_name);

-- Keep updated_at current
drop trigger if exists trg_item_systems_updated_at on public."ItemSystems";
create trigger trg_item_systems_updated_at
    before update on public."ItemSystems"
    for each row execute function public.set_updated_at();


-- ── 2. Migrate existing price + system → ItemSystems ─────────────────────
-- Every current row in ItemCatalogue has system='Conways' and a price.
-- Insert one ItemSystems row per product for the Conways variant.
-- spec is left null for now — users can fill it in via the app.

insert into public."ItemSystems" (item_id, system_name, spec, price)
select
    item_id,
    coalesce(nullif(trim(system), ''), 'Conways') as system_name,
    null                                          as spec,
    price
from public."ItemCatalogue"
where price is not null
on conflict (item_id, system_name) do nothing;


-- ── 3. Remove price and system from ItemCatalogue ─────────────────────────
-- quantity stays — it represents total physical stock, not per-system stock.

alter table public."ItemCatalogue"
    drop column if exists price,
    drop column if exists system;


-- ============================================================================
-- RLS: disabled to match the rest of the schema.
-- ============================================================================
