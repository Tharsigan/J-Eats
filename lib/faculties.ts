/**
 * The 11 faculties of the University of Sri Jayewardenepura.
 * Customer -> Student accounts pick one at registration; the code is stored in
 * users.faculty. Keep this list in step with backend/faculties.py.
 */
export const FACULTIES = [
  { code: "applied-sciences", label: "Faculty of Applied Sciences", short: "Applied Sciences" },
  { code: "management-studies-commerce", label: "Faculty of Management Studies and Commerce", short: "Management" },
  { code: "humanities-social-sciences", label: "Faculty of Humanities and Social Sciences", short: "Humanities" },
  { code: "medical-sciences", label: "Faculty of Medical Sciences", short: "Medical" },
  { code: "graduate-studies", label: "Faculty of Graduate Studies", short: "Graduate Studies" },
  { code: "engineering", label: "Faculty of Engineering", short: "Engineering" },
  { code: "technology", label: "Faculty of Technology", short: "Technology" },
  { code: "allied-health-sciences", label: "Faculty of Allied Health Sciences", short: "Allied Health" },
  { code: "urban-aquatic-bioresources", label: "Faculty of Urban and Aquatic Bioresources", short: "Urban & Aquatic" },
  { code: "dental-sciences", label: "Faculty of Dental Sciences", short: "Dental" },
  { code: "computing", label: "Faculty of Computing", short: "Computing" },
] as const;

export type FacultyCode = (typeof FACULTIES)[number]["code"];

export function isFacultyCode(code: string | undefined | null): code is FacultyCode {
  return FACULTIES.some((f) => f.code === code);
}

export function facultyLabel(code: string | undefined | null): string | undefined {
  return FACULTIES.find((f) => f.code === code)?.label;
}
