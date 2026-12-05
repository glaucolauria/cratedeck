import { render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";

type Reply = { status: number; body: unknown } | "network-error" | "not-json";
/** A reply, or one the test holds back until it resolves the promise. */
type Answer = Reply | Promise<Reply>;

function json(status: number, body: unknown): Reply {
  return { status, body };
}

/** A fake gateway: each path answers as given; anything else is a 404. */
function gateway(answers: Record<string, Answer>) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const answer = await (answers[String(input)] ??
      json(404, { error: "not_found", message: "-" }));
    if (answer === "network-error") {
      throw new TypeError("Failed to fetch");
    }
    if (answer === "not-json") {
      return new Response("<html>proxy error</html>", { status: 502 });
    }
    return new Response(JSON.stringify(answer.body), {
      status: answer.status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

const DEV = { id: "dev", label: "Development" };

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("App", () => {
  it("shows each cluster's name and CrateDB version", async () => {
    gateway({
      "/api/clusters": json(200, [DEV]),
      "/api/clusters/dev": json(200, { ...DEV, name: "cratedeck-dev", versions: ["6.5.1"] }),
    });
    render(<App />);
    const row = (await screen.findByText("cratedeck-dev")).closest("tr");
    expect(row).toBeInstanceOf(HTMLTableRowElement);
    const cells = within(row as HTMLTableRowElement);
    expect(cells.getByRole("rowheader")).toHaveTextContent("Development");
    expect(cells.getByText("6.5.1")).toBeInTheDocument();
  });

  it("lists every version when the nodes run more than one", async () => {
    gateway({
      "/api/clusters": json(200, [DEV]),
      "/api/clusters/dev": json(200, { ...DEV, name: "c", versions: ["6.4.8", "6.5.1"] }),
    });
    render(<App />);
    expect(await screen.findByText("6.4.8, 6.5.1")).toBeInTheDocument();
  });

  it("shows why a cluster cannot be reached, next to the others", async () => {
    gateway({
      "/api/clusters": json(200, [DEV, { id: "down", label: "Down" }]),
      "/api/clusters/dev": json(200, { ...DEV, name: "cratedeck-dev", versions: ["6.5.1"] }),
      "/api/clusters/down": json(502, {
        error: "unreachable",
        message: "No node of the cluster answered.",
      }),
    });
    render(<App />);
    const down = (await screen.findByRole("rowheader", { name: "Down" })).closest("tr");
    expect(down).toBeInstanceOf(HTMLTableRowElement);
    expect(await within(down as HTMLTableRowElement).findByRole("alert")).toHaveTextContent(
      "Could not connect to Down: No node of the cluster answered.",
    );
    expect(await screen.findByText("cratedeck-dev")).toBeInTheDocument();
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });

  it("says it is loading, then shows the table", async () => {
    let answer: (value: Reply) => void = () => undefined;
    gateway({
      "/api/clusters": json(200, [DEV]),
      "/api/clusters/dev": new Promise<Reply>((resolve) => (answer = resolve)),
    });
    render(<App />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading clusters…");
    expect(await screen.findByText("Connecting…")).toBeInTheDocument();
    answer(json(200, { ...DEV, name: "cratedeck-dev", versions: ["6.5.1"] }));
    expect(await screen.findByText("cratedeck-dev")).toBeInTheDocument();
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.queryByText("Connecting…")).toBeNull();
  });

  it("says so when no cluster is configured", async () => {
    gateway({ "/api/clusters": json(200, []) });
    render(<App />);
    expect(await screen.findByText(/No clusters are configured/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("shows the gateway's own error when the list fails", async () => {
    gateway({ "/api/clusters": json(500, { error: "internal", message: "The gateway failed." }) });
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("The gateway failed.");
  });

  it("says so when an error answer is not the gateway's", async () => {
    gateway({ "/api/clusters": json(503, { detail: "x" }) });
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent("The gateway answered 503.");
  });

  it("shows an answer of the wrong shape as an error in its row, not a blank page", async () => {
    gateway({
      "/api/clusters": json(200, [DEV]),
      "/api/clusters/dev": json(200, { ...DEV, name: "c", versions: "6.5.1" }),
    });
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The gateway answered in a form cratedeck does not know.",
    );
    expect(screen.getByRole("heading", { name: "cratedeck" })).toBeInTheDocument();
  });

  it("renders a hostile label, name and version as text", async () => {
    const hostile = '<img src=x onerror="alert(1)">';
    const odd = { id: "odd", label: `label ${hostile}` };
    gateway({
      "/api/clusters": json(200, [odd]),
      "/api/clusters/odd": json(200, { ...odd, name: `name ${hostile}`, versions: [hostile] }),
    });
    const { container } = render(<App />);
    expect(await screen.findByText(`name ${hostile}`)).toBeInTheDocument();
    expect(screen.getByText(`label ${hostile}`)).toBeInTheDocument();
    expect(screen.getByText(hostile)).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });

  it("renders CrateDB's error text as text, never as HTML", async () => {
    const hostile = '<img src=x onerror="alert(1)">MissingPrivilegeException';
    gateway({
      "/api/clusters": json(200, [DEV]),
      "/api/clusters/dev": json(502, { error: "refused", message: hostile }),
    });
    const { container } = render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent(hostile);
    expect(container.querySelector("img")).toBeNull();
  });

  it("says so when the gateway does not answer", async () => {
    gateway({ "/api/clusters": "network-error" });
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The cratedeck gateway did not answer.",
    );
  });

  it("says so when something other than the gateway answers", async () => {
    gateway({ "/api/clusters": "not-json" });
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The gateway answered 502 without JSON.",
    );
  });

  it("asks for a cluster by its encoded id", async () => {
    const fetchMock = gateway({
      "/api/clusters": json(200, [{ id: "a/b", label: "Odd" }]),
    });
    render(<App />);
    await screen.findByRole("alert");
    expect(fetchMock).toHaveBeenCalledWith("/api/clusters/a%2Fb", expect.anything());
  });
});
