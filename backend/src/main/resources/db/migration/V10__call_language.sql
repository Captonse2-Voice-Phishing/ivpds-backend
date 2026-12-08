-- English call support (docs/PLAN_ENGLISH_SUPPORT.md, step E10).
-- The language the user chose for a call: vi, en, or auto (let the AI service detect it). Calls stored before this
-- migration were all analysed as Vietnamese, so they get 'vi'.
alter table call_records
    add column language varchar(8) not null default 'vi',
    add constraint ck_call_records_language check (language in ('vi', 'en', 'auto'));

-- The language the transcript was actually analysed in (never 'auto'), and how it was decided:
-- USER (chosen), DEFAULT (not given), AUTO (detected), FALLBACK (detection unsure: Vietnamese, user should confirm).
-- Rows from before this migration have no source.
alter table transcripts
    add column language_source varchar(10),
    add column language_confirmation_required boolean not null default false,
    add constraint ck_transcripts_language check (language in ('vi', 'en')),
    add constraint ck_transcripts_language_source
        check (language_source in ('USER', 'DEFAULT', 'AUTO', 'FALLBACK'));
