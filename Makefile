# Project Orange Ball: atalhos da rotina mensal (ver CLAUDE.md, seção 8)
UV ?= $(HOME)/.local/bin/uv
PY := $(UV) run python

.PHONY: setup ingest model report build stats daily overlay publish preview backtest test update

setup:      ## instala o ambiente Python travado em uv.lock
	$(UV) sync

ingest:     ## baixa estatísticas até hoje, monta a base jogador-temporada e o relatório de cobertura
	$(PY) -m pipeline.ingest
	$(PY) -m pipeline.features
	$(PY) -m pipeline.coverage

model:      ## recalcula projeções e o ranking do modelo (sem ajustes do analista)
	$(PY) -m pipeline.project
	$(PY) -m pipeline.value

report:     ## gera snapshots/AAAA-MM/report.md (com os ajustes atuais)
	$(PY) -m pipeline.report

build:      ## valida e aplica os ajustes, gera snapshots/AAAA-MM/projections.json e site/data/current.json
	$(PY) -m pipeline.build
	$(PY) -m pipeline.season

stats:      ## só as estatísticas da temporada (baixa os jogos e gera site/data/temporada.json); não mexe nas projeções
	$(PY) -m pipeline.season --baixar

daily:      ## o que o GitHub faz todo dia: estatísticas e lesões pela ESPN (não roda o modelo)
	$(PY) -m pipeline.daily

overlay: build   ## só os ajustes, sem rodar o modelo de novo (make overlay publish)

publish:    ## confere os testes e mostra o que commitar; o push na main publica o site
	$(UV) run pytest -q
	git status --short snapshots site/data data/processed overlays
	@echo "Revise o site com 'make preview', depois: git add snapshots site/data data/processed overlays && git commit && git push"

backtest:   ## valida o modelo contra temporadas passadas
	$(PY) -m pipeline.backtest

test:
	$(UV) run pytest -q

preview:    ## serve o site localmente em http://localhost:8000
	$(PY) -m http.server 8000 -d site

update: ingest model report   ## refaz o mês (a revisão humana vem antes do build)
