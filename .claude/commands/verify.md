---
description: Run the full local verification and report exactly what passed and failed
---
Run `make verify` (lint, typecheck, unit+property tests, scenarios, validate). If `make` is unavailable, run the equivalent commands from the Makefile individually.
Report each step as PASSED, FAILED (with the real output tail) or NOT RUN (with the reason). Do not claim a step passed unless it executed. Do not weaken tests or gates to get green; fix the cause or report it.
