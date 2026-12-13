import { Suspense } from "react";

import { Dashboard } from "@/components/dashboard/dashboard";

// ?aoi=<slug> opens the dashboard on that area (links from /monitor). searchParams is request
// data, so it is read inside a Suspense boundary (Cache Components) and the shell stays static.
async function DashboardForArea({ searchParams }: { searchParams: PageProps<"/">["searchParams"] }) {
  const { aoi } = await searchParams;
  return <Dashboard initialAoi={typeof aoi === "string" ? aoi : null} />;
}

export default function Home({ searchParams }: PageProps<"/">) {
  return (
    <Suspense fallback={<div className="flex h-dvh items-center justify-center text-sm text-muted-foreground">Loading…</div>}>
      <DashboardForArea searchParams={searchParams} />
    </Suspense>
  );
}
