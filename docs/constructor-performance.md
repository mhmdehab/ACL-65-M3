# Constructor performance and entity handling

The public intent `constructor_performance` replaces `constructor_season_points`; there are still ten intent labels. It answers constructor Grand Prix points, wins, driver podium finishes, and races with a podium. A request can specify one season, a year range, or all recorded history, and optionally a circuit name or city. With no period, the answer explicitly covers all recorded data rather than implying current real-world totals.

| Request | Interpretation |
| --- | --- |
| How many wins did Mercedes AMG have? | Mercedes constructor wins, all recorded data |
| How many wins did team McLaren have? | McLaren constructor wins |
| How many wins did Bruce McLaren have? | Bruce McLaren driver wins |
| How many wins did McLaren have? | Ask Bruce McLaren or McLaren constructor |
| The constructor | Complete the pending choice, retaining statistic, period and circuit |
| Ferrari points in 2021, then “How many wins?” | Ferrari wins in 2021 |
| Then “What about McLaren?” | Replace the constructor, retaining the metric and period |
| Schumacher or Lotus without a unique identity | Ask which canonical identity |

Both classifiers use subject-aware patterns for explicit statistical requests. The neural classifier remains available for other phrasings; its score and margin thresholds remain 0.70 and 0.01 from the original development calibration. Version 2 expands the constructor prototypes, so original v1 comparison scores describe the historical version. Re-running the known v1 questions is a regression check, not an independent held-out evaluation of version 2.

Entity matching preserves every collision. Constructor spaced names and reviewed aliases also supply compact keys, including `redbullracing` and `mercedesamg`. Whole-token, longest-phrase matching preserves locations such as Red Bull Ring. Common-word names such as Hill and March are recovered in entity positions without treating an ordinary calendar mention of March as a constructor. Unknown names, including lowercase subjects, ask for clarification instead of reusing a cached identity. Fuzzy spelling correction is not implemented.

Pending choices accept type wording, full candidate names, driver forenames and numbered choices. A correction can reverse an earlier driver/constructor choice. Refusals preserve the pending request and session cache; completed requests resume once. Explicitly identified drivers, constructors, circuits and periods remain visible in the interface.

The fixed, parameterized query follows the existing `Constructor <- FOR_CONSTRUCTOR - Result - FOR_RACE -> Race - IN_SEASON -> Season` relationships, with `Result - BY_DRIVER -> Driver` for driver/race deduplication and an optional `Race - AT_CIRCUIT -> Circuit` filter. It does not change the graph schema or merge historical teams.

- Points sum recorded result points. They exclude sprints and do not claim to be official constructor championship standings.
- Wins count distinct winning races.
- Podium finishes count each driver once per constructor/race; two teammates on a podium count twice. Historical shared-drive result rows are deduplicated for each driver/race.
- Podium races count each race once, even if multiple drivers reached its podium.
- Entries count result records; races with data count distinct races. Observed zero is successful evidence; no matching records return no data.

Historical `constructor_season_points` labels remain readable, and its original template is retained only for replaying existing evidence. Active QA uses `qa-integration-v2.json` and the independently recaptured `qa-gold-v3.json`. Earlier datasets, captures, and benchmark metrics remain separate.

Reproduce the regression and live read-only checks with fresh output paths:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/check_constructor_performance.py --output .cache/constructor-live.json
.\.venv\Scripts\python.exe scripts/check_stage6.py --output .cache/constructor-qa.json
.\.venv\Scripts\python.exe scripts/check_stage6.py --live --output .cache/constructor-qa-live.json
.\.venv\Scripts\python.exe scripts/stage4.py regression --output .cache/constructor-intent-regression
```

The constructor live verification compares 15 queries with independent CSV calculations and repeats them. It includes all-history, seasonal, range, circuit, historical identity, zero and empty cases; graph node/relationship counts are checked before and after. Points comparisons allow `1e-7` floating-point summation tolerance; count comparisons are exact. The LLM fallback tests use retrieved rows, and no live LLM calls are required for these checks.

Current verification evidence:

- Full test suite: 418 passed, plus 72 subtests. Only the installed encoder API's existing deprecation warnings remain.
- [Constructor query parity](../evaluation/results/constructor-performance-live-v2.json): 15/15 matched CSV facts.
- [Offline application QA](../evaluation/results/constructor-qa-offline-v2-verified.json) and [live application QA](../evaluation/results/constructor-qa-live-v2-verified.json): 44/44 cases each.
- [Classifier regression](../evaluation/results/stage4/constructor-performance-v2-verified/metrics.json): current classifiers measured on previously seen v1 questions; original v1 scores and captures are preserved.

The broader checks also exposed an explicit season-entry-list routing gap, which is covered by a shared rule. Unsupported finishing-statistic questions (for example constructor average finish) are refused rather than answered with points and wins. Runtime resources are held per Streamlit session; restart Streamlit or refresh the browser session after upgrading, then begin a new chat.
