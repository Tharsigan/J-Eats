"use client";

import { DocumentUploadField } from "@/components/auth/DocumentUploadField";
import { PendingVerification } from "@/components/auth/PendingVerification";
import { TextField } from "@/components/auth/TextField";
import { AuthShell } from "@/components/layout/AuthShell";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { registerWithDocuments } from "@/lib/api/auth";
import { useFieldErrors } from "@/lib/hooks/useFieldErrors";
import {
  checkDocument,
  checkEmail,
  checkIdNumber,
  checkName,
  checkPassword,
  collectErrors,
  MIN_PASSWORD,
  summarize,
} from "@/lib/validation/registration";
import { useState } from "react";

export default function RiderRegisterPage() {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [idNumber, setIdNumber] = useState("");
  const [vehicle, setVehicle] = useState("bicycle");
  const [idDoc, setIdDoc] = useState<File | null>(null);
  const [licenseDoc, setLicenseDoc] = useState<File | null>(null);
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
      idNumber: checkIdNumber(idNumber, "NIC / Student ID number"),
      idDoc: checkDocument(idDoc, "NIC / Student ID"),
      licenseDoc: checkDocument(licenseDoc, "driving license or vehicle proof"),
    });
    fields.setErrors(errors);
    if (Object.keys(errors).length) return;
    setBusy(true);
    try {
      const form = new FormData();
      form.set("role", "courier");
      form.set("name", name.trim());
      form.set("email", email.trim());
      form.set("password", password);
      form.set("idNumber", idNumber.trim());
      form.set("extra", vehicle);
      form.set("verificationDoc", idDoc!);
      form.set("verificationDocKind", "NIC / Student ID");
      form.set("verificationDoc2", licenseDoc!);
      form.set("verificationDocKind2", "Driving License / Vehicle Proof");
      await registerWithDocuments(form);
      setSubmitted(true);
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : "Unable to submit registration. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell>
      {submitted ? (
        <PendingVerification loginHref="/login/rider" email={email.trim()} />
      ) : (
        <Card className="p-8">
          <h1 className="text-3xl font-bold tracking-tight">Rider registration</h1>
          <p className="mt-2 text-sm text-muted">NIC and vehicle proof are reviewed before you can accept jobs.</p>
          <form
            className="mt-6 space-y-4"
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
          >
            <TextField
              id="name"
              label="Full name"
              autoComplete="name"
              value={name}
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
              value={email}
              error={fields.errors.email}
              onValueChange={(v) => {
                setEmail(v);
                fields.clear("email");
              }}
            />
            <TextField
              id="password"
              label="Password"
              hint={`At least ${MIN_PASSWORD} characters`}
              type="password"
              autoComplete="new-password"
              value={password}
              error={fields.errors.password}
              onValueChange={(v) => {
                setPassword(v);
                fields.clear("password");
              }}
            />
            <TextField
              id="idNumber"
              label="NIC / Student ID number"
              value={idNumber}
              error={fields.errors.idNumber}
              onValueChange={(v) => {
                setIdNumber(v);
                fields.clear("idNumber");
              }}
            />
            <div>
              <p className="text-sm font-semibold">Vehicle / delivery mode</p>
              <div className="mt-2">
                <SegmentedControl
                  value={vehicle}
                  onChange={setVehicle}
                  options={[
                    { value: "bicycle", label: "Bicycle" },
                    { value: "scooter", label: "Scooter" },
                    { value: "walk", label: "On foot" },
                  ]}
                />
              </div>
            </div>
            <DocumentUploadField
              label="NIC / Student ID"
              hint="Upload a clear copy of your NIC or student ID"
              file={idDoc}
              error={fields.errors.idDoc}
              onChange={(file) => {
                setIdDoc(file);
                fields.clear("idDoc");
              }}
            />
            <DocumentUploadField
              label="Driving License / Vehicle Proof"
              hint="Upload a license, registration, or campus vehicle permit"
              file={licenseDoc}
              error={fields.errors.licenseDoc}
              onChange={(file) => {
                setLicenseDoc(file);
                fields.clear("licenseDoc");
              }}
            />
            {fields.hasErrors && (
              <p role="alert" className="note-danger rounded-xl px-3 py-2 text-sm">
                {summarize(fields.errors)}
              </p>
            )}
            {error && <p role="alert" className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
            <Button type="submit" disabled={busy}>
              {busy ? "Submitting…" : "Submit for verification"}
            </Button>
          </form>
        </Card>
      )}
    </AuthShell>
  );
}
