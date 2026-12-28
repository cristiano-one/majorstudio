import { normalizeClinicSlug } from "@/lib/public";
import { getPublicClinicInfoServer } from "@/lib/public-server";
import { buildClinicManifest } from "@/lib/pwa";

export const dynamic = "force-dynamic";

export async function GET(
  _request: Request,
  context: { params: Promise<{ slug: string }> },
): Promise<Response> {
  const { slug } = await context.params;
  const normalized = normalizeClinicSlug(slug);
  const info = normalized
    ? await getPublicClinicInfoServer(normalized)
    : null;

  const manifest = buildClinicManifest({
    slug: normalized ?? slug,
    tenantName: info?.tenant_name,
    themeColor: info?.theme_primary_color,
    locale: info?.locale,
  });

  return new Response(JSON.stringify(manifest), {
    status: 200,
    headers: {
      "Content-Type": "application/manifest+json; charset=utf-8",
      "Cache-Control": "public, max-age=300",
    },
  });
}
