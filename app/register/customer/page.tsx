"use client";

import { ChoiceSegment } from "@/components/auth/ChoiceSegment";
import { DocumentUploadField } from "@/components/auth/DocumentUploadField";
import { PasswordField } from "@/components/auth/PasswordField";
import { PendingVerification } from "@/components/auth/PendingVerification";
import {
  FormAlerts,
  FormSection,
  RegisterFootnote,
  RegisterHeader,
  RegisterSteps,
  SubmitButton,
} from "@/components/auth/RegisterParts";
import { SelectField } from "@/components/auth/SelectField";
import { TextField } from "@/components/auth/TextField";
import { registerWithDocuments } from "@/lib/api/auth";
import { FACULTIES } from "@/lib/faculties";
import { useFieldErrors } from "@/lib/hooks/useFieldErrors";
import type { CustomerSubRole } from "@/lib/types";
import {
  checkDocument,
  checkEmail,
  checkFaculty,
  checkIdNumber,
  checkName,
  checkPassword,
  checkRequired,
  collectErrors,
  MIN_PASSWORD,
  summarize,
} from "@/lib/validation/registration";
import { Building2, GraduationCap, IdCard, Mail, UserRound } from "lucide-react";
import { useState } from "react";

const COPY: Record<
  CustomerSubRole,
  { idLabel: string; extraLabel?: string; extraHint?: string; docLabel: string; docHint: string }
> = {
  student: {
    idLabel: "University Registration Number",
    docLabel: "University Student ID Card",
    docHint: "Upload a clear photo or scan of your university student ID card (record books are not accepted)",
  },
  academic: {
    idLabel: "Academic Staff ID",
    extraLabel: "Faculty / Department",
    extraHint: "e.g. Faculty of Applied Sciences",
    docLabel: "Academic Staff ID or Appointment Letter",
    docHint: "Upload your academic ID or appointment letter",
  },
  "non-academic": {
    idLabel: "Employee / Staff Number",
    extraLabel: "Division / Unit",
    extraHint: "e.g. Maintenance Division",
    docLabel: "Non-Academic Staff ID or Service Letter",
    docHint: "Upload your staff ID or service letter",
  },
};

export default function CustomerRegisterPage() {
  const [subRole, setSubRole] = useState<CustomerSubRole>("student");
  const copy = COPY[subRole];
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [idNumber, setIdNumber] = useState("");
  const [extra, setExtra] = useState("");
  const [faculty, setFaculty] = useState("");
  const [doc, setDoc] = useState<File | null>(null);
  const [error, setError] = useState("");
  const fields = useFieldErrors();
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  async function submit() {
    setError("");
    const errors = collectErrors({
      name: checkName(name),
      email: checkEmail(email),
      password: checkPassword(password),
      idNumber: checkIdNumber(idNumber, copy.idLabel),
      faculty: subRole === "student" ? checkFaculty(faculty) : undefined,
      extra: copy.extraLabel ? checkRequired(extra, copy.extraLabel) : undefined,
      doc: checkDocument(doc, copy.docLabel),
    });
    fields.setErrors(errors);
    if (Object.keys(errors).length) return;
    setBusy(true);
    try {
      const form = new FormData();
      form.set("role", "customer");
      form.set("name", name.trim());
      form.set("email", email.trim());
      form.set("password", password);
      form.set("idNumber", idNumber.trim());
      form.set("customerSubRole", subRole);
      if (subRole === "student") form.set("faculty", faculty);
      if (extra.trim()) form.set("extra", extra.trim());
      form.set("verificationDoc", doc!);
      form.set("verificationDocKind", copy.docLabel);
      await registerWithDocuments(form);
      setSubmitted(true);
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : "Unable to submit registration. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <RegisterSteps step={submitted ? 3 : 2} />
      {submitted ? (
        <PendingVerification loginHref="/login/customer" email={email.trim()} />
      ) : (
        <>
          <RegisterHeader
            role="customer"
            title="Customer registration"
            subtitle="Campus ID verification is required before you can order."
          />
          <form
            className="mt-7 space-y-4"
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
          >
            <FormSection index={1} title="Who you are on campus" description="Pick the option that matches your university ID.">
              <ChoiceSegment
                label="Customer type"
                value={subRole}
                onChange={(value) => {
                  // Clicking the type that is already selected must not drop the uploaded document.
                  if (value === subRole) return;
                  setSubRole(value);
                  setExtra("");
                  setFaculty("");
                  setDoc(null);
                  fields.setErrors({});
                }}
                options={[
                  { value: "student", label: "Student" },
                  { value: "academic", label: "Academic Staff" },
                  { value: "non-academic", label: "Non-Academic Staff" },
                ]}
              />
            </FormSection>

            <FormSection index={2} title="Account details" description="You'll sign in with this email and password.">
              <TextField
                id="name"
                label="Full name"
                autoComplete="name"
                placeholder="As it appears on your ID"
                icon={UserRound}
                value={name}
                valid={!checkName(name)}
                error={fields.errors.name}
                onValueChange={(v) => {
                  setName(v);
                  fields.clear("name");
                }}
              />
              <TextField
                id="email"
                label="Email"
                type="email"
                autoComplete="email"
                placeholder="name@sjp.ac.lk"
                icon={Mail}
                value={email}
                valid={!checkEmail(email)}
                error={fields.errors.email}
                onValueChange={(v) => {
                  setEmail(v);
                  fields.clear("email");
                }}
              />
              <PasswordField
                id="password"
                hint={`At least ${MIN_PASSWORD} characters`}
                autoComplete="new-password"
                meter
                value={password}
                error={fields.errors.password}
                onValueChange={(v) => {
                  setPassword(v);
                  fields.clear("password");
                }}
              />
            </FormSection>

            <FormSection index={3} title="Campus identity" description="Used by administrators to confirm you belong to the university.">
              <TextField
                id="idNumber"
                label={copy.idLabel}
                icon={IdCard}
                value={idNumber}
                valid={!checkIdNumber(idNumber, copy.idLabel)}
                error={fields.errors.idNumber}
                onValueChange={(v) => {
                  setIdNumber(v);
                  fields.clear("idNumber");
                }}
              />
              {subRole === "student" && (
                <SelectField
                  id="faculty"
                  label="Faculty"
                  hint="Required for students"
                  icon={GraduationCap}
                  value={faculty}
                  required
                  error={fields.errors.faculty}
                  onChange={(e) => {
                    setFaculty(e.target.value);
                    fields.clear("faculty");
                  }}
                >
                  <option value="">Choose your faculty</option>
                  {FACULTIES.map((f) => (
                    <option key={f.code} value={f.code}>
                      {f.label}
                    </option>
                  ))}
                </SelectField>
              )}
              {copy.extraLabel && (
                <TextField
                  id="extra"
                  label={copy.extraLabel}
                  placeholder={copy.extraHint}
                  icon={Building2}
                  value={extra}
                  valid={!checkRequired(extra, copy.extraLabel)}
                  error={fields.errors.extra}
                  onValueChange={(v) => {
                    setExtra(v);
                    fields.clear("extra");
                  }}
                />
              )}
              <DocumentUploadField
                key={subRole}
                label={copy.docLabel}
                hint={copy.docHint}
                file={doc}
                error={fields.errors.doc}
                onChange={(file) => {
                  setDoc(file);
                  fields.clear("doc");
                }}
              />
            </FormSection>

            <FormAlerts summary={fields.hasErrors ? summarize(fields.errors) : undefined} error={error} />
            <SubmitButton busy={busy} />
            <RegisterFootnote loginHref="/login/customer" />
          </form>
        </>
      )}
    </>
  );
}
