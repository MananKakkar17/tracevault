# Running TraceVault on Kubernetes (local)

This is optional and for learning: the free Render setup in [deploy.md](deploy.md) is how the
app is actually hosted. The files are in `infra/k8s`.

**Tested here:** the manifests render with `kubectl kustomize`, an automatic test checks their
safety rules and that every setting they name exists in the app, and the image was run with the
same restrictions Kubernetes applies (non-root user, read-only filesystem, no extra powers,
512 MB cap).
**Not tested here:** applying them to a live cluster, because none was running. The first real
`apply` is the check, and the steps below say what to look at if something is off.

## What Kubernetes does, in plain words

You describe the state you want ("one copy of this container, with this much memory, that is
healthy when this address answers") and Kubernetes keeps it true. If the container dies it starts
another. When you ship a new version it starts the new copy, waits until it is ready, and only
then stops the old one.

| Word | Meaning here |
|---|---|
| Pod | The running container (one copy of the app) |
| Deployment | The rule "keep one pod running, and replace it safely on an update" (`deployment.yaml`) |
| Service | A stable address in front of the pods (`service.yaml`) |
| ConfigMap | Settings that are not secret (`configmap.yaml`) |
| Secret | Passwords and keys (created by `create-secret.ps1`, never stored in git) |
| Probe | A question Kubernetes asks the app: still alive? ready for traffic? |
| Namespace | A folder that keeps these objects together (`tracevault`) |

## What the files set, and why

- **Not root, nothing extra.** The container runs as user 10001, cannot gain powers, cannot write
  to its own filesystem (only to a small `/tmp`), and drops every Linux capability. If an attacker
  got into the app, there is little they could change.
- **512 MB memory limit** to match the free host; it used about 316 MB in testing.
- **Three probes.** *Startup* waits up to 2.5 minutes while the search model loads. *Readiness*
  asks `/api/ready` (database and index) and stops sending visitors if one is down. *Liveness*
  asks only `/api/health`, so a database outage does not make Kubernetes restart a healthy app.
- **One copy only.** Sign-in and question limits are counted in the server's memory. Two copies
  would count separately, so a person could get double. To run more than one, move the counters
  into Redis or Postgres first.
- **Rolling update with no gap** (`maxUnavailable: 0`): the old copy serves until the new one is ready.

## Steps (Docker Desktop's built-in Kubernetes)

1. In Docker Desktop: Settings, Kubernetes, **Enable Kubernetes**, Apply. Wait for the green light.
   Check: `kubectl config current-context` says `docker-desktop`.
2. Start the databases the app needs (they stay in docker-compose, outside the cluster):

   ```powershell
   docker compose up -d --wait
   ```

3. Build the image where Kubernetes can see it (Docker Desktop shares its images):

   ```powershell
   docker build -t tracevault:local .
   ```

4. Create the namespace and the app, then the secret:

   ```powershell
   kubectl apply -k infra/k8s
   powershell -File infra/k8s/create-secret.ps1
   ```

   The pod fails to start until the secret exists; it starts by itself once it does.
5. Watch it start, then open it:

   ```powershell
   kubectl get pods -n tracevault --watch
   kubectl port-forward -n tracevault service/tracevault 8080:80
   ```

   Open <http://localhost:8080>. (`COOKIE_SECURE` is `false` in the ConfigMap because a local
   port-forward is plain http.)

## Useful commands

```powershell
kubectl logs -n tracevault deployment/tracevault        # the JSON log lines
kubectl describe pod -n tracevault -l app.kubernetes.io/name=tracevault   # why it will not start
kubectl rollout restart -n tracevault deployment/tracevault   # restart after changing the secret
kubectl rollout undo -n tracevault deployment/tracevault      # go back to the previous version
kubectl delete namespace tracevault                     # remove everything
```

## If something is off

| Sign | Likely cause |
|---|---|
| `ImagePullBackOff` | The image `tracevault:local` was not built, or the cluster cannot see your local images (kind and minikube need `kind load docker-image` or `minikube image load`) |
| `CreateContainerConfigError` | The secret does not exist yet |
| Pod restarts, log says it cannot connect | Docker Desktop only: the databases are not running, or `host.docker.internal` is not reachable; change the addresses in `configmap.yaml` |
| Pod is `Running` but never `Ready` | `/api/ready` fails: read its message with `kubectl exec` or check the database and index |
| `OOMKilled` | The 512 MB limit was hit; read the memory figure on the Admin System panel |

## Optional extras (`infra/k8s/optional`)

- `ingress.yaml`: a public address through an ingress controller (then set `PROXY_HOPS` to 1).
- `networkpolicy.yaml`: only lets the web port in and only lets the app call DNS, the databases and https.
