# Admin Guide

## Overview

The admin dashboard lets program coordinators manage mentors, view mentee profiles, monitor matches, and track program capacity.

## Accessing the Dashboard

1. Sign in at the app URL with your `@microsoft.com` account
2. Click the **⚙️ Admin** button in the chat header
3. If you see a 403 error, your email needs to be added to the `ADMIN_EMAILS` configuration

### Configuring Admin Access

Set the `ADMIN_EMAILS` environment variable in Azure Static Web Apps app settings:

```
ADMIN_EMAILS=admin1@microsoft.com,admin2@microsoft.com
```

Multiple emails are comma-separated. Only these users can access `/api/dash_*` endpoints.

## Dashboard Tabs

### Overview
Displays key metrics:
- **Mentors** — total registered mentors
- **Mentees** — total registered mentees
- **Matches** — completed matches
- **Unmatched** — mentees awaiting a match
- **Capacity Left** — remaining mentor slots across all mentors

### Mentors
Table of all registered mentors showing name, team, location, business function, and capacity (current/max mentees).

Mentors are added via the external intake form or through the `POST /api/dash_mentors` API endpoint.

### Mentees
Table of all mentees with their match status:
- ✅ **Matched** — paired with a mentor
- ⏳ **Awaiting match** — profile complete, waiting for matching
- 📝 **In progress** — still completing their profile via chat

### Matches
Table of all mentor-mentee matches with confidence scores and dates. Matches can be deleted using the 🗑️ button. **Deleting a match cascades:** the match record is removed, the mentor's slot is freed (their `current_mentees` count is decremented), **and the mentee's profile is deleted** so they restart the onboarding flow from scratch the next time they chat. The dashboard prompts for confirmation before deleting.

> Caveat: the orchestrator caches a mentee's chat thread in memory keyed by their sign-in identity. If the mentee is actively chatting when the match is deleted, they may need to click the **↻ Restart** button (or refresh) to pick up a fresh onboarding conversation; otherwise their next message resumes the stale thread until the Function App recycles.

## API Endpoints

All admin endpoints require authentication and admin role (`ADMIN_EMAILS`).

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/dash_stats` | Program statistics |
| GET | `/api/dash_mentors` | List all mentors |
| POST | `/api/dash_mentors` | Add a new mentor |
| GET | `/api/dash_mentees` | List all mentees |
| GET | `/api/dash_matches` | List all matches |
| DELETE | `/api/dash_matches?match_id={id}` | Delete a match |

> NOTE: Routes use the `dash_` prefix (e.g. `dash_stats` not `admin_stats`) because SWA Managed Functions on the Python v2 model does NOT register any function whose route or name starts with `admin` — those collide with the Functions host's reserved `/admin/*` management endpoints. Verified empirically: `admx` registers fine, `adminx` returns 404.

### Adding a Mentor via API

```bash
curl -X POST https://<your-app>.azurestaticapps.net/api/dash_mentors \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Maria Garcia",
    "email": "mgarcia@microsoft.com",
    "alias": "mgarcia",
    "location": "Redmond, WA",
    "business_function": "Software Engineering",
    "team": "Azure Core",
    "hobbies": ["Hiking", "Cooking", "Board games"],
    "mentoring_areas": ["Career Development", "Networking"],
    "erg_affiliation": ["HOLA", "SOMOS"],
    "interesting_fact": "Hiked every major trail in WA",
    "max_mentees": 3
  }'
```

## Managing Sessions

To reset a mentee's conversation (e.g., if they need to re-do their profile), they can click the **↻ Restart** button in the chat UI. This clears their conversation state but does not delete their profile from the database.

## Azure Resources

See [azure-resources.md](azure-resources.md) for details on the deployed infrastructure.
