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

type Fields = Record<string, unknown>;

function isObject(body: unknown): body is Fields {
  return typeof body === "object" && body !== null;
}

function isErrorBody(body: unknown): body is { error: string; message: string } {
  return isObject(body) && typeof body.error === "string" && typeof body.message === "string";
}

function isCluster(body: unknown): body is Cluster {
  return isObject(body) && typeof body.id === "string" && typeof body.label === "string";
}

function isClusterInfo(body: unknown): body is ClusterInfo {
  if (!isObject(body) || !isCluster(body)) {
    return false;
  }
  const { name, versions } = body as Fields;
  return (
    typeof name === "string" &&
    Array.isArray(versions) &&
    versions.every((v: unknown) => typeof v === "string")
  );
}

/** A guard per endpoint: an answer of the wrong shape is an error, not a crash. */
async function get<T>(path: string, is: (body: unknown) => body is T): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { headers: { Accept: "application/json" } });
  } catch {
    throw new ApiError(
      "gateway_unreachable",
      "The cratedeck gateway did not answer. Check that it is running, then reload the page.",
    );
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
  if (!is(body)) {
    throw new ApiError("bad_response", "The gateway answered in a form cratedeck does not know.");
  }
  return body;
}

function isClusterList(body: unknown): body is Cluster[] {
  return Array.isArray(body) && body.every(isCluster);
}

export function listClusters(): Promise<Cluster[]> {
  return get("/api/clusters", isClusterList);
}

export function getCluster(id: string): Promise<ClusterInfo> {
  return get(`/api/clusters/${encodeURIComponent(id)}`, isClusterInfo);
}
