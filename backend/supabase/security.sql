-- LearnSphere — Row Level Security for Supabase Postgres
-- ---------------------------------------------------------------
-- How the app talks to the database:
--   * Normal LearnSphere API requests go through the FastAPI backend, which connects with the
--     Postgres role in DATABASE_URL (the Supabase "postgres" / service-role style connection).
--     That role BYPASSES Row Level Security. The backend enforces ownership checks on every
--     endpoint (courses, documents, lessons, quizzes, decks, notes, groups, exports, ...).
--   * These policies protect the database if a browser or another client talks to Supabase
--     directly with the anon key and a Supabase Auth session (auth.uid()).
--
-- Run this once in the Supabase SQL Editor after you create the project.
-- The backend creates the tables on first start (SQLAlchemy create_all). Run this file after
-- the backend has started at least once, or let it create missing tables with IF EXISTS guards.
--
-- Notes:
--   * LearnSphere user ids are UUID strings, so auth.uid()::text = user_id works.
--   * Curated courses (is_curated) and published public courses are readable by any signed-in
--     user through the "courses_public_read" policy below.
--   * The service role key must stay ONLY on the backend. Never put it in the frontend.

create extension if not exists vector;

-- 1. Enable RLS on every user-owned table and add an owner-only policy.
do $$
declare
  t text;
  owned_tables text[] := array[
    'profiles', 'user_preferences', 'learning_goals', 'folders', 'documents', 'document_chunks',
    'document_sources', 'courses', 'chapters', 'lessons', 'lesson_sources', 'generated_summaries',
    'quizzes', 'quiz_questions', 'quiz_attempts', 'flashcard_decks', 'flashcards', 'review_schedules',
    'tutor_conversations', 'tutor_messages', 'practical_actions', 'action_completions', 'bookmarks',
    'personal_notes', 'learning_progress', 'activity_log', 'study_groups', 'group_members',
    'group_notes', 'study_challenges', 'integrations', 'audio_assets',
    'bookshelf_items', 'reading_collections', 'collection_books', 'reading_progress',
    'reading_activity', 'book_bookmarks', 'book_highlights', 'book_notes', 'book_reviews',
    'reader_profiles', 'downloads'
  ];
begin
  foreach t in array owned_tables loop
    if to_regclass(format('public.%I', t)) is not null then
      execute format('alter table public.%I enable row level security', t);
      execute format('drop policy if exists "owner_all" on public.%I', t);
      execute format(
        'create policy "owner_all" on public.%I for all to authenticated ' ||
        'using (auth.uid()::text = user_id) with check (auth.uid()::text = user_id)', t);
    end if;
  end loop;
end $$;

-- 2. users: a signed-in user can read and update only their own row (id = auth.uid()).
alter table if exists public.users enable row level security;
drop policy if exists "users_self_read" on public.users;
create policy "users_self_read" on public.users for select to authenticated
  using (auth.uid()::text = id);
drop policy if exists "users_self_update" on public.users;
create policy "users_self_update" on public.users for update to authenticated
  using (auth.uid()::text = id) with check (auth.uid()::text = id);

-- 3. Password reset tokens: never readable through the public API role.
alter table if exists public.password_reset_tokens enable row level security;
drop policy if exists "reset_tokens_no_client_access" on public.password_reset_tokens;
create policy "reset_tokens_no_client_access" on public.password_reset_tokens for all to authenticated
  using (false) with check (false);

-- 4. Shared learning content: signed-in users can read curated and published public courses,
--    and the chapters/lessons that belong to them. Writing stays owner-only (policy above).
do $$
begin
  if to_regclass('public.courses') is not null then
    execute 'drop policy if exists "courses_public_read" on public.courses';
    execute 'create policy "courses_public_read" on public.courses for select to authenticated ' ||
            'using (is_curated = true or (is_public = true and status = ''published''))';
  end if;

  if to_regclass('public.chapters') is not null then
    execute 'drop policy if exists "chapters_public_read" on public.chapters';
    execute 'create policy "chapters_public_read" on public.chapters for select to authenticated ' ||
            'using (exists (select 1 from public.courses c where c.id = chapters.course_id ' ||
            'and (c.is_curated = true or (c.is_public = true and c.status = ''published''))))';
  end if;

  if to_regclass('public.lessons') is not null then
    execute 'drop policy if exists "lessons_public_read" on public.lessons';
    execute 'create policy "lessons_public_read" on public.lessons for select to authenticated ' ||
            'using (exists (select 1 from public.courses c where c.id = lessons.course_id ' ||
            'and (c.is_curated = true or (c.is_public = true and c.status = ''published''))))';
  end if;

  if to_regclass('public.document_chunks') is not null then
    -- A shared course may cite a passage; backend routes enforce the full check. Direct access
    -- stays owner-only so private documents never leak.
    execute 'drop policy if exists "chunks_owner_only" on public.document_chunks';
    execute 'create policy "chunks_owner_only" on public.document_chunks for all to authenticated ' ||
            'using (auth.uid()::text = user_id) with check (auth.uid()::text = user_id)';
  end if;
end $$;

-- 5. Study groups: members can read their groups, their shared courses, group notes and challenges.
--    The backend does these checks for API calls; these policies cover a direct Supabase client.
do $$
begin
  if to_regclass('public.shared_courses') is not null then
    execute 'alter table public.shared_courses enable row level security';
    execute 'drop policy if exists "shared_courses_member_read" on public.shared_courses';
    execute 'create policy "shared_courses_member_read" on public.shared_courses for select to authenticated ' ||
            'using (exists (select 1 from public.group_members gm where gm.group_id = shared_courses.group_id ' ||
            'and gm.user_id = auth.uid()::text))';
  end if;

  if to_regclass('public.activity_log') is not null then
    -- Activity is private by default. Group progress is computed by the backend, which can read
    -- all rows. A direct client sees only its own activity (owner_all policy above).
    null;
  end if;
end $$;

-- 5b. Digital book library: the catalog is readable by signed-in users; adult books are
--     filtered by the API (age gate). Reading progress, shelves, notes, highlights, bookmarks,
--     collections, reviews and reader profiles are owner-only (owner_all policy in section 1).
--     Book admin rows are never accessible through the public API role.
do $$
begin
  if to_regclass('public.books') is not null then
    execute 'alter table public.books enable row level security';
    execute 'drop policy if exists "books_catalog_read" on public.books';
    execute 'create policy "books_catalog_read" on public.books for select to authenticated ' ||
            'using (is_published = true and is_adult = false)';
  end if;

  if to_regclass('public.book_chapters') is not null then
    execute 'alter table public.book_chapters enable row level security';
    execute 'drop policy if exists "book_chapters_catalog_read" on public.book_chapters';
    execute 'create policy "book_chapters_catalog_read" on public.book_chapters for select to authenticated ' ||
            'using (exists (select 1 from public.books b where b.id = book_chapters.book_id ' ||
            'and b.is_published = true and b.is_adult = false))';
  end if;

  if to_regclass('public.book_admins') is not null then
    execute 'alter table public.book_admins enable row level security';
    execute 'drop policy if exists "book_admins_no_client_access" on public.book_admins';
    execute 'create policy "book_admins_no_client_access" on public.book_admins for all to authenticated ' ||
            'using (false) with check (false)';
  end if;
end $$;

-- 6. Storage bucket (optional). Create a private bucket named like SUPABASE_STORAGE_BUCKET
--    (default: learnsphere-materials) in the Supabase dashboard, then restrict files to a
--    per-user folder:  <user-id>/<file>.
--    Backend uploads use the service role and bypass these policies.
--
-- insert into storage.buckets (id, name, public) values ('learnsphere-materials', 'learnsphere-materials', false)
--   on conflict (id) do nothing;
-- create policy "materials_owner_read" on storage.objects for select to authenticated
--   using (bucket_id = 'learnsphere-materials' and (storage.foldername(name))[1] = auth.uid()::text);
-- create policy "materials_owner_write" on storage.objects for insert to authenticated
--   with check (bucket_id = 'learnsphere-materials' and (storage.foldername(name))[1] = auth.uid()::text);

-- 7. Useful indexes for the API.
create index if not exists idx_courses_user on public.courses (user_id);
create index if not exists idx_courses_origin on public.courses (origin_course_id);
create index if not exists idx_lessons_course on public.lessons (course_id, position);
create index if not exists idx_chunks_document on public.document_chunks (document_id, chunk_index);
create index if not exists idx_progress_user on public.learning_progress (user_id, course_id);
create index if not exists idx_activity_user_date on public.activity_log (user_id, occurred_on);
create index if not exists idx_books_category on public.books (category, is_published);
create index if not exists idx_book_chapters_order on public.book_chapters (book_id, position);
create index if not exists idx_book_chunks_order on public.book_chunks (book_id, position);
create index if not exists idx_bookshelf_user on public.bookshelf_items (user_id, status);
create index if not exists idx_reading_progress_user on public.reading_progress (user_id, last_read_at);

-- Reminder: RLS policies above apply to the `authenticated` and `anon` Supabase roles.
-- The backend's DATABASE_URL role (postgres / service role) bypasses RLS by design, so the
-- FastAPI ownership checks are the main protection for API traffic. Do not expose
-- SUPABASE_SERVICE_ROLE_KEY to the browser.
