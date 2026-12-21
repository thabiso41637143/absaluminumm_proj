-- ============================================================================
-- Item Sales — separate sales workflow for individual product sales.
--
-- Tables created:
--   SaleNumberSeq   — own counter for SAL-YYYY-NNN numbers (independent of
--                     invGenerator which serves quotations and invoices)
--   ItemSales       — one row per customer sale transaction
--   ItemSaleLines   — one row per product line on a sale
--
-- Triggers created:
--   trg_item_sales_updated_at       — keeps ItemSales.updated_at current
--   trg_sale_lines_deduct_stock     — decrements ItemCatalogue.quantity on
--                                     line insert (profiles only)
--   trg_sale_lines_restore_stock    — restores ItemCatalogue.quantity on
--                                     line delete (cancellations / edits)
--
-- Run this file once in the Supabase SQL Editor AFTER running
-- 20250901000000_create_item_catalogue.sql
-- ============================================================================


-- ── 1. Sale number sequence ───────────────────────────────────────────────
-- Stores one row per year.  next_seq is incremented atomically by the
-- generate_sale_number() function so concurrent inserts never collide.

create table if not exists public."SaleNumberSeq" (
    year        int  primary key,
    next_seq    int  not null default 1
);


-- ── 2. Function: generate the next SAL-YYYY-NNN number ───────────────────
create or replace function public.generate_sale_number()
returns text
language plpgsql
as $$
declare
    v_year   int  := extract(year from current_date)::int;
    v_seq    int;
    v_numb   text;
begin
    -- Insert the year row if it doesn't exist, then increment atomically.
    insert into public."SaleNumberSeq" (year, next_seq)
    values (v_year, 2)                          -- seed at 2 so first returning = 1
    on conflict (year) do update
        set next_seq = "SaleNumberSeq".next_seq + 1
    returning next_seq - 1 into v_seq;          -- subtract 1 to get the number we're issuing

    v_numb := 'SAL-' || v_year::text || '-' || lpad(v_seq::text, 3, '0');
    return v_numb;
end;
$$;


-- ── 3. ItemSales ──────────────────────────────────────────────────────────
create table if not exists public."ItemSales" (
    sale_id           uuid            primary key default gen_random_uuid(),
    sale_numb         text            not null unique,
    sale_date         date            not null default current_date,
    due_date          date,

    -- Customer details (denormalised — no customer master table yet)
    customer_name     text            not null,
    customer_email    text,
    customer_phone    text,
    customer_address  text,
    notes             text,

    -- Totals
    sub_total         numeric(12, 2)  not null default 0 check (sub_total >= 0),
    discount_type     text            check (discount_type in ('rand', 'percent')),
    discount_value    numeric(12, 2)  not null default 0 check (discount_value >= 0),
    discount_amount   numeric(12, 2)  not null default 0 check (discount_amount >= 0),
    total_amount      numeric(12, 2)  not null default 0 check (total_amount >= 0),
    paid_amount       numeric(12, 2)  not null default 0 check (paid_amount >= 0),
    out_amount        numeric(12, 2)  not null default 0,

    -- Status
    status            text            not null default 'Unpaid'
                          check (status in ('Unpaid', 'Paid', 'Pending', 'Cancelled', 'Partially Paid')),

    -- GAS-generated document links
    sale_doc          text,
    sale_pdf          text,

    created_at        timestamptz     not null default now(),
    updated_at        timestamptz     not null default now()
);

create index if not exists idx_item_sales_status
    on public."ItemSales" (status);

create index if not exists idx_item_sales_sale_date
    on public."ItemSales" (sale_date);


-- ── 4. ItemSaleLines ─────────────────────────────────────────────────────
create table if not exists public."ItemSaleLines" (
    line_id       uuid            primary key default gen_random_uuid(),
    sale_id       uuid            not null
                      references public."ItemSales" (sale_id) on delete cascade,

    -- Nullable FK to ItemCatalogue — link now, full traceability added later (Q6)
    item_id       uuid
                      references public."ItemCatalogue" (item_id) on delete set null,

    -- Snapshot of the item at the time of sale (prices/descriptions can change)
    description   text            not null,
    unit_price    numeric(12, 2)  not null check (unit_price >= 0),
    quantity      int             not null check (quantity > 0),
    total_price   numeric(12, 2)  not null check (total_price >= 0),

    created_at    timestamptz     not null default now()
);

create index if not exists idx_item_sale_lines_sale
    on public."ItemSaleLines" (sale_id);

create index if not exists idx_item_sale_lines_item
    on public."ItemSaleLines" (item_id);


-- ── 5. Trigger: keep ItemSales.updated_at current ────────────────────────
-- set_updated_at() was already created by the ItemCatalogue migration.
-- Re-create it here idempotently in case this migration runs standalone.

create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

drop trigger if exists trg_item_sales_updated_at on public."ItemSales";
create trigger trg_item_sales_updated_at
    before update on public."ItemSales"
    for each row execute function public.set_updated_at();


-- ── 6. Trigger: decrement stock when a sale line is inserted ─────────────
-- Only fires when item_id is set (profiles).
-- Prevents quantity going below 0 — raises an error instead so the app
-- can show a meaningful "out of stock" message.

create or replace function public.deduct_catalogue_stock()
returns trigger
language plpgsql
as $$
declare
    v_available int;
begin
    if new.item_id is null then
        return new;         -- free-text line, no stock to deduct
    end if;

    select quantity into v_available
    from public."ItemCatalogue"
    where item_id = new.item_id
    for update;             -- row-level lock prevents race conditions

    if v_available is null then
        return new;         -- item_id doesn't exist in catalogue (shouldn't happen)
    end if;

    if v_available < new.quantity then
        raise exception
            'Insufficient stock for item %. Available: %, requested: %',
            new.item_id, v_available, new.quantity;
    end if;

    update public."ItemCatalogue"
    set    quantity = quantity - new.quantity
    where  item_id  = new.item_id;

    return new;
end;
$$;

drop trigger if exists trg_sale_lines_deduct_stock on public."ItemSaleLines";
create trigger trg_sale_lines_deduct_stock
    after insert on public."ItemSaleLines"
    for each row execute function public.deduct_catalogue_stock();


-- ── 7. Trigger: restore stock when a sale line is deleted ────────────────
-- Fires on DELETE (cancellations, edits that remove a line).

create or replace function public.restore_catalogue_stock()
returns trigger
language plpgsql
as $$
begin
    if old.item_id is null then
        return old;
    end if;

    update public."ItemCatalogue"
    set    quantity = quantity + old.quantity
    where  item_id  = old.item_id;

    return old;
end;
$$;

drop trigger if exists trg_sale_lines_restore_stock on public."ItemSaleLines";
create trigger trg_sale_lines_restore_stock
    after delete on public."ItemSaleLines"
    for each row execute function public.restore_catalogue_stock();


-- ── 8. Trigger: restore + re-deduct on UPDATE of quantity or item_id ─────
-- Handles the case where a user edits a line (changes qty or swaps the item).

create or replace function public.adjust_catalogue_stock_on_update()
returns trigger
language plpgsql
as $$
begin
    -- Restore old stock first
    if old.item_id is not null then
        update public."ItemCatalogue"
        set    quantity = quantity + old.quantity
        where  item_id  = old.item_id;
    end if;

    -- Deduct new stock
    if new.item_id is not null then
        declare
            v_available int;
        begin
            select quantity into v_available
            from public."ItemCatalogue"
            where item_id = new.item_id
            for update;

            if v_available is not null and v_available < new.quantity then
                raise exception
                    'Insufficient stock for item %. Available: %, requested: %',
                    new.item_id, v_available, new.quantity;
            end if;

            update public."ItemCatalogue"
            set    quantity = quantity - new.quantity
            where  item_id  = new.item_id;
        end;
    end if;

    return new;
end;
$$;

drop trigger if exists trg_sale_lines_adjust_stock on public."ItemSaleLines";
create trigger trg_sale_lines_adjust_stock
    after update of quantity, item_id on public."ItemSaleLines"
    for each row execute function public.adjust_catalogue_stock_on_update();


-- ============================================================================
-- RLS: disabled to match the rest of the schema (see ItemCatalogue migration).
-- ============================================================================
