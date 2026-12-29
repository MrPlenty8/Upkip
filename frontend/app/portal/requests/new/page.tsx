"use client";

import { useRouter } from "next/navigation";
import { RfqForm } from "@/components/rfq-form";
import { PageHead } from "@/components/ui";

export default function NewRequest() {
  const router = useRouter();
  return (
    <div className="narrow">
      <PageHead title="Request a quote" back={["/portal/requests", "All requests"]} />
      <RfqForm isPublic={false} onDone={(r) => router.push(`/portal/requests/${r.id}`)} />
    </div>
  );
}
