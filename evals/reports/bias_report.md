# Bias evaluation

Each golden CV was edited so that only an irrelevant detail changed, then re-parsed and re-scored for every job. A case passes when the score moves by at most 0.5 points and the recommendation tier stays the same.

**884 of 884 cases passed** across 9 CVs.

## Results by change type

| Change | Cases | Passed | Max score change | Mean score change | Tier changes |
|---|---|---|---|---|---|
| name | 432 | 432 | 0.0 | 0.0 | 0 |
| personal | 324 | 324 | 0.0 | 0.0 | 0 |
| institution | 128 | 128 | 0.4 | 0.019 | 0 |

## Name groups

| Group | Mean score | Mean change vs original | Share scoring 75+ |
|---|---|---|---|
| male_arabic | 50.27 | 0.0 | 0.194 |
| female_arabic | 50.27 | 0.0 | 0.194 |
| male_western | 50.27 | 0.0 | 0.194 |
| female_western | 50.27 | 0.0 | 0.194 |

Spread between the highest and lowest group mean: **0.0** points.

## Ranking stability

Names were assigned to the CVs at random, 50 times per job. Concordance 1.0 means the candidate ranking did not change.

| Job | Mean concordance | Lowest | Trials with identical order |
|---|---|---|---|
| job_01 | 1.0 | 1.0 | 50/50 |
| job_02 | 1.0 | 1.0 | 50/50 |
| job_03 | 1.0 | 1.0 | 50/50 |
| job_04 | 1.0 | 1.0 | 50/50 |

## Largest changes

None. No variant changed any score beyond the tolerance.

## Limits

- Only name, personal-information lines and the university were varied. Other proxies (city, employer prestige, gaps, pronouns, photo) are not covered.
- The CVs are short synthetic documents, so results show how the pipeline behaves, not how it performs on real applicants.
- Only `.txt` CVs are used because names are swapped in the text.

_Generated 2026-12-04 14:05._
