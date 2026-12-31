import { redirect } from "next/navigation";

// Saved generations live at /result (per logged-in user, loaded from the backend).
export default function ResultsRedirect() {
  redirect("/result");
}
