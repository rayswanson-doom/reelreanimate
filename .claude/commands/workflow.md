---
description: Explain or drive the job state machine for a project
argument-hint: "[project-id]"
---

Show where the project is in new -> analyzing -> styling -> planning -> plan_review -> producing -> critiquing -> done, from `projects/<id>/job.json` (stage, failed, needs, pipeline). Explain what the server will do next and what the user must provide. For actions use the HTTP API (`/api/projects/<id>/approve|retry|resume|accept|cancel`) rather than editing job.json.
