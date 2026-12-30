# Azure Blob Repository Backup

[![CircleCI](https://dl.circleci.com/status-badge/img/gh/kevnm67/azure-blob-repo-backup/tree/main.svg?style=svg)](https://dl.circleci.com/status-badge/redirect/gh/kevnm67/azure-blob-repo-backup/tree/main)
[![Coverage](https://qlty.sh/badges/3bef122e-c41e-4001-b52a-f47273f44e4a/coverage.svg)](https://qlty.sh/gh/kevnm67/projects/azure-blob-repo-backup)
[![Maintainability](https://qlty.sh/badges/3bef122e-c41e-4001-b52a-f47273f44e4a/maintainability.svg)](https://qlty.sh/gh/kevnm67/projects/azure-blob-repo-backup)

A GitHub Action that backs up a repository to Azure Blob Storage, signing in with OpenID Connect instead of stored keys.

## Table of Contents

- [Usage](#usage)
- [Azure setup and permissions](#azure-setup-and-permissions)
- [Inputs and outputs](#inputs-and-outputs)
- [Modes](#modes)
- [Restore](#restore)
- [Limits](#limits)
- [Testing](#testing)
- [Architecture](#architecture)
- [Credit and license](#credit-and-license)

More detail for contributors is in the [wiki](https://github.com/kevnm67/azure-blob-repo-backup/wiki), including [DevOps onboarding](https://github.com/kevnm67/azure-blob-repo-backup/wiki/DevOps-Onboarding).

## Usage

```yaml
name: Back up repository
on:
  push:
    branches: [main]
  schedule:
    - cron: "17 3 * * *"

permissions:
  contents: read
  id-token: write # for azure/login with OIDC

jobs:
  backup:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0 # needed for mode: bundle
          persist-credentials: false
      - uses: azure/login@v3
        with:
          client-id: ${{ vars.AZURE_CLIENT_ID }}
          tenant-id: ${{ vars.AZURE_TENANT_ID }}
          subscription-id: ${{ vars.AZURE_SUBSCRIPTION_ID }}
      - uses: kevnm67/azure-blob-repo-backup@v1
        with:
          account-name: mystorageaccount
          container: repo-backups
          mode: bundle
```

For a supply-chain-safe setup, pin every action to a commit SHA.

The action installs Python 3.15 itself with `actions/setup-python`, without changing your job's `python`. The runner needs `git` and `azcopy` on `PATH`; GitHub-hosted Ubuntu runners have both.

## Azure setup and permissions

| Where | What is needed |
| --- | --- |
| Workflow | `contents: read` and `id-token: write` |
| Identity | An app registration or user-assigned managed identity with a federated credential for your repository and branch or environment |
| Role | `Storage Blob Data Contributor`, scoped to the one container |
| Storage | The container must already exist. The action creates no Azure resources |

A SAS token (`sas-token`) works if you cannot use OIDC. Keep it in a secret, give it the shortest useful lifetime, and limit it to the container with read, add, create, write, delete and list.

Turn on [blob soft delete](https://learn.microsoft.com/azure/storage/blobs/soft-delete-blob-overview) or versioning on the storage account. A backup that follows the source also follows a bad push.

## Inputs and outputs

| Input | Default | Description |
| --- | --- | --- |
| `account-name` | required | Storage account name |
| `container` | required | Existing blob container |
| `destination-prefix` | `owner/repo` | Path inside the container; `/` for the root |
| `source` | `.` | Directory inside the workspace |
| `mode` | `files` | `files` or `bundle` |
| `delete-extraneous` | `false` | `files` mode: delete blobs under the prefix that are not in the source |
| `bundle-name` | `repository.bundle` | `bundle` mode: blob name |
| `sas-token` | empty | SAS token instead of the `azure/login` session |
| `endpoint` | public cloud | Blob service URL for sovereign clouds, e.g. `https://account.blob.core.usgovcloudapi.net` |

| Output | Description |
| --- | --- |
| `destination` | URL of the backup, without any token |

## Modes

| Mode | What is stored | Git history |
| --- | --- | --- |
| `files` | One blob per file in `source`, overwritten on each run | No |
| `bundle` | One [git bundle](https://git-scm.com/docs/git-bundle) with all branches and tags | Yes |

In `files` mode:

- `.git` directories are never uploaded, because `actions/checkout` can leave the workflow token in them.
- Everything else in `source` is uploaded, including untracked files. Run the action right after checkout so that build output and credential files are not there.
- Symbolic links are skipped.
- A source with no files is refused, so a missing checkout cannot empty the backup.

A bundle overwrites the previous one. Use blob versioning, or put the run number in `bundle-name`, to keep older copies.

## Restore

```bash
az storage blob download --auth-mode login --account-name mystorageaccount \
  --container-name repo-backups --name OWNER/REPO/repository.bundle --file repository.bundle
git clone --mirror repository.bundle restored.git
```

## Limits

- Issues, pull requests, releases, wikis and Git LFS objects are not backed up.
- A shallow checkout cannot be bundled: set `fetch-depth: 0`.
- A very long upload with OIDC can outlast the sign-in session.

## Testing

`make gates` runs lint and tests. The integration tests use real `azcopy` against the [Azurite](https://github.com/Azure/Azurite) emulator with a SAS token (set `AZURITE_BLOB_ENDPOINT`), and a workflow runs the action itself the same way.

Not tested against real Azure: OIDC sign-in through `azure/login`, role assignments, sovereign clouds and large repositories. Azurite is an emulator, so run it once against your own account and restore the result before you rely on it.

## Architecture

[![azure-blob-repo-backup architecture](docs/architecture/azure-blob-repo-backup-architecture-dark.svg)](docs/architecture/azure-blob-repo-backup-architecture-dark.svg)

*Click diagram to open full size.*

Source: [`docs/architecture/azure-blob-repo-backup-architecture.d2`](docs/architecture/azure-blob-repo-backup-architecture.d2).

## Credit and license

Inspired by [peter-evans/s3-backup](https://github.com/peter-evans/s3-backup) (MIT, Copyright (c) 2019 Peter Evans), which does this for S3-compatible storage. This is an independent implementation and shares no code with it. Released under the [MIT license](LICENSE).
