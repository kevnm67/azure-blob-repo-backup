The first release backs up a repository to Azure Blob Storage from GitHub Actions.

- Mirror the files, or upload a git bundle with every branch and tag.
- Sign in with `azure/login` (OpenID Connect) or pass a SAS token.
- The `.git` directory is never uploaded as files, and deleting extra blobs is off unless you turn it on.
