---
name: ragforge-cmd-generate-blueprint
description: >-
  Export a sanitized, approved SolutionBlueprint (YAML/JSON/Markdown/Mermaid/EvaluationPlan) and SpecForge handoff bundle.
---

# `/generate-blueprint` — RAGForge AI Sanitized Blueprint & SpecForge Handoff

Follow the **ragforge-blueprint** skill strictly. Never export or draft an official blueprint before Gate G4 (`ArchitectureDecision.state == "approved"`) passes.

## Procedure
1. **Verify Approval & Version Alignment:**
   - Run `ragforge blueprint export --actor <owner> -w <workspace> --json` (add `--output-dir <path>` if requested).
   - If the command exits with `APPROVAL_REQUIRED` or `GATE_VIOLATION`, report the exact missing gate or stale-spec drift (`ragforge gate impact --from-version <v> -w <workspace>`) and stop.
2. **Summarize Exported Artifacts:**
   - Confirm all 7 sanitized files were generated:
     - `blueprint.yaml`, `blueprint.json`, `blueprint.md`, `architecture.mmd`
     - `specforge-handoff/prd.md`, `specforge-handoff/requirements.yaml`, `specforge-handoff/modules.yaml`
   - Present the Mermaid diagram, layered `EvaluationPlan` thresholds, mandatory security tests, and Day-1 validation spikes.
3. **Next Step Guidance:**
   - Recommend running Day-1 validation spikes first, or handing `specforge-handoff/` into SpecForge / Phase 2 CSEP for spec-by-spec implementation using the installed **LangChain v1.x** implementation skills.
