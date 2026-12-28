---
description: Run adaptive 9-section RAGForge AI Discovery (Brief-First or structured intake), classify R1-R4 risk, and evaluate Gate G1.
argument-hint: "[workspace-path]"
---

# `/discover` — RAGForge AI Adaptive Discovery

Follow the **ragforge-discover** skill strictly. Never invent requirements, never silently infer missing hard constraints, and never auto-approve Gate G1.

## Procedure
1. **Check Workspace State:**
   - Run `ragforge doctor -w <workspace> --json` and `ragforge discover resume -w <workspace> --json`.
   - If `.ragforge/` is not initialized, ask the user for `project_id`, `name`, `owner`, and `engagement_mode` (`greenfield` or `brownfield_audit`), then run:
     `ragforge init -p <id> -n "<name>" -o <owner> --mode <mode> -w <workspace>`
2. **Offer Two-Speed Intake (`ADR-008`):**
   - If the user provides a rough brief/PRD, run `ragforge discover ingest-brief --text "<brief>" -w <workspace> --json` (or `--use-offline-fake` if offline). Present every `assumed` proposal with its verbatim quote and ask the user to confirm via `ragforge discover confirm <QID>`.
   - Otherwise list remaining visible questions with `ragforge discover questions --unanswered-only -w <workspace>` and collect confirmed answers section-by-section using `ragforge discover answer <QID> --value ...` (or `--status unknown` / `--status not_applicable`).
3. **Assess Risk & Evaluate Gate G1:**
   - Run `ragforge risk assess --review-owner <owner> -w <workspace> --json`.
   - Run `ragforge gate check-g1 -w <workspace> --json`.
   - Report exact blocking criteria (`G1-01`–`G1-08`), any automatic contradictions, and open questions.
   - Only run `ragforge gate approve-g1 --actor <owner> --rationale "<rationale>"` after the human owner explicitly approves.
