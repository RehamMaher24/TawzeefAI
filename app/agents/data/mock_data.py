"""Mock data used when the Feature Flags are on (offline/demo mode)."""

MOCK_JOBS = {
    "job_01": {
        "id": "job_01",
        "title": "Machine Learning Engineer",
        "description": (
            "Build and deploy NLP models for our recruitment platform. "
            "2+ years of experience with Python and machine learning in production."
        ),
        "required_skills": ["python", "machine learning", "nlp", "docker"],
        "nice_to_have_skills": ["fastapi", "aws"],
        "experience_years": 2,
        "qualifications": "Bachelor degree in Computer Science or related field",
        "is_open": True,
    },
    "job_02": {
        "id": "job_02",
        "title": "Frontend Web Developer",
        "description": "Build responsive web applications using React, TypeScript, HTML, and CSS.",
        "required_skills": ["javascript", "react", "html", "css"],
        "nice_to_have_skills": ["typescript", "git"],
        "experience_years": 1,
        "qualifications": "Bachelor degree in Computer Science",
        "is_open": True,
    },
    "job_04": {
        "id": "job_04",
        "title": "Data Analyst",
        "description": "Analyze recruitment and business metrics using SQL, Python, Excel, and Power BI.",
        "required_skills": ["sql", "data analysis", "excel", "power bi"],
        "nice_to_have_skills": ["python", "tableau"],
        "experience_years": 3,
        "qualifications": "Bachelor degree in Computer Science, Statistics, or Business",
        "is_open": True,
    },
}

MOCK_POLICIES = [
    {
        "keywords": ["leave", "vacation", "sick", "إجازة", "اجازة"],
        "answer": (
            "Employees receive paid vacation and sick leave according to company policy. "
            "Submit leave requests through HR in advance for manager approval."
        ),
        "source": "DATA/policies/clef/Vacation and Sick Leave.md",
    },
    {
        "keywords": ["remote", "work from home", "wfh", "عن بعد"],
        "answer": (
            "Remote work is supported with team alignment on core working hours, "
            "communication expectations, and equipment security."
        ),
        "source": "DATA/policies/clef/Working Remotely.md",
    },
    {
        "keywords": ["holiday", "holidays", "عطلة", "عطلات"],
        "answer": "Official paid public holidays are published annually in the company Holiday List.",
        "source": "DATA/policies/clef/Holiday List.md",
    },
    {
        "keywords": ["referral", "bonus", "ترشيح", "مكافأة"],
        "answer": "Employees who refer a successful hire are eligible for a referral bonus after probation.",
        "source": "DATA/policies/clef/Referral Bonuses.md",
    },
]

MOCK_SLOTS = [
    {"id": "SLOT-101", "starts_at": "2026-12-08 11:00 AM", "ends_at": "2026-12-08 11:45 AM", "status": "available"},
    {"id": "SLOT-102", "starts_at": "2026-12-09 02:00 PM", "ends_at": "2026-12-09 02:45 PM", "status": "available"},
    {"id": "SLOT-103", "starts_at": "2026-12-10 04:00 PM", "ends_at": "2026-12-10 04:45 PM", "status": "available"},
]

MOCK_AUDIT_LOG: list[dict] = []
