# Volga File Monitor

Plataforma local para monitorar **entradas**, **saídas**, **renomeações** e **alterações** de arquivos e subpastas em pastas locais e na unidade de rede **Volga Fileserver (`Y:`)**, sem necessidade de acesso administrativo ao servidor.

## Recursos

- **Três modos de coleta**:
  - `realtime`: eventos instantâneos via Win32 `ReadDirectoryChangesW` (`watchdog`).
  - `polling`: varredura incremental rápida via `os.scandir` comparando estado no SQLite.
  - `hybrid`: eventos em tempo real combinados com reconciliação periódica para garantir zero perda sobre SMB.
- **Laboratório de Benchmark**: compara latência, taxa de captura, uso de CPU/RAM e velocidade de leitura (`arquivos/s` via SMB) em modo controlado ou *read-only*.
- **Saúde do disco `Y:`**: acompanha espaço usado/livre e emite alertas quando o limite configurado é atingido.
- **Auditoria e Exportação**: linha do tempo ao vivo via WebSocket, filtros avançados e exportação em CSV e Excel (`.xlsx`).
- **Alertas**: detecção de exclusão em massa, arquivos sensíveis, queda de conexão com pasta/rede e disparo opcional via Webhook (Teams/Slack/HTTP).

## Execução Rápida (Windows)

```powershell
cd volga-file-monitor
.\start.ps1
```

Ou manualmente:

```powershell
# Backend
cd volga-file-monitor\backend
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Frontend (desenvolvimento)
cd volga-file-monitor\frontend
npm run dev
```

## Limitação conhecida (sem acesso ao servidor)

Sem acesso ao Log de Segurança do Windows no servidor (`Event IDs 4663 / 5145`), exclusões feitas por outros usuários na rede não permitem recuperar quem executou a exclusão após o arquivo desaparecer. Para arquivos novos/existentes no NTFS, a plataforma tenta resolver o **Proprietário NTFS (Owner)** quando acessível pela rede.
