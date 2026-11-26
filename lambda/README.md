# Versão AWS Lambda (HTTP direto + Amazon SES)

Alternativa leve sem navegador/Playwright, usando `requests` + `BeautifulSoup` para consultar o formulário JSF do SIPAC/UFPE, **SSM Parameter Store** para guardar o último processo visto e **Amazon SES** para enviar os e-mails.

## Teste local

```bash
cd /home/perazzo/Projetos/sipac_ufpe
.venv/bin/python lambda/lambda_function.py --dry-run
```

## Empacotamento `.zip` para AWS Lambda (Python 3.12+)

O `boto3` já vem instalado no runtime da AWS Lambda, então só é preciso empacotar `requests` e `beautifulsoup4`:

```bash
cd lambda
mkdir -p package
pip install -r requirements.txt -t package/
cp lambda_function.py package/
cd package && zip -r ../sipac_lambda.zip .
```

## Configuração na AWS

- **Handler:** `lambda_function.lambda_handler`
- **Timeout recomendado:** `30s` (memória padrão `128 MB` é suficiente)
- **Variáveis de ambiente (opcionais):**
  - `SES_SENDER`: e-mail remetente verificado no SES (padrão: `rafaelperazzo@gmail.com`)
  - `SSM_PARAM_NAME`: nome do parâmetro no SSM (padrão: `/sipac_ufpe/ultimo_processo`)
- **Permissões IAM da role da Lambda:**
  - `ses:SendEmail`
  - `ssm:GetParameter` e `ssm:PutParameter` no parâmetro configurado
- **Agendamento (EventBridge Scheduler):**
  - Para rodar todos os dias às **12:00 (BRT / UTC-3)**: `cron(0 15 * * ? *)`
