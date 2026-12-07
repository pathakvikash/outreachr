// Dependency-free: maps health + an authenticated probe to a connection state (tested by Node).

export type ConnState = "ok" | "unreachable" | "unauthorized";

/**
 * `health` is null when /api/health failed. `profileStatus` is the HTTP status of the
 * authenticated probe (200 on success), or null if it never got a response.
 * Only called with a probe when the API says a token is required.
 */
export function connState(health: { auth_required: boolean } | null, profileStatus: number | null): ConnState {
  if (!health) return "unreachable";
  if (!health.auth_required) return "ok";
  if (profileStatus === 401) return "unauthorized";
  if (profileStatus === null) return "unreachable";
  return "ok";
}
