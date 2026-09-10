# Security policy

## Status

Version 0.1.0rc1 is a release candidate for development/test workspaces. It is not certified for production or multi-tenant deployment. No response-time or commercial support SLA is offered.

## Reporting a vulnerability

Use the repository's **Security → Report a vulnerability** option when private vulnerability reporting is enabled. If that option is unavailable, contact the maintainer through a privately agreed channel; a public issue should contain only a request to establish a private channel, not exploit details or sensitive evidence.

Never attach bearer tokens, account caches, client secrets, full report/model definitions from a tenant, private plan files, or run journals. Provide a synthetic reproduction, affected version/SHA, expected versus observed behavior, and a minimal description of the safety boundary crossed.

The maintainer must enable private reporting and push protection where available before promoting a release. The existence of this document does not enable those settings.

## Immediate precautions

Revoke exposed credentials first. Removing them from the current tree does not invalidate them or remove historical copies. Stop new deployment attempts after an uncertain write, retain the private journal, and inspect/reconcile the remote operation. Do not delete a lock until no related process is running.

See [the threat model](docs/SECURITY_MODEL.md) and [recovery procedures](docs/OPERATIONS.md).
