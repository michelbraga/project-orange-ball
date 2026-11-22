# Resultados do backtest

Gerado por `python -m pipeline.backtest` em 2026-11-22.

Erro absoluto médio (MAE) do **total por jogo**, ponderado pelos minutos realizados. MPG = minutos por jogo. JOGOS = fração dos jogos da temporada disputados. ✅/❌ = modelo melhor/pior que o melhor baseline naquela coluna.

## Critério (seção 5.5)

O modelo vence se, em t1 e t2, o erro médio relativo ao melhor baseline nas 7 categorias for < 1 e ele perder em no máximo 2 categorias.

## Teste: alvos 2021-22 a 2025-26 (resultado oficial)

### t1 (restante da temporada)

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | MPG | JOGOS | n |
|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 2.185 ✅ | 0.724 ✅ | 0.618 ✅ | 0.185 ✅ | 0.139 ✅ | 0.346 ✅ | 0.303 ✅ | 3.265 ✅ | 0.225 ✅ | 6268 |
| media3 | 3.048 | 0.963 | 0.826 | 0.213 | 0.156 | 0.421 | 0.387 | 4.535 | 0.250 | 6268 |
| ritmo | 2.425 | 0.847 | 0.681 | 0.237 | 0.174 | 0.378 | 0.353 | 3.710 | 0.235 | 6268 |
| ultima | 2.750 | 0.898 | 0.759 | 0.219 | 0.171 | 0.399 | 0.373 | 4.228 | 0.256 | 6268 |

**Vence**: erro relativo ao melhor baseline, média das 7 categorias: 0.885 (+11.5% de melhora); categorias perdidas: nenhuma.

### t2 

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | MPG | JOGOS | n |
|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 2.660 ✅ | 0.825 ✅ | 0.741 ✅ | 0.196 ✅ | 0.148 ✅ | 0.421 ✅ | 0.351 ✅ | 3.901 ✅ | 0.239 ✅ | 5836 |
| media3 | 3.608 | 1.102 | 0.944 | 0.234 | 0.163 | 0.481 | 0.433 | 5.109 | 0.278 | 5836 |
| ultima | 3.363 | 1.058 | 0.911 | 0.239 | 0.182 | 0.471 | 0.432 | 4.900 | 0.286 | 5836 |

**Vence**: erro relativo ao melhor baseline, média das 7 categorias: 0.833 (+16.7% de melhora); categorias perdidas: nenhuma.

### t3 

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | MPG | JOGOS | n |
|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 3.220 ✅ | 0.976 ✅ | 0.870 ✅ | 0.209 ✅ | 0.158 ✅ | 0.519 ✅ | 0.400 ✅ | 4.537 ✅ | 0.271 ✅ | 5012 |
| media3 | 4.198 | 1.245 | 1.055 | 0.245 | 0.175 | 0.546 | 0.472 | 5.638 | 0.342 | 5012 |
| ultima | 3.914 | 1.231 | 1.045 | 0.252 | 0.186 | 0.541 | 0.472 | 5.510 | 0.351 | 5012 |

**Vence**: erro relativo ao melhor baseline, média das 7 categorias: 0.859 (+14.1% de melhora); categorias perdidas: nenhuma.

## Validação: alvos 2014-15 a 2018-19 (usada para ajustar os parâmetros)

### t1 (restante da temporada)

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | MPG | JOGOS | n |
|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 2.029 ✅ | 0.777 ✅ | 0.564 ✅ | 0.177 ✅ | 0.138 ✅ | 0.277 ✅ | 0.291 ✅ | 3.132 ✅ | 0.220 ✅ | 5988 |
| media3 | 3.005 | 1.047 | 0.753 | 0.215 | 0.163 | 0.366 | 0.382 | 4.654 | 0.246 | 5988 |
| ritmo | 2.232 | 0.883 | 0.618 | 0.227 | 0.169 | 0.303 | 0.342 | 3.590 | 0.230 | 5988 |
| ultima | 2.683 | 0.993 | 0.698 | 0.216 | 0.163 | 0.337 | 0.363 | 4.204 | 0.251 | 5988 |

**Vence**: erro relativo ao melhor baseline, média das 7 categorias: 0.877 (+12.3% de melhora); categorias perdidas: nenhuma.

### t2 

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | MPG | JOGOS | n |
|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 2.532 ✅ | 0.930 ✅ | 0.675 ✅ | 0.193 ✅ | 0.149 ✅ | 0.329 ✅ | 0.346 ✅ | 3.911 ✅ | 0.255 ✅ | 5560 |
| media3 | 3.605 | 1.193 | 0.867 | 0.238 | 0.178 | 0.437 | 0.442 | 5.436 | 0.290 | 5560 |
| ultima | 3.346 | 1.157 | 0.836 | 0.242 | 0.182 | 0.401 | 0.437 | 5.219 | 0.294 | 5560 |

**Vence**: erro relativo ao melhor baseline, média das 7 categorias: 0.803 (+19.7% de melhora); categorias perdidas: nenhuma.

### t3 

| Método | PTS | REB | AST | STL | BLK | FG3M | TOV | MPG | JOGOS | n |
|---|---|---|---|---|---|---|---|---|---|---|
| modelo | 3.061 ✅ | 1.074 ✅ | 0.801 ✅ | 0.214 ✅ | 0.168 ✅ | 0.392 ✅ | 0.402 ✅ | 4.677 ✅ | 0.284 ✅ | 4780 |
| media3 | 4.230 | 1.355 | 1.000 | 0.265 | 0.200 | 0.507 | 0.501 | 6.196 | 0.351 | 4780 |
| ultima | 3.936 | 1.313 | 0.979 | 0.269 | 0.207 | 0.483 | 0.496 | 5.928 | 0.364 | 4780 |

**Vence**: erro relativo ao melhor baseline, média das 7 categorias: 0.812 (+18.8% de melhora); categorias perdidas: nenhuma.

## t1 por data da projeção (teste)

Erro médio relativo ao melhor baseline nas 7 categorias (abaixo de 1 = modelo melhor).

| Data | PTS | REB | AST | STL | BLK | FG3M | TOV | média |
|---|---|---|---|---|---|---|---|---|
| pre | 0.922 | 0.899 | 0.939 | 0.887 | 0.938 | 0.986 | 0.908 | 0.926 |
| 22/nov | 0.838 | 0.770 | 0.841 | 0.859 | 0.860 | 0.827 | 0.767 | 0.823 |
| 15/jan | 0.930 | 0.899 | 0.927 | 0.845 | 0.861 | 0.938 | 0.892 | 0.899 |
| 1/mar | 0.968 | 0.949 | 0.968 | 0.917 | 0.931 | 0.976 | 0.946 | 0.951 |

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
  "k_mpg": 10.0,
  "k_gfrac": 20.0,
  "age_adjust_past": true,
  "curves": {
    "first_season": 1983,
    "half_life": null,
    "min_minutes": 250,
    "survivor_fix": true,
    "smooth": 2,
    "gfrac_role": true,
    "linear": false
  }
}
```

## Ajuste na validação

- ponto de partida: 0.66483
- rodada 1: w_cur_mpg = 10.0 -> 0.66433
- rodada 1: k_mpg = 10.0 -> 0.66330
