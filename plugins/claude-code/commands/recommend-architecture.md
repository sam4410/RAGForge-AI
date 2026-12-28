---
description: Run deterministic constraints, non-RAG suitability check, 6D candidate generation, 7D scoring, Cost/Latency ranges, and Gate G4 review.
argument-hint: "[--provisional] [workspace-path]"
---

# `/recommend-architecture` — RAGForge AI Deterministic Decision Engine

Follow the **ragforge-decision** skill strictly. All candidate filtering, scoring, and cost/latency estimation MUST come from the deterministic `ragforge` CLI — never invent scores or override hard constraints in prose.

## Procedure
1. **Check G1 Baseline vs. Provisional Triage:**
   - Run `ragforge discover resume -w <workspace> --json`.
   - If G1 is **not yet approved**, only run watermarked provisional triage if the user explicitly asks:
     `ragforge decision recommend --provisional -w <workspace> --json`
     Clearly banner the output as **PROVISIONAL TRIAGE — UNAPPROVED**.
   - If G1 **is approved**, run:
     `ragforge decision recommend --actor <owner> -w <workspace> --json`
     (Optional custom weights via `--weights-json '{"latency_cost": 0.35, ...}'`.)
2. **Present Transparent Evidence:**
   - Show whether **non-RAG** (read-only SQL or lexical BM25) is recommended.
   - Present the ranked viable candidates with `net_heuristic_score`, `weighted_score`, `complexity_penalty`, planning **P95 latency range (`low–high ms`)**, planning **monthly cost range (`$low–$high/mo`)**, and matched providers.
   - Present every **hard-excluded** candidate with its exact `RULE-*` ID and evidence.
   - Highlight the **Data-Reality Confidence Cap**, `evidence_gaps`, and **Day-1 Validation Spikes**.
3. **Gate G4 Governance:**
   - Submit for review: `ragforge decision review <ADR-ID> --actor <owner> -w <workspace>`.
   - Wait for explicit human approval (plus mandatory `--reviewer-signoff` for `R3`/`R4` tiers) before running `ragforge decision approve <ADR-ID>`.
