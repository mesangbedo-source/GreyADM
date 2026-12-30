# MOK enrollment procedure (GreyADM / greyadm)

Module: **Security → Secure Boot and MOK** (native `mokutil` backend;
no replacement utility, no AI-authorized enrollment).

## Procedure

1. Open **Security → Secure Boot and MOK**.
2. **Secure Boot Status** shows `mokutil --sb-state` plus UEFI firmware
   detection (`/sys/firmware/efi`).
3. **List Enrolled MOKs** / **List Pending Enrollments** show the current
   `mokutil --list-enrolled` / `--list-new` state (fingerprint + issuer).
4. **Enroll MOK**:
   - UEFI and mokutil presence are checked first; non-UEFI systems get an
     informative message.
   - Enter the path of a **DER public certificate** (`.der`). PEM files
     are rejected with the conversion command
     (`openssl x509 -inform pem -in x.crt -outform der -out x.der`).
     Private keys must never be enrolled.
   - Subject, issuer and SHA1 fingerprint are displayed (openssl).
   - Already-enrolled / already-pending certificates are detected and
     the request is refused (no duplicates).
   - Explicit confirmation is required. `mokutil --import` then runs on
     the terminal with the ncurses screen suspended: **enter and confirm
     the one-time MOK password directly** — GreyADM never sees, records or
     logs it.
   - After a successful request, GreyADM verifies the certificate appears
     in `--list-new` (pending) and shows the MokManager completion
     steps.
5. Complete enrollment **at the next reboot** (GreyADM never reboots for
   you): MokManager → *Enroll MOK* → Continue → one-time password →
   Yes → reboot.
6. **Verify MOK Enrollment** after rebooting: `mokutil --test-key`
   reports enrolled / not enrolled (mokutil 0.6 "is (not) enrolled" and
   older "returned 0/1" formats both parsed).

## Safety

- Enrollment is conventional OK with explicit confirmation only; AI OK
  never authorizes it.
- No delete/reset/revoke actions are exposed; Secure Boot state is never
  changed; no automatic reboot; GRUB profiles untouched.
- Pending request vs. enrolled certificate are always distinguished.

## Limitations

- Enrollment completion requires a physical reboot into MokManager
  (out of scope for automation).
- `mokutil --test-key` may print a harmless "Failed to access kernel
  trusted keyring" note on some kernels; the result line is still parsed.