import { NextRequest, NextResponse } from "next/server";
import { randomUUID } from "node:crypto";

type ChatRequest = {
  message?: string;
  sessionId?: string;
};

function demoAnswer(message: string): string {
  const normalized = message.toLowerCase();
  if (normalized.includes("node-003") || normalized.includes("cpu")) {
    return "Node-003 is showing sustained CPU saturation. Drain the node, preserve a diagnostic snapshot, restart the affected worker, and verify queue depth returns below 100 within fifteen minutes.\n\n[RB-NODE-001, 3. Remediation, Page 4]";
  }
  if (normalized.includes("s201") || normalized.includes("stream")) {
    return "S201 is a stale source offset. Validate the offset boundary and resume processing, then confirm lag falls for three consecutive intervals.\n\n[RB-STREAM-002, 3. Remediation, Page 4]";
  }
  return "The interface is running in demo mode. Set DATANIC_AGENT_URL on the Next.js server to connect the live DurableAgentServer. Try node-003 or streaming code S201.";
}

export async function POST(request: NextRequest) {
  const body = (await request.json()) as ChatRequest;
  const message = body.message?.trim();
  if (!message) {
    return NextResponse.json({ error: "message is required" }, { status: 400 });
  }

  const agentUrl = process.env.DATANIC_AGENT_URL?.replace(/\/$/, "");
  if (!agentUrl) {
    return NextResponse.json({ answer: demoAnswer(message), mode: "demo" });
  }

  const sessionId = body.sessionId || randomUUID();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-Routing-Key": sessionId,
  };
  if (process.env.DATABRICKS_TOKEN) {
    headers.Authorization = `Bearer ${process.env.DATABRICKS_TOKEN}`;
  }

  const response = await fetch(`${agentUrl}/api/invocations`, {
    method: "POST",
    headers,
    body: JSON.stringify({
      id: randomUUID(),
      session_id: sessionId,
      input: [{ role: "user", content: message }],
    }),
    cache: "no-store",
  });
  const payload = await response.json();
  if (!response.ok) {
    return NextResponse.json(
      { error: payload.detail || `Datanic returned HTTP ${response.status}` },
      { status: response.status },
    );
  }
  const output = payload.output ?? payload;
  return NextResponse.json({ answer: output.answer ?? output.message ?? String(output), mode: "live" });
}
