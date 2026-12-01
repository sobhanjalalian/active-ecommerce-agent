# V2 Agent Design

Code: `app/agents/agents.py`, `app/agents/recommendations.py`.

## Principles (enforced in code)
* One job per agent; tools are read-only and listed per agent (`TOOLS`); a call outside the list raises
  `PermissionError`. Every call is traced and stored with the recommendation's evidence.
* The only write is creating a recommendation. Approve / edit / reject requires a signed-in person;
  an actor named `agent:*` is refused.
* Deterministic rules; no LLM (`llm_tokens: 0`). Missing data → a CHECK-type recommendation, never a guess.
* Deduplicated by `agent|entity|evidence`; new evidence supersedes the earlier pending recommendation.

## Recommendation schema
recommendation_id, agent, entity_type, entity_id, finding, severity, priority, evidence (incl. tool trace),
source, confidence, data_freshness, suggested_action, expected_impact, risk, origin, created_at,
approval_status (PENDING / APPROVED / EDITED / REJECTED / SUPERSEDED), decided_by, decided_at, final_action, decision_note.

## Agents
| Agent | Status | Tools | Output |
|---|---|---|---|
| Orchestrator | implemented | — | runs requested agents, summary |
| Promotion | implemented | list_active_promotions, read_policy_cap | breach (high), stale data (medium), no policy (medium), unmatched offer (low) |
| Budget | implemented | read_optimization_run | draft allocation or the reason it is infeasible / insufficient |
| Media (`MediaPlanAgent`) | implemented | read_optimization_run | one draft media plan (banners + keywords) or the reason it is infeasible; sample rate card is SIMULATED |
| Search intelligence | not implemented | needs keyword ranking data | — |
| Product matching | not implemented in V2 (V1 matcher exists) | needs a V2 catalogue | — |
| Performance analytics | not implemented as agent (KPI engine exists) | — | — |

## Agent KPIs
Precision/recall/F1 need human-labelled outcomes. The approval decisions (APPROVED/EDITED vs REJECTED) are
recorded so acceptance rate can be computed once enough decisions exist; no accuracy figure is claimed now.
