# Prompt de Auditoria para ChatGPT (Agentes, Skills e Playbook)

Atue como um Arquiteto Principal de Software, Engenheiro de Segurança (AppSec) e QA Lead.

Quero que você crie um conjunto estruturado de **Agentes Especializados**, **Skills Reutilizáveis** e um **Processo Completo de Auditoria, Análise e Testes** para auditar o projeto **Volga File Monitor** disponível neste repositório.

## 1. Contexto Técnico do Projeto
- **Objetivo**: Plataforma web local (sem acesso administrativo e sem agente instalado no servidor) para monitorar **entradas**, **saídas**, **renomeações** e **alterações** de arquivos/pastas em diretórios locais e em uma unidade de rede Windows SMB mapeada (`Y:\`, ~10 TB NTFS), além de acompanhar saúde de disco e comparar eficiência de coleta.
- **Backend (`backend/`)**: Python 3.12, FastAPI, Uvicorn, SQLite em modo WAL (`database.py`), `watchdog` (`ReadDirectoryChangesW`), `pywin32` (`win32security` para tentar resolver proprietário NTFS), `os.scandir` incremental, `psutil`, `openpyxl`, `httpx`, WebSocket (`/ws/events`) e testes em `pytest`.
- **Motores de Coleta (`backend/app/collectors/` e `services/benchmark.py`)**:
  - `realtime`: `WindowsApiObserver` / `ReadDirectoryChangesW` com debounce e reconexão SMB.
  - `polling`: varredura incremental `os.scandir` comparada contra `folder_snapshots` no SQLite.
  - `hybrid`: eventos em tempo real + reconciliação periódica.
  - `BenchmarkService`: modos `synthetic` (rajada controlada) e `readonly` (medição de `itens/s` sem modificar arquivos).
- **Frontend (`frontend/`)**: React 19, TypeScript, Vite (`src/pages/Dashboard.tsx`, `AuditLog.tsx`, `FoldersConfig.tsx`, `BenchmarkLab.tsx`, `AlertsPage.tsx`).
- **Restrição arquitetural conhecida**: Não há acesso ao Windows Security Event Log do servidor (`FILESERVER`), portanto exclusões não possuem autoria garantida (`N/A`), enquanto entradas/alterações consultam o proprietário NTFS quando acessível pela rede.

## 2. O que você deve gerar primeiro (Framework de Auditoria)

### A) Agentes de Auditoria (papel, escopo, arquivos-alvo e critérios de falha)
1. **Agente de Concorrência, SMB & Resiliência Windows**:
   - Auditar locks SQLite WAL entre múltiplas threads de coletores + FastAPI async.
   - Auditar tratamento de desconexão da unidade `Y:\`, vazamento de threads/observers no `CollectorManager` ao atualizar/excluir pastas, precisão do `baseline_done` e duplicação entre `hybrid_realtime` e `hybrid_reconcile`.
2. **Agente de Segurança (AppSec / Rede Corporativa)**:
   - Auditar exposição de diretórios em `/api/folders/browse` (controle de acesso / uso em localhost vs LAN), configuração de CORS (`allow_origins`), risco de SSRF em `webhook_url` de regras de alerta, SQL dinâmico em `update_folder`/`update_rule`, e proteção contra **CSV/Excel Formula Injection** na exportação (`/api/events/export`).
3. **Agente de QA & Cobertura de Testes**:
   - Auditar os testes atuais em `backend/tests/` e propor novos testes automatizados (`pytest` para cenários de concorrência, WebSocket, falhas SMB simuladas por mocks, SSRF/CSV injection, edge cases de `should_ignore` e filtros de auditoria; e plano de verificação/testes para o frontend React/TypeScript).
4. **Agente de Performance & UX Operacional**:
   - Auditar custo de rede SMB em pastas profundas, crescimento da tabela `file_events` e `disk_metrics` ao longo de meses (política de retenção/arquivamento), e usabilidade das telas React com grande volume de dados.

### B) Skills Reutilizáveis (`SKILL.md` com passos objetivos e checklist binário PASS/FAIL)
1. `audit-fastapi-sqlite-concurrency`
2. `audit-windows-smb-file-watchers`
3. `audit-appsec-local-web-platforms`
4. `audit-react-ts-telemetry-ui`

### C) Processo de Auditoria em Fases (Playbook Executável)
- **Fase 1 — Inventário e Mapeamento de Superfície** (rotas, fluxos de dados, threads, estado persistido).
- **Fase 2 — Execução das Skills por cada Agente** (com evidências por arquivo e linha exata).
- **Fase 3 — Execução de Testes e Simulações**:
  - Diferencie explicitamente **o que pode ser testado em sandbox Linux** (lógica de API, SQLite, exportação, mocks de coletor, `tsc -b` e `vite build`) daquilo que **exige ambiente Windows/SMB real** (`pywin32`, `ReadDirectoryChangesW` em unidade mapeada `Y:\`).
  - Gere os testes adicionais prontos para rodar localmente no Windows via `pytest`.
- **Fase 4 — Relatório Final Consolidado**:
  - Tabela de achados priorizada (`CRÍTICO`, `ALTO`, `MÉDIO`, `BAIXO`) com: Arquivo/Linha, Impacto Real no ambiente corporativo, Prova/Reprodução, Correção recomendada e Critério de Aceite.

## 3. Formato da Resposta
1. Entregue primeiro a arquitetura completa dos **Agentes**, **Skills** e **Playbook do Processo de Auditoria**.
2. Em seguida, execute a **Fase 1 e Fase 2** sobre os arquivos do repositório, listando apenas achados comprovados no código lido (cite sempre arquivo, símbolo e linha).
3. Por fim, entregue os **novos testes sugeridos** e o **plano de correções priorizado**.
