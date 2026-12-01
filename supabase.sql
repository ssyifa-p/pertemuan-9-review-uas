-- ============================================================
-- Autograder Latihan Review UAS · Pemrograman Komputer 2
-- Jalankan SEKALI di Supabase: SQL Editor → New query → tempel semua → Run.
--
-- Hasilnya:
--   * praktikan (tanpa login, memakai anon key) HANYA bisa menambah baris pengumpulan;
--     tidak bisa membaca, mengubah, atau menghapus pengumpulan siapa pun.
--   * asisten (login email + password, emailnya terdaftar di tabel asisten) bisa membaca semua.
-- ============================================================

create table if not exists public.pengumpulan (
  id            bigint generated always as identity primary key,
  dibuat        timestamptz not null default now(),
  npm           text  not null check (npm ~ '^[0-9]{6,15}$'),
  nama          text  not null check (char_length(nama) between 1 and 80),
  soal          text  not null check (soal in ('s1', 's2', 's3', 's4', 's5')),
  kode          jsonb not null check (jsonb_typeof(kode) = 'object' and pg_column_size(kode) < 100000),
  nilai_klien   int   check (nilai_klien between 0 and 30),
  rincian_klien jsonb check (pg_column_size(rincian_klien) < 5000),
  versi_grader  text  check (char_length(versi_grader) <= 20)
);

create index if not exists pengumpulan_npm_soal on public.pengumpulan (npm, soal, id desc);

create table if not exists public.asisten (
  email text primary key
);

-- Row Level Security: tanpa policy, tidak ada yang boleh apa-apa.
alter table public.pengumpulan enable row level security;
alter table public.asisten     enable row level security;

drop policy if exists "praktikan boleh mengumpulkan" on public.pengumpulan;
create policy "praktikan boleh mengumpulkan"
  on public.pengumpulan for insert
  to anon, authenticated
  with check (true);

drop policy if exists "asisten boleh membaca" on public.pengumpulan;
create policy "asisten boleh membaca"
  on public.pengumpulan for select
  to authenticated
  using (exists (select 1 from public.asisten a where a.email = (auth.jwt() ->> 'email')));

drop policy if exists "asisten melihat dirinya" on public.asisten;
create policy "asisten melihat dirinya"
  on public.asisten for select
  to authenticated
  using (email = (auth.jwt() ->> 'email'));

-- Hak akses tabel (lapisan kedua di bawah RLS).
revoke all on public.pengumpulan from anon, authenticated;
revoke all on public.asisten     from anon, authenticated;
grant insert on public.pengumpulan to anon, authenticated;
grant select on public.pengumpulan to authenticated;
grant select on public.asisten     to authenticated;

-- ============================================================
-- Daftarkan email asisten. Ganti dengan email akun yang kamu buat di
-- Authentication → Users (boleh lebih dari satu baris).
-- ============================================================
insert into public.asisten (email) values
  ('GANTI_DENGAN_EMAIL_ASISTEN')
on conflict do nothing;

-- Cek cepat (opsional): harus muncul 2 tabel dengan rowsecurity = true.
-- select tablename, rowsecurity from pg_tables where schemaname = 'public';
