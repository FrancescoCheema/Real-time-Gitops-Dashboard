# Real-time GitOps Dashboard

A Flask service turns GitHub push webhooks into Prometheus metrics, and Grafana charts push activity by author and branch. It runs locally with Docker Compose, or on Amazon EKS deployed through GitOps: GitHub Actions builds and scans the image, Terraform provisions the cluster, Helm packages the app and ArgoCD syncs every merge to the cluster.

## Architecture

```mermaid
flowchart LR
    dev[Developer push] --> gh[GitHub]
    gh -- push webhook --> app

    subgraph ci[GitHub Actions]
        test[Lint + tests] --> scan[Gitleaks + Trivy]
        scan --> ecr[Push image to ECR]
        ecr --> bump[Commit new image tag]
    end
    gh -- merge to main --> ci
    bump --> gh

    subgraph eks[Amazon EKS]
        argo[ArgoCD] -- syncs --> app[webhook-monitor pods]
        prom[Prometheus] -- scrapes /metrics --> app
        graf[Grafana] --> prom
    end
    argo -- watches argocd/ --> gh
    tf[Terraform] -. provisions .-> eks
```

## Repository layout

| Path | Contents |
| --- | --- |
| `webhook-monitor/` | Flask app and its tests |
| `Dockerfile` | Multi-stage image, non-root user, gunicorn |
| `compose.yml` | Local stack: app, Prometheus, Grafana, optional ngrok tunnel |
| `grafana/provisioning/` | Grafana data source and dashboard provisioning for local use |
| `charts/webhook-monitor/` | Helm chart: Deployment, Service, ServiceMonitor, PDB, optional Ingress, Grafana dashboard |
| `argocd/apps/` | ArgoCD Applications (app of apps): the webhook monitor and kube-prometheus-stack |
| `argocd/values/` | Environment values; CI writes the image tag here |
| `terraform/` | VPC, EKS, ECR, GitHub OIDC role for CI, ArgoCD bootstrap |
| `.github/workflows/ci.yml` | CI/CD pipeline |

## Metrics

| Metric | Labels | Meaning |
| --- | --- | --- |
| `github_push_total` | `author`, `branch` | Push events received |
| `github_webhook_rejected_total` | `reason` | Requests rejected: bad signature, unsupported event or bad payload |

Example queries: `sum by (author) (rate(github_push_total[5m]))`, `sum(increase(github_push_total[24h]))`.

## Run locally

```bash
docker compose up --build
```

- Webhook listener: http://localhost:8080 (`/healthz`, `/metrics`, `/test_push`)
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (admin / admin); the **GitHub push activity** dashboard loads automatically

To receive real webhooks, start the ngrok tunnel and point a GitHub webhook at the URL it prints:

```bash
export NGROK_AUTHTOKEN=your-token
export WEBHOOK_SECRET=a-long-random-string
docker compose --profile tunnel up --build
```

In GitHub, open **Settings → Webhooks → Add webhook**. Set the payload URL to `https://<ngrok-url>/webhook`, the content type to `application/json` and the secret to `WEBHOOK_SECRET`, and pick the **push** event.

When `WEBHOOK_SECRET` is set, the app checks GitHub's `X-Hub-Signature-256` header and rejects unsigned requests.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q webhook-monitor
ruff check webhook-monitor
```

## CI/CD pipeline

Every pull request runs these checks:

1. Ruff lint and format check, then pytest
2. Gitleaks secret scan
3. `terraform fmt`, `init` and `validate`
4. `helm lint`, then the rendered manifests and ArgoCD Applications validated with kubeconform
5. Docker build, a Trivy scan that fails on fixable HIGH or CRITICAL vulnerabilities, and a smoke test against `/healthz` and `/metrics`

A merge to `main` also runs the release job. It assumes an AWS role through GitHub OIDC (no stored keys), pushes the image to ECR tagged with the commit SHA, and commits the new tag to `argocd/values/webhook-monitor.yaml`. ArgoCD sees the commit and rolls out the new version.

## Deploy to EKS

Requirements: an AWS account, the AWS CLI, Terraform 1.6 or later, kubectl, and an S3 bucket for Terraform state.

**1. Provision the infrastructure**

```bash
cd terraform
cp backend.hcl.example backend.hcl            # set your state bucket
cp terraform.tfvars.example terraform.tfvars  # optional overrides
terraform init -backend-config=backend.hcl
terraform plan -out tfplan
terraform apply tfplan
```

This creates the VPC, the EKS cluster, the ECR repository and the GitHub OIDC role. It also installs ArgoCD and points it at `argocd/apps`.

**2. Connect GitHub Actions**

In the repository, open **Settings → Secrets and variables → Actions → Variables** and add the following from `terraform output`:

| Variable | Value |
| --- | --- |
| `AWS_ROLE_ARN` | `github_actions_role_arn` |
| `ECR_REPOSITORY_URL` | `ecr_repository_url` |
| `AWS_REGION` | `region` |

The release job only runs after these are set. If `main` is protected, allow `github-actions[bot]` to push, or change the job to open a pull request instead.

**3. Create the webhook secret**

```bash
aws eks update-kubeconfig --name gitops-dashboard --region us-west-2
kubectl create namespace gitops-dashboard
kubectl -n gitops-dashboard create secret generic webhook-secret \
  --from-literal=WEBHOOK_SECRET=a-long-random-string
```

**4. Open the UIs**

```bash
# ArgoCD (user: admin)
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d
kubectl -n argocd port-forward svc/argocd-server 8081:80

# Grafana (admin / admin, change it)
kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80
```

To receive webhooks from GitHub on EKS, enable the chart's Ingress in `argocd/values/webhook-monitor.yaml`. Only the `/webhook` path is exposed.

**5. Tear down**

```bash
terraform destroy
```

## Cost

The EKS stack costs roughly USD 0.20–0.25 per hour while it runs: the EKS control plane, two `t3.medium` nodes and one NAT gateway. That comes to about USD 150–180 a month if left running, so destroy it when you're done. Check current prices in the AWS Pricing Calculator for your region.
