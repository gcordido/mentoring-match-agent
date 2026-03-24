# Mentoring Match Agent

A multi-agent solution for matching interns (mentees) with mentors using Azure AI Foundry and Bot Framework.

## Overview

This solution automates the mentor-mentee matching process for internship programs:

1. **Intake Agent** - Welcomes mentees and verifies Microsoft SSO authentication
2. **Profile Builder Agent** - Conducts conversational interviews to gather mentee information
3. **Matching Agent** - Analyzes profiles and finds the best mentor match

## Architecture

```
Microsoft Teams → Azure Bot Service → Multi-Agent Orchestrator → Cosmos DB
                                              ↓
                                    Azure AI Foundry (GPT-5.2)
```

## Prerequisites

- Python 3.11+
- Azure subscription
- Azure Developer CLI (`azd`)
- Microsoft Teams (for testing)

## Getting Started

### 1. Install dependencies

```bash
pip install -e ".[dev]"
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

### 4. Run locally

```bash
python -m src.bot.app
```

## Project Structure

```
mentoring-match-agent/
├── src/
│   ├── agents/          # AI agents (intake, profile builder, matching)
│   ├── bot/             # Bot Framework integration
│   ├── data/            # Data access layer (Cosmos DB)
│   └── utils/           # Shared utilities
├── infra/               # Azure Bicep templates
├── tests/               # Unit and integration tests
└── .azd/                # Azure Developer CLI configuration
```

## License

MIT
