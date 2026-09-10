# Authentication and permissions

## Initial supported path

The CLI invokes Azure CLI's **documented command interface**, not its private token files:

```bash
az login --tenant YOUR_TENANT_ID --allow-no-subscriptions
az account show --query tenantId --output tsv
```

Use Azure CLI 2.54 or newer so `az account get-access-token` provides `expires_on`. The package invokes the token command with the selected tenant, resource `https://api.fabric.microsoft.com`, JSON output, a 30-second process timeout, and `shell=False`. It rejects an unexpected returned tenant or a nearly expired token and never prints captured output.

On Windows, a normal Azure CLI installation must resolve `az` from PATH. The shell is not used as a fallback. Verify this path in the Windows live checklist; the package does not claim that every installation layout has been tested.

## Required access

| Operation | API-specific requirements to check |
|---|---|
| Create report | Contributor or higher workspace role; delegated `Report.ReadWrite.All` or `Item.ReadWrite.All` |
| Read/update report definition | Read and write permission on the report; `Report.ReadWrite.All` or `Item.ReadWrite.All` |
| Inspect model definition | Read and write permission on the semantic model; `SemanticModel.ReadWrite.All` or `Item.ReadWrite.All` |

Workspace access, tenant settings, licensed/capacity capabilities, and access to the selected model must all be appropriate. Obtaining a token does not prove that a specific tenant permits the workflow. The tool's online preflight checks actual access and stops on permission failures.

Both report-definition and model-definition retrieval are **non-mutating POST requests**, not GET-only operations. Definition APIs can be blocked for encrypted sensitivity labels; ordinary labels are not included in returned definitions. The workflow must fail rather than silently skip a required backup.

## Identity modes and automation boundary

Microsoft documents user, service-principal, and managed-identity support on the relevant report/model APIs, subject to item dependencies and tenant settings. This candidate's tested authentication behavior is a mocked Azure CLI command contract. A real interactive login is still a release gate.

A separately designed automation environment could preauthenticate Azure CLI using workload identity federation before using the same command interface. This requires configuring a narrowly scoped Entra application/federated credential, explicit tenant/workspace/environment restrictions, and protected approvals. **No Azure identity or live deployment workflow is provisioned here, and secretless CI deployment is not claimed as verified.**

No GitHub Actions or cloud-authenticated automation is shipped. Run tests locally without tenant credentials, and never execute untrusted contribution code in an authenticated deployment environment.

## Official references

- [Azure CLI token command](https://learn.microsoft.com/en-us/cli/azure/account#az-account-get-access-token)
- [Create report](https://learn.microsoft.com/en-us/rest/api/fabric/report/items/create-report)
- [Get report definition](https://learn.microsoft.com/en-us/rest/api/fabric/report/items/get-report-definition)
- [Get model definition](https://learn.microsoft.com/en-us/rest/api/fabric/semanticmodel/items/get-semantic-model-definition)
- [Fabric identity support](https://learn.microsoft.com/en-us/rest/api/fabric/articles/identity-support)

Reviewed 2026-09-10. Recheck Microsoft documentation and tenant policy before changing the supported identity matrix.
