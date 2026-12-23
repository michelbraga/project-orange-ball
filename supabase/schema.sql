-- Banco do Orange Ball (Supabase). Cole tudo no SQL Editor do projeto e clique em Run. Pode rodar de novo sem perder dados.
-- Regra única: cada pessoa logada só lê e altera as PRÓPRIAS ligas. Quem não está logado não acessa nada.
-- O e-mail fica só na área de login do Supabase (auth.users), que o site não consegue consultar.

create table if not exists public.ligas (
  id            uuid primary key default gen_random_uuid(),
  dono          uuid not null default auth.uid() references auth.users (id) on delete cascade,
  nome          text not null check (char_length(btrim(nome)) between 1 and 60),
  config        jsonb not null check (jsonb_typeof(config) = 'object' and pg_column_size(config) < 2000),
  elenco        text[] not null default '{}' check (cardinality(elenco) <= 30 and pg_column_size(elenco) < 2000),
  titulares     text[] not null default '{}' check (cardinality(titulares) <= 20 and pg_column_size(titulares) < 2000),
  adversario    text[] not null default '{}' check (cardinality(adversario) <= 20 and pg_column_size(adversario) < 2000),
  criada_em     timestamptz not null default now(),
  atualizada_em timestamptz not null default now()
);
-- jogadores monitorados (possíveis alvos de troca); separado para também atualizar bancos criados antes desta coluna
alter table public.ligas add column if not exists monitorados text[] not null default '{}'
  check (cardinality(monitorados) <= 30 and pg_column_size(monitorados) < 2000);
-- liga padrão dos rankings: a escolhida por último (uma data, para trocar com uma única gravação)
alter table public.ligas add column if not exists padrao_em timestamptz;
-- times adversários salvos, sempre dentro da liga: lista de {id, nome, jogadores}
alter table public.ligas add column if not exists adversarios jsonb not null default '[]'
  check (jsonb_typeof(adversarios) = 'array' and pg_column_size(adversarios) < 20000);
create index if not exists ligas_dono on public.ligas (dono);

alter table public.ligas enable row level security;

-- permissões: ninguém sem login; com login, só as colunas que o site usa ("dono" nunca é escrito pelo site)
revoke all on public.ligas from anon, authenticated;
grant select, delete on public.ligas to authenticated;
grant insert (nome, config, elenco, titulares, adversario, monitorados, padrao_em, adversarios) on public.ligas to authenticated;
grant update (nome, config, elenco, titulares, adversario, monitorados, padrao_em, adversarios) on public.ligas to authenticated;

drop policy if exists "ver as proprias ligas" on public.ligas;
drop policy if exists "criar as proprias ligas" on public.ligas;
drop policy if exists "alterar as proprias ligas" on public.ligas;
drop policy if exists "apagar as proprias ligas" on public.ligas;
create policy "ver as proprias ligas"     on public.ligas for select to authenticated using (dono = (select auth.uid()));
create policy "criar as proprias ligas"   on public.ligas for insert to authenticated with check (dono = (select auth.uid()));
create policy "alterar as proprias ligas" on public.ligas for update to authenticated using (dono = (select auth.uid())) with check (dono = (select auth.uid()));
create policy "apagar as proprias ligas"  on public.ligas for delete to authenticated using (dono = (select auth.uid()));

-- no máximo 20 ligas por pessoa (evita abuso do plano grátis) e data da última alteração
create or replace function public.ligas_antes() returns trigger language plpgsql set search_path = '' as $$
begin
  if tg_op = 'INSERT' and (select count(*) from public.ligas where dono = new.dono) >= 20 then
    raise exception 'limite de 20 ligas por conta';
  end if;
  new.atualizada_em := now();
  return new;
end $$;
drop trigger if exists ligas_antes on public.ligas;
create trigger ligas_antes before insert or update on public.ligas for each row execute function public.ligas_antes();

-- "Apagar minha conta": só apaga a conta de quem chamou; as ligas somem junto (on delete cascade)
create or replace function public.apagar_minha_conta() returns void language sql security definer set search_path = '' as $$
  delete from auth.users where id = (select auth.uid());
$$;
revoke all on function public.apagar_minha_conta() from public, anon;
grant execute on function public.apagar_minha_conta() to authenticated;
