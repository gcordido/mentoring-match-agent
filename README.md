# Mentoring Match Agent

A multi-agent solution that automates mentor-mentee matching for the HOLA/SOMOS Employee Resource Groups' internship mentoring program at Microsoft.

## Overview

Interns authenticate via Microsoft Entra ID, chat with an AI-powered bot to build their profile, and receive a personalized mentor match — all through a web-based chat interface.

1. **Intake Agent** — Welcomes the mentee and collects explicit consent before any data gathering
2. **Profile Builder Agent** — Conducts a conversational interview to learn about the mentee's interests, goals, and background
3. **Matching Agent** — Analyzes mentor-mentee compatibility and selects the best match using a weighted rubric

## Architecture

![Architecture Diagram](diagrams/architecture-diagram0426.png)

**Tech Stack:** React + TypeScript | Azure Static Web Apps | Azure Functions (Python 3.11) | Azure AI Foundry Agent Service (GPT-5.2) | Cosmos DB

## Prerequisites

- Python 3.11+
- Node.js 18+ (for frontend)
- Azure subscription
- Azure Developer CLI (`azd`)

## Getting Started

### 1. Install dependencies

```bash
# Backend
pip install -e ".[dev]"

# Frontend
cd frontend && npm install
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env with your Azure credentials
```

### 3. Deploy Azure resources

```bash
azd up
```

### 4. Provision AI agents

```bash
python scripts/provision_agents.py
```

## Project Structure

```
mentoring-match-agent/
├── frontend/            # React + TypeScript SPA
├── src/
│   ├── api/             # Azure Functions API layer
│   ├── foundry_agents/  # AI Foundry orchestrator, prompts, tools
│   ├── data/            # Data models & Cosmos DB repository
├── scripts/             # Agent provisioning & utilities
├── infra/               # Azure Bicep templates
├── diagrams/            # Architecture diagrams
└── tests/               # Unit and integration tests
```

## License

MIT
