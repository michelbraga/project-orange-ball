# Resultados do backtest

Gerado por `python -m pipeline.backtest` em 2026-11-22.

Erro absoluto médio (MAE) do **total por jogo**, ponderado pelos minutos realizados. FG% e FT% = erro em pontos percentuais, ponderado pelas tentativas realizadas. MPG = minutos por jogo. JOGOS = fração dos jogos da temporada disputados. ✅/❌ = modelo melhor/pior que o melhor baseline naquela coluna.

## Critério (seção 5.5)

O modelo vence se, em t1 e t2, o erro médio relativo ao melhor baseline nas 7 categorias for < 1 e ele perder em no máximo 2 categorias.

## Teste: alvos 2021-22 a 2025-26 (resultado oficial)

### t1 (restante da temporada)

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | FG% | FT% | MPG | JOGOS | n |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 2.198 ✅ | 0.720 ✅ | 0.622 ✅ | 0.184 ✅ | 0.139 ✅ | 0.340 ✅ | 0.305 ✅ | 2.774 ✅ | 4.184 ✅ | 3.321 ✅ | 0.225 ✅ | 6268 |
| media3 | 3.048 | 0.963 | 0.826 | 0.213 | 0.156 | 0.421 | 0.387 | 3.021 | 4.463 | 4.535 | 0.250 | 6268 |
| ritmo | 2.425 | 0.847 | 0.681 | 0.237 | 0.174 | 0.378 | 0.353 | 3.719 | 5.801 | 3.710 | 0.235 | 6268 |
| ultima | 2.750 | 0.898 | 0.759 | 0.219 | 0.171 | 0.399 | 0.373 | 3.263 | 5.049 | 4.228 | 0.256 | 6268 |

**Vence**: erro relativo ao melhor baseline, média das 7 categorias: 0.885 (+11.5% de melhora); categorias perdidas: nenhuma; percentuais (fora do critério): FG%: +8.2%; FT%: +6.2%.

### t2 

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | FG% | FT% | MPG | JOGOS | n |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 2.676 ✅ | 0.801 ✅ | 0.747 ✅ | 0.189 ✅ | 0.144 ✅ | 0.392 ✅ | 0.353 ✅ | 2.766 ✅ | 3.850 ✅ | 3.826 ✅ | 0.241 ✅ | 5836 |
| media3 | 3.608 | 1.102 | 0.944 | 0.234 | 0.163 | 0.481 | 0.433 | 3.112 | 4.299 | 5.109 | 0.278 | 5836 |
| ultima | 3.363 | 1.058 | 0.911 | 0.239 | 0.182 | 0.471 | 0.432 | 3.422 | 4.736 | 4.900 | 0.286 | 5836 |

**Vence**: erro relativo ao melhor baseline, média das 7 categorias: 0.816 (+18.4% de melhora); categorias perdidas: nenhuma; percentuais (fora do critério): FG%: +11.1%; FT%: +10.5%.

### t3 

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | FG% | FT% | MPG | JOGOS | n |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 3.234 ✅ | 0.934 ✅ | 0.879 ✅ | 0.203 ✅ | 0.155 ✅ | 0.459 ✅ | 0.400 ✅ | 3.031 ✅ | 4.087 ✅ | 4.452 ✅ | 0.278 ✅ | 5012 |
| media3 | 4.198 | 1.245 | 1.055 | 0.245 | 0.175 | 0.546 | 0.472 | 3.298 | 4.673 | 5.638 | 0.342 | 5012 |
| ultima | 3.914 | 1.231 | 1.045 | 0.252 | 0.186 | 0.541 | 0.472 | 3.575 | 5.095 | 5.510 | 0.351 | 5012 |

**Vence**: erro relativo ao melhor baseline, média das 7 categorias: 0.834 (+16.6% de melhora); categorias perdidas: nenhuma; percentuais (fora do critério): FG%: +8.1%; FT%: +12.5%.

## Validação: alvos 2014-15 a 2018-19 (usada para ajustar os parâmetros)

### t1 (restante da temporada)

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | FG% | FT% | MPG | JOGOS | n |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 2.021 ✅ | 0.771 ✅ | 0.561 ✅ | 0.176 ✅ | 0.138 ✅ | 0.284 ✅ | 0.293 ✅ | 2.689 ✅ | 4.283 ✅ | 3.155 ✅ | 0.220 ✅ | 5988 |
| media3 | 3.005 | 1.047 | 0.753 | 0.215 | 0.163 | 0.366 | 0.382 | 3.032 | 4.716 | 4.654 | 0.246 | 5988 |
| ritmo | 2.232 | 0.883 | 0.618 | 0.227 | 0.169 | 0.303 | 0.342 | 3.587 | 5.841 | 3.590 | 0.230 | 5988 |
| ultima | 2.683 | 0.993 | 0.698 | 0.216 | 0.163 | 0.337 | 0.363 | 3.244 | 5.129 | 4.204 | 0.251 | 5988 |

**Vence**: erro relativo ao melhor baseline, média das 7 categorias: 0.879 (+12.1% de melhora); categorias perdidas: nenhuma; percentuais (fora do critério): FG%: +11.3%; FT%: +9.2%.

### t2 

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | FG% | FT% | MPG | JOGOS | n |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 2.544 ✅ | 0.906 ✅ | 0.673 ✅ | 0.184 ✅ | 0.147 ✅ | 0.339 ✅ | 0.350 ✅ | 2.666 ✅ | 4.045 ✅ | 3.795 ✅ | 0.256 ✅ | 5560 |
| media3 | 3.605 | 1.193 | 0.867 | 0.238 | 0.178 | 0.437 | 0.442 | 3.114 | 4.757 | 5.436 | 0.290 | 5560 |
| ultima | 3.346 | 1.157 | 0.836 | 0.242 | 0.182 | 0.401 | 0.437 | 3.330 | 5.100 | 5.219 | 0.294 | 5560 |

**Vence**: erro relativo ao melhor baseline, média das 7 categorias: 0.799 (+20.1% de melhora); categorias perdidas: nenhuma; percentuais (fora do critério): FG%: +14.4%; FT%: +15.0%.

### t3 

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | FG% | FT% | MPG | JOGOS | n |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 3.047 ✅ | 1.037 ✅ | 0.781 ✅ | 0.199 ✅ | 0.165 ✅ | 0.406 ✅ | 0.399 ✅ | 2.901 ✅ | 4.323 ✅ | 4.314 ✅ | 0.292 ✅ | 4780 |
| media3 | 4.230 | 1.355 | 1.000 | 0.265 | 0.200 | 0.507 | 0.501 | 3.342 | 5.292 | 6.196 | 0.351 | 4780 |
| ultima | 3.936 | 1.313 | 0.979 | 0.269 | 0.207 | 0.483 | 0.496 | 3.628 | 5.861 | 5.928 | 0.364 | 4780 |

**Vence**: erro relativo ao melhor baseline, média das 7 categorias: 0.798 (+20.2% de melhora); categorias perdidas: nenhuma; percentuais (fora do critério): FG%: +13.2%; FT%: +18.3%.

## t1 por data da projeção (teste)

Erro médio relativo ao melhor baseline nas 7 categorias (abaixo de 1 = modelo melhor).

| Data | PTS | REB | AST | STL | BLK | FG3M | TOV | média |
|---|---|---|---|---|---|---|---|---|
| pre | 0.935 | 0.900 | 0.951 | 0.889 | 0.944 | 0.955 | 0.923 | 0.928 |
| 22/nov | 0.842 | 0.761 | 0.844 | 0.857 | 0.864 | 0.817 | 0.768 | 0.822 |
| 15/jan | 0.925 | 0.891 | 0.925 | 0.843 | 0.861 | 0.934 | 0.890 | 0.896 |
| 1/mar | 0.964 | 0.944 | 0.964 | 0.915 | 0.932 | 0.977 | 0.942 | 0.948 |

## Viés no topo (teste)

Erro com sinal (projetado − real) entre os 150 veteranos com mais minutos projetados em cada data. Positivo = o modelo superestima. "Antes" = modelo anterior à revisão do autor.

### t1

| Modelo | PTS | REB | AST | STL | BLK | FG3M | TOV | FG% | FT% | MPG |
|---|---|---|---|---|---|---|---|---|---|---|
| antes | -0.53 | +0.02 | -0.18 | -0.02 | +0.01 | +0.05 | -0.02 | -0.49 | -0.07 | +0.24 |
| agora | -0.72 | -0.04 | -0.23 | -0.02 | +0.01 | -0.05 | -0.03 | -0.42 | -0.12 | -0.00 |

### t2

| Modelo | PTS | REB | AST | STL | BLK | FG3M | TOV | FG% | FT% | MPG |
|---|---|---|---|---|---|---|---|---|---|---|
| antes | -0.39 | +0.08 | -0.18 | -0.04 | +0.00 | +0.17 | -0.05 | -0.54 | +0.25 | +0.88 |
| agora | -1.08 | -0.13 | -0.32 | -0.06 | -0.01 | -0.07 | -0.09 | -0.40 | +0.14 | -0.03 |

### t3

| Modelo | PTS | REB | AST | STL | BLK | FG3M | TOV | FG% | FT% | MPG |
|---|---|---|---|---|---|---|---|---|---|---|
| antes | -0.42 | +0.12 | -0.23 | -0.04 | -0.00 | +0.26 | -0.06 | -0.85 | +0.42 | +1.15 |
| agora | -1.35 | -0.17 | -0.41 | -0.08 | -0.02 | -0.09 | -0.12 | -0.63 | +0.35 | -0.09 |

## Novatos (teste)

Jogadores sem temporada completa, projetados no meio da sua primeira temporada (≥ 100 min). Comparação com o ritmo da temporada até a data. MAE e erro com sinal do total por jogo.

### t1

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | FG% | FT% | MPG |
|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 2.82 | 1.01 | 0.71 | 0.22 | 0.19 | 0.39 | 0.41 | 3.96 | 6.26 | 4.68 |
| ritmo | 3.00 | 1.02 | 0.74 | 0.24 | 0.19 | 0.40 | 0.42 | 4.45 | 7.36 | 4.68 |
| viés do modelo | -2.08 | -0.66 | -0.53 | -0.10 | -0.08 | -0.19 | -0.22 | -0.74 | 0.79 | -3.33 |

393 projeções de novatos.

### t2

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | FG% | FT% | MPG |
|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 2.77 | 0.91 | 0.74 | 0.22 | 0.16 | 0.43 | 0.35 | 3.75 | 5.23 | 4.29 |
| ritmo | 3.80 | 1.22 | 0.98 | 0.27 | 0.18 | 0.49 | 0.45 | 4.83 | 7.32 | 5.65 |
| viés do modelo | -0.71 | -0.17 | -0.29 | -0.08 | -0.03 | -0.05 | -0.08 | -0.19 | 1.72 | 0.25 |

406 projeções de novatos.

### t3

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | FG% | FT% | MPG |
|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 3.36 | 0.99 | 0.96 | 0.26 | 0.17 | 0.51 | 0.44 | 3.69 | 5.81 | 4.58 |
| ritmo | 5.13 | 1.46 | 1.24 | 0.36 | 0.20 | 0.64 | 0.55 | 4.99 | 7.98 | 6.78 |
| viés do modelo | -0.77 | -0.01 | -0.18 | -0.07 | -0.01 | -0.02 | -0.01 | -0.98 | 1.46 | 1.43 |

381 projeções de novatos.

## Parâmetros escolhidos

```json
{
  "w_cur": 4.0,
  "w_prev": [
    1.0,
    0.4,
    0.2
  ],
  "w_cur_mpg": 10.0,
  "k_mult": 0.5,
  "k_mpg": 0.0,
  "k_gfrac": 20.0,
  "age_adjust_past": true,
  "w_cur_long": 2.0,
  "w_cur_mpg_long": 4.0,
  "k_rookie_mult": 2.0,
  "rookie_prior": false,
  "role_prior": false,
  "curves": {
    "first_season": 1983,
    "half_life": null,
    "min_minutes": 250,
    "survivor_fix": true,
    "smooth": 2,
    "gfrac_role": true,
    "mpg_model": "banded",
    "detrend": true
  }
}
```

## Ajuste na validação

- sem ajuste (parâmetros padrão)
