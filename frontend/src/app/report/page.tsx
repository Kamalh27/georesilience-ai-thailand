import { connection } from "next/server";
import { Suspense } from "react";

import { ReportForm } from "@/components/report/report-form";

export const metadata = { title: "Report flooding · แจ้งน้ำท่วม" };

// The form defaults to the current time, so render it per request, not at build time.
async function Form() {
  await connection();
  return <ReportForm />;
}

export default function Page() {
  return (
    <Suspense>
      <Form />
    </Suspense>
  );
}
