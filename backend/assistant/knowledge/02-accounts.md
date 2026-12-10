---
id: accounts
title: User accounts, sign-in and passwords
roles: all
source_files: backend/routes/auth.py, app/register/customer/page.tsx, app/register/rider/page.tsx, app/register/cafeteria/page.tsx, app/forgot-password/page.tsx, components/customer/ProfileView.tsx
last_verified: 2026-12-09
---

## Creating an account
1. Open Register (/register) and choose Customer, Rider or Cafeteria.
2. Customers choose Student, Academic Staff or Non-Academic Staff, enter name, email, password and their ID number (for students, the university registration number), and upload a verification document (for students, the university student ID card only, as record books are not accepted; for academic staff, a staff ID or appointment letter).
3. Riders upload an NIC or student ID and a driving licence or vehicle proof.
4. Cafeterias upload the university canteen tender approval letter and a food handling or business registration certificate.
5. J-Eats emails a confirmation link. Click it to confirm your email.
6. An administrator then reviews the application. Until it is approved, signing in says the account is under review.
Passwords must be 6 to 128 characters.

## Signing in
Go to Sign in (/login), choose your account type, and enter your email or campus ID and password. Too many wrong passwords lock sign-in for that account for a while (about 15 minutes). A sign-in lasts about 8 hours.

## Forgot password
Use "Forgot password" (/forgot-password) and enter the email you registered with. J-Eats emails a reset link that works once and expires after 30 minutes. For privacy, the page answers the same way whether or not the email has an account.

## Changing your password or profile
Customers can change their name, phone number and password on the Profile page (/customer/profile). Changing or resetting the password signs the account out on every device.

## Signing out
Sign out from the sidebar. It signs the account out everywhere.

## Suspended or rejected accounts
An administrator can suspend an account; it then cannot sign in. If an application was rejected or an account was suspended, contact J-Eats support at hello@jeats.lk.

## Deleting an account
There is no delete-account option in J-Eats yet. Contact hello@jeats.lk.
