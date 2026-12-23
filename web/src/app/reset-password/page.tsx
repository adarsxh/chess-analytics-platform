import type { Metadata } from "next";
import { Suspense } from "react";

import { ResetForm } from "@/app/reset-password/reset-form";
import { AuthShell } from "@/components/auth-shell";

// The token is in the URL: never send it on to another site as a Referer.
export const metadata: Metadata = { title: "Set a new password", referrer: "no-referrer" };

export default function ResetPasswordPage() {
  return (
    <AuthShell subtitle="Choose a new password for your account.">
      <Suspense>
        <ResetForm />
      </Suspense>
    </AuthShell>
  );
}
