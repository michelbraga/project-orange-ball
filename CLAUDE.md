# Projeto: Ranking Dynasty de Fantasy NBA (v0)

> Codinome: **Project Orange Ball** (nome do produto a definir). Este arquivo é a especificação do v0 e o contexto permanente para o Claude Code neste repositório.

## 1. Objetivo do produto

Um ranking de valor de jogadores da NBA para ligas de fantasy **dynasty de categorias**, que o usuário customiza para o formato da própria liga e para a estratégia do próprio time. Público inicial: jogadores brasileiros (site em português), começando por um painel de ~40 jogadores conhecidos do autor e pela comunidade do fantasygm.com.br.

Diferenciais que o v0 precisa entregar:

1. **Customização pelo formato da liga**: categorias usadas, número de times e tamanho de elenco.
2. **Customização pela estratégia do time**: brigando pelo título, equilibrado ou reconstruindo. Isso muda o peso de cada temporada futura no valor.
3. **Valor em % do teto salarial**: quanto do teto faz sentido gastar num jogador hoje, comparável entre ligas.
4. **Camada de análise humana**: ajustes qualitativos do autor (troca de time, mudança de papel, lesão etc.) aplicados sobre o modelo, visíveis e explicados no site.

O ranking é a **base de todo o conteúdo futuro** (sinais de buy low/sell high, análises, tags filtráveis). O v0 entrega só o ranking, mas os dados e o JSON já devem nascer preparados para isso (ver seção 12).

Fora do escopo do v0: ligas de pontos, ligas não dynasty (redraft), newsletter, contas de usuário, monetização, integração automática com plataformas de fantasy.

## 2. Princípios de trabalho

- O autor é analista de dados sênior, mas não programa todos os dias. Explique decisões técnicas em linguagem clara, sem simplificar demais.
- **Simplicidade antes de sofisticação.** Cada componente do modelo só entra se o backtest mostrar que ele melhora a previsão em relação a um baseline mais simples.
- **Nada atualiza sozinho.** O modelo roda **uma vez por mês, manualmente**, com revisão humana antes de publicar.
- Custo de infraestrutura: zero.
- Tudo reprodutível: `make update` (ou equivalente) refaz o mês inteiro a partir dos dados.

## 3. Arquitetura

```
repo/
  CLAUDE.md
  Makefile                  # atalhos: ingest, model, report, build, publish
  pipeline/                 # Python
    ingest.py               # baixa e guarda estatísticas
    features.py             # monta a base jogador-temporada
    aging.py                # curvas de idade aprendidas do histórico
    project.py              # projeções 1 a 3 temporadas à frente
    overlay.py              # aplica ajustes do analista
    value.py                # z-scores, replacement level, % do teto (usado também no site)
    report.py               # relatório mensal de mudanças
    backtest.py             # validação do modelo contra temporadas passadas
  data/
    raw/                    # dados brutos por temporada (parquet), fora do git
    processed/
  overlays/
    ajustes.yaml            # camada de análise do autor
  snapshots/
    AAAA-MM/
      projections.json      # projeções publicadas naquele mês (nunca sobrescrever)
      report.md             # relatório de mudanças daquele mês
  site/                     # site estático (HTML + JS puro ou framework leve)
    index.html
    app.js
    data/current.json       # cópia do snapshot publicado mais recente
```

- **Linguagem do pipeline:** Python 3.11+, pandas, `nba_api`, pyyaml.
- **Execução:** local, no Mac do autor. Não usar GitHub Actions para baixar dados (o stats.nba.com costuma bloquear IPs de nuvem).
- **Publicação:** GitHub Pages (ou Vercel), com deploy acionado por push na branch `main`. O único agendamento é o diário, de estatísticas e lesões (seção 33).
- **O site recalcula o ranking no navegador** a partir das projeções por categoria. O JSON publicado contém projeções, não valores finais, para a customização funcionar sem servidor.

## 4. Dados

### 4.1 Fonte

`nba_api` (dados do stats.nba.com). Não usar scraping de Basketball-Reference nem de outros sites cujos termos proíbem isso.

### 4.2 Escopo histórico

Baixar **todo o histórico disponível**, guardar tudo e escolher no modelo qual período usar para treinar.

- Endpoints por temporada (ex.: `LeagueDashPlayerStats`), começando em 1996-97. **Verificar** a disponibilidade real antes de assumir.
- Temporadas anteriores, se necessário, via `PlayerCareerStats` por jogador. É lento: usar cache, intervalo entre requisições e retomada em caso de falha.
- Atenção à disponibilidade por categoria: roubos e tocos só existem a partir de 1973-74, turnovers a partir de 1977-78 e bola de 3 a partir de 1979-80.
- **Para treinar as curvas de idade, usar por padrão as temporadas a partir de 1996-97**, com peso maior nas mais recentes. O jogo mudou muito (volume de bolas de 3, ritmo), e eras antigas podem distorcer a projeção. Testar no backtest se incluir mais anos ajuda.

### 4.3 Campos mínimos por jogador-temporada

`player_id`, nome, temporada, idade, time(s), jogos (GP), jogos como titular (GS), minutos, PTS, REB, AST, STL, BLK, 3PM, TOV, FGM, FGA, FTM, FTA. Os arremessos e lances livres ficam guardados para ligas que usam percentuais, mesmo que a liga do autor não use.

Dentro da temporada corrente, guardar também um recorte mensal (estatísticas acumuladas até a data do snapshot), para comparar projetado com realizado mais tarde.

## 5. Modelo de projeção (v0)

### 5.1 Unidade de projeção

Projetar separadamente **taxa por 36 minutos** de cada categoria, **minutos por jogo** e **jogos na temporada**. O total projetado por jogo é a taxa vezes minutos dividido por 36. Separar taxa de volume é o que permite à camada de análise mexer só nos minutos quando um jogador vira titular ou reserva.

### 5.2 Ponto de partida

Média ponderada das últimas 3 temporadas (pesos sugeridos 5/3/2, ajustáveis), com regressão à média proporcional ao tamanho da amostra em minutos.

### 5.3 Curvas de idade

Método delta: para cada categoria, a variação média da taxa por 36 entre a temporada t e t+1, por idade, ponderada por minutos e calculada com o histórico. Fazer o mesmo para minutos e jogos. Suavizar as curvas (média móvel ou spline). Aplicar a curva para projetar t+1, t+2 e t+3.

Melhoria candidata para depois do v0, só se o backtest justificar: projeção por jogadores comparáveis (k-vizinhos mais próximos por perfil estatístico e idade).

### 5.4 Novatos e prospectos

Sem histórico NBA, não entram no modelo automático. No v0 entram **apenas pela camada de análise**, com projeção informada pelo autor (ver seção 7).

### 5.5 Backtest (obrigatório antes de publicar)

- Simular projeções para temporadas passadas usando só dados disponíveis até então. Usar pelo menos as últimas 5 temporadas como teste.
- Comparar o erro por categoria (MAE ponderado por minutos) com dois baselines: "próxima temporada = última temporada" e "média das 3 últimas sem curva de idade".
- O modelo só vai para o site se vencer os baselines em t+1 e t+2 no **erro agregado**, podendo perder em no máximo 1 ou 2 categorias.
- Corrigir o viés de sobrevivência do método delta (quem sai da liga some da curva) e medir o efeito no backtest. Registrar os resultados em `backtest/RESULTS.md`.

## 6. Valoração (calculada no site, com a mesma lógica em `value.py`)

### 6.1 Parâmetros do usuário

| Parâmetro | Padrão | Observação |
|---|---|---|
| Categorias | PTS, REB, AST, STL, BLK, 3PM, TO, FG%, FT% | Qualquer subconjunto das 9, escolhido pelo usuário (padrão: as 9, decisão de 2026-11-28) |
| Peso por categoria | 1,0 cada | Permite estratégias de punt (peso 0) |
| Número de times | 24 | Padrão = liga do autor |
| Jogadores por elenco | 15 | Define a qualidade do reserva (disponibilidade) |
| Titulares por rodada | 6 | Define a linha de reposição |
| Estratégia | Equilibrado | Ver 6.3 |
| Teto salarial | opcional | Ativa a coluna de % do teto |

### 6.2 Valor por temporada

1. Pool de jogadores relevantes = times × elenco (estatísticas de referência dos z-scores). O pool depende do ranking, então calcular de forma iterativa até estabilizar.
2. Para cada categoria, z-score do total projetado por jogo em relação ao pool. TO entra com sinal invertido. Percentuais, se usados, entram pelo método de impacto (volume × diferença em relação à média do pool).
3. Valor bruto = soma ponderada dos z-scores.
4. **Disponibilidade:** valor efetivo = fração de jogos esperados × valor do jogador + fração de jogos perdidos × valor do reserva (nível de elenco, posição times × elenco + 1; a calibrar na Etapa 3).
5. **Valor acima da reposição (VAR)** = valor efetivo menos o valor do jogador na posição **times × titulares + 1** (titulares são o que gera valor; o banco cobre ausências). Em ligas profundas, a reposição é baixa e jogadores marginais ganham valor. O modelo precisa refletir isso.

### 6.3 Valor dynasty (horizonte)

Valor dynasty = soma ponderada do VAR em t+1, t+2 e t+3, mais um termo pequeno de valor residual para jogadores jovens.

| Estratégia | t+1 | t+2 | t+3 |
|---|---|---|---|
| Brigando pelo título | 0,70 | 0,20 | 0,10 |
| Equilibrado | 0,45 | 0,30 | 0,25 |
| Reconstruindo | 0,20 | 0,35 | 0,45 |

Os pesos são editáveis num modo avançado. Um horizonte só com t+1 equivale, mais tarde, à versão redraft.

### 6.4 % do teto salarial

% do teto justo: o teto da liga (número de times × 100%) é repartido entre os **jogadores de elenco**, na proporção do valor dynasty acima do melhor jogador fora dos elencos (posição times × elenco + 1). Expressar como % do teto de um time, com **limite de 50%** e o excedente redistribuído. Quem fica abaixo dessa linha vale o salário mínimo. (Revisado em 2026-11-23: repartir só entre os titulares punha estrelas acima de 100% do teto.) Se o usuário informar o salário atual do jogador, mostrar a diferença (barato ou caro em relação ao valor).

## 7. Camada de análise do autor (`overlays/ajustes.yaml`)

Ajustes qualitativos aplicados **depois** da projeção estatística e **antes** da valoração. Cada ajuste é explícito, datado, com prazo de validade e explicado publicamente.

```yaml
- player_id: 1641705
  nome: "Exemplo Jogador"
  data: 2026-12-01
  tipo: papel            # troca | papel | lesao | uso | prospecto | outro
  efeito:
    minutos_delta: +6    # minutos por jogo
    jogos: null          # jogos esperados na temporada, se mudar
    multiplicadores:     # opcional, por categoria (taxa por 36)
      AST: 1.10
  temporadas: [t1]       # quais temporadas futuras o ajuste afeta
  expira_em: 2027-03-01  # depois disso, o ajuste é ignorado e aparece no relatório
  confianca: media       # baixa | media | alta
  nota_publica: "Virou titular após a troca do armador; deve ganhar volume de criação."
```

Para novatos e prospectos (`tipo: prospecto`), o ajuste informa diretamente a projeção por jogo de t+1 a t+3.

Regras:
- O site mostra, ao lado do jogador, que há um ajuste do analista, com a `nota_publica` e o valor antes e depois do ajuste.
- O pipeline valida o arquivo (ids existentes, campos obrigatórios, ajustes vencidos) e falha com mensagem clara se algo estiver errado.
- Os ajustes podem ser editados e publicados entre as atualizações mensais sem rodar o modelo inteiro (`make overlay publish`).

## 8. Rotina mensal

1. `make ingest`: baixa os dados até a data e atualiza o histórico.
2. `make model`: recalcula as projeções. Ajustes ainda não aplicados.
3. `make report`: gera `snapshots/AAAA-MM/report.md` para orientar a análise do autor, contendo:
   - maiores altas e quedas de valor em relação ao mês anterior;
   - jogadores que trocaram de time;
   - mudanças de papel: variação de minutos acima de um limiar e mudança na proporção de jogos como titular;
   - ajustes vencidos ou prestes a vencer;
   - na fase 2, desvios entre projetado e realizado (seção 9).
4. O autor revisa o relatório e edita `overlays/ajustes.yaml`.
5. `make build`: aplica os ajustes, gera `projections.json` do snapshot e copia para `site/data/current.json`.
6. Revisão local do site (`make preview`).
7. Commit e push: o deploy publica.

Snapshots publicados **nunca são sobrescritos**. Eles são a base para medir a qualidade do modelo e para a fase 2.

## 9. Fase 2 (não implementar no v0, mas preparar os dados)

**Sinais de buy low e sell high** a partir da diferença entre o projetado no snapshot e o realizado desde então:

- comparar a taxa por 36 e os minutos realizados com os projetados, por categoria;
- exigir amostra mínima (ex.: 300 minutos) e testar estatisticamente o desvio contra a variância esperada, para não confundir ruído com sinal;
- separar desvio de **volume** (minutos, papel: tende a persistir) de desvio de **eficiência** (taxas como roubos e bola de 3: tende a regredir);
- classificação sugerida: realizado bem acima do projetado com causa de eficiência = candidato a sell high; bem abaixo por eficiência com volume estável = candidato a buy low.

O v0 só precisa guardar os snapshots mensais e o recorte mensal da temporada corrente (seção 4.3) para isso ser possível.

## 10. Site (v0)

- Português, responsivo, carregamento rápido, sem login.
- Tela principal: tabela do ranking com nome, time, idade, valor dynasty, **médias projetadas do restante da temporada (t1)**, contribuição por categoria e % do teto (se ativado). Ordenável e com busca.
- **As estatísticas projetadas de t2 e t3 não aparecem no site**: são as mais incertas e só entram no cálculo do valor dynasty. A página "Como funciona" explica que o valor considera as próximas temporadas. (Decisão do autor em 2026-11-22.)
- Painel de configuração da liga (seção 6.1), salvo no navegador com `localStorage` e tolerante a falhas.
- Página do jogador: média da temporada até aqui, depois a projeção do restante da temporada (nesta ordem), histórico e ajuste do analista, se houver.
- Página "Como funciona": metodologia em linguagem simples e data do último snapshot.
- Rodapé: fonte dos dados e aviso de que o site não é afiliado à NBA.

## 11. Ordem de construção

1. **Ingestão e histórico**, com verificação de cobertura por temporada e categoria.
2. **Projeção e backtest.** Parar aqui e revisar os resultados com o autor antes de seguir.
3. **Valoração** em Python, com testes unitários (z-scores, reposição, horizonte, % do teto).
4. **Camada de análise e relatório mensal.**
5. **Site** consumindo o JSON, com a mesma lógica de valoração em JS e testes que confirmem que o JS e o Python dão os mesmos resultados.
6. **Publicação** no GitHub Pages.

Ao fim de cada etapa: resumir o que foi feito, o que foi decidido e o que ficou em aberto.

## 12. Decisões registradas (2026-11-22)

**Horizonte.** Com a temporada em andamento, **t+1 = restante da temporada 2026-27**, t+2 = 2027-28, t+3 = 2028-29. As estatísticas de 2026-27 até a data entram no ponto de partida da projeção, com peso proporcional à amostra.

**Formato da liga do autor.** 24 times, até 15 jogadores, 6 titulares. As rodadas acompanham a NBA: a rodada N usa o N-ésimo jogo de cada time, e só um jogo conta. É um confronto de categorias rodada a rodada, por isso o ranking usa **médias por jogo**. Volume semanal e streaming não entram no ranking. Times, elenco e titulares são parâmetros configuráveis.

**Disponibilidade.** Projetar os jogos esperados de cada jogador a partir do histórico e descontar no valor (seção 6.2, passo 4).

**Pool e análise.** O modelo projeta todos os jogadores. A análise do autor foca nas maiores variações: trocas de time, mudanças de papel e desvios fortes em relação à projeção e ao histórico.

**Preparação para conteúdo futuro (não implementar no v0).** Cada jogador terá `tags` filtráveis, como `buy_low`, `sell_high`, `trocado`, `novo_titular` e `lesao`. Já no v0, o esquema de `projections.json` e de `ajustes.yaml` inclui um campo `tags: []`, e o site deve ignorar tags desconhecidas sem quebrar. Titularidade temporária por lesão é informação útil de conteúdo, mas não muda o ranking.

**Ordem.** Seguir a seção 11 à risca, com o histórico completo.

**Infraestrutura.** Repositório **privado** no GitHub; decidir na Etapa 6 entre Pages (exige repo público) e Vercel. Ambiente Python isolado com **uv** (Python 3.11+, versões travadas em `uv.lock`). `data/raw/` fica fora do git, porque pode ser recriado com `make ingest`; `data/processed/` e `snapshots/` são versionados.

## 13. Resultado da Etapa 1 (2026-11-22)

**Fontes usadas (todas via `nba_api`):**
- `LeagueGameLog`: todos os jogos de todos os jogadores, **desde 1946-47**. É a base de tudo.
- `LeagueDashPlayerStats`: idade, e jogos como titular pelo filtro `Starters`. **Só desde 1996-97.**
- `PlayerIndex`: posição, altura e draft, numa chamada só.
- `CommonPlayerInfo`: data de nascimento, uma chamada por jogador.

**Cobertura real** (detalhes em `data/processed/coverage.md`):
- Antes de 1951-52 não há minutos, então esses anos não servem para taxas por 36.
- Entre 1973-74 e 1982-83, roubos, tocos e turnovers só existem numa parte dos box scores (de 28% a 83% dos jogos). A taxa por 36 usa só os minutos dos jogos com a categoria registrada (colunas `{CAT}_min`).
- **Dados completos em todas as categorias desde 1983-84.**
- Jogos como titular (GS) existem só desde 1996-97.
- Os totais da temporada 2025-26 batem 100% com os oficiais (GP, PTS, STL).

**Decisões:**
- A idade é a idade completa em 1º de fevereiro da temporada, calculada pela data de nascimento. Sem data de nascimento, usa a idade do `LeagueDashPlayerStats`. A data de nascimento foi obtida para 5.156 de 5.158 jogadores; ficaram sem idade só 3 jogador-temporadas antigas (ids 79635 e 200603, sem dados no endpoint). Comparada com a idade do `LeagueDashPlayerStats`, a nossa costuma ser igual ou 1 ano menor, porque a data de referência é outra; o importante é usar uma definição só em todas as eras.
- Como os logs são jogo a jogo, `features.build(asof=data)` reconstrói qualquer recorte mensal de qualquer temporada. Isso cobre a seção 4.3 e permite fazer o backtest no meio da temporada, coerente com t+1 = restante da temporada.

**Em aberto:**
- Se o backtest indicar que 1973-83 ajudam, testar os totais de temporada via `PlayerCareerStats`, que podem ser mais completos que os box scores.

## 14. Resultado da Etapa 2 (2026-11-22), aguardando revisão do autor

**Modelo** (`aging.py`, `project.py`):
- Taxa por 36 de cada categoria: as 3 temporadas completas anteriores mais a corrente até a data, cada uma levada para a idade atual pela curva de idade, com média ponderada pelos minutos e regressão à média da liga.
- Minutos por jogo: mesma lógica, com mais peso para a temporada corrente (o papel atual importa mais).
- Fração de jogos: t2 e t3 avançam com uma transição que usa a idade, os jogos do ano e os **minutos por jogo**. Quem sai da liga conta como 0 jogos, que é a correção de sobrevivência.

**Backtest** (`backtest.py`, resultados em `backtest/RESULTS.md`):
- Projeções simuladas em 4 datas por temporada: pré-temporada, 22/nov, 15/jan e 1/mar.
- Parâmetros ajustados nos alvos 2014-15 a 2018-19; resultado oficial medido nos alvos 2021-22 a 2025-26.
- **O modelo vence o melhor baseline em todas as 7 categorias nos 3 horizontes.** O erro médio é 11,5% menor em t1, 16,7% em t2 e 14,1% em t3. Os baselines são última temporada, média de 3 temporadas e ritmo atual.

**Decisões tomadas pelos dados:**
- Treinar as curvas desde **1983-84**, porque foi melhor que 1996-97.
- Sem dar peso maior às temporadas recentes no treino das curvas.
- Pesos das temporadas passadas **1 / 0,4 / 0,2**: mais concentrados no ano mais recente que os 5/3/2 sugeridos.
- Temporada corrente com peso alto: 4× nas taxas e 10× nos minutos, relativo à última temporada completa e já ponderado pelos minutos jogados.
- Curva de minutos pelo delta puro. A transição linear foi testada e ficou pior.
- Correção de sobrevivência mantida.

**Viés encontrado e corrigido:** sem os minutos por jogo, o modelo previa 56% dos jogos em t3 para titulares com 34 minutos ou mais, que na realidade jogaram 72%. Com o termo de papel, a previsão ficou em 72,5%.

**Em aberto:**
- Reservas com menos de 20 minutos ainda têm os jogos superestimados em t2 e t3 (53% previsto contra 32% real em t3). O efeito no ranking é pequeno, porque ficam abaixo da reposição.
- Os novatos sem temporada completa entram com os dados da temporada corrente e regressão forte, mas não foram avaliados no backtest, que cobre só veteranos.
- FG% e FT% ainda não foram avaliados no backtest (ficam para a valoração, pelo método de impacto).

### 14.1 Revisão após o feedback do autor (2026-11-22)

**O que o autor notou:** as estatísticas de t2 e t3 estavam infladas no topo. Os exemplos foram Acuff no nível de Wembanyama e Flagg, e Acuff e Luka com mais de 3 bolas de 3 por jogo. O erro com sinal confirmou: nos jogadores com 32 minutos ou mais projetados, o modelo inflava t3 em +1,2 pontos, +0,55 bola de 3 e +2,6 minutos. Em t1 não havia viés, então a causa não era o peso da temporada atual.

**Causas e correções:**
1. **Curva de bolas de 3 com a tendência da liga.** As bolas de 3 por 36 minutos quase triplicaram desde 2000, e a curva confundia isso com efeito da idade. Agora cada taxa é dividida pela média da liga na temporada antes de formar a curva (`detrend`).
   - A validação (2014-19, auge da explosão das bolas de 3) preferia manter a tendência. O teste (2021-26, liga já estável) mostra o contrário: o viés de bolas de 3 em t3 vai de +0,29 para +0,01.
   - **Decisão por julgamento, não pelo ajuste automático:** assumir o ambiente de liga atual como estável é a hipótese neutra para o futuro.
2. **Minutos sem teto.** A curva somava cerca de 2 minutos por ano aos jovens, independente do nível. Agora o delta de minutos é calculado por faixa de minutos por jogo (`mpg_model="banded"`). O viés de minutos do topo em t3 foi de +1,5 para −0,1.
3. **Novatos com pouca regressão.** A regressão passou a ser 2× mais forte para quem não tem temporada completa, e os novatos entraram no backtest: o modelo erra menos que o ritmo atual deles.
4. **Peso separado para t2 e t3:** a temporada corrente pesa 2× nas taxas e 4× nos minutos, contra 4× e 10× em t1.

**Também testado e descartado:** regredir as taxas à média dos jogadores com papel parecido em vez da média da liga. Piorou um pouco.

**Resultado no teste:** erro 11,5% menor que o melhor baseline em t1, 18,4% em t2 e 16,6% em t3. O modelo vence em todas as categorias.

**Em aberto:**
- Os pontos do topo ficam subestimados em cerca de 1 por jogo em t3 entre os que seguem jogando. Boa parte deve ser seleção, porque só dá para medir quem continuou na liga e esses tendem a ser os que envelheceram bem.
- Novatos em contexto de muita liberdade (como Acuff no Sacramento) continuam altos: o modelo não vê contexto de time. **É o caso de uso do ajuste do analista** (seção 7).
- **O site mostra só as projeções de t1.** As de t2 e t3 entram apenas no valor dynasty (seção 10).

### 14.2 FG%, FT%, era dos minutos e blowouts (2026-11-22)

**FG% e FT%:** os percentuais saem das projeções de convertidos e tentados. No backtest, o erro (em pontos percentuais, ponderado pelas tentativas) é menor que o do melhor baseline nos três horizontes: FG% de 8% a 11% menor, FT% de 6% a 12%. Ficam fora do critério de aprovação, que continua sendo as 7 categorias padrão.

**Era dos minutos (`mpg_first_season=2014`):**
- Os 60 jogadores com mais minutos por jogo caíram de ~38 (2000) para ~34 (2015) e estão estáveis desde então. Treinada desde 1983, a curva de minutos herdava essa queda.
- Agora usa só pares desde 2014-15, com no mínimo 5 temporadas. No backtest, isso significa as 5 temporadas mais recentes disponíveis.
- Referência: estrelas estáveis (3 temporadas com 33+ min, de 25 a 30 anos) perdem em média 1,2 minuto no ano seguinte desde 2014 (mediana de 0,6).

**Minutos neutros de blowout (`blowout_adj`), ideia do autor:**
- Titulares jogam ~34 minutos em jogos normais e ~29 nos decididos por 20 pontos ou mais. O OKC teve 35% de blowouts em 2025-26, contra 23% da liga.
- Cada temporada passada é recalculada como se o time tivesse a taxa de blowouts da liga. Em t1 fica um meio-termo com a taxa do próprio time (`blow_keep_t1=0.5`), porque o domínio dentro da mesma temporada tende a continuar.
- No agregado o efeito é nulo, porque só afeta poucos times. Nos titulares de times com muitos blowouts, o erro de minutos cai de 3,68 para 3,54 em t2 e de 4,39 para 4,26 em t3, sem piorar nos demais.

**Resultado no teste:** erro 11,6% menor que o melhor baseline em t1, 18,7% em t2 e 16,8% em t3, o melhor até aqui.

## 15. Resultado da Etapa 3 (2026-11-23), aguardando revisão do autor

**`pipeline/value.py`**, a valoração da seção 6. Testes em `tests/test_value.py`: z-scores, TOV invertido, impacto dos percentuais, punt, reposição, disponibilidade, pesos da estratégia, valor residual e % do teto.

**Decisões de implementação:**
- **Universo valorado:** quem está num elenco da NBA hoje (`PlayerIndex`, `ROSTER_STATUS`) ou já jogou na temporada, cerca de 510 jogadores. Isso exclui aposentados e quem está sem time.
- **Pool** de times × elenco (360 na liga do autor), escolhido de forma iterativa até estabilizar.
- **Disponibilidade:** o reserva é o jogador na posição times × elenco + 1, e o valor efetivo nunca fica abaixo dele, porque um jogador pior seria trocado por ele.
- **Reposição** na posição times × titulares + 1 (o 145º). 147 jogadores ficam com VAR dynasty positivo.
- **Valor residual** dos jovens: 0,15 × VAR de t3 (se positivo), com peso integral até 22 anos em t3, caindo até zero aos 26. **Parâmetro provisório.**
- **Percentuais** (FG%, FT%) pelo método de impacto, só quando a liga usa (`--percentuais`).

**Pontos para o autor decidir:**
- **% do teto acima de 100%:** pela fórmula, Wembanyama vale 102% do teto de um time. Ligas com contrato máximo precisam de um limite e de uma redistribuição do excedente.
- **Disponibilidade em t1 de quem perdeu o começo da temporada:** Edwards, com só 135 minutos, aparece com 49% dos jogos restantes. Lesões passadas não deveriam reduzir t1 se o jogador já voltou.
- **Especialistas em categoria** (Dyson Daniels em roubos, Clingan em tocos e rebotes) ficam no top 10. É o comportamento esperado dos z-scores em ligas de categorias, mas vale a checagem do autor.

### 15.1 Revisão após o feedback do autor (2026-11-23)

1. **% do teto:** nenhum jogador pode valer mais de 50% do teto de um time, porque isso inviabiliza montar um time em volta dele.
   - Só limitar e redistribuir punha os 5 primeiros em 50%, apagando as diferenças entre eles.
   - **Solução:** repartir o teto entre os 360 jogadores de elenco, pelo valor acima do 361º, já que o teto paga o elenco inteiro e não só os titulares. A ordem é a mesma do ranking.
   - Resultado: Wembanyama 30%, top 10 entre 20% e 30%, 144º com 6,8%. O limite de 50% fica só como segurança.
2. **Especialistas pesavam demais:** tocos e roubos têm distribuição com cauda longa (z de até 7,7 em tocos, contra ~3,9 nas outras categorias). Agora os z-scores além de ±2,5 valem a metade (`z_knee`, `z_slope`). Dyson Daniels caiu de 7º para 13º e Clingan de 8º para 14º.
3. **Jovens beneficiados demais:** o valor residual caiu de 15% para 8% do VAR de t3. Boozer caiu de 10º para 16º e Acuff de 11º para 15º.
4. **Disponibilidade no dynasty:** o valor usa uma **disponibilidade de vários anos** (`gfrac_dyn`), não a da temporada em andamento.
   - A temporada atual pesa 0,5, as três anteriores pesam 1 / 0,8 / 0,6, e há regressão à média equivalente a 60 jogos.
   - Uma lesão atual ou uma temporada de exceção mexe pouco no valor: Edwards subiu de 22º para 6º, Haliburton de 31º para 8º e Holmgren de 65º para 25º.
   - A previsão de jogos do restante da temporada (`gfrac`) continua existindo e é a que o backtest avalia.

### 15.2 Segundo ajuste (2026-11-23)

O autor achou que especialistas e jovens ainda eram favorecidos.
- **Amortecimento:** z-scores além de **±2,0** passam a valer **40%** (antes: além de ±2,5, valiam 50%).
- **Valor residual:** caiu para **4%** do VAR de t3 (antes 8%).

Efeito no ranking:
- Daniels foi de 13º para 16º, Clingan de 14º para 20º, Acuff de 15º para 19º, Sarr de 23º para 27º, Kessler de 76º para 87º.
- Boozer subiu de 16º para 13º: o perfil dele é equilibrado, e o amortecimento tirou valor de quem estava à frente.
- **O que ainda favorece os jovens é o crescimento projetado em t2 e t3** (curvas de idade), não o residual. O backtest não indica que esse crescimento esteja exagerado: os novatos foram até subestimados.
- **As alavancas que sobram:** os pesos da estratégia (equilibrado = 0,45 / 0,30 / 0,25) ou um desconto de incerteza nas projeções de longo prazo de quem tem pouco histórico.

### 15.3 Nove categorias, incerteza e prêmio de estrela (2026-11-28)

- **As 9 categorias passam a ser o padrão**, com FG% e FT% pelo método de impacto. O usuário escolhe qualquer subconjunto (`League.categories`; na linha de comando, `--categorias PTS,REB,...`). Há testes com 9, 7, 3 e 1 categoria.
- **Fator de incerteza:** o VAR positivo de t2 e t3 é descontado em até 8% e 15% para quem tem pouca experiência na NBA. O desconto cai linearmente e some aos 5.000 minutos de carreira, então quem já tem algumas temporadas, como Wembanyama, não é afetado.
  - Efeito: os novatos caem de 2 a 5 posições. Acuff tem desconto de 13% em t3 e Flagg de 6%.
- **Prêmio de estrela no % do teto:** a divisão é proporcional a valor^1,2 (`star_power`), porque uma estrela concentra num só lugar do elenco o que exigiria vários jogadores medianos. A ordem do ranking não muda.
  - Wembanyama vale 39% do teto, Shai e Jokić 35%, e o 144º 6,7%.
  - Com 1,35, Wembanyama iria a 46% e Shai a 41%, concentrado demais.
- **Efeito de FG% e FT% no ranking:** novatos que arremessam muito e mal caem bastante. Acuff vai de 21º para 53º (40% em 22 arremessos por jogo), Caleb Wilson de 23º para 75º e Peterson de 33º para 62º. Bons arremessadores sobem: Knueppel vai de 44º para 19º. Giannis (64% nos lances livres) e Gobert também caem.

## 16. Resultado da Etapa 4 (2026-11-28)

**`pipeline/overlay.py`**, a camada de análise da seção 7:
- Valida `overlays/ajustes.yaml` e **falha com uma mensagem por problema**: campos obrigatórios, tipos, ids, datas, multiplicadores e temporadas.
- Ignora ajustes vencidos e avisa os que vencem em até 30 dias.
- Aplica os ajustes válidos, na ordem do arquivo, antes da valoração:
  - `minutos_delta` soma aos minutos por jogo;
  - `jogos` (de 82) substitui a disponibilidade;
  - `multiplicadores` multiplicam a taxa por 36 de cada categoria (ou o percentual, em `FG_PCT`/`FT_PCT`);
  - `tipo: prospecto` cria a projeção de quem não tem jogos na NBA.
- Cada ajuste pode trazer `tags`, que chegam ao JSON do site.
- Exemplos em `overlays/ajustes.exemplo.yaml`, que não é aplicado.

**`pipeline/build.py`** (`make build`, ou `make overlay` sem rodar o modelo de novo):
- Gera `snapshots/AAAA-MM/projections.json` e copia para `site/data/current.json`, cerca de 370 KB com ~510 jogadores.
- O JSON traz projeções por jogo (minutos, jogos do restante da temporada, jogos dynasty, as 7 categorias de contagem e os arremessos convertidos e tentados), não valores.
- Para quem tem ajuste, traz também `proj_modelo`, a projeção antes do ajuste, para o site mostrar o valor antes e depois.
- **Um snapshot já commitado no git é considerado publicado e não é sobrescrito.**
- A data de corte é o dia do último jogo baixado, não o dia da execução.

**`pipeline/report.py`** (`make report`) gera `snapshots/AAAA-MM/report.md` com:
- maiores altas e quedas contra o último snapshot publicado;
- jogadores que trocaram de time;
- mudanças de papel: ±5 minutos por jogo ou ±40 p.p. de jogos como titular;
- desempenho muito diferente da temporada passada, por categoria;
- ajustes vencidos ou perto de vencer;
- espaço para a fase 2.

**Rotina mensal:** `make ingest` → `make model` → `make report` → editar `overlays/ajustes.yaml` → `make build` → `make preview` → `make publish` (testes e o que commitar) → commit e push.

O primeiro snapshot (2026-11) foi gerado mas **não foi commitado**, à espera da revisão do autor.

## 17. Resultado da Etapa 5 (2026-11-28)

**Site estático em `site/`**, em HTML e JS puros, sem dependências nem build:
- `value.js` é a valoração, uma tradução linha a linha de `pipeline/value.py`.
- `app.js` é a interface: ranking, configuração da liga, página do jogador e "Como funciona", com navegação por `#/`.
- `style.css` tem o visual, com tema escuro automático e layout responsivo.

**Paridade JS × Python:** `tests/test_parity.py` roda `value.js` no V8 (pelo pacote `mini-racer`, sem Node) e o Python sobre os mesmos dados, e exige os mesmos valores (até 10⁻⁶) e a mesma ordem.
- São 6 configurações de liga, em dados sintéticos e no snapshot publicado.
- Os empates (reservas no piso) desempatam pelo id, e a chave de ordenação é arredondada a 9 casas nas duas linguagens.

**O que o site tem:**
- **Ranking:**
  - busca e ordenação por qualquer coluna;
  - "Médias" (projeção do restante da temporada) ou "Contribuição" (z-score por categoria, com cores);
  - % do teto;
  - selo "A" para jogadores com ajuste e as tags de cada um.
- **Configuração da liga:**
  - as 9 categorias (qualquer subconjunto), times, elenco e titulares;
  - estratégia (título, equilibrado ou reconstrução);
  - no modo avançado, peso por categoria (0 = punt) e pesos próprios das temporadas;
  - fica salva no `localStorage` e é validada ao carregar, para um valor estranho nunca quebrar o site.
- **Página do jogador:**
  - posição, valor e % do teto na liga do usuário;
  - a análise do Orange Ball, com nota, tipo, confiança, validade e o valor antes e depois do ajuste;
  - a projeção do restante da temporada, a contribuição por categoria e o histórico de 4 temporadas;
  - o salário informado pelo usuário, que diz se o jogador está barato ou caro.
- **"Como funciona":** a metodologia em linguagem simples, com a data dos dados.
- **Rodapé:** a fonte dos dados e o aviso de que o site não é afiliado à NBA.
- **Estatísticas de t2 e t3 não aparecem** (decisão do autor). Elas só entram no valor.

**Testado no navegador**, no desktop e no celular (375 px): sem erros no console. Um ajuste temporário de teste confirmou a nota, a tag e o "antes e depois", e foi removido em seguida.

**JSON:** passou a incluir o histórico de 4 temporadas por jogador, ficando com ~650 KB (~120 KB comprimido).

## 18. Publicação (Etapa 6, 2026-11-28)

- **Repositório público** (decisão do autor, para compartilhar com amigos e receber feedback): https://github.com/michelbraga/project-orange-ball
- **Site:** https://michelbraga.github.io/project-orange-ball/, pelo GitHub Pages.
  - O workflow `.github/workflows/pages.yml` publica a pasta `site/` a cada push na `main` que mexa em `site/`, ou manualmente com `gh workflow run pages.yml`.
  - Ele não baixa dados nem roda o modelo: isso continua local, uma vez por mês.
- **Privacidade:** antes de abrir o repositório, o histórico foi reescrito com o e-mail privado do GitHub (`…@users.noreply.github.com`). Este repositório está configurado com esse e-mail (`git config user.email`).
- **Primeiro snapshot publicado:** 2026-11, com dados até 21/11/2026.

## 19. Ajustes no site após o feedback do autor (2026-11-28)

- **"% do teto" virou "% justo do cap"** em toda a interface.
- **Ícone de tendência na lista principal:**
  - Compara esta temporada com a anterior, por jogo, com os mesmos limites do relatório mensal: 4 PTS, 2 REB, 2 AST, 1 3PM, 0,5 STL, 0,5 BLK, e ao menos 200 minutos nesta temporada.
  - Seta verde se há mais categorias muito melhores que muito piores; seta vermelha no caso contrário (complemento simétrico, não pedido explicitamente).
  - Passando o mouse (ou focando), aparecem as categorias com os valores.
  - É calculado no navegador, a partir do histórico que já está no JSON.
- **Página do jogador, seção "Esta temporada × a passada":** as 10 estatísticas por jogo, com a variação e os destaques (▲▼) que contam para o ícone. Não aparece para novatos.
- **"Onde ele ajuda o seu time" troca o z-score por percentil:**
  - Mostra de quantos jogadores do pool da liga (times × elenco) ele é melhor em cada categoria, numa escala: Elite (top 10%), Muito bom, Bom, Na média, Abaixo da média, Fraco.
  - O `value.js` passou a informar quem está no pool (`pool_t1`).
  - O modo "Contribuição" da tabela principal continua em z-score.

## 20. Tendência em 3 níveis e atualização no meio do mês (2026-11-28)

**`pipeline/trend.py`** substitui os limites fixos da tendência. É usado pelo site (no JSON, campo `tendencia`) e pelo relatório mensal (seção 4), para os dois contarem a mesma história.
- **Régua:** a variação típica de um ano para o outro, medida na mesma situação de hoje.
  - Para cada temporada desde 2014-15, compara o que cada jogador fez até a mesma data do calendário com a temporada anterior inteira. Isso embute o ruído de uma amostra curta.
  - Os jogadores são divididos em faixas (quintis) pelo nível da temporada anterior.
- **O que conta:**
  - variação significativa: além do percentil 95 (ou 5) → força 1;
  - variação muito acima do normal: além do percentil 99 (ou 1) → força 2.
  - Com limites de 90%, as 9 categorias marcavam 3 em cada 4 jogadores; com 95%/99%, cerca de metade.
- **As 9 categorias:** turnovers contam ao contrário; FG% e FT% só com 5 FGA e 2 FTA por jogo nas duas temporadas. É preciso ter ao menos 200 minutos nesta temporada e 500 na anterior.
- **Nível:** saldo = forças das altas − forças das quedas. Saldo 1 → nível 1; 2–3 → nível 2 (várias, ou uma muito acima do normal); 4+ → nível 3. O mesmo vale para as quedas.
- **No site:**
  - 1 a 3 triângulos (verdes para cima, vermelhos para baixo) ao lado do nome, com os detalhes ao passar o mouse;
  - seis botões acima da tabela filtram por nível, com a contagem de cada um;
  - a página do jogador marca as variações com ▲/▲▲.

**Atualização no meio do mês:** se o snapshot do mês já foi publicado, `make report` e `make build` usam a pasta `snapshots/AAAA-MM-DD/` (data de corte dos dados), sem sobrescrever o publicado. A primeira atualização foi `2026-11-27`, com dados até 27/11.

**Ingestão:** jogadores que o endpoint `CommonPlayerInfo` nunca devolve (79635, 200603) ficam marcados com `.sem_dados` no cache e não são tentados de novo. Falhas de rede continuam sendo tentadas a cada execução.

## 21. Estatísticas de acesso (2026-11-28)

- **GoatCounter**: anônimo e sem cookies, por isso dispensa aviso de consentimento. Painel em https://michelbraga.goatcounter.com/ (conta do autor).
- O site muda de tela pelo `#`, que o contador ignora. Por isso o `app.js` conta cada tela com um caminho próprio: `/` (ranking), `/jogador/<id>` (com o nome do jogador como título) e `/como-funciona`.
- **Eventos**, contados uma vez por visita: `configurou-liga` e `filtro-tendencia`.
- Acessos a partir de `localhost` não são contados.
- A página "Como funciona" informa a coleta anônima.

## 22. Tabela mais legível e convite ao clique (2026-11-28)

- **Cores nas médias:** no modo "Médias", cada categoria ganha o fundo da contribuição do jogador naquela categoria, na mesma escala do modo "Contribuição" (verde ajuda, vermelho atrapalha). O valor exato aparece ao passar o mouse. Minutos não ganham cor.
- **Página do jogador pouco visitada:**
  - a **linha inteira** da tabela passou a ser clicável. Ao passar o mouse, o nome fica laranja, sublinhado e com "›". O nome continua sendo um link, para teclado e "abrir em nova aba";
  - a legenda da tabela ganhou "**Clique em um jogador para ver a análise completa.**" na mesma frase, sem criar elemento novo;
  - a legenda saiu de dentro da tabela, para quebrar linha na largura da tela.
  - O efeito pode ser acompanhado no GoatCounter, pelas visitas a `/jogador/...`.

## 23. Configuração no topo e tabela sem rolagem lateral (2026-11-28)

- **A configuração da liga virou uma faixa recolhível no topo:** fica uma linha com "Sua liga", o resumo e o botão "Editar liga". Os campos abrem abaixo, lado a lado, na largura inteira, e "Pronto" fecha. Começa fechada.
- **Tabela mais enxuta:**
  - o cabeçalho "% justo do cap" virou "% cap", com o nome completo ao passar o mouse;
  - o espaço entre colunas diminuiu;
  - abaixo de 1100 px de largura, as margens da página também diminuem.
- Com as 9 categorias, a tabela cabe sem rolagem lateral a partir de 1024 px de largura. No celular continua rolando de lado, com jogador e posição fixos à esquerda.

## 24. Três rankings públicos, contas e área da liga (2026-12-23)

Substitui o "sem login" e o "sem contas de usuário" das seções 1 e 10. As listas continuam abertas; o login só é preciso para criar ligas.

**Área pública:** `#/` ranking da temporada (médias reais), `#/projecao` resto da temporada e `#/dynasty` (o ranking original). Mesma tabela, configuração e filtros nas três.
- As duas listas novas usam a mesma conta de valor, com uma temporada só (`rankSeason` em `value.js`). Ausências não descontam em nenhuma das duas (seção 35).
- Estratégia, % do cap e peso das temporadas só aparecem no dynasty.

**Estatísticas realizadas:** `pipeline/season.py` gera `site/data/temporada.json` (temporada, 30 dias, 7 dias e último jogo). São fatos, separados dos snapshots. **`make stats`** baixa os jogos e atualiza só esse arquivo, sem rodar o modelo; `make build` também o regenera.

**Área com login** (`site/account.js`, `site/league.js`): criar liga (nome, estatísticas, elenco, titulares e número de times), Meu time, Confronto e Ajustes. (A aba Time titular existiu e foi absorvida por Meu time; ver seção 26.)
- O número de times não foi pedido pelo autor; entrou porque define o time médio, que é a régua da nota.
- Em localhost sem `config.js` preenchido, o login entra em **modo de teste** (dados no navegador). No site publicado sem `config.js`, aparece "em breve".

**Nota de 0 a 100** (`site/matchup.js`; a escala mudou para melhor de 5, ver seção 29): chance de vencer uma rodada contra o titular médio da liga (média dos times × titulares melhores), com empate valendo meio. Na liga padrão, os 6 melhores jogadores dão 93, times de um draft equilibrado ficam entre 40 e 57 e o fundo da liga dá 0.
- Um jogo por titular. Usava a projeção do restante da temporada; desde a seção 30, usa as médias reais do período escolhido. Supõe que todos jogam; quem perdeu 3 ou mais jogos seguidos do time ganha um aviso (campo `fora` em `temporada.json`; antes eram 14 dias sem jogar).
- Variância por jogo ≈ proporcional à média, com correlação entre categorias, medidas em 2023-26.
- **Calibração** (`python -m pipeline.matchup_check`, 3.000 confrontos com jogos de 2024-26): previsto 65% → real 65%; 75% → 76%; 85% → 81%. As constantes usam as mesmas temporadas do teste, mas só descrevem a variação por jogo, não o resultado dos confrontos.

**Banco:** Supabase, com `supabase/schema.sql` (cada pessoa só acessa as próprias ligas; o e-mail fica só na área de login) e o passo a passo em `supabase/COMO-LIGAR.md`. Login só com Google, sem nenhum e-mail automático. O cliente é próprio e pequeno, sem biblioteca externa, e o `index.html` tem uma política de segurança (CSP) que só aceita scripts do site e do GoatCounter.

**Verificado em 2026-12-23 com o projeto real:** sem login, o banco recusa ler, criar, alterar e apagar; o autor entrou com o Google e criou uma liga; `supabase/teste-isolamento.sql`, que finge ser outra pessoa logada, deu PASSOU (resultado informado pelo autor). Rodar esse teste de novo a cada mudança no `schema.sql`.

**Política de privacidade:** `site/privacidade.html`, revisada pelo autor. Atualizar se mudar o que é guardado.

**No ar desde 2026-12-23:** o autor entrou com o Google no site publicado e viu as ligas salvas. O provedor Email está desligado no Supabase, para nunca sair e-mail automático: não religar.

O app foi publicado no Google (informado pelo autor), então qualquer conta Google pode entrar.

**Em aberto:** trocar o *Site URL* do Supabase, que ainda é `http://localhost:3000`. O plano grátis do Supabase pausa o projeto após 1 semana sem uso.

## 25. Monitorados e titulares por arrastar e soltar (2026-12-23)

- **Meu time** tem três áreas com estatísticas e média: Titulares, Meu time (quem não é titular) e Monitorados (possíveis alvos de troca, até 30, coluna `monitorados` da tabela `ligas`). No topo, o gráfico de força por categoria, com as faixas fraco/média/forte (limites de 43% e 57% de chance contra o titular médio).
- **Escalação em teste:** arrastar para Titulares só muda um rascunho. Só o botão "Salvar como time titular" grava.
- **Monitorado pode ser titular e o time pode ser salvo assim** (pedido do autor; antes era só simulação). Ele continua em Monitorados, não ocupa vaga no elenco e aparece com a etiqueta "monitorado" em Meu time e no Confronto. Se for removido dos monitorados, sai também dos titulares. Soltar um monitorado em Meu time o traz para o elenco e isso grava na hora.
- Com os titulares completos, é preciso soltar em cima de quem sai.
- Usa eventos de ponteiro, sem biblioteca: no mouse a linha toda arrasta; no toque, só a alça ⠿. A caixa ao lado do nome faz o mesmo sem arrastar (seção 29).
- O `schema.sql` pode ser rodado de novo inteiro para criar a coluna nova sem perder dados.

## 26. Liga salva como configuração dos rankings (2026-12-23)

- **A aba Time titular saiu:** Meu time já mostra a força e permite montar a escalação.
- **Os três rankings e a página do jogador abrem com a liga padrão** de quem está logado (estatísticas, times, elenco e titulares). A faixa do topo tem um seletor com todas as ligas e "Outra configuração", que é a configuração própria guardada no navegador.
- **A liga padrão fica na conta:** coluna `padrao_em` (data) da tabela `ligas`; vale a mais recente e, sem nenhuma, a primeira liga criada. Troca-se por "Tornar padrão" nos rankings ou em Minhas ligas.
- **Ajustar nos rankings nunca altera a liga salva:** a mudança vale para as três listas até recarregar a página, trocar de liga ou clicar em "Voltar para <liga>". A liga só muda em Minhas ligas > Ajustes.
- Estratégia, peso das temporadas e % do cap não fazem parte da liga: são preferências do navegador e continuam ao trocar de liga.

## 27. Aviso da data dos dados (2026-12-23)

- Uma linha logo abaixo do título de todas as telas do site diz até que dia vão os dados da NBA. A data vem dos próprios arquivos (`data_corte`), sem edição manual, e por isso saiu do rodapé.
- Se as estatísticas forem atualizadas (`make stats`) sem rodar o modelo, o aviso mostra as duas datas: a das estatísticas e a das projeções.
- A política de privacidade não tem o aviso, porque não usa dados da NBA.

## 28. Dynasty com 6 temporadas (2026-12-23)

Substitui os pesos da seção 6.3, o valor residual e o desconto por minutos de carreira (seções 15.1 a 15.3).

**Motivo:** o autor achou estranho Murray (29 anos) à frente de Edwards e Cade (25). A conta parava na terceira temporada, justo quando os dois passam Murray. As lesões atuais pesavam pouco.

- **Horizonte de t1 a t6** (`N_HORIZONS` em `project.py`), com a mesma curva de idade aplicada ano a ano. Projeções além de t1 continuam fora do site. Quem só tem projeção até t3 (prospecto do analista) repete a última.
- **Pesos:** título 70/20/10/0/0/0 (igual a antes); equilibrado 27/22/17/14/11/9 (cada temporada vale ~80% da anterior); reconstrução 10/15/20/20/20/15.
- **Desconto de incerteza por idade:** o VAR positivo de t2 a t6 perde 10, 20, 30, 40 e 50%. Inteiro até os 20 anos, linear e zero aos 26.

**Backtest** (projeções de 15/jan, temporadas 2011 a 2020, contra o valor real das 6 temporadas seguintes):
- A **ordem não ficou mais precisa**: correlação de 0,617 para 0,606 entre os ~60 primeiros e de 0,671 para 0,682 entre os ~150. O ganho é de equilíbrio entre idades: o excesso de valor de quem tem 27 a 30 anos caiu de 1,39 para 0,32; o de 23 a 26, de 1,25 para 0,65; até 22, de 0,57 para 0,34. Os de 31 ou mais ficam 0,37 abaixo do real.
- Sem o desconto, o valor de quem tem até 22 anos sairia 1,00 acima do real.
- **Testado e descartado:** tirar a temporada em andamento da disponibilidade dynasty. Não melhora a previsão, e quem perde muitos jogos num ano segue perdendo mais nos seguintes.
- A previsão individual de t4 a t6 é fraca, principalmente para jovens.

## 29. Nota em melhor de 5 e ajustes em Meu time (2026-12-23)

- **A nota do time titular é a chance de vencer uma melhor de 5 rodadas** contra o titular médio da liga, com empate valendo meio: `p³ × (10 − 15p + 6p²)`, com p = chance em uma rodada e rodadas independentes. 50 continua sendo o equilíbrio. Logo abaixo aparece a chance em uma rodada. O Confronto continua mostrando uma rodada só.
  - **Motivo:** um time muito forte do autor (Wembanyama, Luka, LaVine, Jabari Smith, Alexander-Walker e Lendeborg) tirava 79 e parecia pouco. A régua estava certa: em 12 ligas simuladas de 24 times (7 categorias), o time médio tirou 46 e o melhor de 288 tirou 70. O que segurava a nota era a sorte de uma rodada só. Agora ele tira 93.
  - Faixas da nota: 90 dominante, 75 muito forte, 60 acima da média, 40 na média, 25 abaixo, 10 fraco.
- **Caixa ao lado do nome** marca ou desmarca o titular (no lugar dos botões ↑/↓). Arrastar continua funcionando. Com os titulares completos, marcar outro é recusado com aviso.
- **Última linha só na tabela de titulares:** Total (padrão) ou Média, por um botão. FG% e FT% são sempre convertidos ÷ tentados. Quem não jogou no período soma zero (seção 30).

## 30. Período vale para nota, gráficos e Confronto (2026-12-23)

- O botão de período (temporada, último mês, última semana, último jogo) é comum às abas Meu time e Confronto e muda tabelas, nota, gráficos e chances. Começa em Temporada.
- **A nota deixou de usar a projeção:** as contas usam as médias reais do período. A calibração da seção 24 foi feita com médias reais de 20 jogos ou mais, então vale para Temporada; períodos curtos são menos confiáveis.
- **O titular médio usa o mesmo período,** mas quem são os titulares da liga (times × titulares) vem sempre da projeção. Escolher os melhores de uma semana ou de um jogo inflaria a régua, porque pegaria só quem teve sorte.
- **Titular que não jogou no período conta como zero em tudo** e a linha fica vermelha, para o usuário trocar (pedido do autor; antes entrava com a média da temporada). Vale para nota, gráficos, Total/Média (a média divide por todos os titulares) e Confronto, dos dois lados.
  - Zero turnovers ajuda na categoria TOV, e zero arremessos não mexe em FG%/FT%: é o que acontece na liga de verdade.
  - A régua não muda: no titular médio, quem não jogou no período segue com a média da temporada, senão as ausências dos outros times subiriam a nota de todos.
  - Em "Último jogo" todo mundo tem um último jogo, mesmo antigo; ninguém é zerado, e vale o aviso de ausência.

## 31. Jogadores do usuário e cabeçalho congelado (2026-12-23)

- **Bolinha laranja à esquerda do nome** marca os jogadores do elenco da liga em uso, nos três rankings e na página do jogador. Só aparece com uma liga salva selecionada; em "Outra configuração" some. Monitorados não são marcados.
- **Cabeçalho dos rankings congelado:** a tabela rola de lado, então `position: sticky` não funciona em relação à tela. `app.js` mantém uma cópia do cabeçalho presa abaixo do menu enquanto o original está fora da vista. Clicar nela ordena e volta ao começo da lista.

## 32. Lesões com estimativa de retorno (2026-12-23)

- **Fonte: ESPN** (`site.api.espn.com`), endereço público mas não oficial. Os termos sobre republicar não foram confirmados; o autor foi avisado e decidiu publicar com crédito e link. O site oficial da NBA recusa consulta automática. Se a ESPN pedir para parar ou o endereço cair, basta apagar `lesoes.json` e o passo do workflow: o site funciona sem o arquivo.
- `pipeline/injuries.py` (`python -m pipeline.injuries`, só biblioteca padrão) gera `site/data/lesoes.json`: situação, parte do corpo, retorno e o calendário dos times. O jogador é casado pelo nome; quem não casa com um só id fica de fora.
- **"16G"** = jogos do time de hoje até a véspera do retorno estimado, contados no navegador, então o número diminui sozinho a cada dia.
- Aparece nos três rankings (etiqueta curta à direita do nome: "3G", ou "Fora"/"Dúvida" sem jogos a perder), na página do jogador, em Meu time e no Confronto. Substitui o "não joga desde", que continua para quem está ausente sem lesão conhecida. **Não mexe em nota, projeção ou ranking.**
- **Exceção ao "nada atualiza sozinho":** o workflow roda todo dia às 9h de Brasília e a cada push, sem commit (seção 33). Se a ESPN falhar, mantém a última versão; o site esconde dados com mais de 4 dias. O GitHub desliga agendamentos de repositório público após 60 dias sem atividade.

## 33. Atualização diária pelo GitHub (2026-12-23)

- **Todo dia por volta das 9h de Brasília** (três tentativas: 8h43, 9h17 e 10h37) e a cada push, o workflow roda `python -m pipeline.daily` e publica. Atualiza `temporada.json` e `lesoes.json`, sem commit.
- **Por que três tentativas:** em 24/12, primeiro dia do agendamento às 9h em ponto, o GitHub não criou a execução. A documentação dele avisa que agendamentos em hora cheia podem atrasar ou ser descartados. Para rodar na mão: `gh workflow run pages.yml`.
- **Fonte dos jogos novos: ESPN,** porque o stats.nba.com bloqueia servidores de nuvem. A base são os jogos já baixados da NBA, em `data/processed/gamelogs_current.parquet` (no git, gravado por `make stats` e `make build`). O último dia da base é refeito.
- **Conferência:** com a base cortada em 01/12 e 21 dias (134 jogos) refeitos só com a ESPN, os 501 jogadores saíram iguais aos da NBA, menos 1 turnover de um jogador e até 1 minuto em 0,4% das linhas.
- **Projeções, dynasty e tendência continuam mensais e manuais,** com revisão do autor. O aviso de data mostra as duas datas.
- **Se algo vier incompleto** (jogo sem resultado final, box score pela metade), nada é trocado: fica o mais recente entre o arquivo do repositório e o do ar, com um aviso na execução.
- **Estreantes** que não estão na base só entram depois de `make stats` no Mac, porque o id vem da NBA.
- Para refrescar a base de vez em quando: `make stats`, commit e push.

## 34. Período no ranking da temporada e Confronto completo (2026-12-23)

- **Ranking da temporada por período:** temporada inteira, último mês, última semana ou último jogo. Quem não jogou no período sai da lista. Ausências não descontam (seção 35).
  - Em "Último jogo" conta o último jogo **do time**: quem ficou fora dele não aparece. Em Meu time e no Confronto continua valendo a última partida de cada jogador.
  - Os triângulos de tendência não mudam com o período.
- **Confronto:** abaixo da comparação, uma tabela para cada time, com as médias por jogador e o total na última linha. Tudo segue o período.
- **Adversários salvos:** até 40 por liga, na coluna `adversarios` (jsonb) da própria liga. Por isso não aparecem em outras ligas e somem junto com ela. O adversário em edição continua em `adversario`.
  - O site lê as ligas com `select=*`: enquanto a coluna não existir no banco, ele funciona e só não oferece salvar.

## 35. Ausências só descontam no dynasty (2026-12-23)

- **Ranking da temporada (todos os períodos) e Projeção usam só a média por jogo.** Decisão do autor: Edwards, com 4 dos 30 jogos, caía para perto do 290º. Quem tem um jogo no período já conta com ele; quem não tem nenhum sai da lista.
  - Consequência aceita: amostras de um ou dois jogos podem subir muito. A coluna J mostra o número de jogos.
  - A coluna "% jogos" da Projeção continua, só como informação.
- **Nota do time e Confronto** já seguiam essa regra: um jogo no período conta, nenhum jogo vale zero.
- **O dynasty não mudou:** segue com a disponibilidade de vários anos.
- **Lesão sem prazo ("3G+"):** a ESPN preenche uma data mesmo quando o texto dela diz que não há prazo (caso do Edwards: 28/12 na data, "without a firm timetable" no texto, e a imprensa falando em meados ou fim de janeiro). Nesses casos (`sem_prazo` em `lesoes.json`), o site trata a data como mínimo.

## 36. Datas de retorno próprias (2026-12-23)

- **`overlays/lesoes.yaml`** guarda datas tiradas do noticiário, que valem no lugar das da ESPN. Cada uma traz a previsão, a fonte com link e um vencimento. O site mostra a previsão e o link na página do jogador.
- **Motivo:** CBS repete a data da ESPN; Yahoo e Sleeper não dão data. Não usar sites concorrentes como fonte (decisão do autor).
- **A ESPN volta a valer** se a data própria vencer, se ela tirar o jogador da lista, passá-lo para dúvida ou der uma data mais distante.
- **Só entra quem tem previsão melhor que a da ESPN.** Dos 13 jogadores sem prazo em 23/12, só Edwards e Karim López tinham. Os outros ficam com "3G+".
- **Não se atualiza sozinha.** O log da execução diária lista cada data e diz se foi usada ou ignorada. Se o arquivo tiver erro, a lista de lesões fica na última versão boa.
- Um push que mexa no arquivo já publica.
