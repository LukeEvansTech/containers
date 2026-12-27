# APC NMC Certificate Deployer

Container for deploying SSL certificates to APC Network Management Cards (NMC) via SSH using the [apc-p15-tool](https://github.com/gregtwallace/apc-p15-tool).

## Supported Devices

- APC UPS with Network Management Cards
- Supports both modern and legacy APC devices with cryptlib SSH

## Features

- Automated certificate deployment via apc-p15-tool
- Support for legacy APC devices with `--insecurecipher` flag
- Non-root container execution (runs as nobody:nobody)
- Pre-installed kubectl for Kubernetes integration
- Detailed logging and error reporting

## Standalone example inputs

The example passes these four values to a shell in the container. It expands them
into the arguments required by the Python script. Use `--insecure-cipher` only for
a legacy device that needs it.

| Variable              | Required | Description                                                                     |
| --------------------- | -------- | ------------------------------------------------------------------------------- |
| `APC_HOSTNAME`        | Yes      | APC NMC hostname or IP address                                                  |
| `APC_USERNAME`        | Yes      | APC admin username                                                              |
| `APC_PASSWORD`        | Yes      | APC admin password                                                              |
| `APC_FINGERPRINT`     | Yes      | SSH host key fingerprint: SHA256 in base64 or hex, without the `SHA256:` prefix |

## Usage

### Standalone

Place `cert.pem` and `key.pem` in a dedicated `certs` directory under the current
directory. Allow the image user (UID 65534) to read both files. Set the connection
values below for the device.

```bash
docker run --rm \
  -e APC_HOSTNAME="10.0.0.1" \
  -e APC_USERNAME="apc" \
  -e APC_PASSWORD="password" \
  -e APC_FINGERPRINT="xxx..." \
  -v "$PWD/certs:/certs:ro" \
  ghcr.io/lukeevanstech/apc-deployer:latest \
  /bin/sh -c 'exec python3 /app/scripts/apc_updater.py \
    --hostname "$APC_HOSTNAME" \
    --username "$APC_USERNAME" \
    --password "$APC_PASSWORD" \
    --fingerprint "$APC_FINGERPRINT" \
    --cert-file /certs/cert.pem \
    --key-file /certs/key.pem'
```

Add `--debug` to see the tool's full output. The password, key and certificate blocks and long
runs of base64 or hex are replaced with `[hidden]` in it. Without `--debug` the log holds the
installation result and the tool's return code. An installation can succeed even if the
subsequent Web UI check fails.

### With Cert Warden

A post-processing wrapper must write the PEM inputs to protected files and pass
their mounted paths as shown above. The script reads certificate data from files.

### Kubernetes Job

See the talos-cluster repository for complete Kubernetes Job examples that use this container with ExternalSecrets for credential management.

## Getting SSH Fingerprint

For legacy APC devices with cryptlib SSH:

```bash
ssh -o KexAlgorithms=+diffie-hellman-group1-sha1,diffie-hellman-group14-sha1 \
    -o HostKeyAlgorithms=+ssh-rsa \
    -o PubkeyAcceptedAlgorithms=+ssh-rsa \
    -v apc@<APC_IP> exit 2>&1 | grep "Server host key"
```

## Building

```bash
docker build -t ghcr.io/lukeevanstech/apc-deployer:latest .
docker push ghcr.io/lukeevanstech/apc-deployer:latest
```

## Image Size

Approximately 120-130MB

## Security

- Runs as non-root user (nobody:nobody)
- Multi-stage build for minimal attack surface
- No unnecessary packages installed
- Uses official Python Alpine base image

## Credits

- [apc-p15-tool](https://github.com/gregtwallace/apc-p15-tool) by Greg Wallace
- Certificate deployment pattern from Cert Warden documentation

## License

GPL-2.0
