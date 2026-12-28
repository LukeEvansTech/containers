# NVIDIA Onyx Switch Certificate Deployer

Container for deploying SSL certificates to NVIDIA Onyx switches via the JSON API.

## Supported Hardware

- **NVIDIA Onyx** switches running version 3.9+ with JSON API enabled
- Tested on Onyx v3.10.4606

## Usage with Cert Warden

### 1. Build and Push Container

```bash
docker build -t ghcr.io/lukeevanstech/onyx-deployer:latest .
docker push ghcr.io/lukeevanstech/onyx-deployer:latest
```

### 2. Prepare the post-processing wrapper

The image runs `python3 /app/onyx_cert_updater.py` and requires command-line arguments.
Use a separate post-processing wrapper to translate Cert Warden inputs into files and arguments.
The following names are examples for that wrapper. The image ignores these variables.

| Variable          | Required | Description                                         | Example               |
| ----------------- | -------- | --------------------------------------------------- | --------------------- |
| `CERTIFICATE_PEM` | Yes      | Certificate from Cert Warden                        | `{{CERTIFICATE_PEM}}` |
| `PRIVATE_KEY_PEM` | Yes      | Private key from Cert Warden                        | `{{PRIVATE_KEY_PEM}}` |
| `ONYX_HOSTNAME`   | Yes      | Switch hostname or IP                               | `10.0.0.1`            |
| `ONYX_USERNAME`   | Yes      | Admin username                                      | `admin`               |
| `ONYX_PASSWORD`   | Yes      | Password supplied to the wrapper                    | `<your password>`     |
| `ONYX_CERT_NAME`  | No       | Certificate name on switch (default: `custom-cert`) | `my-cert`             |
| `ONYX_NO_SAVE`    | No       | Skip saving config (default: false)                 | `false`               |

### 3. Launch the image from the wrapper

1. Write the two PEM values to separate files in a protected directory. Allow UID 65534 to read the files, mount the directory read-only at `/certs` and remove it after the run.
2. Pass the switch settings as `--hostname`, `--username` and `--password` arguments. Pass the mounted paths as `--cert-file /certs/fullchain.pem` and `--key-file /certs/privkey.pem`.
3. Pass `--cert-name` when set and add `--no-save` only when requested. Choose a certificate check as described below. The manual example shows the complete command.

### 4. Kubernetes Secret for Password

Store switch credentials securely:

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: onyx-credentials
  namespace: infrastructure
type: Opaque
stringData:
  ONYX_PASSWORD: "your-secure-password"
```

Reference the secret in the deployment that runs the wrapper.

```yaml
envFrom:
  - secretRef:
      name: onyx-credentials
```

## Manual Testing

Test the container directly. It runs as UID 65534, which needs read access to both files:

```bash
docker run --rm \
  -v /path/to/certs:/certs:ro \
  ghcr.io/lukeevanstech/onyx-deployer:latest \
  --hostname 192.168.1.100 \
  --username admin \
  --password '<your password>' \
  --cert-file /certs/fullchain.pem \
  --key-file /certs/privkey.pem \
  --cert-name custom-cert \
  --fingerprint '<SHA-256 fingerprint>'
```

Or test with the Python script directly:

```bash
python3 onyx_cert_updater.py \
  --hostname 192.168.1.100 \
  --username admin \
  --password 'your-password' \
  --cert-file /path/to/cert.pem \
  --key-file /path/to/key.pem \
  --cert-name custom-cert \
  --fingerprint '<SHA-256 fingerprint>'
```

## Checking the Switch's Certificate

Give one of these options. The check runs on every connection, before the request is sent.

| Option              | Check                                                                               | Use it for                                 |
| ------------------- | ----------------------------------------------------------------------------------- | ------------------------------------------ |
| `--ca-file PATH`    | The certificate is issued by a CA in this PEM file and is valid for `--hostname`    | Renewals                                   |
| `--fingerprint HEX` | The certificate has this SHA-256 fingerprint: 64 hex digits, with or without colons | The first deployment, self-signed switches |
| `--insecure`        | None                                                                                | A switch that cannot use the other two     |

The options exclude each other. With `--insecure` the log warns that the certificate is not
checked. Without any option the check is also skipped and the log says a later version will
require one of the three. Both messages appear even with `--quiet`.

**Renewals:** the deployer replaces the switch's certificate, so a fingerprint is only right until
the next renewal. Use `--ca-file` with the switch's hostname. Set `--hostname` to a name in the
certificate, not to an IP address that is missing from it. For a certificate from a public CA, the
image has a CA bundle at `/etc/ssl/certs/ca-certificates.crt`.

Use a different `--cert-name` from the active certificate for the first checked renewal.
The updater deletes an existing certificate of the requested name before importing its
replacement. If the switch changes to a fallback certificate at that point, the next
connection must also trust that certificate or the update stops before import.

**First deployment:** read the fingerprint of the certificate that the switch serves now, over a
connection you trust:

```bash
openssl s_client -connect switch.example.com:443 </dev/null 2>/dev/null |
  openssl x509 -noout -fingerprint -sha256 | cut -d= -f2
```

The deployer connects again after it sets the new certificate, to save the configuration and to
read the result. With `--fingerprint`, those connections accept the given fingerprint or that of the
first certificate in `--cert-file`. With `--ca-file`, the new certificate must pass the same check.

## How It Works

1. Logs in and checks the active HTTPS certificate name and the requested certificate's expiry.
2. Imports the certificate and key if the named certificate is missing or has a different expiry.
3. Activates the certificate for HTTPS. Rerun after a failed activation to reuse the import.
4. Saves the running configuration unless `--no-save` is specified, then checks the active name.

When the requested certificate is already active and the expiry matches, a normal run makes
no changes. This check does not confirm whether the configuration was saved or compare
certificate contents. Use `--force-update` to replace a certificate with the same expiry
or to repeat an incomplete key import.

## API Details

The deployer uses the Onyx JSON API:

- **Login**: `POST /admin/launch?script=rh&template=login&action=login`
- **Commands**: `POST /admin/launch?script=rh&template=json-request&action=json-login`

Key commands executed:

```text
crypto certificate name <name> public-cert pem "<PEM>"
crypto certificate name <name> private-key pem "<PEM>"
web https certificate name <name>
write memory
```

## Security Considerations

- Runs as non-root user (UID 65534)
- No certificate data persisted to disk
- The switch's certificate is checked with `--ca-file` or `--fingerprint`, and not with `--insecure`
  (see [Checking the Switch's Certificate](#checking-the-switchs-certificate))
- Redirects are followed only over HTTPS to the same host and port
- The wrapper passes credentials as arguments. Disable command tracing and restrict access to process details.

## Troubleshooting

### Login Failures

- Verify credentials are correct
- Check network connectivity to switch management interface
- Ensure the web interface is accessible

### Certificate Import Failures

- Verify certificate format (PEM)
- Ensure certificate and key match
- Check that the certificate name doesn't conflict with existing certificates

If the switch reports a missing private key, the deployer stops before reusing the
certificate. Check the key and use `--force-update` to replace the incomplete import.

### Configuration Save Failures

A failed save returns exit code 2. Check the account's privileges and available storage.
If the activation reply was lost, check which certificate is active before retrying.
Review all pending changes on the switch before retrying. `write memory` saves the entire
running configuration, including changes unrelated to HTTPS.

Rerun the command with `--retry-save` to save without importing or activating a certificate.
This requires the requested name to be active and the expiry to match. If using
`--fingerprint`, supply the fingerprint of the certificate now served by the switch.
You cannot combine `--retry-save` with `--force-update` or `--no-save`.

### Empty API Response

- The JSON API redirects from `json-login` to `internal-json-login`
- If using cURL, ensure `-L` flag is used to follow redirects
- Session cookie must be preserved across requests

### Certificate Check Failures

- `is not the expected one`: the switch serves another certificate than the one `--fingerprint` names
- `certificate verify failed`: no CA in `--ca-file` issued the certificate, or `--hostname` is not in it
- `redirect to ... not followed`: the switch redirects to another name, port or scheme. Set `--hostname`
  to the name in the message if that is the switch

## Credits

Developed for Cert Warden certificate automation on NVIDIA/Mellanox Onyx switches.

## License

GPL v2
