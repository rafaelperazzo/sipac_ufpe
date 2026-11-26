#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

AWS_DEPLOY_PROFILE="${1:-default}"
AWS_REGION="${AWS_REGION:-us-east-2}"
FUNCTION_NAME="${FUNCTION_NAME:-sipac-ufpe-monitor}"

if [ -x "$PROJECT_DIR/.venv/bin/pip" ]; then
  PIP_BIN="$PROJECT_DIR/.venv/bin/pip"
elif command -v pip3 >/dev/null 2>&1; then
  PIP_BIN="pip3"
else
  echo "Erro: pip não encontrado." >&2
  exit 1
fi

BUILD_DIR="$(mktemp -d)"
ZIP_FILE="$(mktemp --suffix=.zip)"
cleanup() {
  rm -rf "$BUILD_DIR" "$ZIP_FILE"
}
trap cleanup EXIT

echo "==> Empacotando dependências (Python 3.12)..."
"$PIP_BIN" install -q -r "$SCRIPT_DIR/requirements.txt" \
  --platform manylinux2014_x86_64 \
  --python-version 3.12 \
  --only-binary=:all: \
  -t "$BUILD_DIR"

cp "$SCRIPT_DIR/lambda_function.py" "$BUILD_DIR/"

(cd "$BUILD_DIR" && zip -qr "$ZIP_FILE" .)

echo "==> Atualizando função Lambda '$FUNCTION_NAME' em $AWS_REGION (perfil: $AWS_DEPLOY_PROFILE)..."
aws lambda update-function-code \
  --profile "$AWS_DEPLOY_PROFILE" \
  --region "$AWS_REGION" \
  --function-name "$FUNCTION_NAME" \
  --zip-file "fileb://$ZIP_FILE" \
  --query '{FunctionName: FunctionName, LastModified: LastModified, CodeSize: CodeSize, State: State}' \
  --output table

echo "==> Aguardando atualização concluir..."
aws lambda wait function-updated-v2 \
  --profile "$AWS_DEPLOY_PROFILE" \
  --region "$AWS_REGION" \
  --function-name "$FUNCTION_NAME"

echo "Deploy concluído com sucesso!"
