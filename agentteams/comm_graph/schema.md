# Shared Baseline Schema: `agent-comm-graph/v1`

Canonical JSON contract for the Layer 1 **Agent Communications Explorer** (`agentteams.comm_graph`), providing a zero-dependency, offline-safe interactive directed communication graph for multi-agent workflows and coordination traces.

## Top-Level Structure

```json
{
  "schema": "agent-comm-graph/v1",
  "id": "unique-session-slug",
  "title": "Human-readable session title",
  "subtitle": "Short description of scope and date",
  "badges": [{ "label": "Messages", "value": "15" }],
  "categories": [
    { "id": "bus", "label": "Maildir Bus E2EE", "color": "var(--chart-1)" }
  ],
  "lanes": [
    { "id": "lane-slug", "label": "Display Name", "sub": "Role / Mode", "y": 78 }
  ],
  "nodes": [
    {
      "id": "N1",
      "step": "1",
      "phase": "Thread / Phase",
      "category": "bus",
      "lane": "lane-slug",
      "col": 0,
      "laneOffset": 0,
      "time": "13:16 EST (18:16Z)",
      "shortLabel": "Compact Node Title",
      "subLabel": "Secondary line",
      "from": "sender (@orchestrator)",
      "to": "recipient (@orchestrator)",
      "channel": "Maildir Bus (PQ E2EE)",
      "auth": "ML-DSA-87 · Tier-6 inert",
      "msgId": "envelope-or-subagent-id",
      "inReplyTo": null,
      "blocked": false,
      "summary": "1-2 sentence hover tooltip preview",
      "fullText": "Complete verbatim message text rendered in click-to-open page modal"
    }
  ],
  "edges": [
    { "from": "N1", "to": "N2", "label": "optional edge label" }
  ],
  "agentRoles": [
    { "color": "var(--chart-1)", "title": "Role Name", "desc": "Plain-English description of this agent type." }
  ],
  "interpretation": {
    "overview": "1-2 sentence plain-English summary of the whole workflow or trace (<=45 words).",
    "emergentDynamics": [
      "2-4 concise plain-English bullets describing cross-agent dynamics."
    ],
    "chapters": [
      {
        "id": "chapter-slug",
        "title": "Period or Phase Chapter Title",
        "nodeIds": ["N1", "N2"],
        "summary": "Plain-English chapter summary (<=30 words)."
      }
    ],
    "groups": [
      {
        "id": "group-slug",
        "kind": "call-and-response | handoff-chain | fan-out | convergence | retry-cluster",
        "kindLabel": "Human-readable motif badge",
        "title": "Plain-English interaction cluster title",
        "nodeIds": ["N1", "N2"],
        "summary": "Plain-English explanation of what happened in this cluster (<=30 words).",
        "takeaway": "One-line coordination insight (<=20 words)."
      }
    ]
  }
}
```

## Interaction Contract (Shared Baseline)

1. **Hover node:** Highlights connected edges and shows a floating viewport-clamped tooltip with **From**, **To**, **Message** preview, **Time**, and **Lifecycle / OPSEC**.
2. **Click node:** Opens the full-page modal with metadata grid, clickable **Previous / In Reply To** parent jump, **← Prev / Next →** chronological stepping, **Copy text**, and full verbatim message body.
3. **Dismiss page & Esc cascade:** Clicking anywhere outside the modal page boundaries (backdrop), clicking `✕`, or pressing `Esc` closes the modal; when no modal is open, `Esc` clears active group focus, and when neither is active inside an embedded `<iframe>`, posts `{ type: "comm-graph:escape" }` to `window.parent`.
4. **Dataset Switching & Import:** Users can switch between bundled datasets or click **Load JSON** to inspect any local `agent-comm-graph/v1` file offline.
5. **OPSEC (Rules S-1 / S-8):** Datasets and rendered HTML must never contain secrets, CSRF tokens, external `http(s)://` URLs, or raw absolute home paths (`~/`-relative paths only).
