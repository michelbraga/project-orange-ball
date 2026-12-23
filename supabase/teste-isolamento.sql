-- Teste de privacidade: finge ser OUTRA pessoa logada e tenta ler, alterar, apagar e criar ligas de quem já tem liga.
-- Rode no SQL Editor depois de criar ao menos uma liga pelo site. O resultado aparece como uma mensagem de "erro":
-- é de propósito, porque o erro desfaz tudo e garante que nenhum dado muda, mesmo se o teste falhar.
do $$
declare
  vitima uuid; total int; visto_dono int; visto int; mudou int; apagou int; criou text; anonimo text;
begin
  select dono into vitima from public.ligas limit 1;
  if vitima is null then raise exception 'Crie uma liga pelo site antes de rodar o teste.'; end if;
  select count(*) into total from public.ligas where dono = vitima;

  execute 'set local role authenticated';
  perform set_config('request.jwt.claims', json_build_object('sub', vitima, 'role', 'authenticated')::text, true);
  select count(*) into visto_dono from public.ligas;

  perform set_config('request.jwt.claims', json_build_object('sub', gen_random_uuid(), 'role', 'authenticated')::text, true);
  select count(*) into visto from public.ligas;
  update public.ligas set nome = 'invadida' where true;
  get diagnostics mudou = row_count;
  delete from public.ligas where true;
  get diagnostics apagou = row_count;
  begin
    insert into public.ligas (dono, nome, config) values (vitima, 'invasora', '{}');
    criou := 'FALHOU';
  exception when insufficient_privilege then criou := 'bloqueado';
  end;

  execute 'set local role anon';
  begin
    perform 1 from public.ligas;
    anonimo := 'FALHOU';
  exception when insufficient_privilege then anonimo := 'bloqueado';
  end;

  raise exception E'RESULTADO: %\nDono vê as próprias ligas: % de %\nOutra pessoa vê: %\nOutra pessoa altera: %\nOutra pessoa apaga: %\nCriar liga em nome de outro: %\nSem login: %\n(nada foi alterado)',
    case when visto_dono = total and visto = 0 and mudou = 0 and apagou = 0 and criou = 'bloqueado' and anonimo = 'bloqueado'
      then 'PASSOU' else 'FALHOU' end, visto_dono, total, visto, mudou, apagou, criou, anonimo;
end $$;
