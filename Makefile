# Project Orange Ball: atalhos da rotina mensal (ver CLAUDE.md, seção 8)
UV ?= $(HOME)/.local/bin/uv
PY := $(UV) run python

.PHONY: setup ingest model report build overlay publish preview backtest test update

setup:      ## instala o ambiente Python travado em uv.lock
	$(UV) sync

ingest:     ## baixa estatísticas até hoje, monta a base jogador-temporada e o relatório de cobertura
	$(PY) -m pipeline.ingest
	$(PY) -m pipeline.features
	$(PY) -m pipeline.coverage

model:      ## recalcula projeções e o ranking do modelo (sem ajustes do analista)
	$(PY) -m pipeline.project
	$(PY) -m pipeline.value

report:     ## gera snapshots/AAAA-MM/report.md
	$(PY) -m pipeline.report

build:      ## aplica ajustes e gera projections.json + site/data/current.json
	$(PY) -m pipeline.overlay

overlay: build

backtest:   ## valida o modelo contra temporadas passadas
	$(PY) -m pipeline.backtest

test:
	$(UV) run pytest -q

preview:    ## serve o site localmente em http://localhost:8000
	$(PY) -m http.server 8000 -d site

update: ingest model report   ## refaz o mês (a revisão humana vem antes do build)
