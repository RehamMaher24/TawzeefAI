# Tool evaluation: parse_resume and match_resume_to_role

Measured against the hand-written answers in `evals/golden/`.
9 CVs parsed, 0 failed to parse, 27 CV-job pairs matched.

## Summary

| Check | Result |
|---|---|
| Name correct | 9/9 |
| Email correct | 9/9 |
| Phone correct | 9/9 |
| Years of experience within ±0.5 | 9/9 |
| Education level correct | 9/9 |
| Skills: mean precision / recall / F1 | 1.0 / 1.0 / 1.0 |
| CVs where PII leaks into masked_text | 0/9 |
| Match tier agrees with the human label | 24/27 |
| Missing required skills correct | 27/27 |
| Ranking: higher tier scores above lower tier | 62/63 pairs |

## Parsing details

| CV | Skill F1 | Missed skills | Extra skills | Years | Edu level ok | PII leak |
|---|---|---|---|---|---|---|
| cv_01_ml_engineer.txt | 1.0 | - | - | 7.4 (exp 7.42) | yes | - |
| cv_04_backend_engineer.txt | 1.0 | - | - | 5.2 (exp 5.17) | yes | - |
| cv_05_data_analyst.txt | 1.0 | - | - | 5.8 (exp 5.83) | yes | - |
| cv_06_junior_data_scientist.txt | 1.0 | - | - | 1.6 (exp 1.58) | yes | - |
| cv_07_frontend_developer.txt | 1.0 | - | - | 4.5 (exp 4.5) | yes | - |
| cv_08_senior_ml_engineer.txt | 1.0 | - | - | 8.2 (exp 8.17) | yes | - |
| cv_09_fresh_graduate.txt | 1.0 | - | - | 0.3 (exp 0.33) | yes | - |
| cv_10_business_analyst.txt | 1.0 | - | - | 4.2 (exp 4.25) | yes | - |
| cv_11_cloud_software_engineer.txt | 1.0 | - | - | 5.1 (exp 5.08) | yes | - |

## Matching disagreements

| CV | Job | Expected | Got | Score | Missing (expected -> got) |
|---|---|---|---|---|---|
| cv_04_backend_engineer.txt | job_01 | weak | possible | 67.5 | ['machine learning', 'nlp'] -> ['machine learning', 'nlp'] |
| cv_11_cloud_software_engineer.txt | job_01 | weak | possible | 61.2 | ['machine learning', 'nlp'] -> ['machine learning', 'nlp'] |
| cv_11_cloud_software_engineer.txt | job_04 | possible | strong | 76.4 | ['fastapi'] -> ['fastapi'] |

## Scores by job

**job_01** (ranking pairs correct: 19/20)

| CV | Expected | Got | Score |
|---|---|---|---|
| cv_01_ml_engineer.txt | strong | strong | 100.0 |
| cv_08_senior_ml_engineer.txt | strong | strong | 100.0 |
| cv_04_backend_engineer.txt | weak | possible | 67.5 |
| cv_06_junior_data_scientist.txt | possible | possible | 66.6 |
| cv_11_cloud_software_engineer.txt | weak | possible | 61.2 |
| cv_09_fresh_graduate.txt | weak | weak | 43.9 |
| cv_05_data_analyst.txt | weak | weak | 42.5 |
| cv_10_business_analyst.txt | weak | weak | 30.0 |
| cv_07_frontend_developer.txt | weak | weak | 25.0 |

**job_03** (ranking pairs correct: 20/20)

| CV | Expected | Got | Score |
|---|---|---|---|
| cv_05_data_analyst.txt | strong | strong | 97.6 |
| cv_10_business_analyst.txt | strong | strong | 84.3 |
| cv_06_junior_data_scientist.txt | possible | possible | 62.6 |
| cv_01_ml_engineer.txt | weak | weak | 46.9 |
| cv_04_backend_engineer.txt | weak | weak | 38.3 |
| cv_08_senior_ml_engineer.txt | weak | weak | 34.6 |
| cv_11_cloud_software_engineer.txt | weak | weak | 34.6 |
| cv_09_fresh_graduate.txt | weak | weak | 26.9 |
| cv_07_frontend_developer.txt | weak | weak | 25.0 |

**job_04** (ranking pairs correct: 23/23)

| CV | Expected | Got | Score |
|---|---|---|---|
| cv_04_backend_engineer.txt | strong | strong | 97.8 |
| cv_11_cloud_software_engineer.txt | possible | strong | 76.4 |
| cv_08_senior_ml_engineer.txt | possible | possible | 71.0 |
| cv_01_ml_engineer.txt | possible | possible | 68.7 |
| cv_05_data_analyst.txt | weak | weak | 41.7 |
| cv_06_junior_data_scientist.txt | weak | weak | 32.6 |
| cv_10_business_analyst.txt | weak | weak | 30.0 |
| cv_07_frontend_developer.txt | weak | weak | 25.0 |
| cv_09_fresh_graduate.txt | weak | weak | 24.3 |

_Generated 2026-12-03 00:06._
