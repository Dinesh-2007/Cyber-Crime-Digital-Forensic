# Evaluation

Ground-truth files are separate from ordinary evidence processing:

```text
data/ground_truth/<case_number>/
  entities.json
  relationships.json
  events.json
  retrieval_queries.json
```

The seed script writes synthetic labels. Processing does not import or query this directory. The explicit `POST /api/v1/cases/{case_id}/evaluations` workflow loads it.

- **Entity precision** = true positives / (true positives + false positives).
- **Entity recall** = true positives / (true positives + false negatives).
- **Entity F1** = harmonic mean of precision and recall.
- **Relationship recall** (the API compatibility field is `relationship_accuracy`) = expected relationships correctly predicted / expected relationships. Details also include predicted count and precision diagnostic.
- **Timeline ordering** = correctly ordered comparable ground-truth event pairs / all comparable pairs. Ties are ignored; the implementation uses the first matching source event for filename-only labels.
- **Average processing time** = sum of per-file parser time / processed or partial file count. Queue wait is excluded.
- **Evidence retrieval recall** = relevant evidence files returned by literal chunk/entity search / all relevant evidence files in labeled queries.
- **Report traceability** = findings in the latest report with at least one persisted evidence reference / all findings in that report. No report or zero findings yields N/A.

Values are stored as fractions for precision, recall, F1, relationship recall, and timeline accuracy. Retrieval and traceability fields ending in `_pct` are stored from 0 to 100. A missing denominator is represented as `null`, displayed as N/A.
