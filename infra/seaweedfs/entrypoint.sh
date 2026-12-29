#!/bin/sh
# ==============================================================================
# Major — Entrypoint do SeaweedFS (modo mini com S3 privado)
# ==============================================================================
# Gera o config S3 (/tmp/seaweedfs-s3.json) a partir das variáveis STORAGE_*
# e delega ao entrypoint oficial da imagem, que ajusta /data e faz drop para
# o usuário `seaweed`. O bucket é criado no startup via `-bucket` e o
# auto-create fica desabilitado (-s3.autoCreateBucket=false).
set -eu

CONFIG_PATH="${SEAWEEDFS_S3_CONFIG:-/tmp/seaweedfs-s3.json}"
ACCESS_KEY="${STORAGE_ACCESS_KEY_ID:?STORAGE_ACCESS_KEY_ID is required}"
SECRET_KEY="${STORAGE_SECRET_ACCESS_KEY:?STORAGE_SECRET_ACCESS_KEY is required}"
BUCKET="${STORAGE_BUCKET:-major-private}"
REGION="${STORAGE_REGION:-us-east-1}"

json_escape() {
  printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' -e 's/	/\\t/g'
}

umask 077
cat > "$CONFIG_PATH" <<EOF
{
  "identities": [
    {
      "name": "major",
      "credentials": [
        {
          "accessKey": $(printf '"%s"' "$(json_escape "$ACCESS_KEY")"),
          "secretKey": $(printf '"%s"' "$(json_escape "$SECRET_KEY")")
        }
      ],
      "actions": ["Admin", "Read", "Write", "List", "Tagging"]
    }
  ]
}
EOF
chmod 600 "$CONFIG_PATH"
if id seaweed >/dev/null 2>&1; then
  chown seaweed:seaweed "$CONFIG_PATH"
fi

exec /entrypoint.sh mini \
  -dir=/data \
  -s3 \
  -s3.port=8333 \
  -s3.config="$CONFIG_PATH" \
  -s3.region="$REGION" \
  -bucket="$BUCKET" \
  -s3.autoCreateBucket=false \
  -master.telemetry=false \
  -admin.allowInsecureBind=false \
  "$@"
