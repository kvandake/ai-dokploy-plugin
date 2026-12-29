---
name: deploy
description: Deploy or redeploy a specific application or Compose service through Dokploy and verify its rollout. Use when Dokploy is the deployment target.
---

1. Resolve the project and environment with project-all. Check application-one or compose-one for the configured source, branch or image and destination. Compare with the requested revision. Stop on a mismatch or ambiguous production target.
2. Check deployment-all or deployment-allByCompose for an active or already successful matching rollout, especially after a push with automatic deployment. Record the previous working revision if available.
3. Only for an authorized rollout, use the matching application-deploy or compose-deploy tool once. If a request times out, inspect history before considering any retry. Follow the specific new deployment ID to a terminal state or report that it remains pending.
4. Verify the served revision and a safe health check when available. Report target, deployment ID, status and evidence, including anything unverified. A queued job alone does not establish success. Rollback or migration requires its own authorization.
