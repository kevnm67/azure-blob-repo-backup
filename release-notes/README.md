# Release notes

A release is described in plain language by the person who made the change. A commit list does not count.

| Rule | Detail |
| --- | --- |
| When | Your PR title is `feat`, `fix` or `perf` (or breaking, with `!`) |
| Where | A new file `release-notes/<slug>.md` in the same PR, e.g. `release-notes/123-faster-startup.md` |
| What | What changed for the person using azure-blob-repo-backup and what they must do, in sentences or bullets |
| Not | Commit subjects, commit hashes, `#` or `##` headings (`###` is fine) |

Example:

```markdown
The app now starts in half the time. Nothing to change on your side.
```

- The `Release notes` check fails a releasing PR without a note.
- The note becomes the GitHub Release body.
- Leave old notes as they are: a release takes the files added since the previous one.
