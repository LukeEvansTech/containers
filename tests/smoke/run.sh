#!/usr/bin/env bash
# Deploy a certificate from a built image to a stub device, then check what the device holds.
# Usage: tests/smoke/run.sh <app> <image>
set -euo pipefail

app=$1
image=$2
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
net="smoke-$app-$$"

cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then docker logs "$net" 2>&1 | tail -40 || true; fi
    docker rm -f "$net" >/dev/null 2>&1 || true
    docker network rm "$net" >/dev/null 2>&1 || true
    rm -rf "$work"
}
trap cleanup EXIT

mkdir "$work/certs" "$work/state"
for name in old new; do
    openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=$name.example.com" \
        -keyout "$work/certs/$name.key" -out "$work/certs/$name.pem" 2>/dev/null
done
ssh-keygen -q -t rsa -b 2048 -N "" -f "$work/certs/ssh_host"
# The deployers run as nobody and read these through a bind mount.
chmod -R a+rX "$work/certs"
chmod a+r "$work/certs"/*

docker network create "$net" >/dev/null
docker run -d --name "$net" --network "$net" --network-alias device \
    -v "$here:/smoke:ro" -v "$work/certs:/certs:ro" -v "$work/state:/state" \
    python:3.14-slim sh -c "pip install -q -r /smoke/requirements.txt && exec python -u /smoke/$app.py" >/dev/null
for _ in $(seq 60); do
    if [ -f "$work/state/ready" ]; then break; fi
    sleep 1
done
test -f "$work/state/ready"

deploy() {
    local password=$1
    shift
    local cmd
    case "$app" in
    apc-deployer)
        cmd=(python3 /app/scripts/apc_updater.py --hostname device --username apc --password "$password"
            --fingerprint "$(ssh-keygen -lf "$work/certs/ssh_host.pub" | cut -d' ' -f2 | sed 's/^SHA256://')"
            --key-file /certs/new.key --cert-file /certs/new.pem)
        ;;
    brother-deployer)
        # --http: the tool verifies TLS, and the stub's certificate has no trusted issuer.
        cmd=(brother-cert --http --hostname device --password "$password"
            --keyfile /certs/new.key --certfile /certs/new.pem)
        ;;
    onyx-deployer)
        cmd=(--hostname device --username admin --password "$password"
            --key-file /certs/new.key --cert-file /certs/new.pem)
        ;;
    *)
        echo "no smoke test for $app" >&2
        return 64
        ;;
    esac
    docker run --rm --platform linux/amd64 --network "$net" -v "$work/certs:/certs:ro" "$image" "${cmd[@]}" "$@"
}

echo "== wrong password: must fail and change nothing"
status=0
deploy wrong || status=$?
if [ "$status" -eq 0 ] || [ "$status" -ge 64 ] || [ -e "$work/state/active.pem" ]; then
    echo "FAIL: exit $status with a wrong password" >&2
    exit 1
fi

if [ "$app" = onyx-deployer ]; then
    echo "== rejected key import: must fail and log the status, not the command"
    status=0
    deploy secret --cert-name rejected --debug >"$work/rejected.log" 2>&1 || status=$?
    if grep -qF -e "PRIVATE KEY" -f <(grep -v -e "-----" "$work/certs/new.key") "$work/rejected.log"; then
        echo "FAIL: the output contains the text of the key command" >&2
        exit 1
    fi
    if [ "$status" -ne 2 ] || [ -e "$work/state/active.pem" ] ||
        ! grep -qF "Executing command: private key import" "$work/rejected.log" ||
        ! grep -qF "Failed to import private key: status ERROR" "$work/rejected.log"; then
        cat "$work/rejected.log" >&2
        echo "FAIL: exit $status with a rejected key import" >&2
        exit 1
    fi
fi

echo "== right password: the device must end up serving the new certificate"
deploy secret
diff <(openssl x509 -noout -fingerprint -sha256 -in "$work/state/active.pem") \
    <(openssl x509 -noout -fingerprint -sha256 -in "$work/certs/new.pem")
echo "OK: $app"
