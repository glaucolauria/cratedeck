// The gateway's API. The browser talks to its own origin only (SECURITY.md,
// "Design rules for the app"); clusters are named by id, never by address.

export interface Cluster {
  id: string;
  label: string;
}

export interface ClusterInfo extends Cluster {
  name: string;
  versions: string[];
}

/** A failure the screen shows as text: `message` is safe to display. */
export class ApiError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.code = code;
  }
}

function isErrorBody(body: unknown): body is { error: string; message: string } {
  return (
    typeof body === "object" &&
    body !== null &&
    typeof (body as Record<string, unknown>).error === "string" &&
    typeof (body as Record<string, unknown>).message === "string"
  );
}

async function get<T>(path: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { headers: { Accept: "application/json" } });
  } catch {
    throw new ApiError("gateway_unreachable", "The cratedeck gateway did not answer.");
  }
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    throw new ApiError("bad_response", `The gateway answered ${response.status} without JSON.`);
  }
  if (!response.ok) {
    if (isErrorBody(body)) {
      throw new ApiError(body.error, body.message);
    }
    throw new ApiError("bad_response", `The gateway answered ${response.status}.`);
  }
  return body as T;
}

export function listClusters(): Promise<Cluster[]> {
  return get<Cluster[]>("/api/clusters");
}

export function getCluster(id: string): Promise<ClusterInfo> {
  return get<ClusterInfo>(`/api/clusters/${encodeURIComponent(id)}`);
}
