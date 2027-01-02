#!/usr/bin/env bash
set -euo pipefail

# Run from api/v1/permission on a disposable Linux runner only.
if [[ ${RUNNER_ENVIRONMENT:-} != github-hosted || ${GITHUB_EVENT_NAME:-} != pull_request ||
      ${DOTNET_ENVIRONMENT:-} != Development ||
      ${Ports__Rest:-} != 8085 || ${Ports__Grpc:-} != 9085 ||
      ${Jwt__Issuer:-} != kaditsm-ci || ${Jwt__Audience:-} != kaditsm-api ||
      ${Jwt__JwksUrl:-} != http://127.0.0.1:18080/.well-known/jwks.json ||
      $SpiceDb__Endpoint != 127.0.0.1:50051 ||
      $ConnectionStrings__Permission != 'Host=127.0.0.1;Database=ci;Username=ci;Password=ci' ]]; then
  echo 'Expected a hosted PR runner with the CI host, loopback test issuer, database and SpiceDB.' >&2
  exit 1
fi

spicedb=authzed/spicedb@sha256:9ea6df2d3cca23ed63aa7205639cf6babaaf1dc9a264ffb1f50c6455658fd6ba
zed=authzed/zed@sha256:075810514ce2b5b494240b8015dd1ee686b47c00e238a5925eaf5f5fe3c8d02e
docker pull "$zed"
container=$(docker run -d -p 127.0.0.1:50051:50051 "$spicedb" serve \
  --datastore-engine=memory --grpc-preshared-key="$SpiceDb__Token")
cleanup() {
  if [[ -n ${host_pid:-} ]]; then
    kill "$host_pid" 2>/dev/null || true
  fi
  docker rm -f "$container" >/dev/null
}
trap cleanup EXIT

# Apply the same schema used by the local permission service.
export ZED_TOKEN="$SpiceDb__Token"
for attempt in {1..20}; do
  if docker run --rm --network host -e ZED_TOKEN \
    -v "$GITHUB_WORKSPACE/schema/schema.zed:/schema.zed:ro" "$zed" \
    schema write /schema.zed --endpoint "$SpiceDb__Endpoint" --insecure; then
    break
  fi
  if (( attempt == 20 )); then exit 1; fi
  sleep 1
done

dotnet tool install dotnet-ef --version 10.0.13 --tool-path "$RUNNER_TEMP/ef"
"$RUNNER_TEMP/ef/dotnet-ef" database update --no-build --configuration Release \
  --project src/Adapters.Postgres --startup-project src/Host
dotnet src/Host/bin/Release/net10.0/PermissionService.Host.dll &
host_pid=$!
curl --fail --silent --show-error --retry 20 --retry-delay 1 --retry-connrefused \
  --max-time 5 "http://localhost:$Ports__Rest/health"
dotnet test PermissionService.slnx --configuration Release --no-build
