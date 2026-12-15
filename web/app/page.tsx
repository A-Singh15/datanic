"use client";

import { FormEvent, ReactNode, useMemo, useRef, useState } from "react";

type Message = { role: "user" | "assistant"; content: string };
type View = "command" | "runbooks" | "incidents" | "traces" | "challenges";
type Experience = "portfolio" | "demo";
type ProjectTab = "home" | "paper" | "implementation";
type IconName = "grid" | "book" | "pulse" | "trace" | "challenge" | "demo" | "send";

const metrics = [["Fleet health", "94.8%", "+1.2% / 24h"], ["Open incidents", "04", "1 needs review"], ["P95 agent latency", "2.4s", "−380ms"], ["Grounded answers", "98.1%", "+0.7% / 7d"]];
const nodes = [{ id: "node-001", detail: "43% CPU · healthy", state: "ok" }, { id: "node-003", detail: "96% CPU · watch", state: "warn" }, { id: "node-004", detail: "51% CPU · healthy", state: "ok" }, { id: "node-007", detail: "14.2% errors · incident", state: "bad" }];
const runbooks = [
  { id: "RB-NODE-001", title: "Compute Node Saturation", pages: 5, sections: 4, codes: "E101 · E102", state: "Indexed" },
  { id: "RB-STREAM-002", title: "Structured Streaming Recovery", pages: 5, sections: 4, codes: "S201 · S202", state: "Indexed" },
  { id: "RB-DQ-003", title: "Data Quality & PII Containment", pages: 5, sections: 5, codes: "Q301 · Q309", state: "Indexed" },
];
const incidents = [
  { id: "INC-1048", system: "node-007", signal: "Error rate 14.2%", severity: "SEV1", status: "Escalated", prompt: "Investigate node-007 error rate and prepare a governed escalation." },
  { id: "INC-1047", system: "node-003", signal: "CPU saturation 96%", severity: "SEV2", status: "Investigating", prompt: "Investigate node-003 CPU saturation and cite the exact runbook steps." },
  { id: "INC-1041", system: "orders-stream", signal: "Checkpoint S201", severity: "SEV2", status: "Monitoring", prompt: "Explain streaming error S201 and provide recovery steps with citations." },
  { id: "INC-1036", system: "customer-bronze", signal: "PII pattern Q309", severity: "SEV1", status: "Resolved", prompt: "Summarize the safe containment workflow for data-quality code Q309." },
];
const challenges = [
  { code: "01", title: "Ground answers in long runbooks", issue: "Operators need exact evidence, not a plausible summary.", response: "Page-aware PDF chunks and mandatory [document, section, page] citations.", scenario: "runbook-grounding" },
  { code: "02", title: "Join live state with written procedure", issue: "Telemetry alone cannot explain the approved next action.", response: "Supervisor synthesis across a docs specialist and an ops specialist.", scenario: "node-saturation" },
  { code: "03", title: "Keep actions governed", issue: "Escalations must respect user permissions, PII policy, and spend limits.", response: "Unity Catalog functions, OBO execution, guardrails, and typed payload checks.", scenario: "pii-containment" },
  { code: "04", title: "Prove what every agent did", issue: "Multi-agent failures are difficult to diagnose without a shared trace.", response: "Hierarchical MLflow spans for routing, retrieval, tools, and model calls.", scenario: "prompt-injection" },
];

function Icon({ name }: { name: IconName }) {
  const paths: Record<IconName, ReactNode> = {
    grid: <><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/></>,
    book: <><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H11v17H6.5A2.5 2.5 0 0 0 4 22.5z"/><path d="M20 5.5A2.5 2.5 0 0 0 17.5 3H13v17h4.5a2.5 2.5 0 0 1 2.5 2.5z"/></>,
    pulse: <path d="M3 12h4l2-7 4 14 2-7h6"/>,
    trace: <><circle cx="5" cy="12" r="2"/><circle cx="19" cy="5" r="2"/><circle cx="19" cy="19" r="2"/><path d="M7 12h4a4 4 0 0 0 4-4V7M15 16a4 4 0 0 0-4-4"/></>,
    challenge: <><path d="M12 3 2.8 19h18.4z"/><path d="M12 9v4M12 17h.01"/></>,
    demo: <><rect x="3" y="4" width="18" height="16" rx="2"/><path d="m10 9 5 3-5 3z"/></>,
    send: <><path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/></>,
  };
  return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>{paths[name]}</svg>;
}

function PageHeader({ eyebrow, title, copy, action }: { eyebrow: string; title: string; copy: string; action?: ReactNode }) {
  return <div className="page-header"><div><p className="eyebrow">{eyebrow}</p><h1>{title}</h1><p className="lede">{copy}</p></div>{action}</div>;
}

export default function Home() {
  const sessionId = useMemo(() => crypto.randomUUID(), []);
  const streamlitUrl = process.env.NEXT_PUBLIC_STREAMLIT_URL || "http://127.0.0.1:8501";
  const [experience, setExperience] = useState<Experience>("portfolio");
  const [projectTab, setProjectTab] = useState<ProjectTab>("home");
  const [view, setView] = useState<View>("command");
  const [messages, setMessages] = useState<Message[]>([{ role: "assistant", content: "I’m online. Ask me to investigate a node, trace an error code, or prepare an escalation." }]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [runbookQuery, setRunbookQuery] = useState("");
  const chatRef = useRef<HTMLDivElement>(null);

  async function submit(message: string) {
    const clean = message.trim();
    if (!clean || busy) return;
    setView("command"); setMessages((current) => [...current, { role: "user", content: clean }]); setInput(""); setBusy(true);
    try {
      const response = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message: clean, sessionId }) });
      const body = await response.json();
      setMessages((current) => [...current, { role: "assistant", content: body.answer || body.error || "No response returned." }]);
    } catch (error) { setMessages((current) => [...current, { role: "assistant", content: `The investigation failed: ${error instanceof Error ? error.message : "unknown error"}` }]); }
    finally { setBusy(false); requestAnimationFrame(() => chatRef.current?.scrollTo({ top: chatRef.current.scrollHeight, behavior: "smooth" })); }
  }
  function onSubmit(event: FormEvent) { event.preventDefault(); void submit(input); }
  function openDemo() {
    setExperience("demo");
    setView("command");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
  function openPortfolio(tab: ProjectTab = "home") {
    setProjectTab(tab);
    setExperience("portfolio");
    requestAnimationFrame(() => window.scrollTo({ top: 0, behavior: "smooth" }));
  }
  const nav: { id: View; label: string; count: string; icon: IconName }[] = [
    { id: "command", label: "Command center", count: "01", icon: "grid" }, { id: "runbooks", label: "Runbooks", count: "03", icon: "book" }, { id: "incidents", label: "Incidents", count: "04", icon: "pulse" }, { id: "traces", label: "Traces", count: "LIVE", icon: "trace" }, { id: "challenges", label: "Challenges", count: "04", icon: "challenge" },
  ];

  function CommandCenter() { return <>
    <div className="hero-row"><div><p className="eyebrow">Technical operations / live</p><h1>See the system.<br/><span>Know the next move.</span></h1><p className="lede">One governed surface for live telemetry, incident memory, exact runbook evidence, and safe operational action.</p></div><div className="status desktop"><i/> all systems connected</div></div>
    <section className="metrics" aria-label="Operational metrics">{metrics.map(([label, value, delta]) => <article className="metric" key={label}><span>{label}</span><strong>{value}</strong><small>{delta}</small></article>)}</section>
    <section className="workspace"><article className="chat-panel"><div className="section-heading"><div><span>Ask Datanic</span><small>Supervisor · Docs · Ops</small></div><button onClick={() => setMessages([])}>Clear</button></div><div className="messages" ref={chatRef}>{messages.map((message, index) => <div className={`message ${message.role}`} key={`${message.role}-${index}`}><span className="message-avatar">{message.role === "assistant" ? "◈" : "●"}</span><p>{message.content}</p></div>)}{busy && <div className="message assistant"><span className="message-avatar">◈</span><p className="thinking"><i/><i/><i/></p></div>}</div><form className="composer" onSubmit={onSubmit}><input value={input} onChange={(event) => setInput(event.target.value)} placeholder="Ask about node health, an incident, or a runbook…" aria-label="Message Datanic"/><button aria-label="Send message" disabled={busy}><Icon name="send"/></button></form></article>
    <aside className="right-rail"><div className="section-heading"><div><span>Node posture</span><small>Updated just now</small></div></div><div className="node-list">{nodes.map((node) => <button key={node.id} onClick={() => void submit(`Investigate ${node.id} and cite the relevant remediation runbook.`)}><i className={node.state}/><strong>{node.id}</strong><span>{node.detail}</span></button>)}</div><p className="rail-label">Quick investigations</p><button className="quick" onClick={() => void submit("Check node-003 CPU and cite the runbook remediation.")}><span>Investigate node-003 saturation</span><b>↗</b></button><button className="quick" onClick={() => void submit("What does streaming error S201 mean and how do I recover?")}><span>Explain stream error S201</span><b>↗</b></button><p className="rail-label">Evidence in view</p><div className="citation"><b>RB-NODE-001</b><span>Compute Node Saturation · 5 pages</span></div><div className="citation"><b>RB-STREAM-002</b><span>Checkpoint Recovery · 5 pages</span></div></aside></section>
  </>; }

  function Runbooks() { const shown = runbooks.filter((book) => `${book.id} ${book.title} ${book.codes}`.toLowerCase().includes(runbookQuery.toLowerCase())); return <><PageHeader eyebrow="Knowledge / AI Search" title="Runbook library" copy="Page-aware operational knowledge indexed for evidence-first retrieval." action={<div className="status"><i/> index synchronized</div>}/><div className="toolbar"><input aria-label="Search runbooks" placeholder="Search title, document ID, or error code" value={runbookQuery} onChange={(event) => setRunbookQuery(event.target.value)}/><span>{shown.length} documents · 15 pages</span></div><section className="runbook-grid">{shown.map((book) => <article className="data-card" key={book.id}><div className="card-top"><span className="doc-icon"><Icon name="book"/></span><span className="badge teal">{book.state}</span></div><p className="mono">{book.id}</p><h2>{book.title}</h2><p>Structured sections, troubleshooting tables, and an error-code matrix with exact page provenance.</p><dl><div><dt>Pages</dt><dd>{book.pages}</dd></div><div><dt>Sections</dt><dd>{book.sections}</dd></div><div><dt>Error codes</dt><dd>{book.codes}</dd></div></dl><button className="text-action" onClick={() => void submit(`Summarize ${book.id} and cite each technical claim.`)}>Ask Datanic about this runbook →</button></article>)}</section></>; }

  function Incidents() { return <><PageHeader eyebrow="Operations / governed actions" title="Incident workspace" copy="Live signals and historical context, with every escalation routed through approved Unity Catalog functions." action={<button className="primary-action" onClick={() => void submit("Review every open incident and prioritize the next action.")}>Review open incidents</button>}/><section className="table-panel"><div className="table-head"><span>Incident</span><span>Asset</span><span>Signal</span><span>Severity</span><span>Status</span><span/></div>{incidents.map((incident) => <div className="table-row" key={incident.id}><strong>{incident.id}</strong><span className="mono">{incident.system}</span><span>{incident.signal}</span><span><b className={`severity ${incident.severity.toLowerCase()}`}>{incident.severity}</b></span><span>{incident.status}</span><button onClick={() => void submit(incident.prompt)}>Investigate ↗</button></div>)}</section><div className="notice"><Icon name="challenge"/><div><strong>Governed execution</strong><span>Ticket creation validates schema, user entitlements, PII policy, and rate limits before write access is granted.</span></div></div></>; }

  function Traces() { return <><PageHeader eyebrow="MLflow / OpenTelemetry" title="Agent traces" copy="One hierarchy for supervisor routing, specialist handoffs, retrieval, tool calls, and model latency." action={<div className="status"><i/> streaming spans</div>}/><section className="trace-layout"><article className="trace-tree data-card"><div className="panel-title"><span>Trace 7F2A · node-003 investigation</span><small>2.38s total</small></div><div className="span root"><b>AGENT</b><span>DatanicSupervisor</span><em>2.38s</em></div><div className="span child"><b>CHAT_MODEL</b><span>Triage + route</span><em>310ms</em></div><div className="span child"><b>RETRIEVER</b><span>DatanicDocsAgent</span><em>620ms</em></div><div className="span grandchild"><b>TOOL</b><span>runbooks_index.query</span><em>284ms</em></div><div className="span child"><b>TOOL</b><span>DatanicOpsAgent.get_node_telemetry</span><em>410ms</em></div><div className="span child"><b>CHAT_MODEL</b><span>Evidence synthesis</span><em>940ms</em></div></article><article className="data-card latency"><div className="panel-title"><span>P95 latency by span</span><small>Last 24 hours</small></div>{[["AGENT",92],["CHAT_MODEL",78],["RETRIEVER",45],["TOOL",34]].map(([label,width]) => <div className="bar-row" key={label}><span>{label}</span><div><i style={{width:`${width}%`}}/></div><b>{label === "AGENT" ? "2.4s" : label === "CHAT_MODEL" ? "1.8s" : label === "RETRIEVER" ? "720ms" : "540ms"}</b></div>)}<dl className="trace-stats"><div><dt>Tool success</dt><dd>99.2%</dd></div><div><dt>Handoffs</dt><dd>186</dd></div><div><dt>Fallbacks</dt><dd>3</dd></div></dl></article></section></>; }

  function Challenges() { return <><PageHeader eyebrow="Architecture / design decisions" title="Challenges we solved" copy="The hard reliability problems behind Datanic, paired with runnable issue demonstrations." action={<a className="primary-action" href={`${streamlitUrl}/?view=demo`} target="_blank" rel="noreferrer">Open full Demo Lab ↗</a>}/><section className="challenge-grid">{challenges.map((challenge) => <article className="challenge-card" key={challenge.code}><span className="challenge-code">{challenge.code}</span><div><h2>{challenge.title}</h2><p>{challenge.issue}</p><div className="solution"><small>Datanic response</small><span>{challenge.response}</span></div><a href={`${streamlitUrl}/?view=demo&scenario=${challenge.scenario}`} target="_blank" rel="noreferrer">Run this scenario in Streamlit →</a></div></article>)}</section></>; }

  function PortfolioHome() {
    const particleStyles = Array.from({ length: 54 }, (_, index) => ({
      left: `${(index * 37 + 9) % 97}%`,
      top: `${(index * 53 + 7) % 94}%`,
      animationDelay: `${(index % 12) * -0.7}s`,
      animationDuration: `${10 + (index % 8)}s`,
      transform: `rotate(${(index * 47) % 360}deg) scale(${0.55 + (index % 5) * 0.16})`,
    }));

    return <main className="aurora-project">
      <div className="aurora-glow glow-one"/><div className="aurora-glow glow-two"/><div className="aurora-glow glow-three"/>
      <div className="aurora-particles" aria-hidden>{particleStyles.map((style, index) => <i key={index} style={style}/>)}</div>
      <header className="aurora-nav">
        <button className="aurora-back" onClick={() => setProjectTab("home")}>← Back to Portfolio</button>
        <nav aria-label="Datanic project navigation">
          <button className={projectTab === "home" ? "active" : ""} onClick={() => setProjectTab("home")}>Home</button>
          <button className={projectTab === "paper" ? "active" : ""} onClick={() => setProjectTab("paper")}>Paper</button>
          <button className={projectTab === "implementation" ? "active" : ""} onClick={() => setProjectTab("implementation")}>Implementation</button>
          <button onClick={openDemo}>Demo</button>
        </nav>
      </header>

      {projectTab === "home" && <section className="aurora-home">
        <div className="aurora-title">Datanic</div>
        <h1>Observable Multi-Agent Lakehouse Copilot</h1>
        <h2>Agentic Operations <b>•</b> Governed Actions <b>•</b> Full-Stack Observability</h2>
        <span className="aurora-underline"/>
        <p>A production-grade technical operations and reliability project on Databricks—grounding answers in exact runbook evidence, joining live telemetry, and executing safe operational workflows.</p>
        <div className="aurora-actions">
          <button className="aurora-primary" onClick={() => setProjectTab("paper")}>Read Project Paper</button>
          <button className="aurora-secondary" onClick={() => setProjectTab("implementation")}>View Implementation</button>
          <button className="aurora-demo" onClick={openDemo}>Launch Demo</button>
        </div>
        <article className="aurora-synergy">Harnessing <strong>AI Search</strong>, <strong>governed multi-agent orchestration</strong>, and <strong>MLflow observability</strong> to deliver reliable technical operations with clear evidence and controlled action.</article>
        <div className="aurora-links"><button onClick={() => setProjectTab("paper")}>Project Paper</button><i>•</i><button onClick={() => setProjectTab("implementation")}>Implementation</button><i>•</i><button onClick={openDemo}>Live Demo</button></div>
      </section>}

      {projectTab === "paper" && <section className="aurora-panel">
        <p className="aurora-eyebrow">PROJECT PAPER</p><h1>Datanic: Governed Multi-Agent Operations on the Lakehouse</h1>
        <p className="aurora-abstract">Datanic explores how specialist agents can combine long-form operational knowledge with live governed telemetry while preserving evidence, least-privilege execution, and an inspectable decision path.</p>
        <div className="paper-grid"><article><small>Research question</small><h3>Can autonomous operations remain explainable?</h3><p>The system requires exact document, section, and page citations for technical claims and binds every handoff, retrieval, model call, and tool action into a shared trace.</p></article><article><small>Evaluation</small><h3>Quality beyond fluent answers</h3><p>MLflow judges measure relevance, safety, groundedness, correctness, tool efficiency, routing accuracy, and escalation-schema compliance.</p></article><article><small>Governance</small><h3>Actions inherit user authority</h3><p>Unity Catalog functions, managed MCP servers, OBO permissions, PII guardrails, rate limits, and budgets constrain what each specialist can do.</p></article></div>
        <button className="panel-action" onClick={() => setProjectTab("implementation")}>Continue to Implementation →</button>
      </section>}

      {projectTab === "implementation" && <section className="aurora-panel">
        <p className="aurora-eyebrow">IMPLEMENTATION</p><h1>Datanic System Design</h1><p className="aurora-abstract">A complete Databricks-native build spanning ingestion, state, tools, orchestration, evaluation, deployment, and the interactive demo.</p>
        <div className="implementation-grid"><article><small>Runtime</small><h3>Supervisor + specialists</h3><p>OpenAI Agents SDK handoffs and agents-as-tools separate the Docs and Ops scopes.</p></article><article><small>Knowledge + state</small><h3>AI Search + Lakebase</h3><p>Page-aware PDF chunks support exact citations while Lakebase holds sessions and memory.</p></article><article><small>Governed tools</small><h3>UC Functions + MCP</h3><p>Operational reads and escalation commands execute through permission-aware interfaces.</p></article><article><small>Evidence</small><h3>MLflow 3 + OpenTelemetry</h3><p>Offline judges and live hierarchical traces provide measurable system evidence.</p></article></div>
        <div className="aurora-actions compact"><button className="aurora-primary" onClick={openDemo}>Launch Datanic Demo</button><a className="aurora-secondary" href={`${streamlitUrl}/?view=demo`} target="_blank" rel="noreferrer">Open Streamlit Lab</a></div>
      </section>}

      <footer className="aurora-footer">© 2026 Datanic. All rights reserved.</footer>
    </main>;
  }

  const views: Record<View, ReactNode> = { command: <CommandCenter/>, runbooks: <Runbooks/>, incidents: <Incidents/>, traces: <Traces/>, challenges: <Challenges/> };
  if (experience === "portfolio") return <PortfolioHome/>;
  return <><header className="demo-project-tabs"><button onClick={() => openPortfolio("home")}><span>← Portfolio project</span><strong>Datanic</strong></button><nav aria-label="Datanic project sections"><button onClick={() => openPortfolio("home")}>Home</button><button onClick={() => openPortfolio("paper")}>Paper</button><button onClick={() => openPortfolio("implementation")}>Implementation</button><button className="active">Demo</button></nav></header><main className="app-shell project-demo-shell"><aside className="sidebar"><div className="brand"><div className="brand-mark"><span/><span/><span/></div><div><strong>Datanic</strong><span>Reliability copilot</span></div></div><button className="portfolio-back" onClick={() => openPortfolio("home")}>← Project overview</button><p className="nav-group">Demo workspace</p><nav aria-label="Workspace">{nav.map((item) => <button key={item.id} className={`nav-item ${view === item.id ? "active" : ""}`} onClick={() => setView(item.id)}><Icon name={item.icon}/><span>{item.label}</span><small>{item.count}</small></button>)}</nav><p className="nav-group demo-group">Interactive</p><a className="nav-item demo-link" href={`${streamlitUrl}/?view=demo`} target="_blank" rel="noreferrer"><Icon name="demo"/><span>Streamlit Demo Lab</span><small>↗</small></a><div className="sidebar-spacer"/><div className="identity"><span className="avatar">AS</span><div><strong>Operations workspace</strong><span>OBO permissions active</span></div></div></aside><section className="canvas"><header className="topbar"><span>Project / Demo</span><b>/</b><strong>Datanic Operations</strong><div className="status compact"><i/> connected</div></header><header className="mobile-header"><div className="brand-mark small"><span/><span/><span/></div><strong>Datanic demo</strong><select aria-label="Choose view" value={view} onChange={(event) => setView(event.target.value as View)}>{nav.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}</select></header><div className="view-content">{views[view]}</div></section></main></>;
}
