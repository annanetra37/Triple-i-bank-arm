# Loading the real library and the V15 data

The seeded `DEMO-2026.1` library is illustrative. For a real engagement:

1. **Library → New draft from this version** (as a Library admin), code e.g. `2026.1`.
2. **Method parameters**: paste the V15 sheet 7 weights, thresholds and anchors in the parameters JSON
   (each weight set must sum to 100%; the API refuses otherwise).
3. **Topics, requirements, questions, request list, peers**: until the generic Excel import (US-15.1) is
   built, load them with a script against the API or directly with a seed migration. The tables are
   `topics`, `requirements` (fix the PCAF rows: R13 → R27), `request_templates` (R01–R43), `peers`,
   `peer_scores`. Enablers (G01–G05, G16, G17) and Core topics (X01–X04) use `preset_role`.
4. **Publish** with change notes. New engagements can then be pinned to it.

Open inputs still needed (from the backlog): the CBA NACE → ESG score table, the Climate Risk Map
settlement data, the completed gap analysis C03, the output language(s), the bucket provider and
data-residency rules, and the Sentry and email providers.
