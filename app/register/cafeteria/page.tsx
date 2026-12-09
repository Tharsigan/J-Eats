"use client";

import { DocumentUploadField } from "@/components/auth/DocumentUploadField";
import { PendingVerification } from "@/components/auth/PendingVerification";
import { TextField } from "@/components/auth/TextField";
import { AuthShell } from "@/components/layout/AuthShell";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { registerWithDocuments } from "@/lib/api/auth";
import { useFieldErrors } from "@/lib/hooks/useFieldErrors";
import {
  checkDocument,
  checkEmail,
  checkName,
  checkPassword,
  collectErrors,
  MIN_PASSWORD,
  summarize,
} from "@/lib/validation/registration";
import { useState } from "react";

export default function CafeteriaRegisterPage() {
  const [stallName, setStallName] = useState("");
  const [ownerName, setOwnerName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [tenderDoc, setTenderDoc] = useState<File | null>(null);
  const [foodDoc, setFoodDoc] = useState<File | null>(null);
  const [error, setError] = useState("");
  const fields = useFieldErrors();
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  async function submit() {
    setError("");
    const errors = collectErrors({
      stallName: checkName(stallName, "the cafeteria or stall name"),
      ownerName: checkName(ownerName, "the owner's full name"),
      email: checkEmail(email),
      password: checkPassword(password),
      tenderDoc: checkDocument(tenderDoc, "tender approval letter"),
      foodDoc: checkDocument(foodDoc, "food handling or business registration certificate"),
    });
    fields.setErrors(errors);
    if (Object.keys(errors).length) return;
    setBusy(true);
    try {
      const form = new FormData();
      form.set("role", "cafeteria");
      form.set("name", stallName.trim());
      form.set("email", email.trim());
      form.set("password", password);
      form.set("extra", `Owner: ${ownerName.trim()}`);
      form.set("verificationDoc", tenderDoc!);
      form.set("verificationDocKind", "University Canteen Tender Approval Letter");
      form.set("verificationDoc2", foodDoc!);
      form.set("verificationDocKind2", "Food Handling / Business Registration Certificate");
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
        <PendingVerification loginHref="/login/cafeteria" email={email.trim()} />
      ) : (
        <Card className="p-8">
          <h1 className="text-3xl font-bold tracking-tight">Cafeteria registration</h1>
          <p className="mt-2 text-sm text-muted">Tender and food-handling documents are reviewed before activation.</p>
          <form
            className="mt-6 space-y-4"
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
          >
            <TextField
              id="stallName"
              label="Cafeteria / stall name"
              autoComplete="organization"
              value={stallName}
              error={fields.errors.stallName}
              onValueChange={(v) => {
                setStallName(v);
                fields.clear("stallName");
              }}
            />
            <TextField
              id="ownerName"
              label="Owner full name"
              autoComplete="name"
              value={ownerName}
              error={fields.errors.ownerName}
              onValueChange={(v) => {
                setOwnerName(v);
                fields.clear("ownerName");
              }}
            />
            <TextField
              id="email"
              label="Owner email"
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
            <DocumentUploadField
              label="University Canteen Tender Approval Letter"
              hint="Upload the current tender or stall approval letter"
              file={tenderDoc}
              error={fields.errors.tenderDoc}
              onChange={(file) => {
                setTenderDoc(file);
                fields.clear("tenderDoc");
              }}
            />
            <DocumentUploadField
              label="Food Handling / Business Registration Certificate"
              hint="Upload food-handling certification or business registration"
              file={foodDoc}
              error={fields.errors.foodDoc}
              onChange={(file) => {
                setFoodDoc(file);
                fields.clear("foodDoc");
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
