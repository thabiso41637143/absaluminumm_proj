-- Auto-saved drafts for the "Generate New Quotation / Invoice" form.
-- One draft per user per document type; overwritten on every change.

create table if not exists public."QuoteDrafts" (
    username   text        not null,
    doc_type   text        not null check (doc_type in ('quotation', 'invoice')),
    data       jsonb       not null,
    updated_at timestamptz not null default now(),
    primary key (username, doc_type)
);

alter table public."QuoteDrafts" enable row level security;

-- Open policy, matching the rest of the schema (the app filters by username).
create policy "allow_all_quote_drafts" on public."QuoteDrafts"
    for all using (true) with check (true);
