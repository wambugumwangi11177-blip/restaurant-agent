/** Legacy helper — Jack APK and webhooks still key off the Eleven tenant name. */
export const ELEVEN_TENANT = "Eleven";
export function isEleven(tenantName?: string | null): boolean {
  return (tenantName ?? "").trim().toLowerCase() === ELEVEN_TENANT.toLowerCase();
}
export function homeFor(
  _tenantName?: string | null,
  staffRole?: string | null,
  opts?: { isFounder?: boolean },
): string {
  if (opts?.isFounder) return "/founder";
  const role = (staffRole ?? "").trim().toLowerCase();
  if (role === "owner" || role === "") return "/eleven";
  if (role === "manager" || role === "stockkeeper" || role === "controller") return "/store";
  return "/store";
}