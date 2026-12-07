"""Manager copilot: a read-only, tool-based assistant for the manager panel.

Rules (docs/COPILOT.md):
  * every number in an answer comes from a tool result; nothing is estimated by a model
  * the copilot reads only; it never approves, rejects or changes anything
  * deterministic by default (no model, no internet); every answer carries evidence, counter-evidence
    (or "none found"), the data that is missing, and an honest status
"""
