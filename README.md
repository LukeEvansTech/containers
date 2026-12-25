# Containers

Container images for home infrastructure certificate management

![GitHub Repo stars](https://img.shields.io/github/stars/LukeEvansTech/containers?style=for-the-badge)
![GitHub Workflow Status](https://img.shields.io/github/actions/workflow/status/LukeEvansTech/containers/build-and-push.yaml?branch=main&style=for-the-badge&label=Build)

Welcome to my container images! These are purpose-built containers for automated certificate
deployment to various hardware devices, designed to work with
[Cert Warden](https://www.certwarden.com/) post-processing.

## Available Containers

| Container                                     | Description                                                                                                                | Architectures |
| --------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- | ------------- |
| [apc-deployer](./apps/apc-deployer)           | Deploy certificates to APC Network Management Cards via SSH ([apc-p15-tool](https://github.com/gregtwallace/apc-p15-tool)) | `linux/amd64` |
| [brother-deployer](./apps/brother-deployer)   | Deploy certificates to Brother network printers ([brother-cert](https://github.com/gregtwallace/brother-cert))             | `linux/amd64` |
| [logstash-sentinel](./apps/logstash-sentinel) | Logstash with the Microsoft Sentinel output plugin baked in                                                                | `linux/amd64` |
| [onyx-deployer](./apps/onyx-deployer)         | Deploy certificates to NVIDIA Onyx switches via the JSON API                                                               | `linux/amd64` |
| [rex](./apps/rex)                             | Rex terminal session server with a small shell toolset                                                                     | `linux/amd64` |

> **Moved:** `supermicro-ipmi-cert` graduated to its own repository on 2026-08-02 —
> [LukeEvansTech/supermicro-ipmi-cert](https://github.com/LukeEvansTech/supermicro-ipmi-cert).
> The published image path (`ghcr.io/lukeevanstech/supermicro-ipmi-cert`) is unchanged.

## Mission Statement

This repository provides specialized post-processing containers for
[Cert Warden](https://www.certwarden.com/), enabling automated certificate deployment to
hardware devices that don't have native certificate management integrations.

Each container:

- Accepts certificate data via environment variables
- Authenticates to the target device
- Deploys the certificate securely
- Reports success/failure for monitoring

## Usage with Cert Warden

These containers are designed to run as
[Cert Warden post-processing binaries](https://www.certwarden.com/docs/using_certificates/post_process_bin/).
Configure them in Cert Warden's certificate settings:

1. Build and push the container to your registry
2. In Cert Warden, configure post-processing for a certificate
3. Set environment variables for device credentials and configuration
4. Cert Warden will automatically trigger the container after certificate renewal

Example configuration:

```yaml
# In Cert Warden post-processing settings
binary: /path/to/container-binary
environment_variables:
  CERTIFICATE_PEM: "{{CERTIFICATE_PEM}}"
  PRIVATE_KEY_PEM: "{{PRIVATE_KEY_PEM}}"
  DEVICE_URL: "https://ipmi.example.com"
  DEVICE_USERNAME: "ADMIN"
  DEVICE_PASSWORD_ENV: "IPMI_PASSWORD"
```

## Building Containers

Each container can be built individually:

```bash
cd apps/apc-deployer
docker build -t ghcr.io/lukeevanstech/apc-deployer:latest .
docker push ghcr.io/lukeevanstech/apc-deployer:latest
```

Run a built deployer against its stub device, which is also what CI does on a pull request:

```bash
tests/smoke/run.sh apc-deployer ghcr.io/lukeevanstech/apc-deployer:latest
```

## Contributing

Contributions are welcome! If you have additional hardware devices that need certificate management, follow this pattern:

1. Create a new directory in `apps/`
2. Include a `Dockerfile`, deployment script, and `README.md`
3. Add a stub device in `tests/smoke/<app>.py`, a `deploy` case in `tests/smoke/run.sh` and the app in `.github/workflows/smoke.yaml`
4. Test with Cert Warden
5. Submit a PR

## Credits

- Built on patterns from [home-operations/containers](https://github.com/home-operations/containers)
- Inspired by [gregtwallace/certwarden](https://github.com/gregtwallace/certwarden) post-processing plugins

## License

See [LICENSE](./LICENSE) file for details.
