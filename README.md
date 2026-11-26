# Monitoramento SIPAC UFPE — Departamento de Nutrição

Script em Python + Playwright para consultar diariamente o processo mais recente do interessado **Departamento de Nutrição** no SIPAC/UFPE e enviar um e-mail via comando `mail` sempre que um novo processo for encontrado (destacando no assunto caso contenha **convocação**, **concurso** ou **aposentadoria**).

## Instalação na VPS

```bash
cd /opt/sipac_ufpe  # ou o diretório onde você colocar o projeto
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium
.venv/bin/playwright install-deps chromium
```

## Teste manual

Antes de agendar, teste sem enviar e-mail:

```bash
.venv/bin/python verificar_sipac.py --dry-run
```

## Agendamento no `/etc/crontab`

Para rodar todos os dias às **08:00**, adicione a linha abaixo no `/etc/crontab` (ajuste o usuário e o caminho da pasta conforme sua VPS):

```cron
0 8 * * * root /opt/sipac_ufpe/.venv/bin/python /opt/sipac_ufpe/verificar_sipac.py >> /var/log/sipac_ufpe.log 2>&1
```
