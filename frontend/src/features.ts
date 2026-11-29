// Turns GET /api/features into patient-safe notes about OPTIONAL features only.
type Feature = { available: boolean; optional?: boolean; label?: string; message: string };
export type Deployment = { hostedDemo: boolean; uploadsEnabled: boolean; storage: string; notice: string | null; sessionTtlSeconds: number | null };
export type FeaturesResponse = { apiKeyRequired: boolean; features: Record<string, Feature>; deployment?: Deployment } | null;

/** Hosting mode from the server. Unknown means local/Docker behaviour (uploads allowed, no public-demo banner). */
export function deploymentInfo(data: FeaturesResponse): { hostedDemo: boolean; uploadsEnabled: boolean } {
  const d = data?.deployment;
  return { hostedDemo: Boolean(d?.hostedDemo), uploadsEnabled: d ? d.uploadsEnabled !== false && !d.hostedDemo : true };
}

export function optionalFeatureNotes(data: FeaturesResponse): string[] {
  if (!data?.features) return [];
  return Object.values(data.features)
    .filter(f => f.optional && !f.available)
    .map(f => `${f.label ?? 'Optional feature'}: ${f.message}`);
}
