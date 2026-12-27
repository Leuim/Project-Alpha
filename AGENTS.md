# Development workflow

For every change, create a new descriptive Git branch from the current main
branch before editing. Keep unrelated work intact.

Review the complete diff and run relevant tests before merging. For application
changes, run `python -m unittest -v` and, when styles change,
`npm run build:css`. Verify the affected user workflow where practical.
Correct issues and repeat checks as needed.

Merge the reviewed, verified branch into main only after checks pass. Push main
to origin and verify the local and remote branches match. Report any checks
that could not be completed.

Keep student files, local databases, and generated caches out of commits.
