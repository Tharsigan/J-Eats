"""The faculties of the University of Sri Jayewardenepura.

Customer -> Student accounts pick one at registration (users.faculty holds the
code). Keep this list in step with lib/faculties.ts.
"""

FACULTIES: dict[str, str] = {
    "applied-sciences": "Faculty of Applied Sciences",
    "management-studies-commerce": "Faculty of Management Studies and Commerce",
    "humanities-social-sciences": "Faculty of Humanities and Social Sciences",
    "medical-sciences": "Faculty of Medical Sciences",
    "graduate-studies": "Faculty of Graduate Studies",
    "engineering": "Faculty of Engineering",
    "technology": "Faculty of Technology",
    "allied-health-sciences": "Faculty of Allied Health Sciences",
    "urban-aquatic-bioresources": "Faculty of Urban and Aquatic Bioresources",
    "dental-sciences": "Faculty of Dental Sciences",
    "computing": "Faculty of Computing",
}


def faculty_label(code: str | None) -> str | None:
    return FACULTIES.get(code) if code else None
