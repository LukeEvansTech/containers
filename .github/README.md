# CI/CD Setup & Usage

This repository uses GitHub Actions to automatically build and push container images to GitHub Container Registry (GHCR).

## GitHub Container Registry

**Good news**: GHCR is automatically available for your GitHub account! No separate setup required.

Your containers will be published to: `ghcr.io/lukeevanstech/<app-name>`

## Initial Repository Setup

### 1. Enable Package Permissions

Keep the default workflow permissions read-only. The build job in
`build-and-push.yaml` requests `packages: write` for publishing with `GITHUB_TOKEN`
and the ID token and attestation permissions it needs for provenance.
For an existing package, check that its Actions access allows this repository to publish.

### 2. Configure Package Visibility (Optional)

By default, packages are private. To make them public:

1. After first build, go to: <https://github.com/users/LukeEvansTech/packages>
2. Click on your container package
3. Go to **Package settings**
4. Under **Danger Zone** → Change visibility to **Public**

## How the CI/CD Works

### Automatic Builds

The build workflow handles these events.

- **Push to main** - Builds and pushes changed apps with `latest` tag
- **Open a PR** - Builds (but doesn't push) for testing
- **Manual run** - Builds the selected app or detects changed apps

### Change Detection

The workflow only builds apps that have changed:

```text
apps/
├── onyx-deployer/      # Changed → builds
├── brother-deployer/   # No changes → skips
└── apc-deployer/       # No changes → skips
```

### Manual Builds

Trigger builds manually from GitHub Actions:

1. Go to: <https://github.com/LukeEvansTech/containers/actions/workflows/build-and-push.yaml>
2. Click **Run workflow**
3. Optionally specify which app to build (or leave empty for changed apps)

## Using Built Containers

### In Kubernetes

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: cert-deploy
spec:
  restartPolicy: Never
  containers:
    - name: deploy
      image: ghcr.io/lukeevanstech/onyx-deployer:latest
      args: ["--help"]
      # Or pin to digest for immutability:
      # image: ghcr.io/lukeevanstech/onyx-deployer:latest@sha256:abc123...
```

### In Docker

```bash
docker pull ghcr.io/lukeevanstech/onyx-deployer:latest
docker run --rm ghcr.io/lukeevanstech/onyx-deployer:latest --help
```

### With Docker Compose

```yaml
services:
  cert-deploy:
    image: ghcr.io/lukeevanstech/onyx-deployer:latest
    command: ["--help"]
```

## Local Development

### Authenticate Docker to GHCR

```bash
# Create a personal access token (classic) with `read:packages` scope
# https://github.com/settings/tokens

# Login to GHCR
echo $GITHUB_TOKEN | docker login ghcr.io -u lukeevanstech --password-stdin
```

### Build Locally

```bash
cd apps/onyx-deployer
docker build --platform linux/amd64 -t ghcr.io/lukeevanstech/onyx-deployer:dev .
```

### Push Manually (if needed)

Use a token with `write:packages` and access to the package for a manual push.

```bash
docker push ghcr.io/lukeevanstech/onyx-deployer:dev
```

## Image Tags

A build on `main` publishes `latest`, `main-<sha>` and the exact value of the app's
`VERSION` file when present. A manual build on another branch uses that branch's
name for the SHA tag and can also publish the app version. Pull requests build
locally with a `pr-<number>` tag and publish nothing.

## Features

### Architecture

The publishing workflow builds for `linux/amd64` with layer caching disabled.

### Attestations

All images include:

- **Provenance attestations** - Verifiable build information
- **SBOM** - Software Bill of Materials

Verify attestations:

```bash
gh attestation verify oci://ghcr.io/lukeevanstech/apc-deployer:latest --repo LukeEvansTech/containers
```

## Troubleshooting

### Build Failed: "Permission denied"

Check the build job permissions and the package’s Actions access for this repository (step 1).

### Can't Pull Image: "access denied"

**Fix 1**: Make package public (see step 2 above)

**Fix 2**: Authenticate with GitHub token:

```bash
echo $GITHUB_TOKEN | docker login ghcr.io -u lukeevanstech --password-stdin
```

### Build Skipped: "No changes detected"

This is normal! The workflow only builds apps that have changed files.

To force a build:

- Use manual workflow dispatch
- Modify a file in the app directory

## Advanced: Creating Releases

Change `apps/onyx-deployer/VERSION` in the same pull request as the app update.
When it merges to `main`, check the build summary for the version tag and image digest.
A later build with the same version can move that tag. Pushing a Git tag alone skips this workflow.

## Monitoring Builds

View build status:

- **Actions tab**: <https://github.com/LukeEvansTech/containers/actions>
- **Packages**: <https://github.com/users/LukeEvansTech/packages>

Each build shows:

- ✅ Build status
- 📦 Image digest
- 🏷️ Tags created
- 🔍 Attestations
