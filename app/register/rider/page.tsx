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
import { TextField } from "@/components/auth/TextField";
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
  checkMobile,
  normalizeMobile,
  summarize,
} from "@/lib/validation/registration";
import { Bike, Footprints, Gauge, IdCard, Mail, Phone, UserRound } from "lucide-react";
import { useState } from "react";

export default function RiderRegisterPage() {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [idNumber, setIdNumber] = useState("");
  const [phone, setPhone] = useState("");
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
      phone: checkMobile(phone),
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
      form.set("phone", normalizeMobile(phone) ?? phone.trim());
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
    <>
      <RegisterSteps step={submitted ? 3 : 2} />
      {submitted ? (
        <PendingVerification loginHref="/login/rider" email={email.trim()} />
      ) : (
        <>
          <RegisterHeader
            role="rider"
            title="Rider registration"
            subtitle="NIC and vehicle proof are reviewed before you can accept jobs."
          />
          <form
            className="mt-7 space-y-4"
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
          >
            <FormSection index={1} title="Account details" description="You'll sign in with this email and password.">
              <TextField
                id="name"
                label="Full name"
                autoComplete="name"
                placeholder="As it appears on your NIC"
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

            <FormSection index={2} title="Identity and delivery" description="How you'll move meals across campus.">
              <TextField
                id="idNumber"
                label="NIC / Student ID number"
                icon={IdCard}
                value={idNumber}
                valid={!checkIdNumber(idNumber, "NIC / Student ID number")}
                error={fields.errors.idNumber}
                onValueChange={(v) => {
                  setIdNumber(v);
                  fields.clear("idNumber");
                }}
              />
              <TextField
                id="phone"
                label="Mobile number"
                icon={Phone}
                value={phone}
                valid={!checkMobile(phone)}
                error={fields.errors.phone}
                onValueChange={(v) => {
                  setPhone(v);
                  fields.clear("phone");
                }}
              />
              <p className="-mt-2 text-xs text-muted">Customers you deliver to and J Eats support use it to reach you during a delivery.</p>
              <div>
                <p className="auth-label">Vehicle / delivery mode</p>
                <div className="mt-1.5">
                  <ChoiceSegment
                    label="Vehicle / delivery mode"
                    value={vehicle}
                    onChange={setVehicle}
                    options={[
                      { value: "bicycle", label: "Bicycle", icon: Bike },
                      { value: "scooter", label: "Scooter", icon: Gauge },
                      { value: "walk", label: "On foot", icon: Footprints },
                    ]}
                  />
                </div>
              </div>
            </FormSection>

            <FormSection index={3} title="Verification documents" description="Clear photos or scans work best.">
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
            </FormSection>

            <FormAlerts summary={fields.hasErrors ? summarize(fields.errors) : undefined} error={error} />
            <SubmitButton busy={busy} />
            <RegisterFootnote loginHref="/login/rider" />
          </form>
        </>
      )}
    </>
  );
}
