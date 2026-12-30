# Software Metrics

No formal metrics have been measured for this submission. The targets below are acceptance goals, not results.

| Metric | Definition | Target / reporting rule | Result |
|---|---|---|---|
| Requirement coverage | Implemented requirements / 12 * 100 | 100% for release | Not measured |
| Test pass rate | Passed automated tests / executed automated tests * 100 | 100% | Not measured; suite is present but dependencies were unavailable in the review environment |
| Defect density | Confirmed defects / KLOC of application source | Report count and source-line basis | Not measured |
| Branch coverage | Covered executable branches / total executable branches * 100 | Report actual tool output; no unsupported claim | Not measured |
| Search response time | p95 elapsed time for room search with 1,000 bookings | At most 1 second on recorded local environment | Not measured |
| Maintainability | Module-level cyclomatic complexity and source size | Record tool, version and scope | Not measured |

## Measurement notes

- Record Python version, OS, hardware, dataset size, command and date with performance results.
- Exclude generated files and templates from source-code metrics unless explicitly stated.
- A passing test suite is evidence for tested behavior, not proof that the application has no defects.
- Complete and run the automated suite before reporting test or coverage results.
