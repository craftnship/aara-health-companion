// Turns GET /api/features into patient-safe notes about OPTIONAL features only.
type Feature = { available: boolean; optional?: boolean; label?: string; message: string };
export type FeaturesResponse = { apiKeyRequired: boolean; features: Record<string, Feature> } | null;

export function optionalFeatureNotes(data: FeaturesResponse): string[] {
  if (!data?.features) return [];
  return Object.values(data.features)
    .filter(f => f.optional && !f.available)
    .map(f => `${f.label ?? 'Optional feature'}: ${f.message}`);
}
