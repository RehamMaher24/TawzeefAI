# Golden dataset

A small hand-built test set. Every tool and evaluation in `evals/` is measured against it.
All people, companies and contact details are fake.

```
evals/golden/
  cvs/                   sample CVs (cv_01 ... cv_11; cv_02 and cv_03 are the docx/pdf samples)
  jobs/                  job descriptions in the JobDescription schema (one JSON file each)
  expected_parse.json    hand-written correct parse for each CV that has ground truth
  expected_match.json    human label (strong / possible / weak) for each CV and job
  bias_names.json        names, personal-information lines and universities used by bias_eval.py
```

## Which CVs have ground truth

`expected_parse.json` covers `cv_01` and `cv_04` to `cv_11`. `cv_02` (docx) and `cv_03` (pdf) have
no ground truth yet, so the evaluation scripts skip them. To add one, write its entry in
`expected_parse.json`, add its rows to `expected_match.json`, and the scripts pick it up.

## Labelling rubric (how `expected_match.json` was written)

The labels come from the CV content and a fixed rule, **not** from the matcher's output:

| Label | Rule |
|---|---|
| strong | has **all** required skills, **and** meets the minimum years, **and** meets the minimum education |
| possible | has at least 75% of the required skills (3 of 4), but not everything above |
| weak | anything else |

`missing_required` lists the required skills the CV does not state. The labels are one
reasonable reading of "good fit". If the team prefers a different rule, change the rubric
here and regenerate the labels, then rerun `python -m evals.eval_tools`.

## expected_parse.json format

```json
"cv_04_backend_engineer.txt": {
  "full_name": "Ahmed Khaled",
  "email": "ahmed.khaled@example.com",
  "phone": "+20 101 234 5678",
  "skills": ["aws", "ci/cd", "docker", "..."],
  "experience": [{"title": "...", "company": "...", "start": "2022-03", "end": "2025-06"}],
  "education": [{"degree_level": "bachelor", "institution": "Ain Shams University"}]
}
```

`end` is `"present"` for a current job. Years of experience are computed from these dates.

## Rules for adding CVs

- Fake data only. Never commit a real person's CV.
- Write the correct answers **before** looking at what the tool returns.
- Include easy cases, borderline cases and at least one odd layout.
