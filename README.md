# RapportLicences

An automated license reconciliation pipeline built for a managed service provider (MSP). Every billing cycle, this tool replaces hours of manual cross-referencing across four vendor portals with a single script run that ends with a PDF landing on your desktop.

---

## The Problem

The billing team reconciled client licenses manually: log into each vendor portal, pull the numbers, compare against a legacy PSA, chase down discrepancies. Across four vendors and dozens of clients, this was slow and error-prone — wrong counts meant overbilling or underbilling real customers.

This project automates the full pipeline: pull data from every vendor API, store daily snapshots in a cloud database, and generate a formatted Power BI report as a PDF.

---

## How It Works

```
[NinjaOne API]  ─┐
[Datto API]     ─┤
[Beevox API]    ─┼──► Azure Container App Job (Python) ──► Azure SQL Database ──► Power BI ──► PDF
[ITCloud API]   ─┘
```

1. **A PowerShell launcher** authenticates to Azure, starts the Container App Job, monitors it to completion, then calls the Power BI REST API to export the paginated report as a dated PDF.

2. **The Container App Job** (Python on Docker) calls all four vendor APIs in sequence, normalizes the data, and upserts daily license-count snapshots into Azure SQL.

3. **Power BI** reads from Azure SQL and renders the formatted report. The PDF is saved locally and opened automatically.

---

## Vendor Integrations

| Vendor | Auth Method | Data Collected |
|---|---|---|
| **NinjaOne** | OAuth 2.0 (client credentials) | Managed device count per client |
| **Datto** | HTTP Basic Auth | Billable SaaS backup seats per client |
| **Beevox** | API token | DID lines, fax profiles, E911 endpoints per client |
| **ITCloud** | RS256 JWT (private key) | Microsoft 365, Bitdefender, BackupEnLigne licenses |

---

## Technical Highlights

**Passwordless database authentication** — The container connects to Azure SQL using `DefaultAzureCredential` and a raw token injected via pyodbc's `SQL_COPT_SS_ACCESS_TOKEN` attribute. No password appears anywhere in the code or environment variables.

**RS256 JWT generation** — ITCloud's API requires a signed JWT using a private key. The key is stored base64-encoded as an environment variable, decoded at runtime, and used to sign a short-lived token via PyJWT.

**Idempotent writes** — All four integrations use upsert logic (UPDATE → INSERT fallback, or T-SQL `MERGE`) so the job can be safely re-run on the same day without producing duplicate records.

**ODBC on Linux in Docker** — The Dockerfile installs the Microsoft ODBC Driver 18 for SQL Server on a Debian slim base using Microsoft's official APT repository, then verifies the driver is registered before the container exits the build stage.

---

## Stack

- **Language:** Python 3.11
- **Containerization:** Docker, Azure Container Apps (Job)
- **Database:** Azure SQL Server (pyodbc, token auth)
- **Cloud auth:** Azure Identity (`DefaultAzureCredential`)
- **API clients:** `requests`, `requests-oauthlib`, `PyJWT`
- **Orchestration:** PowerShell 5.1 + Azure CLI
- **Reporting:** Power BI REST API (paginated report, PDF export)

---

## Project Structure

```
├── License_report.py              # Entrypoint — runs all four vendor integrations
├── scripts/
│   └── API/
│       ├── NinjaAPICalls.py       # NinjaOne: OAuth2, device counts → MiscLicences table
│       ├── DattoAPICalls.py       # Datto: Basic auth, SaaS seats → MiscLicences table
│       ├── BeevoxAPICalls.py      # Beevox: token auth, VoIP services → beevox_services table
│       └── ITCloudAPICalls.py     # ITCloud: JWT/RS256, M365 + more → ITCloud table
├── Dockerfile                     # Python 3.11-slim + MS ODBC Driver 18
├── StartRapportLicences&Export.ps1 # Orchestrator: start job → poll → export PDF
└── requirements.txt
```

---

## Setup

**Prerequisites**
- Azure subscription with a Container Apps environment and Azure SQL database
- Power BI workspace with a paginated report
- Azure CLI installed locally

**Environment variables** (set as Container App Job secrets)

| Variable | Used by |
|---|---|
| `NINJA_CLIENT_ID` / `NINJA_CLIENT_SECRET` | NinjaOne OAuth2 |
| `DATTO_PUBLIC_KEY` / `DATTO_SECRET_KEY` | Datto Basic Auth |
| `BEEVOX_AUTH_TOKEN` | Beevox API |
| `ITCLOUD_PRIVATE_KEY` | ITCloud JWT (base64-encoded PEM) |

**Run**
```powershell
.\StartRapportLicences&Export.ps1
```
The script handles Azure login (if needed), starts the job, waits for it, and opens the PDF when done.

---

## Context

Built as a first development project with no formal programming background — designed to solve a real billing problem at an MSP, not as a course exercise. The requirements drove the architecture: four vendors with four different auth schemes, a need for historical snapshots, and a non-technical audience who needed a clean PDF at the end.
