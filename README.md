# AI Approval Process Portal

> **Automated, explainable document-verification system for education-loan approvals**

Students submit Aadhaar cards, marksheets, and income certificates with a loan application.
The portal reads documents via OCR, analyzes them with computer vision and AI models,
and cross-checks extracted data against the application form — delivering a decision in seconds
instead of days.

| Outcome | Meaning |
|---------|---------|
| ✅ `AUTO_VERIFIED` | All fields match, all checks pass, risk is low |
| ⚠️ `NEEDS_REVIEW` | Specific fields flagged with evidence for officer review |
| ❌ `REJECTED` | Unreadable, wrong document type, or high fraud indicators |

> **Design principle:** A human makes every rejection decision. The system assists — it never decides alone.

---

## Table of Contents

1. [Tech Stack](#tech-stack)
2. [Project Structure](#project-structure)
3. [Prerequisites](#prerequisites)
4. [Step-by-Step Setup](#step-by-step-setup)
5. [Running the Application](#running-the-application)
6. [Architecture Overview](#architecture-overview)
7. [Pipeline Stages](#pipeline-stages)
8. [API Documentation](#api-documentation)
9. [Frontend Screens](#frontend-screens)
10. [Database Schema](#database-schema)
11. [Configuration Reference](#configuration-reference)
12. [Testing](#testing)
13. [Deployment](#deployment)
14. [Troubleshooting](#troubleshooting)
15. [Contributing](#contributing)

---

## Tech Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| Frontend | React 18 + Vite + Tailwind CSS | SPA with responsive UI |
| Document Viewer | react-pdf + Konva | PDF rendering + bounding-box overlays |
| Real-time Updates | Server-Sent Events (SSE) | Live status push to dashboards |
| Backend | FastAPI + Pydantic v2 | Async REST API with auto-generated OpenAPI docs |
| Auth | JWT (RS256) + RBAC | Stateless auth with role-based access |
| Task Queue | Celery + Redis | Async ML pipeline with separate CPU/GPU pools |
| OCR | PaddleOCR + EasyOCR (fallback) | Multi-language text extraction |
| Field Extraction | Rules/regex → LayoutLMv3 → Vision-LLM | 3-tier extraction strategy |
| Classification | EfficientNet-B0 (PyTorch) | Document type classification |
| Similarity | DINOv2/CLIP + RapidFuzz + LaBSE | Image & text similarity matching |
| Database | PostgreSQL + JSONB + pgvector | Relational data + embeddings |
| Object Storage | MinIO (S3-compatible) | Encrypted document storage |
| Deployment | Docker + docker-compose | Full-stack containerization |
| CI/CD | GitHub Actions | Lint, test, build on every push |
| MLOps | MLflow + DVC | Experiment tracking + dataset versioning |

---

## Project Structure

```
ai-approval-portal/
│
├── backend/                          # Python backend
│   ├── app/
│   │   ├── main.py                   # FastAPI application entry point
│   │   ├── core/                     # Configuration, security, database
│   │   │   ├── config.py             #   Pydantic settings (env vars)
│   │   │   ├── database.py           #   Async SQLAlchemy engine + session
│   │   │   ├── security.py           #   JWT tokens + password hashing
│   │   │   └── deps.py               #   Dependency injection (auth, RBAC)
│   │   ├── models/                   # SQLAlchemy ORM models (15 tables)
│   │   │   ├── user.py               #   Users with roles
│   │   │   ├── application.py        #   Loan applications + form data
│   │   │   ├── document.py           #   Uploaded documents + hashes
│   │   │   ├── extraction.py         #   OCR-extracted fields + bboxes
│   │   │   ├── validation.py         #   Rule validation results
│   │   │   ├── match.py              #   Field match scores
│   │   │   ├── flag.py               #   Flags with evidence
│   │   │   ├── decision.py           #   System/officer decisions
│   │   │   ├── embedding.py          #   pgvector document embeddings
│   │   │   ├── similarity_score.py   #   Template/duplicate similarity
│   │   │   ├── tamper_result.py       #   Tamper detection results
│   │   │   ├── audit_log.py          #   Immutable audit trail
│   │   │   ├── model_version.py      #   ML model registry
│   │   │   ├── threshold.py          #   Configurable thresholds
│   │   │   └── fraud_link.py         #   Fraud-ring graph edges
│   │   ├── schemas/                  # Pydantic request/response schemas
│   │   ├── api/                      # FastAPI route modules
│   │   │   ├── auth.py               #   Register, login, JWT refresh
│   │   │   ├── applications.py       #   CRUD + submit + withdraw
│   │   │   ├── documents.py          #   Upload, download, reprocess
│   │   │   ├── results.py            #   Extractions, matches, flags, risk
│   │   │   ├── officer.py            #   Approve, reject, override flags
│   │   │   ├── admin.py              #   Users, thresholds, templates, audit
│   │   │   └── sse.py                #   Server-Sent Events streams
│   │   ├── services/                 # Business logic layer
│   │   │   ├── application_service.py
│   │   │   ├── document_service.py
│   │   │   ├── audit_service.py
│   │   │   └── notification_service.py
│   │   ├── workers/                  # Celery tasks & pipeline
│   │   │   ├── celery_app.py         #   Celery configuration + queues
│   │   │   ├── pipeline.py           #   Pipeline orchestrator (chain/chord)
│   │   │   ├── cpu_tasks.py          #   Preprocessing, hashing, matching
│   │   │   └── gpu_tasks.py          #   OCR, classification, embeddings
│   │   └── ml/                       # ML model wrappers
│   │       ├── ocr/engine.py         #   PaddleOCR + EasyOCR engines
│   │       ├── classification/       #   EfficientNet document classifier
│   │       ├── extraction/           #   Rules, LayoutLMv3, normalizer
│   │       ├── similarity/           #   Text (RapidFuzz/LaBSE) + image (DINOv2)
│   │       └── anomaly/              #   Tamper detection + autoencoder
│   ├── alembic/                      # Database migrations
│   ├── requirements/                 # Layered requirements
│   │   ├── base.txt                  #   Core: FastAPI, SQLAlchemy, Celery
│   │   ├── ml.txt                    #   ML: PyTorch, PaddleOCR, OpenCV
│   │   └── dev.txt                   #   Dev: pytest, ruff, mypy
│   └── requirements.txt              # All-in-one (for Docker)
│
├── frontend/                         # React SPA
│   ├── src/
│   │   ├── App.tsx                   # Router with role-based routes
│   │   ├── main.tsx                  # Entry point with providers
│   │   ├── components/
│   │   │   ├── layout/               # AppLayout, Sidebar, Header
│   │   │   ├── ui/                   # Button, Input, Badge, Card, Modal,
│   │   │   │                         # Table, FileUploader, StatusTimeline,
│   │   │   │                         # Pagination, EmptyState, Skeleton
│   │   │   └── documents/            # DocumentViewer, BoundingBoxOverlay,
│   │   │                             # MatchTable, RiskPanel, FlagsList
│   │   ├── pages/
│   │   │   ├── auth/                 # Login, Register
│   │   │   ├── applicant/            # Dashboard, NewApplication,
│   │   │   │                         # ApplicationStatus, FixFields
│   │   │   ├── officer/              # ReviewQueue, ApplicationReview
│   │   │   └── admin/                # Dashboard, Users, Thresholds,
│   │   │                             # Templates, AuditLogs, Analytics
│   │   ├── hooks/                    # useAuth, useSSE, useApplications,
│   │   │                             # useDocuments
│   │   ├── services/api.ts           # Typed API client (axios)
│   │   ├── lib/                      # axios instance, utils (cn, format)
│   │   ├── i18n/                     # en.json, ta.json, hi.json
│   │   └── types/index.ts            # TypeScript interfaces
│   ├── package.json
│   ├── vite.config.ts
│   ├── tailwind.config.js
│   └── tsconfig.json
│
├── docker/                           # Dockerfiles & nginx
│   ├── Dockerfile.backend
│   ├── Dockerfile.frontend
│   ├── Dockerfile.worker-cpu
│   ├── Dockerfile.worker-gpu
│   └── nginx/nginx.conf
│
├── scripts/                          # Setup & utility scripts
│   ├── setup.sh                      # Full automated setup
│   └── setup-macos.sh                # macOS system deps only
│
├── .github/workflows/ci.yml          # GitHub Actions CI/CD
├── docker-compose.yml                # 10-service stack
├── .env.example                      # Environment variable template
├── .gitignore
└── README.md                         # ← You are here
```

---

## Prerequisites

### Required Software

| Software | Min Version | Check | Install |
|----------|-----------|-------|---------|
| **Python** | 3.11 – 3.13 | `python3 --version` | [python.org](https://python.org) |
| **Node.js** | 18+ | `node --version` | [nodejs.org](https://nodejs.org) |
| **npm** | 9+ | `npm --version` | Bundled with Node.js |
| **Git** | 2.30+ | `git --version` | `brew install git` |

### Required for ML Pipeline (local dev)

| Software | Purpose | Install (macOS) |
|----------|---------|-----------------|
| **Poppler** | PDF to image conversion | `brew install poppler` |
| **libmagic** | File type detection | `brew install libmagic` |
| **zbar** | QR/barcode decoding | `brew install zbar` |
| **CMake** | Building native extensions | `brew install cmake` |

### Required for Full Stack (Docker)

| Software | Min Version | Install |
|----------|-----------|---------|
| **Docker** | 24+ | [docker.com](https://docker.com) |
| **Docker Compose** | v2+ | Bundled with Docker Desktop |

### Optional (for local databases instead of Docker)

| Software | Purpose | Install (macOS) |
|----------|---------|-----------------|
| **PostgreSQL** 16 | Database | `brew install postgresql@16` |
| **Redis** 7 | Message broker + cache | `brew install redis` |

---

## Step-by-Step Setup

### Option A: Automated Setup (Recommended)

```bash
# 1. Clone the repository
git clone <repo-url>
cd "AI Approval Portal"

# 2. Run the setup script (installs everything)
chmod +x scripts/setup.sh
./scripts/setup.sh
```

The script will:
1. Install system dependencies (Homebrew packages)
2. Create a Python virtual environment in `backend/venv`
3. Install all Python packages (base → ML → dev)
4. Install frontend npm packages
5. Create `.env` from `.env.example`

---

### Option B: Manual Step-by-Step Setup

#### Step 1 — Install System Dependencies (macOS)

```bash
# Install Homebrew if not present
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Install required system libraries
brew install poppler       # PDF rendering (pdf2image)
brew install libmagic      # MIME type detection (python-magic)
brew install zbar          # QR/barcode decoding (pyzbar)
brew install cmake         # Building native C extensions
```

<details>
<summary>Ubuntu / Debian</summary>

```bash
sudo apt-get update
sudo apt-get install -y \
    poppler-utils \
    libmagic1 \
    libzbar0 libzbar-dev \
    cmake build-essential \
    libgl1-mesa-glx \
    libglib2.0-0
```
</details>

#### Step 2 — Set Up the Backend

```bash
# Navigate to the backend
cd backend

# Create a Python virtual environment
python3 -m venv venv

# Activate it
source venv/bin/activate      # macOS / Linux
# venv\Scripts\activate       # Windows

# Upgrade pip
pip install --upgrade pip setuptools wheel

# Install requirements (choose one):

# Option 1: Core only (API server, no ML)
pip install -r requirements/base.txt

# Option 2: Core + ML (full pipeline)
pip install -r requirements/ml.txt

# Option 3: Everything including dev tools
pip install -r requirements/dev.txt

# Option 4: All-in-one flat file
pip install -r requirements.txt
```

> **Note on Apple Silicon (M1/M2/M3/M4):** PyTorch and PaddlePaddle install CPU
> versions by default via pip. For GPU acceleration on Mac, PyTorch uses MPS
> (Metal Performance Shaders) automatically — no extra steps needed.

#### Step 3 — Set Up the Frontend

```bash
cd frontend

# Install npm packages
npm install

# Verify the build works
npm run build

# Start development server (optional — for testing)
npm run dev
```

#### Step 4 — Configure Environment Variables

```bash
# From the project root
cd ..
cp .env.example .env
```

Edit `.env` and update these critical values:

```dotenv
# MUST CHANGE in production
JWT_SECRET_KEY=your-random-256-bit-secret-key

# Database (update if not using Docker defaults)
DATABASE_URL=postgresql+asyncpg://portal:portal@localhost:5432/approval_portal

# Redis (update if not using Docker defaults)
REDIS_URL=redis://localhost:6379/0

# MinIO (update if not using Docker defaults)
MINIO_ENDPOINT=localhost:9000
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin
```

#### Step 5 — Set Up the Database

**Option A: Using Docker (recommended)**

```bash
# Start just PostgreSQL and Redis
docker-compose up -d postgres redis minio

# Wait for PostgreSQL to be healthy
docker-compose exec postgres pg_isready -U portal

# Run migrations
cd backend
source venv/bin/activate
alembic upgrade head
```

**Option B: Using local PostgreSQL**

```bash
# Create the database
createdb approval_portal

# Enable required extensions
psql approval_portal -c "CREATE EXTENSION IF NOT EXISTS \"uuid-ossp\";"
psql approval_portal -c "CREATE EXTENSION IF NOT EXISTS pgcrypto;"
psql approval_portal -c "CREATE EXTENSION IF NOT EXISTS vector;"

# Run migrations
cd backend
source venv/bin/activate
alembic upgrade head
```

#### Step 6 — Generate Initial Migration (First Time Only)

```bash
cd backend
source venv/bin/activate

# Auto-generate migration from models
alembic revision --autogenerate -m "initial_schema"

# Apply the migration
alembic upgrade head
```

---

## Running the Application

### Option 1: Docker Compose (Full Stack — Recommended)

```bash
# Start everything (10 services)
docker-compose up --build

# Or start in detached mode
docker-compose up --build -d

# View logs
docker-compose logs -f backend
docker-compose logs -f celery-cpu
```

**Services started:**

| Service | URL | Purpose |
|---------|-----|---------|
| Frontend | http://localhost:3000 | React SPA |
| Backend API | http://localhost:8000 | FastAPI |
| API Docs | http://localhost:8000/docs | Swagger UI |
| MinIO Console | http://localhost:9001 | Object storage admin |
| MLflow | http://localhost:5000 | ML experiment tracking |
| Flower | http://localhost:5555 | Celery task monitor |
| PostgreSQL | localhost:5432 | Database |
| Redis | localhost:6379 | Message broker |

### Option 2: Local Development (each in a separate terminal)

**Terminal 1 — Infrastructure (Docker)**
```bash
# Start only the infrastructure services
docker-compose up -d postgres redis minio
```

**Terminal 2 — Backend API**
```bash
cd backend
source venv/bin/activate
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**Terminal 3 — Celery CPU Worker**
```bash
cd backend
source venv/bin/activate
celery -A app.workers.celery_app worker --queues=cpu --concurrency=4 --pool=prefork --loglevel=info
```

**Terminal 4 — Celery GPU/ML Worker**
```bash
cd backend
source venv/bin/activate
celery -A app.workers.celery_app worker --queues=gpu --concurrency=2 --pool=prefork --loglevel=info
```

**Terminal 5 — Frontend Dev Server**
```bash
cd frontend
npm run dev
```

The frontend dev server proxies `/api` requests to the backend at port 8000.

### Verifying the Setup

```bash
# 1. Check API health
curl http://localhost:8000/api/v1/health

# Expected response:
# {"status":"healthy","version":"1.0.0","timestamp":"..."}

# 2. Check Swagger docs
open http://localhost:8000/docs

# 3. Check frontend
open http://localhost:3000
```

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                        React SPA (Vite)                         │
│  Applicant Dashboard │ Officer Queue │ Admin Panel              │
└──────────┬────────────────────┬──────────────────┬──────────────┘
           │ HTTPS              │ HTTPS            │ SSE
           ▼                    ▼                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                    FastAPI Gateway                               │
│  Auth │ Applications │ Documents │ Results │ Officer │ Admin     │
└──────────┬────────────────────┬──────────────────┬──────────────┘
           │                    │                  │
     ┌─────▼─────┐      ┌──────▼──────┐    ┌──────▼──────┐
     │   Redis    │      │ PostgreSQL  │    │    MinIO    │
     │  (broker)  │      │ (+pgvector) │    │  (storage)  │
     └─────┬──────┘      └─────────────┘    └─────────────┘
           │
     ┌─────▼──────────────────────────────┐
     │         Celery Workers              │
     │                                     │
     │  CPU Pool          GPU/ML Pool      │
     │  ├─ Preprocessing   ├─ OCR          │
     │  ├─ Hashing         ├─ Classification│
     │  ├─ Rule validation ├─ Embeddings   │
     │  ├─ Field matching  ├─ Extraction   │
     │  └─ Risk scoring    └─ Anomaly det. │
     └─────────────────────────────────────┘
```

---

## Pipeline Stages

The document verification pipeline runs 18 stages (A–R) asynchronously via Celery:

| Stage | Name | Worker | What It Does |
|-------|------|--------|-------------|
| **A** | Ingestion | CPU | Validate MIME/size, antivirus scan, SHA-256 + pHash, store in MinIO |
| **B** | Preprocessing | CPU | Deskew, denoise, CLAHE contrast, shadow removal, quality gate |
| **C** | Classification | GPU | EfficientNet → Aadhaar / marksheet / income cert / other |
| **D** | Layout Analysis | GPU | Detect text blocks, tables, QR, stamps, signatures |
| **E** | OCR | GPU | PaddleOCR (primary) → EasyOCR (fallback for low-confidence) |
| **F** | Field Extraction | GPU | Rules → LayoutLMv3 → Vision-LLM fallback |
| **G** | Normalization | CPU | Case, spacing, dates, Indian numbering, transliteration |
| **H** | Rule Validation | CPU | Aadhaar checksum, marks total, DOB plausibility |
| **I** | Field Matching | CPU | Declared vs extracted: exact/fuzzy/phonetic/embedding |
| **J** | Template Similarity | GPU | DINOv2 embedding vs genuine template library |
| **K** | Duplicate Detection | CPU | pHash + pgvector search across all past applications |
| **L** | Cross-Doc Consistency | CPU | Name/DOB/address compared across all documents |
| **M** | Tamper Detection | GPU | ELA, EXIF, copy-move, font inconsistency, autoencoder |
| **N** | Fraud-Ring Analysis | CPU | Graph analysis on shared phone/address/documents |
| **O** | Risk Engine | CPU | Combine all scores → AUTO_VERIFIED / NEEDS_REVIEW / REJECTED |
| **P** | Explainability | CPU | Generate plain-language explanations for each flag |
| **Q** | Feedback Loop | — | Officer corrections → threshold tuning + retraining |
| **R** | Notifications | CPU | SSE push + email/SMS on status changes |

---

## API Documentation

Once the backend is running, full interactive API docs are available at:

- **Swagger UI:** http://localhost:8000/docs
- **ReDoc:** http://localhost:8000/redoc

### Key Endpoints

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| `POST` | `/api/v1/auth/register` | — | Register new user |
| `POST` | `/api/v1/auth/login` | — | Login, get JWT tokens |
| `POST` | `/api/v1/applications` | Applicant | Create application |
| `POST` | `/api/v1/applications/{id}/submit` | Applicant | Submit for processing |
| `POST` | `/api/v1/applications/{id}/documents` | Applicant | Upload document |
| `GET`  | `/api/v1/applications` | All | List (role-filtered) |
| `GET`  | `/api/v1/applications/{id}/flags` | Officer | View flags + evidence |
| `GET`  | `/api/v1/applications/{id}/matches` | Officer | Field match results |
| `POST` | `/api/v1/applications/{id}/approve` | Officer | Approve application |
| `POST` | `/api/v1/applications/{id}/reject` | Officer | Reject with reason |
| `GET`  | `/api/v1/admin/analytics` | Admin | Dashboard analytics |
| `GET`  | `/api/v1/stream/applications/{id}` | Owner | SSE live updates |

---

## Frontend Screens

### Applicant
- **Dashboard** — View all submitted applications with status badges
- **New Application** — 5-step form (personal → education → financial → documents → review)
- **Document Upload** — Drag-and-drop with live quality feedback (blur/glare detection)
- **Status Timeline** — Real-time progress via SSE
- **Fix Flagged Fields** — Re-upload documents or correct form values

### Officer
- **Review Queue** — Prioritized table sorted by risk score (highest first)
- **Application Review** — Split-pane with document viewer + bounding-box overlays
  - Match Table: Declared | Extracted | Match % per field
  - Risk Panel: risk gauge, template similarity, duplicate matches
  - Flags List: severity badges, evidence crops, override buttons
- **Decision Actions** — Approve / Reject / Request Correction

### Admin
- **Dashboard** — Auto-verify rate, pending reviews, processing time cards
- **User Management** — Create/edit users, assign roles
- **Threshold Configuration** — Tune matching and risk thresholds
- **Template Library** — Upload genuine document templates
- **Audit Logs** — Searchable, filterable immutable trail
- **Analytics** — Charts: processing time, mismatch reasons, fraud clusters

---

## Database Schema

15 tables in PostgreSQL with JSONB for flexible data and pgvector for embeddings:

```
users ──< applications ──< documents ──< extractions
                │                 │──< validations
                │                 │──< embeddings (pgvector)
                │                 │──< similarity_scores
                │                 └──< tamper_results
                │──< matches
                │──< flags
                │──< decisions
                └──< fraud_links

Also: audit_logs, model_versions, thresholds
```

See `backend/app/models/` for complete SQLAlchemy model definitions.

---

## Configuration Reference

All configuration is via environment variables (see `.env.example`):

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `postgresql+asyncpg://portal:portal@postgres:5432/approval_portal` | PostgreSQL connection |
| `REDIS_URL` | `redis://redis:6379/0` | Redis broker + cache |
| `MINIO_ENDPOINT` | `minio:9000` | MinIO S3-compatible storage |
| `MINIO_ACCESS_KEY` | `minioadmin` | MinIO access key |
| `MINIO_SECRET_KEY` | `minioadmin` | MinIO secret key |
| `JWT_SECRET_KEY` | ⚠️ **change me** | JWT signing key |
| `JWT_ALGORITHM` | `RS256` | JWT algorithm |
| `MAX_UPLOAD_SIZE_MB` | `15` | Max document upload size |
| `ALLOWED_ORIGINS` | `http://localhost:3000` | CORS allowed origins |
| `LOG_LEVEL` | `INFO` | Logging level |
| `MLFLOW_TRACKING_URI` | `http://mlflow:5000` | MLflow server URL |

---

## Testing

### Backend Tests

```bash
cd backend
source venv/bin/activate

# Run all tests
pytest

# Run with coverage
pytest --cov=app --cov-report=html

# Run specific test file
pytest tests/test_api/test_auth.py -v

# Type checking
mypy app/

# Linting
ruff check app/
ruff format app/ --check
```

### Frontend Tests

```bash
cd frontend

# Type checking
npm run typecheck

# Linting
npm run lint

# Build (catches compile errors)
npm run build
```

---

## Deployment

### Development

```bash
docker-compose up --build
```

### Production Checklist

1. **Security**
   - [ ] Generate a strong `JWT_SECRET_KEY` (`openssl rand -hex 32`)
   - [ ] Change MinIO credentials
   - [ ] Change PostgreSQL password
   - [ ] Enable TLS certificates in nginx
   - [ ] Set `ALLOWED_ORIGINS` to your domain

2. **Performance**
   - [ ] Scale CPU workers: `docker-compose up --scale celery-cpu=4`
   - [ ] Scale GPU workers based on GPU count
   - [ ] Configure PostgreSQL connection pooling
   - [ ] Enable Redis persistence

3. **Monitoring**
   - [ ] Check Flower dashboard (http://host:5555) for task health
   - [ ] Check MLflow (http://host:5000) for model metrics
   - [ ] Set up log aggregation (ELK / Loki)
   - [ ] Set up alerting on error rates

---

## Troubleshooting

### Common Issues

<details>
<summary><strong>ImportError: libGL.so.1</strong></summary>

OpenCV requires GL libraries. Install them:
```bash
# macOS: already included with opencv-python-headless
# Ubuntu:
sudo apt-get install libgl1-mesa-glx
```
</details>

<details>
<summary><strong>PaddleOCR installation fails on Python 3.13</strong></summary>

PaddleOCR 3.x dropped the `paddlepaddle` dependency and uses ONNX Runtime instead, 
which supports Python 3.13. Make sure you install PaddleOCR 3.0+:
```bash
pip install "paddleocr>=3.0.0"
```
If using an older Python (3.11 or 3.12) and you need PaddleOCR 2.x:
```bash
pip install paddlepaddle paddleocr==2.9.1
```
</details>

<details>
<summary><strong>torch / torchvision version incompatible with Python 3.13</strong></summary>

Python 3.13 requires PyTorch 2.6.0+. If you see "No matching distribution found":
```bash
# Install latest compatible versions
pip install "torch>=2.6.0" "torchvision>=0.21.0"
```
Our requirements already use `>=` minimum versions to avoid this.
</details>

<details>
<summary><strong>pyzbar import error: "Unable to find zbar shared library"</strong></summary>

```bash
# macOS
brew install zbar

# Ubuntu
sudo apt-get install libzbar0
```
</details>

<details>
<summary><strong>PostgreSQL: "extension vector does not exist"</strong></summary>

```bash
# Using Docker (pgvector image includes it):
docker-compose up -d postgres

# Local PostgreSQL — install pgvector extension:
# macOS:
brew install pgvector
# Then in psql:
CREATE EXTENSION vector;
```
</details>

<details>
<summary><strong>Redis connection refused</strong></summary>

```bash
# Start Redis via Docker
docker-compose up -d redis

# Or install and start locally
brew install redis
brew services start redis
```
</details>

<details>
<summary><strong>Frontend: "Module not found" errors</strong></summary>

```bash
cd frontend
rm -rf node_modules package-lock.json
npm install
```
</details>

---

## Contributing

1. Create a feature branch: `git checkout -b feature/my-feature`
2. Make changes following the project structure
3. Run linters: `ruff check .` and `npm run lint`
4. Run tests: `pytest` and `npm run typecheck`
5. Submit a pull request

---

## License

Proprietary — All rights reserved.
