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
if [ "$app" = onyx-deployer ]; then
    # Keep a matching leaf and key outside the test CA for the final read checks.
    cp "$work/certs/new.pem" "$work/certs/untrusted.pem"
    # Issue both certificates from one CA, for the name the deployer connects to.
    printf '%s\n' "basicConstraints=critical,CA:TRUE" "keyUsage=critical,keyCertSign,cRLSign" \
        "subjectKeyIdentifier=hash" >"$work/ca.ext"
    printf '%s\n' "subjectAltName=DNS:device" "subjectKeyIdentifier=hash" \
        "authorityKeyIdentifier=keyid" >"$work/device.ext"
    # The key first, in its own step: both ends of the pipe read it.
    openssl genrsa -out "$work/ca.key" 2048 2>/dev/null
    openssl req -new -key "$work/ca.key" -subj "/CN=Smoke Test CA" |
        openssl x509 -req -days 30 -signkey "$work/ca.key" -extfile "$work/ca.ext" \
            -out "$work/certs/ca.pem" 2>/dev/null
    # Keep the initial self-signed leaf as the switch's fallback.
    cp "$work/certs/old.pem" "$work/certs/fallback.pem"
    for name in old new; do
        openssl req -new -key "$work/certs/$name.key" -subj "/CN=$name.example.com" |
            openssl x509 -req -days 30 -CA "$work/certs/ca.pem" -CAkey "$work/ca.key" -CAcreateserial \
                -CAserial "$work/ca.srl" -extfile "$work/device.ext" -out "$work/certs/$name.pem" 2>/dev/null
        cat "$work/certs/ca.pem" >>"$work/certs/$name.pem"
    done
fi
ssh-keygen -q -t rsa -b 2048 -N "" -f "$work/certs/ssh_host"
# The deployers run as nobody and read these through a bind mount.
chmod -R a+rX "$work/certs"
chmod a+r "$work/certs"/*

docker network create "$net" >/dev/null
docker run -d --name "$net" --network "$net" --network-alias device --network-alias elsewhere \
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

fingerprint() {
    openssl x509 -noout -fingerprint -sha256 -in "$work/certs/$1.pem" | cut -d= -f2
}

# Run the Onyx deployer and expect exit 2, a text in its output and a number of requests at the stub.
refused() {
    local text=$1 requests=$2
    shift 2
    local status=0 before after
    before=$(wc -l <"$work/state/requests")
    deploy secret "$@" >"$work/case.log" 2>&1 || status=$?
    after=$(wc -l <"$work/state/requests")
    if [ "$status" -ne 2 ] || [ "$((after - before))" -ne "$requests" ] ||
        ! grep -qF -e "$text" "$work/case.log"; then
        cat "$work/case.log" "$work/state/requests" >&2
        echo "FAIL: exit $status and $((after - before)) requests, expected exit 2, $requests and: $text" >&2
        exit 1
    fi
}

# Run the Onyx deployer and expect a saved certificate, no error, and this many --insecure warnings.
accepted() {
    local warnings=$1
    shift
    local status=0 explicit
    rm -f "$work/state/active.pem"
    deploy secret --quiet "$@" >"$work/case.log" 2>&1 || status=$?
    explicit=$(grep -cF -e "WARNING - --insecure selected" "$work/case.log" || true)
    if [ "$status" -ne 0 ] || [ ! -e "$work/state/active.pem" ] ||
        [ "$explicit" -ne "$warnings" ] ||
        grep -q -e "ERROR" -e "WARNING: " "$work/case.log"; then
        cat "$work/case.log" >&2
        echo "FAIL: exit $status, explicit warnings $explicit/$warnings" >&2
        exit 1
    fi
}

# The Onyx deployer wants a certificate check named on every run.
check=()
if [ "$app" = onyx-deployer ]; then check=(--insecure); fi

echo "== wrong password: must fail and change nothing"
status=0
deploy wrong "${check[@]}" || status=$?
if [ "$status" -eq 0 ] || [ "$status" -ge 64 ] || [ -e "$work/state/active.pem" ]; then
    echo "FAIL: exit $status with a wrong password" >&2
    exit 1
fi

if [ "$app" = onyx-deployer ]; then
    echo "== rejected key import: must fail and log the status, not the command"
    status=0
    deploy secret --insecure --cert-name rejected --debug >"$work/rejected.log" 2>&1 || status=$?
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

    echo "== key import with a nonstandard status or HTTP reason"
    for name in structured reason; do
        refused "Failed to import private key: no usable reply" 9 --insecure --debug --cert-name "$name"
        if grep -qF "reply-marker" "$work/case.log"; then
            echo "FAIL: unexpected reply details in the key import log" >&2
            exit 1
        fi
    done

    echo "== certificate check fails: must stop before the stub gets a request"
    refused "is not the expected one" 0 --fingerprint "$(fingerprint new)"
    # The CA bundle of the image, which the README names. It does not hold the test CA.
    refused "certificate verify failed" 0 --ca-file /etc/ssl/certs/ca-certificates.crt
    refused "certificate is not valid for" 0 --ca-file /certs/ca.pem --hostname elsewhere

    echo "== unusable options: must stop before the stub gets a request"
    refused "one of the arguments --fingerprint --ca-file --insecure is required" 0
    refused "64 hex digits" 0 --fingerprint "$(fingerprint old | cut -c 2-)"
    refused "64 hex digits" 0 --fingerprint ""
    refused "doesn't exist" 0 --ca-file /certs/missing.pem
    refused "doesn't exist" 0 --ca-file ""
    refused "Cannot use --ca-file" 0 --ca-file /certs/old.key
    refused "not allowed with argument" 0 --insecure --ca-file /certs/ca.pem
    refused "not allowed with argument" 0 --insecure --fingerprint "$(fingerprint old)"
    refused "not allowed with argument" 0 --ca-file /certs/ca.pem --fingerprint "$(fingerprint old)"

    echo "== redirect to another host, port or scheme: only the first request may arrive"
    for target in https://elsewhere https://device:8443 http://device; do
        refused "redirect to $target not followed" 1 --insecure --username "$target"
    done

    for target in https://redirect-marker@device https://redirect-marker@elsewhere 'test://device?note=redirect-marker'; do
        case "$target" in
        test:*) message="unsupported redirect scheme" ;;
        *) message="redirect with user information refused" ;;
        esac
        refused "$message" 1 --insecure --username "$target"
        if grep -qF "redirect-marker" "$work/case.log"; then
            echo "FAIL: expected only the redirect diagnostic in the log" >&2
            exit 1
        fi
    done

    # The stub redirects each command from json-login to internal-json-login, and serves the
    # new certificate once it is set. So each of these also covers the redirect and the change.
    echo "== certificate check passes, or is switched off: must deploy"
    accepted 0 --fingerprint "$(fingerprint old)"
    accepted 0 --fingerprint "$(fingerprint new | tr -d : | tr '[:upper:]' '[:lower:]')"
    echo "== renewing the active name: stop on an untrusted fallback"
    accepted 0 --ca-file /certs/ca.pem --cert-name renewal \
        --cert-file /certs/old.pem --key-file /certs/old.key
    rm "$work/state/active.pem"
    # Login and three redirected commands through deletion, then no import.
    refused "certificate verify failed" 7 --ca-file /certs/ca.pem --cert-name renewal --force-update
    test -f "$work/state/fallback"
    test ! -e "$work/state/active.pem"

    echo "== using a different name: complete the CA-checked renewal"
    accepted 0 --fingerprint "$(fingerprint fallback)" --cert-name renewal \
        --cert-file /certs/old.pem --key-file /certs/old.key
    rm "$work/state/fallback"
    accepted 0 --ca-file /certs/ca.pem --cert-name replacement
    test ! -e "$work/state/fallback"
    accepted 1 --insecure
fi

echo "== right password: the device must end up serving the new certificate"
deploy secret "${check[@]}"
diff <(openssl x509 -noout -fingerprint -sha256 -in "$work/state/active.pem") \
    <(openssl x509 -noout -fingerprint -sha256 -in "$work/certs/new.pem")
if [ "$app" = onyx-deployer ]; then
    echo "== CA check after activation: an untrusted replacement must fail"
    # Login and five redirected commands up through activation reach the stub.
    for mode in save read; do
        opts=()
        if [ "$mode" = read ]; then opts+=(--no-save); fi
        rm -f "$work/state/active.pem"
        refused "certificate verify failed" 11 --ca-file /certs/ca.pem \
            --cert-file /certs/untrusted.pem "${opts[@]}"
        if [ -e "$work/state/active.pem" ] || grep -qF "Certificate updated successfully" "$work/case.log"; then
            echo "FAIL: saved or reported an unverified replacement" >&2
            exit 1
        fi
        accepted 0 --fingerprint "$(fingerprint untrusted)"
    done
fi
echo "OK: $app"
