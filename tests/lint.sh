#!/usr/bin/env bash
# Static checks: Compose, shell, and rules that the realm files must keep.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
yq_image=docker.io/mikefarah/yq:4.55.1@sha256:fa87b3ad7c976c0bed64906caf15d7038da29b47d70259a613aa7694de6dc71b
shellcheck_image=docker.io/koalaman/shellcheck:v0.11.0@sha256:61862eba1fcf09a484ebcc6feea46f1782532571a34ed51fedf90dd25f925a8d

docker compose --env-file /dev/null -f docker/docker-compose.yml --profile job config --quiet
docker compose --env-file docker/.env.example -f docker/docker-compose.yml --profile job config --quiet

docker run --rm -v "$root:/mnt:ro" -w /mnt "$shellcheck_image" -x -P SCRIPTDIR \
  docker/keycloak/healthcheck.sh docker/config/entrypoint.sh scripts/*.sh tests/*.sh

for realm in master uye uye-internal; do
  docker run --rm -i "$yq_image" -o=json '.' < "docker/config/realms/$realm.yaml"
done | python3 tests/lint_realms.py

echo 'lint passed'
