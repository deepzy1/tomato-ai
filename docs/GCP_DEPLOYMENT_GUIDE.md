# Tomato AI — Google Cloud Free-Tier (`e2-micro`) Deployment Guide

## 1. Current Account & Billing Blocker (Fix First)

When deploying under `hdeepakranganath@gmail.com`:
- `sonorous-device-5z908` is a restricted folder-managed project (`parent.type=folder`) where your account lacks `serviceusage.services.enable` (`PERMISSION_DENIED`) and `resourcemanager.projects.getIamPolicy` permissions.
- Your personal project `arctic-hybrid-474511-j3` (**My First Project**) currently has **`billingEnabled = False`** because billing accounts `015CD4-8EB576-B2E829` and `019B32-26BB58-160123` are closed (`OPEN = False`).

### How to Unblock in Google Cloud Console (2 Minutes)
1. Open **Billing** in Google Cloud Console: https://console.cloud.google.com/billing
2. Reopen billing account `015CD4-8EB576-B2E829` (or create a new billing account / activate Free Trial) and link it to **`arctic-hybrid-474511-j3`** (*My First Project*), **or** create a new project with an active billing account.
3. Set a **$1–$5 billing budget alert** in **Billing → Budgets & alerts** so you get notified before any accidental spend.

---

## 2. Deployed Tech Stack & Persistence

Deploying via Docker Compose on an **Always Free `e2-micro`** VM runs the exact 5-container stack from [docker-compose.yml](../docker-compose.yml):

| Container | Technology | Port | Persistent Storage |
|---|---|---|---|
| `frontend` | Nginx 1.27 + React 18 / Vite / Tailwind | `3000 -> 80` | Stateless (proxies `/v1/`, `/api/`, `/health` to `backend` with SSE `proxy_buffering off`) |
| `backend` | Python 3.12 + FastAPI + Uvicorn | `8000 -> 8000` | Stateless (runs `alembic upgrade head` & `python -m app.db.seed` on startup) |
| `worker` | Python 3.12 (`app.worker.main`) | — | Stateless (reads Redis Streams `tomato:traces` & `tomato:eval_jobs`, writes to Postgres) |
| `postgres` | PostgreSQL 16 + `pgvector` | `5432` (internal/local) | **Permanent** via Docker volume `tomato_pg_data` on the VM boot disk |
| `redis` | Redis 7 Alpine | `6379` (internal/local) | **Permanent** via Docker volume `tomato_redis_data` on the VM boot disk |

> **Persistence Rule:** Postgres and Redis data survive container restarts, rebuilds, and VM reboots. Data is only deleted if you run `docker compose down -v` or delete the VM (`gcloud compute instances delete`).

---

## 3. Always-Free GCP Limits (`e2-micro`)

To stay within Google Cloud's **Always Free** tier:
- **Machine Type:** `e2-micro` (1 instance/month)
- **Eligible Regions ONLY:** `us-central1` (Iowa), `us-west1` (Oregon), or `us-east1` (South Carolina)
- **Disk:** Up to `30 GB` `pd-standard` persistent disk
- **Network Egress:** `1 GB/month` from North America to non-Google destinations
- **Note:** Ephemeral/static external IPv4 addresses may incur a minor hourly charge (~$0.005/hr) unless covered by Free Trial credits—delete the VM when finished testing.

---

## 4. Step-by-Step Deployment Commands

Replace `PROJECT_ID` (e.g. `arctic-hybrid-474511-j3`) once billing is active.

### Step 1 — Set Project & Enable Compute Engine API
```bash
export PROJECT_ID="arctic-hybrid-474511-j3"
gcloud config set account hdeepakranganath@gmail.com
gcloud config set project "$PROJECT_ID"
gcloud services enable compute.googleapis.com --project="$PROJECT_ID"
```

### Step 2 — Create `e2-micro` VM & Firewall Rule
```bash
gcloud compute instances create tomato-ai-vm \
  --project="$PROJECT_ID" \
  --zone=us-central1-a \
  --machine-type=e2-micro \
  --boot-disk-size=30GB \
  --boot-disk-type=pd-standard \
  --image-family=ubuntu-2404-lts-amd64 \
  --image-project=ubuntu-os-cloud \
  --tags=tomato-web

gcloud compute firewall-rules create allow-tomato-web \
  --project="$PROJECT_ID" \
  --allow=tcp:3000,tcp:8000 \
  --target-tags=tomato-web \
  --source-ranges=0.0.0.0/0
```

### Step 3 — SSH In, Add 2 GB Swap, & Install Docker
```bash
gcloud compute ssh tomato-ai-vm --project="$PROJECT_ID" --zone=us-central1-a
```
Inside the VM:
```bash
# 2 GB swap prevents OOM on 1 GB RAM during frontend npm build
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

# Install Docker + Compose plugin
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
newgrp docker
```

### Step 4 — Upload Codebase (Fast Tarball) & Configure `.env`
From your **local machine** (excludes `.venv`, `node_modules`, and `.git` for fast upload):
```bash
tar --exclude='backend/.venv' \
    --exclude='frontend/node_modules' \
    --exclude='.git' \
    --exclude='**/__pycache__' \
    -czf /tmp/tomato-ai.tar.gz -C /home/deepak/Music/ai_job_india tomato-ai

gcloud compute scp /tmp/tomato-ai.tar.gz tomato-ai-vm:~/tomato-ai.tar.gz \
  --project="$PROJECT_ID" --zone=us-central1-a
```
Inside the VM:
```bash
tar -xzf ~/tomato-ai.tar.gz -C ~
cd ~/tomato-ai
# Verify .env has GEMINI_API_KEY / OPENROUTER_API_KEY / ENABLE_EVAL_TEST_HOOKS=true
ls -la .env
```

### Step 5 — Build & Start All 5 Containers
Inside the VM (`~/tomato-ai`):
```bash
docker compose up --build -d
docker compose ps
docker compose logs -f backend
```

### Step 6 — Get Public URLs & Verify
From your local machine:
```bash
VM_IP=$(gcloud compute instances describe tomato-ai-vm \
  --project="$PROJECT_ID" --zone=us-central1-a \
  --format='get(networkInterfaces[0].accessConfigs[0].natIP)')

echo "Admin UI:  http://${VM_IP}:3000"
echo "Gateway:   http://${VM_IP}:8000"
echo "Health:    http://${VM_IP}:8000/health"

curl -fsS "http://${VM_IP}:8000/health"
```
Run the eval verification script against the live cloud URL:
```bash
cd /home/deepak/Music/ai_job_india/tomato-ai/backend
.venv/bin/python scripts/verify_eval_hooks.py --base-url "http://${VM_IP}:8000"
```

---

## 5. Where to Control Everything in Google Cloud Console

- **VM Instances (Start / Stop / Reset / SSH / Serial Logs / External IP):**
  - Console: **Compute Engine → VM instances** (`https://console.cloud.google.com/compute/instances?project=PROJECT_ID`)
- **Open/Restrict Ports (`3000`, `8000`):**
  - Console: **VPC network → Firewall** (`https://console.cloud.google.com/networking/firewalls/list?project=PROJECT_ID`)
- **Postgres Disk Backups / Snapshots:**
  - Console: **Compute Engine → Storage → Disks / Snapshots** (`https://console.cloud.google.com/compute/disks?project=PROJECT_ID`)
- **Billing & Cost Alerts:**
  - Console: **Billing → Overview / Budgets & alerts** (`https://console.cloud.google.com/billing`)

---

## 6. Common Operations & Cleanup

- **Restart containers without losing Postgres data:**
  ```bash
  docker compose restart
  ```
- **Check Postgres / Redis inside VM:**
  ```bash
  docker compose exec postgres psql -U tomato -d tomato_ai -c "SELECT count(*) FROM teams;"
  docker compose exec redis redis-cli ping
  ```
- **Stop VM when idle (pauses compute, keeps disk & Postgres data):**
  ```bash
  gcloud compute instances stop tomato-ai-vm --project="$PROJECT_ID" --zone=us-central1-a
  ```
- **Delete everything when done testing:**
  ```bash
  gcloud compute instances delete tomato-ai-vm --project="$PROJECT_ID" --zone=us-central1-a --quiet
  gcloud compute firewall-rules delete allow-tomato-web --project="$PROJECT_ID" --quiet
  ```
