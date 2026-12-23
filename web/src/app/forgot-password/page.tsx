import type { Metadata } from "next";

import { ForgotForm } from "@/app/forgot-password/forgot-form";
import { AuthShell } from "@/components/auth-shell";

export const metadata: Metadata = { title: "Forgot password" };

export default function ForgotPasswordPage() {
  return (
    <AuthShell subtitle="We'll email you a link to set a new password.">
      <ForgotForm />
    </AuthShell>
  );
}
