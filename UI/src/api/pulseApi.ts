export type GenerateResponse = {
  iso_week: string;
  review_count: number;
  theme_count: number;
  status: "completed" | "partial" | "failed";
  doc_skipped?: boolean;
  mail_skipped?: boolean;
  errors?: string[];
  doc?: {
    section_link: string;
    document_id: string;
    section_heading?: string;
    skipped_duplicate?: boolean;
  };
  mail?: {
    draft_ids: string[];
    message_ids?: string[];
    recipients: string[];
    section_link?: string;
    skipped_duplicate?: boolean;
  };
};

export function formatGenerateMessage(result: GenerateResponse): {
  type: "ok" | "err";
  message: string;
} {
  if (result.status === "failed") {
    return {
      type: "err",
      message: result.errors?.join(" ") ?? "Generate failed.",
    };
  }

  if (result.status === "partial") {
    return {
      type: "err",
      message: result.errors?.[0] ?? "Draft could not be fully generated.",
    };
  }

  if (!result.doc && !result.mail) {
    return {
      type: "err",
      message: "Could not generate draft. Check your .env settings.",
    };
  }

  const docSkipped = result.doc_skipped || result.doc?.skipped_duplicate;
  const mailSkipped = result.mail_skipped || result.mail?.skipped_duplicate;

  if (docSkipped && mailSkipped) {
    return { type: "ok", message: "Draft already generated for this week." };
  }

  return { type: "ok", message: "Draft generated successfully." };
}

export async function generatePulse(
  isoWeek?: string,
  force = false,
): Promise<GenerateResponse> {
  const res = await fetch("/api/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ iso_week: isoWeek, force }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail =
      typeof body.detail === "string"
        ? body.detail
        : `Generate failed (${res.status})`;
    throw new Error(detail);
  }
  return body as GenerateResponse;
}

export async function openGoogleDoc(isoWeek?: string): Promise<string> {
  const params = isoWeek ? `?iso_week=${encodeURIComponent(isoWeek)}` : "";
  const res = await fetch(`/api/doc/link${params}`);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(
      typeof body.detail === "string"
        ? body.detail
        : `Could not open report (${res.status})`,
    );
  }
  const link = (body as { section_link?: string }).section_link;
  if (!link) {
    throw new Error("Google Doc link missing from server response.");
  }
  window.open(link, "_blank", "noopener,noreferrer");
  return link;
}
