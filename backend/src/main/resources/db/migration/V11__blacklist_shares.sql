-- Numbers that users chose to share from the private blacklist on their phone. A lookup shows how many other users
-- listed a number and the categories they gave it, never who they are. These rows do not block or alert anything: only
-- blacklist_numbers (approved by an administrator) does.
create table blacklist_shares (
    id           uuid primary key,
    user_id      uuid not null,
    phone_number varchar(20) not null,
    -- Category codes the user picked; empty when none was picked.
    categories   varchar(30)[] not null,
    created_at   timestamptz not null,
    constraint fk_blacklist_shares_user foreign key (user_id) references users (id) on delete cascade,
    constraint ck_blacklist_shares_phone_number check (phone_number ~ '^\+?[0-9]{6,15}$'),
    constraint ck_blacklist_shares_categories check (categories <@ array['SPAM', 'TELEMARKETING', 'SCAM',
        'DEBT_COLLECTION', 'ROBOCALL', 'SURVEY']::varchar(30)[]),
    -- One user counts once per number.
    constraint uq_blacklist_shares_user_number unique (user_id, phone_number)
);

create index ix_blacklist_shares_phone_number on blacklist_shares (phone_number);
