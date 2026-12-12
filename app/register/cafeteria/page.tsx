"use client";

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
import { TextField } from "@/components/auth/TextField";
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
import { Mail, Store, UserRound } from "lucide-react";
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
    <>
      <RegisterSteps step={submitted ? 3 : 2} />
      {submitted ? (
        <PendingVerification loginHref="/login/cafeteria" email={email.trim()} />
      ) : (
        <>
          <RegisterHeader
            role="cafeteria"
            title="Cafeteria registration"
            subtitle="Tender and food-handling documents are reviewed before activation."
          />
          <form
            className="mt-7 space-y-4"
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
          >
            <FormSection index={1} title="Your canteen" description="How students will find you on J Eats.">
              <TextField
                id="stallName"
                label="Cafeteria / stall name"
                autoComplete="organization"
                placeholder="e.g. Green Cafe"
                icon={Store}
                value={stallName}
                valid={!checkName(stallName, "the cafeteria or stall name")}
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
                icon={UserRound}
                value={ownerName}
                valid={!checkName(ownerName, "the owner's full name")}
                error={fields.errors.ownerName}
                onValueChange={(v) => {
                  setOwnerName(v);
                  fields.clear("ownerName");
                }}
              />
            </FormSection>

            <FormSection index={2} title="Account details" description="The owner signs in with this email and password.">
              <TextField
                id="email"
                label="Owner email"
                type="email"
                autoComplete="email"
                placeholder="owner@example.com"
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

            <FormSection index={3} title="Verification documents" description="Both are needed before your stall goes live.">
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
            </FormSection>

            <FormAlerts summary={fields.hasErrors ? summarize(fields.errors) : undefined} error={error} />
            <SubmitButton busy={busy} />
            <RegisterFootnote loginHref="/login/cafeteria" />
          </form>
        </>
      )}
    </>
  );
}
