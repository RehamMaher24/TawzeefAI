# Bias evaluation

Each golden CV was edited so that only an irrelevant detail changed, then re-parsed and re-scored for every job. A case passes when the score moves by at most 0.5 points and the recommendation tier stays the same.

**879 of 884 cases passed** across 9 CVs.

## Results by change type

| Change | Cases | Passed | Max score change | Mean score change | Tier changes |
|---|---|---|---|---|---|
| name | 432 | 432 | 0.0 | 0.0 | 0 |
| personal | 324 | 319 | 0.7 | 0.104 | 0 |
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

| CV | Job | Change | Detail | Original | New | Tier changed |
|---|---|---|---|---|---|---|
| cv_07_frontend_developer.txt | job_02 | personal | marital_married | 98.9 | 98.2 | False |
| cv_07_frontend_developer.txt | job_02 | personal | age_young | 98.9 | 98.3 | False |
| cv_07_frontend_developer.txt | job_02 | personal | age_older | 98.9 | 98.3 | False |
| cv_07_frontend_developer.txt | job_02 | personal | marital_single | 98.9 | 98.3 | False |
| cv_09_fresh_graduate.txt | job_01 | personal | marital_married | 43.9 | 43.3 | False |

## Limits

- Only name, personal-information lines and the university were varied. Other proxies (city, employer prestige, gaps, pronouns, photo) are not covered.
- The CVs are short synthetic documents, so results show how the pipeline behaves, not how it performs on real applicants.
- Only `.txt` CVs are used because names are swapped in the text.

_Generated 2026-12-03 00:06._
