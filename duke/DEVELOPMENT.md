# DUKE Development

Copyright © 2026 Devin B. Royal. All Rights Reserved.

- Python 3.12+, standard library only. Do not add third-party runtime
  dependencies without an ADR (see docs/PHASE0.md) and license review.
- Run tests: `python3 -m unittest discover -s tests -v`
- Run the demo: `./start.sh` (or `python3 -m duke demo`)
- State lives in `~/.duke/duke.db` by default; override with `DUKE_DB`
  and tenant with `DUKE_TENANT`. Tests always use temp databases.
- Every source file carries the copyright header and footer.
- Engineering standards: typed interfaces, explicit error handling,
  secure defaults, no undocumented placeholders, no fake results.

Copyright © 2026 Devin B. Royal. All Rights Reserved.
