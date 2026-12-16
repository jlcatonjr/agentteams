| Log state | Gate behaviour |
|---|---|
| Unretracted **HALT** anywhere | **Blocks** — checked first, over the whole log |
| **PASS** (matching, unconsumed) | Allows |
| **CONDITIONAL PASS**, `conditions_verified == "verified"` | Allows |
| **CONDITIONAL PASS**, conditions not verified | Blocks **"as if HALT"** |
| Row already used (its `consumed` cell, or a `USED` row recording it) | Never clears again, and no older row stands in for it; a signed clearing row that appears twice refuses the whole log |
