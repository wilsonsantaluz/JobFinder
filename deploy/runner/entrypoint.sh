#!/bin/bash
set -e
cd /runner
# Estado do runner (.runner/.credentials) persiste no volume /state. Token de registro só é usado no 1º uso.
mkdir -p /state
for f in .runner .credentials .credentials_rsaparams; do
  [ -f /state/$f ] && ln -sf /state/$f /runner/$f
done
if [ ! -f /state/.runner ]; then
  : "${REG_TOKEN:?primeira execução exige REG_TOKEN}"
  ./config.sh --unattended --url "$REPO_URL" --token "$REG_TOKEN" --name "${RUNNER_NAME:-jobfinder-61}" --labels jobfinder --work /work --replace
  for f in .runner .credentials .credentials_rsaparams; do [ -f /runner/$f ] && mv /runner/$f /state/$f && ln -sf /state/$f /runner/$f; done
fi
[ "$1" = "configure-only" ] && exit 0
exec ./run.sh
