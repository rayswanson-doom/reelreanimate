---
description: Prepare and publish a release
argument-hint: "[version]"
---

Bump `VERSION` in src/paths.py, run all tests, update CHANGELOG, commit, tag `v<version>` and push; the windows-latest workflow builds `dist/ReelReanimate` and uploads the artifact. Check licence notices are bundled. Never force-push.
