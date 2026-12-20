# Demo

```mermaid
flowchart TB
  VISIT["Visit"]
```


<!-- living-feature-map:v1 BEGIN -->

### Feature links · demo

```mermaid
flowchart LR
  n0["#64;VISIT · Visit"]
  n1["note · Note / planned"]
  n2["visit · موعد / planned"]
  n1 --> n2
  n2 --> n0
```

<details><summary>Feature history · JSON</summary>

```json
{
  "history": [
    {
      "anchors": {
        "@VISIT": "Visit"
      },
      "record": {
        "id": "visit",
        "links": [
          "@VISIT"
        ],
        "status": "planned",
        "title": "موعد"
      },
      "rev": 1,
      "utc": "2026-12-20T19:07:06.077370+00:00"
    },
    {
      "anchors": {},
      "record": {
        "id": "note",
        "links": [
          "visit"
        ],
        "status": "planned",
        "title": "Note"
      },
      "rev": 2,
      "utc": "2026-12-20T19:07:06.312452+00:00"
    }
  ],
  "project": "demo",
  "schema": 1
}
```

</details>

<!-- living-feature-map:v1 END -->

## Notes
Keep me.
