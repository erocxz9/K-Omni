// Same-origin proxy to the OMNI Python backend (/api/agent/*).
// The per-launch token stays on the server side; the browser never sees it.
// Requests are refused unless they target a loopback host and come from this page (blocks CSRF / DNS rebinding).

const BACKEND = `http://127.0.0.1:${process.env.OMNI_BACKEND_PORT ?? "8090"}/api/agent`;
const LOOPBACK = new Set(["127.0.0.1", "localhost", "[::1]"]);

function hostname(hostHeader: string | null): string {
  if (!hostHeader) return "";
  return hostHeader.startsWith("[") ? hostHeader.slice(0, hostHeader.indexOf("]") + 1) : hostHeader.split(":")[0];
}

function refuse(request: Request): string | null {
  const host = request.headers.get("host");
  if (!LOOPBACK.has(hostname(host).toLowerCase())) return "requests must target a loopback host";
  const site = request.headers.get("sec-fetch-site");
  if (site && site !== "same-origin" && site !== "none") return "cross-site requests are not allowed";
  const origin = request.headers.get("origin");
  if (origin) {
    try {
      if (new URL(origin).host !== host) return "cross-origin requests are not allowed";
    } catch {
      return "bad origin";
    }
  }
  return null;
}

async function forward(request: Request, ctx: { params: Promise<{ path: string[] }> }): Promise<Response> {
  const why = refuse(request);
  if (why) return Response.json({ detail: why }, { status: 403 });
  const { path } = await ctx.params;
  if (path.some((p) => p === ".." || p === "." || p.includes("\\"))) {
    return Response.json({ detail: "bad path" }, { status: 400 });
  }
  const url = `${BACKEND}/${path.map(encodeURIComponent).join("/")}${new URL(request.url).search}`;
  const headers: Record<string, string> = { "X-OMNI-Token": process.env.OMNI_API_TOKEN ?? "" };
  const ct = request.headers.get("content-type");
  if (ct) headers["Content-Type"] = ct;
  try {
    const upstream = await fetch(url, {
      method: request.method,
      headers,
      body: request.method === "GET" || request.method === "HEAD" ? undefined : await request.text(),
      signal: request.signal,
      cache: "no-store",
    });
    return new Response(upstream.body, {
      status: upstream.status,
      headers: {
        "Content-Type": upstream.headers.get("content-type") ?? "application/json",
        "Cache-Control": "no-cache",
      },
    });
  } catch {
    return Response.json({ detail: "OMNI backend is not running" }, { status: 502 });
  }
}

export const GET = forward;
export const POST = forward;
export const PUT = forward;
