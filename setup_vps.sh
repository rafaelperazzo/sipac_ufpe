#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"

echo "==> Diretório do projeto: $SCRIPT_DIR"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Erro: python3 não encontrado. Instale o Python 3 antes de continuar." >&2
  exit 1
fi

if ! command -v mail >/dev/null 2>&1; then
  echo "Aviso: comando 'mail' não encontrado no PATH. Certifique-se de que está instalado na VPS." >&2
fi

echo "==> Criando ambiente virtual em $VENV_DIR..."
python3 -m venv "$VENV_DIR"

echo "==> Instalando dependências Python..."
"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install -r "$SCRIPT_DIR/requirements.txt"

echo "==> Instalando Chromium do Playwright..."
"$VENV_DIR/bin/playwright" install chromium

echo "==> Instalando dependências de sistema do Chromium..."
if [ "$(id -u)" -eq 0 ]; then
  "$VENV_DIR/bin/playwright" install-deps chromium
elif command -v sudo >/dev/null 2>&1; then
  sudo "$VENV_DIR/bin/playwright" install-deps chromium
else
  echo "Aviso: execute como root ou com sudo: $VENV_DIR/bin/playwright install-deps chromium" >&2
fi

echo ""
echo "=================================================================="
echo "Ambiente configurado com sucesso!"
echo ""
echo "Teste rápido (sem enviar e-mail):"
echo "  $VENV_DIR/bin/python $SCRIPT_DIR/verificar_sipac.py --dry-run"
echo ""
echo "Adicione a linha abaixo ao seu /etc/crontab (todos os dias às 12:00):"
echo "0 12 * * * root $VENV_DIR/bin/python $SCRIPT_DIR/verificar_sipac.py >> /var/log/sipac_ufpe.log 2>&1"
echo "=================================================================="
