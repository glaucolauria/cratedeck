import { useEffect, useState } from "react";

import { ApiError, getCluster, listClusters, type Cluster, type ClusterInfo } from "./api";

type Load<T> =
  { state: "loading" } | { state: "error"; message: string } | { state: "ready"; value: T };

function messageOf(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong.";
}

// Every value from the database is rendered as text, never as HTML
// (SECURITY.md, "Design rules for the app", rule 2): JSX text only.
function ClusterRow({ cluster }: { cluster: Cluster }) {
  const [info, setInfo] = useState<Load<ClusterInfo>>({ state: "loading" });

  useEffect(() => {
    let current = true;
    getCluster(cluster.id).then(
      (value) => current && setInfo({ state: "ready", value }),
      (error: unknown) => current && setInfo({ state: "error", message: messageOf(error) }),
    );
    return () => {
      current = false;
    };
  }, [cluster.id]);

  return (
    <tr>
      <th scope="row">{cluster.label}</th>
      {info.state === "loading" && <td colSpan={2}>Connecting…</td>}
      {info.state === "error" && (
        <td colSpan={2} role="alert">
          {info.message}
        </td>
      )}
      {info.state === "ready" && (
        <>
          <td>{info.value.name}</td>
          <td>{info.value.versions.join(", ")}</td>
        </>
      )}
    </tr>
  );
}

export function App() {
  const [clusters, setClusters] = useState<Load<Cluster[]>>({ state: "loading" });

  useEffect(() => {
    let current = true;
    listClusters().then(
      (value) => current && setClusters({ state: "ready", value }),
      (error: unknown) => current && setClusters({ state: "error", message: messageOf(error) }),
    );
    return () => {
      current = false;
    };
  }, []);

  return (
    <main>
      <h1>cratedeck</h1>
      {clusters.state === "loading" && <p>Loading clusters…</p>}
      {clusters.state === "error" && <p role="alert">{clusters.message}</p>}
      {clusters.state === "ready" && (
        <table>
          <caption>Configured clusters</caption>
          <thead>
            <tr>
              <th scope="col">Cluster</th>
              <th scope="col">Name</th>
              <th scope="col">CrateDB version</th>
            </tr>
          </thead>
          <tbody>
            {clusters.value.map((cluster) => (
              <ClusterRow key={cluster.id} cluster={cluster} />
            ))}
          </tbody>
        </table>
      )}
    </main>
  );
}
