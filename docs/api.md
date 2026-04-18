# LobbyTrace API Reference

Base URL: `http://localhost:8000`  
Interactive docs: `http://localhost:8000/docs`

---

## Graph Endpoints

### GET /graph/full
Returns the complete graph (all nodes + edges).

```json
{
  "nodes": [{ "id": "l1", "type": "lobbyist", "label": "James Thornton", "data": {} }],
  "edges": [{ "id": "e1", "source": "o1", "target": "r1", "type": "DONATED_TO", "weight": 4.7 }]
}
```

### GET /graph/node/{node_id}?depth=1
Expand a node to depth N (1–4). Returns subgraph.

### GET /graph/shell-corps?max_depth=5
Detect shell corp ownership chains. Returns paths sorted by suspicion score.

```json
[
  {
    "path": ["o2", "o5", "o6", "o7"],
    "labels": ["EnergyGiant LLC", "Global Energy Partners", "Meridian Capital LLC", "Summit Resources LLC"],
    "hops": 3,
    "suspicion_score": 0.94
  }
]
```

### GET /graph/money-trail?donor_id=X&recipient_id=Y&max_hops=5
Trace all paths from a donor to a recipient through intermediaries.

---

## Members

### GET /members?chamber=Senate&party=R&state=TX
List representatives with optional filters.

### GET /members/{member_id}
Get a single representative by ID.

---

## Organizations

### GET /organizations?industry=Energy&llc_only=true
List organizations. `llc_only=true` returns only flagged shell corps.

### GET /organizations/{org_id}
Get a single organization.

---

## Analysis

### GET /analysis/anomalies
Returns entities with statistically unusual donation patterns (z-score > 2.5).

```json
[
  {
    "entity_id": "o2",
    "entity_type": "shell_corp",
    "entity_name": "EnergyGiant LLC",
    "anomaly_type": "donation_spike",
    "severity": 0.91,
    "description": "Donation of $200,000 is 3.8σ above baseline."
  }
]
```

### GET /analysis/influence-scores
Returns composite influence scores (0–100) for tracked entities.

Components:
- 50%: donation volume (log-scaled vs $1M baseline)
- 30%: voting alignment percentage
- 20%: lobbying spend

### GET /analysis/voting-correlations
Returns representative–industry pairs where voting behavior correlates with donation patterns (Pearson r ≥ 0.50, p < 0.10).

---

## Search

### GET /search?q=hayes&entity_types=representative,pac
Full-text search across all entity names.

```json
[
  {
    "id": "r1",
    "type": "representative",
    "name": "Sen. Robert Hayes",
    "description": "R-TX, Senate"
  }
]
```

---

## Node Types

| Type           | Color   | Description                          |
|----------------|---------|--------------------------------------|
| lobbyist       | red     | Registered lobbyist / firm           |
| representative | blue    | Member of Congress                   |
| organization   | yellow  | Corporate client / donor             |
| pac            | orange  | Political Action Committee           |
| shell_corp     | gray    | LLC with low public disclosure       |
| bill           | green   | Piece of legislation                 |

## Edge Types

| Type            | Direction            | Weight Source    |
|-----------------|----------------------|------------------|
| DONATED_TO      | org/pac → rep        | donation amount  |
| LOBBIED_FOR     | lobbyist → org       | lobbying spend   |
| VOTED_ON        | rep → bill           | (binary)         |
| OWNS            | org → org            | (binary)         |
| AFFILIATED_WITH | org → org            | (binary)         |
| FILED_BY        | lobbyist → pac       | (binary)         |
