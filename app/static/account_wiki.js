/* Account Wiki ('DeepWiki for Customer Accounts') — Proposal & Demo Environment UI */
(function () {
  "use strict";

  const VALID_CUSTOMERS = ["aldervane", "northgate", "halberd"];
  const VALID_DEMO_TABS = ["ask", "wiki", "brief", "digest", "console", "bundle", "tiers", "mcp"];
  const PROPOSAL_SECTIONS = [
    { id: "problem", label: "1. The problem" },
    { id: "scope", label: "2. Scope" },
    { id: "concept", label: "3. Account Wiki concept" },
    { id: "hybrid-support", label: "4. Hybrid support" },
    { id: "how-it-runs", label: "5. How it runs on Cohere" },
    { id: "what-it-improves", label: "6. What it improves" },
    { id: "see-it-working", label: "7. See it working" },
  ];

  const PROPOSAL_PIPELINE_MERMAID = `flowchart LR
    subgraph Sources["Tier-Allowed Account Corpus"]
        S1["CRM & Presales"]
        S2["Slack & Calls"]
        S3["Jira & Support Tickets"]
        S4["Usage & Logs (Policy-Gated)"]
        S5["FDE Skills & Approved Bundles"]
    end

    Sources --> Ingest["1. Ingest & Chunk\\n(tier, provenance, file, date)"]
    Ingest --> Embed["2. Cohere Embed\\n(embed-v5.0-fast)"]
    Embed --> Store[("3. Per-Customer Qdrant\\nVector Collections")]
    Query["Human / Agent Query"] --> EmbedQ["Cohere Embed\\n(search_query)"]
    EmbedQ --> Store
    Store --> Rerank["4. Cohere Rerank\\n(rerank-v5.0-fast)"]
    Rerank --> Gen["5. Cohere Command\\n(command-a-03-2025 + Citations)"]
    Gen --> Wiki["Wiki Builder\\n(7 Cited Pages)"]
    Gen --> UI["Web UI & Console\\n(Ask, Brief, Digest, Cases)"]
    Gen --> MCP["MCP Server\\n(Devin / Claude / North)"]`;

  let wikiState = {
    appMode: "proposal",
    proposalSection: "problem",
    initialized: false,
    customer: "aldervane",
    customersData: null,
    casesData: [],
    bundleResult: null,
    activeView: "ask",
    activeSection: "overview",
    archSimMode: "generic",
    wikiData: null,
    statusData: null,
    askHistory: [],
    briefData: null,
    digestData: null,
    citationRegistry: {},
  };

  function parseLocationHash() {
    const raw = (window.location.hash || "").replace(/^#/, "").trim();
    if (!raw || raw === "proposal" || raw.startsWith("proposal/")) {
      const sec = raw.startsWith("proposal/") ? raw.slice("proposal/".length) : "problem";
      const validSec = PROPOSAL_SECTIONS.some((s) => s.id === sec) ? sec : "problem";
      return { appMode: "proposal", proposalSection: validSec };
    }
    if (raw === "demo" || raw.startsWith("demo/")) {
      const parts = raw.split("/").filter(Boolean);
      const cust = VALID_CUSTOMERS.includes(parts[1]) ? parts[1] : wikiState.customer || "aldervane";
      const tab = VALID_DEMO_TABS.includes(parts[2]) ? parts[2] : "ask";
      return { appMode: "demo", customer: cust, activeView: tab };
    }
    if (raw === "account-wiki") {
      return { appMode: "demo", customer: "aldervane", activeView: "ask" };
    }
    return { appMode: "proposal", proposalSection: "problem" };
  }

  function updateHash(newHash) {
    const normalized = newHash.startsWith("#") ? newHash : `#${newHash}`;
    if (window.location.hash !== normalized) {
      history.pushState(null, "", normalized);
    }
  }

  function syncModeChrome() {
    const isDemo = wikiState.appMode === "demo";
    const btnProp = document.getElementById("modeBtnProposal");
    const btnDemo = document.getElementById("modeBtnDemo");
    const demoBar = document.getElementById("demoControlsBar");
    if (btnProp) {
      btnProp.classList.toggle("active", !isDemo);
      btnProp.setAttribute("aria-selected", String(!isDemo));
    }
    if (btnDemo) {
      btnDemo.classList.toggle("active", isDemo);
      btnDemo.setAttribute("aria-selected", String(isDemo));
    }
    if (demoBar) {
      demoBar.classList.toggle("visible", isDemo);
    }
  }

  function tierBadgeClass(tier) {
    if (tier === "connected") return "live";
    if (tier === "sovereign") return "demo";
    return "blue";
  }

  function tierLabel(tier) {
    if (tier === "connected") return "Connected";
    if (tier === "sovereign") return "Sovereign (Default)";
    if (tier === "air_gapped") return "Air-Gapped";
    return tier || "";
  }

  function wikiHeaders() {
    const h = { "Content-Type": "application/json" };
    const k = localStorage.getItem("cohere_api_key") || sessionStorage.getItem("cohere_api_key");
    if (k) h["X-Cohere-Api-Key"] = k;
    return h;
  }

  function isForceDemo() {
    const el = document.getElementById("forceDemoToggle");
    return Boolean(el && el.checked);
  }

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function registerCitations(citations, prefix) {
    (citations || []).forEach((c) => {
      wikiState.citationRegistry[`${prefix}:${c.index}`] = c;
    });
  }

  function renderCitedMarkdown(md, citations, prefix) {
    registerCitations(citations, prefix);
    const lines = String(md || "").split("\n");
    let html = "";
    let inList = false;

    const formatInline = (line) => {
      let s = esc(line);
      s = s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
      s = s.replace(/`([^`]+)`/g, '<code class="aw-code">$1</code>');
      s = s.replace(/\[(\d+)\]/g, (_, n) => {
        const key = `${prefix}:${n}`;
        const cit = wikiState.citationRegistry[key];
        const title = cit ? esc(`${cit.title} (${cit.file})`) : `Source ${n}`;
        return `<button type="button" class="aw-cit-chip" title="${title}" onclick="window.openWikiCitation('${esc(key)}')">[${n}]</button>`;
      });
      return s;
    };

    for (const raw of lines) {
      const line = raw.trim();
      if (!line) {
        if (inList) {
          html += "</ul>";
          inList = false;
        }
        continue;
      }
      if (line.startsWith("### ")) {
        if (inList) { html += "</ul>"; inList = false; }
        html += `<h4 class="aw-h4">${formatInline(line.slice(4))}</h4>`;
      } else if (line.startsWith("## ")) {
        if (inList) { html += "</ul>"; inList = false; }
        html += `<h3 class="aw-h3">${formatInline(line.slice(3))}</h3>`;
      } else if (line.startsWith("# ")) {
        if (inList) { html += "</ul>"; inList = false; }
        html += `<h2 class="aw-h2">${formatInline(line.slice(2))}</h2>`;
      } else if (/^[-*]\s+/.test(line) || /^\d+\.\s+/.test(line)) {
        if (!inList) {
          html += '<ul class="aw-list">';
          inList = true;
        }
        const body = line.replace(/^([-*]|\d+\.)\s+/, "");
        html += `<li>${formatInline(body)}</li>`;
      } else {
        if (inList) { html += "</ul>"; inList = false; }
        html += `<p class="aw-p">${formatInline(line)}</p>`;
      }
    }
    if (inList) html += "</ul>";
    return html;
  }

  window.openWikiCitation = async function (key) {
    let cit = wikiState.citationRegistry[key];
    if (!cit) return;
    if (!cit.text && cit.chunk_id) {
      try {
        const r = await fetch(`/api/account-wiki/chunk/${encodeURIComponent(cit.chunk_id)}?customer=${encodeURIComponent(wikiState.customer)}`);
        if (r.ok) cit = Object.assign({}, cit, await r.json());
      } catch (_) {}
    }
    const drawer = document.getElementById("awCitationDrawer");
    const body = document.getElementById("awCitationDrawerBody");
    if (!drawer || !body) return;
    body.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:12px; margin-bottom:12px;">
        <div>
          <span class="badge badge-blue">${esc(cit.source_type || "source")}</span>
          <span class="badge badge-demo" style="margin-left:6px;">${esc(cit.date || "")}</span>
          <h3 style="margin:8px 0 2px; font-size:16px;">[${esc(cit.index)}] ${esc(cit.title)}</h3>
          <div style="font-size:12px; color:var(--muted); font-family:var(--font-mono);">${esc(cit.file)} · ${esc(cit.author || "")}</div>
        </div>
        <button type="button" class="secondary" onclick="window.closeWikiCitation()">Close</button>
      </div>
      ${cit.rerank_score != null ? `<div style="font-size:12px; color:var(--accent); margin-bottom:10px;">Cohere Rerank score: <strong>${Number(cit.rerank_score).toFixed(4)}</strong> · Chunk ID: <code>${esc(cit.chunk_id)}</code></div>` : ""}
      <pre class="aw-source-pre">${esc(cit.text || cit.excerpt || "")}</pre>
    `;
    drawer.style.display = "flex";
  };

  window.closeWikiCitation = function () {
    const drawer = document.getElementById("awCitationDrawer");
    if (drawer) drawer.style.display = "none";
  };

  let mermaidWaitBound = false;

  async function renderMermaidBlocks() {
    if (!window.mermaid) {
      if (!mermaidWaitBound) {
        mermaidWaitBound = true;
        const retry = () => {
          mermaidWaitBound = false;
          if (window.mermaid) renderMermaidBlocks();
        };
        const script = document.querySelector('script[src*="mermaid"]');
        if (script) {
          script.addEventListener("load", retry, { once: true });
        }
        window.addEventListener("DOMContentLoaded", retry, { once: true });
        window.addEventListener("load", retry, { once: true });
      }
      return;
    }
    try {
      window.mermaid.initialize({
        startOnLoad: false,
        theme: "dark",
        securityLevel: "loose",
        themeVariables: {
          primaryColor: "#1f2833",
          primaryTextColor: "#e8eef5",
          primaryBorderColor: "#39d399",
          lineColor: "#58a6ff",
          secondaryColor: "#171e26",
          tertiaryColor: "#0f1419",
          fontFamily: "-apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif",
        },
      });
      const nodes = document.querySelectorAll("#accountWikiRoot .mermaid:not([data-processed])");
      if (nodes.length > 0) {
        await window.mermaid.run({ nodes });
      }
    } catch (err) {
      console.warn("Mermaid render fallback:", err);
    }
  }

  function renderAdoptionChartSvg(series) {
    if (!series || !series.length) return "";
    const W = 680, H = 240, padL = 46, padR = 24, padT = 22, padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const targetWau = Number(series[series.length - 1].target_wau || 300);
    const maxVal = Math.max(targetWau, ...series.map((r) => Number(r.total_wau || 0)));
    const maxY = Math.ceil((maxVal + 20) / 50) * 50;
    const xAt = (i) => padL + (i / Math.max(1, series.length - 1)) * plotW;
    const yAt = (v) => padT + plotH - (v / maxY) * plotH;

    const linePts = series.map((r, i) => `${xAt(i).toFixed(1)},${yAt(r.total_wau).toFixed(1)}`).join(" ");
    const areaPts = `${padL},${yAt(0).toFixed(1)} ${linePts} ${xAt(series.length - 1).toFixed(1)},${yAt(0).toFixed(1)}`;
    const targetY = yAt(targetWau).toFixed(1);

    const gridLines = [0, Math.round(maxY / 3), Math.round((2 * maxY) / 3), maxY].map((val) => {
      const y = yAt(val).toFixed(1);
      return `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#2c3847" stroke-dasharray="3 3"/>
              <text x="${padL - 8}" y="${Number(y) + 4}" text-anchor="end" fill="#93a4b8" font-size="11">${val}</text>`;
    }).join("");

    const dots = series.map((r, i) => {
      const cx = xAt(i).toFixed(1);
      const cy = yAt(r.total_wau).toFixed(1);
      const isLast = i === series.length - 1;
      return `<circle cx="${cx}" cy="${cy}" r="${isLast ? 5.5 : 3.5}" fill="${isLast ? "#f2b84b" : "#39d399"}" stroke="#0f1419" stroke-width="1.5">
                <title>${r.week} (Day ${r.day}): ${r.total_wau} WAU</title>
              </circle>
              ${i % 2 === 0 || isLast ? `<text x="${cx}" y="${H - 12}" text-anchor="middle" fill="#93a4b8" font-size="10">${r.week}</text>` : ""}
              ${isLast ? `<text x="${Number(cx) - 6}" y="${Number(cy) - 10}" text-anchor="end" fill="#f2b84b" font-size="11" font-weight="700">${r.total_wau} WAU (Day ${r.day})</text>` : ""}`;
    }).join("");

    return `
      <svg viewBox="0 0 ${W} ${H}" style="width:100%; max-width:720px; height:auto; display:block; background:#0f1419; border:1px solid var(--border); border-radius:8px; padding:4px;">
        ${gridLines}
        <line x1="${padL}" y1="${targetY}" x2="${W - padR}" y2="${targetY}" stroke="#ff7b72" stroke-width="2" stroke-dasharray="6 4"/>
        <text x="${W - padR - 4}" y="${Number(targetY) - 6}" text-anchor="end" fill="#ff7b72" font-size="11" font-weight="700">Day-90 Target: ${targetWau} WAU</text>
        <polygon points="${areaPts}" fill="rgba(57, 211, 153, 0.14)"/>
        <polyline points="${linePts}" fill="none" stroke="#39d399" stroke-width="2.6"/>
        ${dots}
      </svg>
    `;
  }

  function renderLoopDiagramSvg() {
    return `
      <svg data-diagram="operating-loop" viewBox="0 0 960 430" style="width:100%; height:auto; display:block; background:#0f1419; border:1px solid var(--border); border-radius:10px;">
        <defs>
          <marker id="awArrowGreen" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" fill="#39d399"/>
          </marker>
          <marker id="awArrowBlue" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" fill="#58a6ff"/>
          </marker>
          <marker id="awArrowAmber" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" fill="#f2b84b"/>
          </marker>
        </defs>

        <!-- Orbiting teams (Read & Write) -->
        <rect data-box="loop-presales" x="24" y="34" width="218" height="76" rx="10" fill="#171e26" stroke="#58a6ff" stroke-width="1.5"/>
        <text data-label-for="loop-presales" x="133" y="64" text-anchor="middle" fill="#e8eef5" font-size="14" font-weight="700">Presales &amp; SAs</text>
        <text data-label-for="loop-presales" x="133" y="88" text-anchor="middle" fill="#93a4b8" font-size="12">Discovery · Promises · Spec</text>

        <rect data-box="loop-fde" x="24" y="308" width="218" height="76" rx="10" fill="#171e26" stroke="#39d399" stroke-width="1.5"/>
        <text data-label-for="loop-fde" x="133" y="338" text-anchor="middle" fill="#e8eef5" font-size="14" font-weight="700">FDE &amp; Services</text>
        <text data-label-for="loop-fde" x="133" y="362" text-anchor="middle" fill="#93a4b8" font-size="12">Custom Skills · Audits · Jira</text>

        <rect data-box="loop-cs" x="282" y="24" width="236" height="70" rx="10" fill="#171e26" stroke="#f2b84b" stroke-width="1.5"/>
        <text data-label-for="loop-cs" x="400" y="53" text-anchor="middle" fill="#e8eef5" font-size="14" font-weight="700">Customer Success</text>
        <text data-label-for="loop-cs" x="400" y="76" text-anchor="middle" fill="#93a4b8" font-size="12">QBRs · Adoption · Renewal</text>

        <rect data-box="loop-support" x="282" y="324" width="236" height="70" rx="10" fill="#171e26" stroke="#ff7b72" stroke-width="1.5"/>
        <text data-label-for="loop-support" x="400" y="353" text-anchor="middle" fill="#e8eef5" font-size="14" font-weight="700">Support Engineering</text>
        <text data-label-for="loop-support" x="400" y="376" text-anchor="middle" fill="#93a4b8" font-size="12">Escalations · Root Causes</text>

        <!-- Center Hub: Account Wiki -->
        <rect data-box="loop-hub" x="264" y="148" width="272" height="122" rx="14" fill="rgba(57,211,153,0.12)" stroke="#39d399" stroke-width="2.5"/>
        <text data-label-for="loop-hub" x="400" y="182" text-anchor="middle" fill="#39d399" font-size="16" font-weight="800">ACCOUNT WIKI</text>
        <text data-label-for="loop-hub" x="400" y="207" text-anchor="middle" fill="#e8eef5" font-size="13">Cohere Embed · Rerank · Command</text>
        <text data-label-for="loop-hub" x="400" y="229" text-anchor="middle" fill="#93a4b8" font-size="12">Always current · Cited · Web UI + MCP</text>
        <text data-label-for="loop-hub" x="400" y="251" text-anchor="middle" fill="#93a4b8" font-size="12">Read &amp; written by humans and agents</text>

        <!-- Orthogonal Read/Write connectors -->
        <path d="M 133 110 V 188 H 260" fill="none" stroke="#58a6ff" stroke-width="2" marker-end="url(#awArrowBlue)"/>
        <path d="M 133 308 V 230 H 260" fill="none" stroke="#39d399" stroke-width="2" marker-end="url(#awArrowGreen)"/>
        <line x1="400" y1="94" x2="400" y2="144" stroke="#f2b84b" stroke-width="2" marker-end="url(#awArrowAmber)"/>
        <line x1="400" y1="324" x2="400" y2="274" stroke="#ff7b72" stroke-width="2" marker-end="url(#awArrowGreen)"/>

        <!-- Outputs on the Right -->
        <rect data-box="loop-out1" x="636" y="64" width="296" height="106" rx="12" fill="#171e26" stroke="#58a6ff" stroke-width="2"/>
        <text data-label-for="loop-out1" x="784" y="96" text-anchor="middle" fill="#58a6ff" font-size="14" font-weight="800">OUTPUT 1: DEPLOYMENT BRIEFS</text>
        <text data-label-for="loop-out1" x="784" y="122" text-anchor="middle" fill="#e8eef5" font-size="12.5">Presales-to-FDE handoff with context</text>
        <text data-label-for="loop-out1" x="784" y="145" text-anchor="middle" fill="#93a4b8" font-size="12">Promises, guardrails, and risks cited</text>

        <rect data-box="loop-out2" x="636" y="238" width="296" height="114" rx="12" fill="#171e26" stroke="#39d399" stroke-width="2"/>
        <text data-label-for="loop-out2" x="784" y="270" text-anchor="middle" fill="#39d399" font-size="14" font-weight="800">OUTPUT 2: PRODUCT &amp; VERTICALS</text>
        <text data-label-for="loop-out2" x="784" y="296" text-anchor="middle" fill="#e8eef5" font-size="12.5">Weekly Friction Digest with evidence</text>
        <text data-label-for="loop-out2" x="784" y="319" text-anchor="middle" fill="#93a4b8" font-size="12">Repeated FDE skills → Core roadmap</text>
        <text data-label-for="loop-out2" x="784" y="340" text-anchor="middle" fill="#f2b84b" font-size="12">Linked directly to customer tickets</text>

        <!-- Orthogonal arrows out from Account Wiki to Outputs -->
        <path d="M 536 188 H 586 V 117 H 632" fill="none" stroke="#58a6ff" stroke-width="2.4" marker-end="url(#awArrowBlue)"/>
        <path d="M 536 230 H 586 V 295 H 632" fill="none" stroke="#39d399" stroke-width="2.4" marker-end="url(#awArrowGreen)"/>
      </svg>
    `;
  }

  function renderSectionExtras(sectionId, structured) {
    if (!structured) return "";
    const opp = structured.opportunity || {};

    if (sectionId === "promises") {
      const rows = (opp.success_criteria || []).map((sc) => {
        const isRisk = sc.status.toLowerCase().includes("risk");
        return `
          <tr>
            <td><strong>${esc(sc.id)}</strong></td>
            <td>${esc(sc.criterion)}</td>
            <td><span class="badge ${isRisk ? "badge-coral" : "badge-live"}">${esc(sc.status)}</span></td>
            <td>${esc(sc.current_evidence)}</td>
          </tr>`;
      }).join("");
      return `
        <div class="card" style="margin-top:14px;">
          <h4 style="margin:0 0 10px;">Contractual Success Criteria Scorecard</h4>
          <div style="overflow-x:auto;">
            <table class="matrix">
              <thead><tr><th>ID</th><th>Promise</th><th>Status</th><th>Verified Evidence</th></tr></thead>
              <tbody>${rows}</tbody>
            </table>
          </div>
        </div>`;
    }

    if (sectionId === "deployment") {
      const diagrams = structured.diagrams || {};
      const diagram = diagrams.deployment || "";
      const title = diagrams.deployment_title || `${opp.account_name || "Customer"} — Product Deployment Architecture`;
      const subtitle = diagrams.deployment_subtitle || "Customer-specific Cohere North deployment topology, models, enterprise connectors, and security boundaries.";
      return `
        <div class="card" style="margin-top:14px;">
          <div class="row" style="justify-content:space-between; margin-bottom:6px;">
            <div>
              <h4 style="margin:0 0 4px;">${esc(title)}</h4>
              <p class="subtitle" style="margin:0;">${esc(subtitle)}</p>
            </div>
            <span class="badge blue">Customer Product Architecture</span>
          </div>
          <div class="mermaid" style="margin-top:10px;">${esc(diagram)}</div>
        </div>`;
    }

    if (sectionId === "people") {
      const cust = (opp.stakeholders || {}).customer || [];
      const coh = (opp.stakeholders || {}).cohere || [];
      return `
        <div class="grid-2" style="margin-top:14px;">
          <div class="card">
            <h4 style="margin:0 0 10px;">${esc(opp.account_name || "Customer")} Stakeholders</h4>
            ${cust.map((p) => `
              <div style="padding:10px; border:1px solid var(--border); border-radius:8px; margin-bottom:8px; background:var(--surface-2);">
                <div style="display:flex; justify-content:space-between; gap:8px;">
                  <strong>${esc(p.name)}</strong>
                  <span class="badge badge-blue">${esc(p.role)}</span>
                </div>
                <div style="font-size:12px; color:var(--muted); margin-top:2px;">${esc(p.title)} · ${esc(p.location)}</div>
                <div style="font-size:12.5px; margin-top:6px;">${esc(p.sentiment)}</div>
              </div>`).join("")}
          </div>
          <div class="card">
            <h4 style="margin:0 0 10px;">Cohere Account &amp; Delivery Team</h4>
            ${coh.map((p) => `
              <div style="padding:10px; border:1px solid var(--border); border-radius:8px; margin-bottom:8px; background:var(--surface-2); display:flex; justify-content:space-between; align-items:center;">
                <strong>${esc(p.name)}</strong>
                <span style="font-size:12px; color:var(--muted);">${esc(p.role)}</span>
              </div>`).join("")}
          </div>
        </div>`;
    }

    if (sectionId === "adoption") {
      if (structured.tier === "air_gapped") {
        return `
          <div class="card" style="margin-top:14px;">
            <h4 style="margin:0 0 6px;">Telemetry Unavailable (Air-Gapped Tier)</h4>
            <p class="muted" style="margin:0;">Air-gapped deployments never stream WAU or usage telemetry to Cohere. Only manually exported, Ed25519-signed support bundles are visible in this Account Wiki.</p>
          </div>`;
      }
      const series = structured.usage_series || [];
      const targetWau = series.length ? series[series.length - 1].target_wau : 300;
      const curDay = opp.current_day || (series.length ? series[series.length - 1].day : 75);
      const ucs = opp.use_cases || [];
      return `
        <div class="card" style="margin-top:14px;">
          <h4 style="margin:0 0 8px;">12-Week Adoption Trajectory vs. ${targetWau} WAU Day-90 Target</h4>
          ${renderAdoptionChartSvg(series)}
          <h4 style="margin:16px 0 8px;">Current WAU by Use Case (Day ${curDay})</h4>
          <div class="grid-3">
            ${ucs.map((uc) => {
              const pct = Math.min(100, Math.round((uc.current_wau / uc.target_users) * 100));
              const color = pct >= 75 ? "var(--accent)" : "var(--coral)";
              return `
                <div style="padding:10px; border:1px solid var(--border); border-radius:8px; background:var(--surface-2);">
                  <div style="font-size:12px; color:var(--muted);">${esc(uc.department)}</div>
                  <div style="font-weight:700; font-size:13.5px; margin:2px 0 6px;">${esc(uc.name)}</div>
                  <div style="display:flex; justify-content:space-between; font-size:12px; margin-bottom:4px;">
                    <span><strong>${uc.current_wau}</strong> / ${uc.target_users} WAU</span>
                    <span style="color:${color}; font-weight:700;">${pct}%</span>
                  </div>
                  <div style="height:7px; background:#0f1419; border-radius:999px; overflow:hidden;">
                    <div style="width:${pct}%; height:100%; background:${color};"></div>
                  </div>
                </div>`;
            }).join("")}
          </div>
        </div>`;
    }

    if (sectionId === "issues") {
      const p2s = structured.open_p2_tickets || [];
      return `
        <div class="card" style="margin-top:14px;">
          <h4 style="margin:0 0 10px;">Active P2 Support Escalations (${p2s.length})</h4>
          <div class="grid-2">
            ${p2s.map((t) => `
              <div style="padding:12px; border:1px solid rgba(255,123,114,0.45); border-radius:8px; background:var(--coral-dim);">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
                  <strong>${esc(t.id)} · ${esc(t.priority)} Open</strong>
                  <span style="font-size:11.5px; font-family:var(--font-mono);">${esc((t.linked_jira || []).join(", "))}</span>
                </div>
                <div style="font-weight:700; font-size:13.5px; margin-bottom:6px;">${esc(t.summary)}</div>
                <div style="font-size:12.5px; color:var(--text);">${esc(t.details)}</div>
              </div>`).join("")}
          </div>
        </div>`;
    }

    return "";
  }

  function renderCitationsStrip(citations, prefix) {
    if (!citations || !citations.length) return "";
    registerCitations(citations, prefix);
    return `
      <div style="margin-top:14px; padding-top:12px; border-top:1px solid var(--border);">
        <div style="font-size:11.5px; color:var(--muted); text-transform:uppercase; letter-spacing:0.05em; margin-bottom:8px;">
          Clickable Grounding Sources (click any source to inspect exact chunk)
        </div>
        <div style="display:flex; flex-wrap:wrap; gap:6px;">
          ${citations.map((c) => `
            <button type="button" class="aw-source-pill" onclick="window.openWikiCitation('${esc(prefix)}:${c.index}')">
              <strong>[${c.index}]</strong> ${esc(c.title)} <span style="opacity:0.75;">· ${esc(c.provenance || "cohere_internal")} · ${esc(c.date)}</span>
            </button>`).join("")}
        </div>
      </div>`;
  }

  function renderAskView() {
    const preloaded = (wikiState.statusData && wikiState.statusData.preloaded_questions) || [
      "What did we promise Aldervane on EU data residency?",
      "Why is adoption behind target?",
      "What custom work has the FDE built, and is it reusable?",
    ];

    const historyHtml = wikiState.askHistory.length
      ? wikiState.askHistory.map((item, idx) => `
          <div class="card" style="margin-top:14px; border-left:3px solid var(--accent);">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; flex-wrap:wrap; margin-bottom:10px;">
              <div style="font-weight:700; font-size:14.5px; color:var(--blue);">Q: ${esc(item.question)}</div>
              <div style="display:flex; gap:6px; align-items:center;">
                <span class="badge ${item.mode === "live" ? "badge-live" : "badge-demo"}">${esc(item.mode)}</span>
                <span style="font-size:11.5px; color:var(--muted); font-family:var(--font-mono);">${item.latency_ms} ms · ${esc((item.models || {}).chat || "command-a-03-2025")}</span>
              </div>
            </div>
            <div class="aw-md">${renderCitedMarkdown(item.answer, item.citations, `ask-${idx}`)}</div>
            ${renderCitationsStrip(item.citations, `ask-${idx}`)}
          </div>`).join("")
      : `<div class="card" style="margin-top:14px; text-align:center; padding:28px; color:var(--muted);">
           Click any pre-loaded question above — or ask your own — to run <strong>Cohere Embed → Qdrant → Cohere Rerank → Cohere Command</strong> with clickable inline citations.
         </div>`;

    return `
      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:10px;">
          <div>
            <h3 style="margin:0;">Ask the Account</h3>
            <div style="font-size:12.5px; color:var(--muted);">Natural-language Q&amp;A across CRM, presales notes, Slack, Jira, Support, calls, usage CSV &amp; FDE code.</div>
          </div>
        </div>
        <div style="display:flex; flex-wrap:wrap; gap:8px; margin-bottom:12px;">
          ${preloaded.map((q) => `
            <button type="button" class="secondary aw-preset-btn" onclick="window.askAccountWiki(${JSON.stringify(q).replace(/"/g, "&quot;")})">
              ${esc(q)}
            </button>`).join("")}
        </div>
        <div style="display:flex; gap:8px;">
          <input id="awAskInput" type="text" style="flex:1;" placeholder="Ask anything about Aldervane Therapeutics (e.g., renewal risk, P2 ETAs, stakeholders)..." onkeydown="if(event.key==='Enter') window.askAccountWiki();" />
          <button id="awAskBtn" type="button" onclick="window.askAccountWiki()">Ask</button>
        </div>
      </div>
      <div id="awAskResults">${historyHtml}</div>
    `;
  }

  function renderWikiPagesView() {
    if (!wikiState.wikiData) return '<div class="card">Loading Account Wiki pages...</div>';
    const order = wikiState.wikiData.sections_order || Object.keys(wikiState.wikiData.pages || {});
    const page = wikiState.wikiData.pages[wikiState.activeSection] || wikiState.wikiData.pages[order[0]];
    if (!page) return '<div class="card">No wiki pages built yet.</div>';

    return `
      <div class="aw-wiki-layout">
        <aside class="aw-wiki-sidebar card">
          <div style="font-size:11px; color:var(--muted); text-transform:uppercase; letter-spacing:0.06em; margin-bottom:8px;">Generated Wiki Pages (7)</div>
          ${order.map((sid) => {
            const p = wikiState.wikiData.pages[sid];
            const active = sid === page.id;
            return `<button type="button" class="aw-side-btn ${active ? "active" : ""}" onclick="window.selectWikiSection('${esc(sid)}')">${esc(p.title)}</button>`;
          }).join("")}
        </aside>
        <div class="aw-wiki-content">
          <div class="card">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:10px; flex-wrap:wrap; margin-bottom:10px;">
              <div>
                <h3 style="margin:0 0 2px;">${esc(page.title)}</h3>
                <div style="font-size:12.5px; color:var(--muted);">${esc(page.subtitle)}</div>
              </div>
              <span class="badge ${wikiState.wikiData.mode === "live" ? "badge-live" : "badge-demo"}">
                ${esc(wikiState.wikiData.mode)} · ${page.citations.length} citations
              </span>
            </div>
            <div class="aw-md">${renderCitedMarkdown(page.markdown, page.citations, `page-${page.id}`)}</div>
            ${renderCitationsStrip(page.citations, `page-${page.id}`)}
          </div>
          ${renderSectionExtras(page.id, wikiState.wikiData.structured)}
        </div>
      </div>
    `;
  }

  function renderBriefView() {
    const b = wikiState.briefData;
    return `
      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
          <div>
            <h3 style="margin:0 0 2px;">Presales-to-FDE Deployment Brief Generator</h3>
            <div style="font-size:12.5px; color:var(--muted);">One-click cited handoff brief covering use cases, success criteria, architecture, stakeholders, promises &amp; risks.</div>
          </div>
          <div style="display:flex; gap:8px;">
            <button id="awGenBriefBtn" type="button" onclick="window.generateDeploymentBrief()">Generate Deployment Brief</button>
            ${b ? `<button type="button" class="secondary" onclick="window.copyWikiMarkdown('brief')">Copy Markdown</button>` : ""}
          </div>
        </div>
      </div>
      ${b ? `
        <div class="card" style="margin-top:14px;">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
            <span class="badge ${b.mode === "live" ? "badge-live" : "badge-demo"}">${esc(b.mode)} · ${b.latency_ms} ms</span>
            <span style="font-size:12px; color:var(--muted);">Generated ${esc(b.generated_at)}</span>
          </div>
          <div class="aw-md">${renderCitedMarkdown(b.markdown, b.citations, "brief")}</div>
          ${renderCitationsStrip(b.citations, "brief")}
        </div>` : `
        <div class="card" style="margin-top:14px; text-align:center; padding:28px; color:var(--muted);">
          Click <strong>Generate Deployment Brief</strong> to compile a cited handoff brief from CRM, presales notes, calls &amp; Jira in seconds.
        </div>`}
    `;
  }

  function renderDigestView() {
    const d = wikiState.digestData;
    return `
      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
          <div>
            <h3 style="margin:0 0 2px;">Weekly Product Friction Digest</h3>
            <div style="font-size:12.5px; color:var(--muted);">Clusters all 40 Support &amp; Jira tickets into themes ranked by ARR at risk, framed as a weekly note to Product.</div>
          </div>
          <div style="display:flex; gap:8px;">
            <button id="awGenDigestBtn" type="button" onclick="window.generateFrictionDigest()">Generate Friction Digest</button>
            ${d ? `<button type="button" class="secondary" onclick="window.copyWikiMarkdown('digest')">Copy Markdown</button>` : ""}
          </div>
        </div>
      </div>
      ${d ? `
        <div class="card" style="margin-top:14px;">
          <h4 style="margin:0 0 10px;">Ticket Themes Ranked by ARR Impact (${d.total_tickets_analyzed} tickets clustered)</h4>
          <div style="overflow-x:auto;">
            <table class="matrix">
              <thead>
                <tr><th>Theme</th><th>ARR Impact</th><th>Severity</th><th>Open / Total</th><th>Linked Tickets</th><th>Product Ask</th></tr>
              </thead>
              <tbody>
                ${(d.clusters || []).slice(0, 6).map((c) => `
                  <tr>
                    <td><strong>${esc(c.theme)}</strong></td>
                    <td style="font-family:var(--font-mono); color:var(--amber); font-weight:700;">$${(c.arr_at_risk_usd / 1e6).toFixed(1)}M</td>
                    <td><span class="badge ${c.open_count > 0 ? "badge-coral" : "badge-live"}">${esc(c.severity)}</span></td>
                    <td><strong>${c.open_count}</strong> / ${c.total_tickets}</td>
                    <td style="font-size:11.5px; font-family:var(--font-mono);">${esc([...c.support_tickets, ...c.jira_tickets].slice(0, 4).join(", "))}</td>
                    <td style="font-size:12.5px;">${esc(c.product_ask)}</td>
                  </tr>`).join("")}
              </tbody>
            </table>
          </div>
        </div>
        <div class="card" style="margin-top:14px;">
          <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
            <span class="badge ${d.mode === "live" ? "badge-live" : "badge-demo"}">${esc(d.mode)} · ${d.latency_ms} ms</span>
            <span style="font-size:12px; color:var(--muted);">Weekly Note to Product</span>
          </div>
          <div class="aw-md">${renderCitedMarkdown(d.markdown, d.citations, "digest")}</div>
          ${renderCitationsStrip(d.citations, "digest")}
        </div>` : `
        <div class="card" style="margin-top:14px; text-align:center; padding:28px; color:var(--muted);">
          Click <strong>Generate Friction Digest</strong> to cluster all 25 Jira + 15 Support tickets by ARR at risk.
        </div>`}
    `;
  }

  function renderMcpView() {
    const opp = (wikiState.wikiData && wikiState.wikiData.structured && wikiState.wikiData.structured.opportunity) || {};
    const custName = opp.account_name || "the selected customer";
    const mcpSnippet = JSON.stringify(
      {
        mcpServers: {
          "cohere-account-wiki": {
            command: ".venv/bin/python",
            args: ["-m", "app.account_wiki.mcp_server"],
            env: { COHERE_API_KEY: "${COHERE_API_KEY}" },
          },
        },
      },
      null,
      2
    );
    return `
      <div class="card">
        <div class="row" style="justify-content:space-between; margin-bottom:6px;">
          <h3 style="margin:0;">MCP &amp; Agent Access</h3>
          <span class="badge blue">4 stdio JSON-RPC Tools</span>
        </div>
        <p class="muted" style="margin:0 0 12px;">Any MCP client (Devin, Claude Desktop, or a North agent) can query ${esc(custName)}'s Account Wiki over stdio using four tools: <code>ask_account(question, customer)</code>, <code>get_wiki_page(section, customer)</code>, <code>get_deployment_brief(customer)</code>, and <code>get_friction_digest(customer)</code>.</p>
        <div class="grid-2" style="margin-bottom:14px;">
          <div style="padding:12px; border:1px solid var(--border); border-radius:8px; background:var(--surface-2);">
            <strong style="font-size:13px;">Launch locally</strong>
            <div class="muted" style="margin-top:4px;">Run <code>make mcp</code> from the repo root to start the stdio MCP server against the same tier-filtered Qdrant index used by this UI.</div>
          </div>
          <div style="padding:12px; border:1px solid var(--border); border-radius:8px; background:var(--surface-2);">
            <strong style="font-size:13px;">Tier visibility enforced</strong>
            <div class="muted" style="margin-top:4px;">Tool responses inherit the customer's sharing tier and provenance tags, so agents only see data permitted by the customer's policy.</div>
          </div>
        </div>
        <h4 style="margin:0 0 8px;">Client configuration</h4>
        <pre class="aw-source-pre">${esc(mcpSnippet)}</pre>
      </div>
    `;
  }

  function renderGenericPlatformArchitectureSvg(simMode) {
    const isAll = simMode === "generic";
    const opConn = isAll || simMode === "connected" ? 1 : 0.22;
    const opSov = isAll || simMode === "sovereign" ? 1 : 0.22;
    const opAir = isAll || simMode === "air_gapped" ? 1 : 0.22;
    const wConn = simMode === "connected" ? 3.2 : 2.2;
    const wSov = simMode === "sovereign" ? 3.2 : 2.2;
    const wAir = simMode === "air_gapped" ? 3.2 : 2.2;

    return `
      <svg data-diagram="hybrid-platform" viewBox="0 0 1180 730" style="width:100%; height:auto; display:block; background:#0b1016; border:1px solid var(--border); border-radius:12px;">
        <defs>
          <marker id="archArrowGreen" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" fill="#39d399"/>
          </marker>
          <marker id="archArrowAmber" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" fill="#f5b951"/>
          </marker>
          <marker id="archArrowBlue" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" fill="#58a6ff"/>
          </marker>
          <marker id="archArrowRed" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" fill="#f87171"/>
          </marker>
          <marker id="archArrowMuted" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto">
            <path d="M0,0 L7,3.5 L0,7 z" fill="#7d8fa4"/>
          </marker>
        </defs>

        <!-- LEFT BOUNDARY: CUSTOMER ENVIRONMENT -->
        <rect data-box="cust-boundary" x="16" y="16" width="414" height="698" rx="14" fill="rgba(88,166,255,0.04)" stroke="#304156" stroke-width="1.8" stroke-dasharray="6 4"/>
        <text data-label-for="cust-boundary" x="34" y="42" fill="#58a6ff" font-size="14" font-weight="800" letter-spacing="0.4">CUSTOMER ENVIRONMENT</text>
        <text data-label-for="cust-boundary" x="34" y="62" fill="#93a4b8" font-size="13.5">Hosted Vault · Private VPC · Air-Gapped Enclave</text>

        <!-- Row 1 Left: Product User + Doc Pack/Logs -->
        <rect data-box="product-user" x="32" y="78" width="184" height="66" rx="9" fill="#171e26" stroke="#58a6ff" stroke-width="1.5"/>
        <text data-label-for="product-user" x="124" y="106" text-anchor="middle" fill="#e8eef5" font-size="14" font-weight="700">Product User</text>
        <text data-label-for="product-user" x="124" y="128" text-anchor="middle" fill="#93a4b8" font-size="13.5">North Workspace</text>

        <rect data-box="local-assets" x="228" y="78" width="186" height="66" rx="9" fill="#171e26" stroke="#3b4d63" stroke-width="1.4"/>
        <text data-label-for="local-assets" x="321" y="106" text-anchor="middle" fill="#e8eef5" font-size="14" font-weight="700">Doc Pack + Logs</text>
        <text data-label-for="local-assets" x="321" y="128" text-anchor="middle" fill="#93a4b8" font-size="13.5">Versioned · Local</text>

        <!-- Row 2 Left: Embedded Support Agent -->
        <rect data-box="embedded-agent" x="32" y="168" width="382" height="100" rx="11" fill="rgba(57,211,153,0.10)" stroke="#39d399" stroke-width="2"/>
        <text data-label-for="embedded-agent" x="223" y="196" text-anchor="middle" fill="#39d399" font-size="15" font-weight="800">Embedded Support Agent</text>
        <text data-label-for="embedded-agent" x="223" y="218" text-anchor="middle" fill="#e8eef5" font-size="13.5">
          <tspan x="223" dy="0">One codebase, config-driven per deployment</tspan>
          <tspan x="223" dy="19" fill="#93a4b8">Local RAG · Version drift · Inline citations</tspan>
          <tspan x="223" dy="19" fill="#93a4b8">Cohere API, Ollama, vLLM, or local RAG</tspan>
        </text>

        <line x1="124" y1="144" x2="124" y2="164" stroke="#7d8fa4" stroke-width="1.6" marker-end="url(#archArrowMuted)"/>
        <line x1="321" y1="144" x2="321" y2="164" stroke="#7d8fa4" stroke-width="1.6" marker-end="url(#archArrowMuted)"/>

        <!-- Row 3 Left: Policy Gate & Redactor -->
        <rect data-box="policy-gate" x="32" y="292" width="382" height="82" rx="10" fill="#171e26" stroke="#f5b951" stroke-width="1.8"/>
        <text data-label-for="policy-gate" x="223" y="319" text-anchor="middle" fill="#f5b951" font-size="14.5" font-weight="800">Policy Gate &amp; Redactor</text>
        <text data-label-for="policy-gate" x="223" y="341" text-anchor="middle" fill="#e8eef5" font-size="13.5">
          <tspan x="223" dy="0">profile.yaml allowed/blocked categories</tspan>
          <tspan x="223" dy="19" fill="#93a4b8">PII, host, IP &amp; token redaction · Air-gap guard</tspan>
        </text>

        <line x1="223" y1="268" x2="223" y2="288" stroke="#7d8fa4" stroke-width="1.6" marker-end="url(#archArrowMuted)"/>

        <!-- Row 4 Left: Admin Approval Queue -->
        <rect data-box="approval-queue" x="32" y="398" width="382" height="70" rx="9" fill="#171e26" stroke="#f5b951" stroke-width="1.6" opacity="${opSov}"/>
        <text data-label-for="approval-queue" x="223" y="426" text-anchor="middle" fill="#e8eef5" font-size="14" font-weight="700" opacity="${opSov}">Admin Approval Queue</text>
        <text data-label-for="approval-queue" x="223" y="449" text-anchor="middle" fill="#93a4b8" font-size="13.5" opacity="${opSov}">Preview, edit, approve/reject · SHA-256 audit log</text>

        <line x1="223" y1="374" x2="223" y2="394" stroke="#f5b951" stroke-width="1.6" opacity="${opSov}" marker-end="url(#archArrowAmber)"/>

        <!-- Row 5 Left: Offline Signed Bundle -->
        <rect data-box="signed-bundle" x="32" y="492" width="382" height="70" rx="9" fill="#171e26" stroke="#58a6ff" stroke-width="1.6" opacity="${opAir}"/>
        <text data-label-for="signed-bundle" x="223" y="520" text-anchor="middle" fill="#e8eef5" font-size="14" font-weight="700" opacity="${opAir}">Offline Signed .bundle</text>
        <text data-label-for="signed-bundle" x="223" y="543" text-anchor="middle" fill="#93a4b8" font-size="13.5" opacity="${opAir}">Ed25519 private key (0600) · Zero network egress</text>

        <line x1="223" y1="468" x2="223" y2="488" stroke="#58a6ff" stroke-width="1.6" opacity="${opAir}" marker-end="url(#archArrowBlue)"/>

        <!-- Row 6 Left: Human Bypass -->
        <rect data-box="human-bypass" x="32" y="596" width="382" height="70" rx="9" fill="rgba(248,113,113,0.10)" stroke="#f87171" stroke-width="1.6"/>
        <text data-label-for="human-bypass" x="223" y="624" text-anchor="middle" fill="#f87171" font-size="14" font-weight="800">Human Bypass (Every Tier)</text>
        <text data-label-for="human-bypass" x="223" y="647" text-anchor="middle" fill="#e8eef5" font-size="13.5">Skip AI agent · Open direct support case</text>

        <!-- CENTER TRUST BOUNDARY DIVIDER -->
        <line x1="590" y1="54" x2="590" y2="710" stroke="#2c3847" stroke-width="1.5" stroke-dasharray="4 6"/>
        <rect data-box="policy-pill" x="504" y="18" width="172" height="30" rx="15" fill="#171e26" stroke="#2c3847"/>
        <text data-label-for="policy-pill" x="590" y="38" text-anchor="middle" fill="#93a4b8" font-size="13.5" font-weight="700">SHARING POLICY</text>

        <!-- RIGHT BOUNDARY: COHERE CLOUD -->
        <rect data-box="cohere-boundary" x="750" y="16" width="414" height="698" rx="14" fill="rgba(57,211,153,0.04)" stroke="#2c4a3e" stroke-width="1.8" stroke-dasharray="6 4"/>
        <text data-label-for="cohere-boundary" x="768" y="42" fill="#39d399" font-size="14" font-weight="800" letter-spacing="0.4">COHERE CLOUD</text>
        <text data-label-for="cohere-boundary" x="768" y="62" fill="#93a4b8" font-size="13.5">Account Wiki · Provenance RAG · Support</text>

        <!-- Row 1 Right: Internal Corpus -->
        <rect data-box="internal-corpus" x="766" y="78" width="372" height="66" rx="9" fill="#171e26" stroke="#3b4d63" stroke-width="1.4"/>
        <text data-label-for="internal-corpus" x="952" y="106" text-anchor="middle" fill="#e8eef5" font-size="14" font-weight="700">Cohere Internal Account Corpus</text>
        <text data-label-for="internal-corpus" x="952" y="128" text-anchor="middle" fill="#93a4b8" font-size="13.5">CRM · Presales · Slack · Jira · Calls · FDE</text>

        <!-- Row 2-3 Right: Cohere Account Wiki Hub -->
        <rect data-box="account-wiki" x="766" y="168" width="372" height="206" rx="12" fill="rgba(57,211,153,0.13)" stroke="#39d399" stroke-width="2.4"/>
        <text data-label-for="account-wiki" x="952" y="199" text-anchor="middle" fill="#39d399" font-size="15.5" font-weight="800">Cohere Account Wiki</text>
        <text data-label-for="account-wiki" x="952" y="224" text-anchor="middle" fill="#e8eef5" font-size="13.5">
          <tspan x="952" dy="0">Embed v5 · Per-Customer Qdrant</tspan>
          <tspan x="952" dy="20">Rerank v5 · Command A + Citations</tspan>
          <tspan x="952" dy="24" fill="#93a4b8">Provenance tags per chunk:</tspan>
          <tspan x="952" dy="21" fill="#39d399">cohere_internal · auto_telemetry</tspan>
          <tspan x="952" dy="20" fill="#39d399">customer_approved · air_gapped_bundle</tspan>
        </text>

        <line x1="952" y1="144" x2="952" y2="164" stroke="#7d8fa4" stroke-width="1.6" marker-end="url(#archArrowMuted)"/>

        <!-- Row 4 Right: Outputs -->
        <rect data-box="out-briefs" x="766" y="398" width="118" height="70" rx="9" fill="#171e26" stroke="#58a6ff" stroke-width="1.4"/>
        <text data-label-for="out-briefs" x="825" y="426" text-anchor="middle" fill="#58a6ff" font-size="13.5" font-weight="800">Briefs</text>
        <text data-label-for="out-briefs" x="825" y="449" text-anchor="middle" fill="#93a4b8" font-size="13.5">Handoffs</text>

        <rect data-box="out-digest" x="893" y="398" width="118" height="70" rx="9" fill="#171e26" stroke="#39d399" stroke-width="1.4"/>
        <text data-label-for="out-digest" x="952" y="426" text-anchor="middle" fill="#39d399" font-size="13.5" font-weight="800">Digest</text>
        <text data-label-for="out-digest" x="952" y="449" text-anchor="middle" fill="#93a4b8" font-size="13.5">Product</text>

        <rect data-box="out-mcp" x="1020" y="398" width="118" height="70" rx="9" fill="#171e26" stroke="#b392f0" stroke-width="1.4"/>
        <text data-label-for="out-mcp" x="1079" y="426" text-anchor="middle" fill="#b392f0" font-size="13.5" font-weight="800">MCP</text>
        <text data-label-for="out-mcp" x="1079" y="449" text-anchor="middle" fill="#93a4b8" font-size="13.5">4 tools</text>

        <line x1="825" y1="374" x2="825" y2="394" stroke="#58a6ff" stroke-width="1.5" marker-end="url(#archArrowBlue)"/>
        <line x1="952" y1="374" x2="952" y2="394" stroke="#39d399" stroke-width="1.5" marker-end="url(#archArrowGreen)"/>
        <line x1="1079" y1="374" x2="1079" y2="394" stroke="#7d8fa4" stroke-width="1.5" marker-end="url(#archArrowMuted)"/>

        <!-- Row 5 Right: Bundle Verifier (aligned with Offline Signed .bundle) -->
        <rect data-box="bundle-verifier" x="766" y="492" width="372" height="70" rx="9" fill="#171e26" stroke="#58a6ff" stroke-width="1.6" opacity="${opAir}"/>
        <text data-label-for="bundle-verifier" x="952" y="520" text-anchor="middle" fill="#58a6ff" font-size="14" font-weight="800" opacity="${opAir}">Bundle Verifier</text>
        <text data-label-for="bundle-verifier" x="952" y="543" text-anchor="middle" fill="#e8eef5" font-size="13.5" opacity="${opAir}">Ed25519 + SHA-256 · Read-only public.pem</text>

        <!-- Verified bundle -> Account Wiki orthogonal return along right margin -->
        <path d="M 1138 527 H 1152 V 270 H 1142" fill="none" stroke="#58a6ff" stroke-width="1.6" opacity="${opAir}" marker-end="url(#archArrowBlue)"/>

        <!-- Row 6 Right: Support Console (aligned with Human Bypass) -->
        <rect data-box="support-console" x="766" y="596" width="372" height="70" rx="9" fill="#171e26" stroke="#f87171" stroke-width="1.6"/>
        <text data-label-for="support-console" x="952" y="624" text-anchor="middle" fill="#e8eef5" font-size="14" font-weight="800">Support Engineer Console</text>
        <text data-label-for="support-console" x="952" y="647" text-anchor="middle" fill="#93a4b8" font-size="13.5">Bypass, escalation &amp; bundle cases + Wiki</text>

        <!-- 4 ORTHOGONAL CROSS-BOUNDARY LANES (NO BOX OR LABEL CROSSINGS) -->

        <!-- 1. Connected: Policy Gate -> Account Wiki (straight horizontal at y=314) -->
        <g opacity="${opConn}">
          <path d="M 414 314 H 762" fill="none" stroke="#39d399" stroke-width="${wConn}" marker-end="url(#archArrowGreen)"/>
          <rect data-box="lbl-connected" x="478" y="254" width="224" height="50" rx="8" fill="#0f1419" stroke="#39d399" stroke-width="1.3"/>
          <text data-label-for="lbl-connected" x="590" y="275" text-anchor="middle" fill="#39d399" font-size="13.5" font-weight="800">1. Connected</text>
          <text data-label-for="lbl-connected" x="590" y="295" text-anchor="middle" fill="#e8eef5" font-size="13.5">Auto usage, logs &amp; tickets</text>
        </g>

        <!-- 2. Sovereign: Admin Approval Queue -> Account Wiki (orthogonal lane x=458, horizontal y=354) -->
        <g opacity="${opSov}">
          <path d="M 414 433 H 458 V 354 H 762" fill="none" stroke="#f5b951" stroke-width="${wSov}" marker-end="url(#archArrowAmber)"/>
          <rect data-box="lbl-sovereign" x="478" y="366" width="224" height="50" rx="8" fill="#0f1419" stroke="#f5b951" stroke-width="1.3"/>
          <text data-label-for="lbl-sovereign" x="590" y="387" text-anchor="middle" fill="#f5b951" font-size="13.5" font-weight="800">2. Sovereign (Default)</text>
          <text data-label-for="lbl-sovereign" x="590" y="407" text-anchor="middle" fill="#e8eef5" font-size="13.5">Admin-approved summaries</text>
        </g>

        <!-- 3. Air-Gapped: Offline Signed Bundle -> Bundle Verifier (straight dashed horizontal at y=527) -->
        <g opacity="${opAir}">
          <path d="M 414 527 H 762" fill="none" stroke="#58a6ff" stroke-width="${wAir}" stroke-dasharray="8 5" marker-end="url(#archArrowBlue)"/>
          <rect data-box="lbl-airgapped" x="478" y="467" width="224" height="50" rx="8" fill="#0f1419" stroke="#58a6ff" stroke-width="1.3"/>
          <text data-label-for="lbl-airgapped" x="590" y="488" text-anchor="middle" fill="#58a6ff" font-size="13.5" font-weight="800">3. Air-Gapped</text>
          <text data-label-for="lbl-airgapped" x="590" y="508" text-anchor="middle" fill="#e8eef5" font-size="13.5">Manual offline transfer</text>
        </g>

        <!-- 4. Human Bypass: Human Bypass -> Support Console (straight horizontal at y=631) -->
        <g>
          <path d="M 414 631 H 762" fill="none" stroke="#f87171" stroke-width="2.4" marker-end="url(#archArrowRed)"/>
          <rect data-box="lbl-bypass" x="478" y="571" width="224" height="50" rx="8" fill="#0f1419" stroke="#f87171" stroke-width="1.3"/>
          <text data-label-for="lbl-bypass" x="590" y="592" text-anchor="middle" fill="#f87171" font-size="13.5" font-weight="800">4. Human Bypass</text>
          <text data-label-for="lbl-bypass" x="590" y="612" text-anchor="middle" fill="#e8eef5" font-size="13.5">Direct to human support</text>
        </g>
      </svg>
    `;
  }

  function renderProposalView() {
    const simMode = wikiState.archSimMode || "generic";
    const simMeta = {
      generic: {
        title: "Generic system (all tiers)",
        badge: "blue",
        summary: "One config-driven Embedded Support Agent runs inside every customer environment, connected by a customer-controlled policy to Cohere's provenance-aware Account Wiki.",
      },
      connected: {
        title: "Connected tier example",
        badge: "live",
        summary: "The embedded agent calls the Cohere API over a hosted deployment. The policy gate strips sensitive fields, then automatically syncs usage, redacted logs, and tickets into the Account Wiki with auto_telemetry provenance.",
      },
      sovereign: {
        title: "Sovereign tier example (default)",
        badge: "demo",
        summary: "The embedded agent answers locally inside the customer's VPC or on-prem network using local models and a versioned doc pack. Nothing leaves until a customer admin reviews the redacted draft in the Approval Queue and approves it, writing a SHA-256 audit entry.",
      },
      air_gapped: {
        title: "Air-gapped tier example",
        badge: "blue",
        summary: "The embedded agent runs with zero outbound network access and fails closed on any network call. An admin exports a redacted, Ed25519-signed .bundle offline; Cohere Support verifies the signature against the customer's public key before ingesting it.",
      },
    }[simMode] || {};

    const flowCards = [
      {
        title: "1. Connected tier",
        badge: "live",
        badgeText: "Automatic sync",
        steps: [
          "Product user queries the embedded agent grounded in the deployment's versioned doc pack and local logs.",
          "Policy gate redacts emails, tokens, and secrets before data leaves the environment.",
          "Usage, redacted logs, and tickets sync automatically to the Account Wiki with `auto_telemetry` provenance.",
        ],
      },
      {
        title: "2. Sovereign tier (default)",
        badge: "demo",
        badgeText: "Admin approval queue",
        steps: [
          "Embedded agent answers locally using local models or local RAG over logs and the installed North doc pack.",
          "Draft escalations strip names, emails, hostnames, IPs, tokens, and document text before entering the Approval Queue.",
          "Customer admin edits and approves what leaves, recording an append-only SHA-256 audit entry (`customer_approved`).",
        ],
      },
      {
        title: "3. Air-gapped tier",
        badge: "blue",
        badgeText: "Signed offline bundle",
        steps: [
          "Embedded agent runs offline with a fail-closed network guard blocking all outbound requests.",
          "Admin exports a redacted `.bundle` signed with an enclave-only Ed25519 private key.",
          "After out-of-band transfer, Cohere verifies the Ed25519 signature and SHA-256 digest before ingesting (`air_gapped_bundle`).",
        ],
      },
      {
        title: "4. Human bypass",
        badge: "warn",
        badgeText: "Every tier",
        steps: [
          "Any user in any deployment tier can skip the embedded agent and reach a human directly.",
          "Opens a standard support case (`origin: bypass`, `provenance: human_bypass`) in the Support Console.",
          "Support engineers see the case alongside whatever context the customer's sharing policy permits.",
        ],
      },
    ];

    const tocHtml = PROPOSAL_SECTIONS.map((s) => `
      <a href="#proposal/${esc(s.id)}"
         class="${wikiState.proposalSection === s.id ? "active" : ""}"
         onclick="window.openProposalSection('${esc(s.id)}'); return false;">${esc(s.label)}</a>
    `).join("");

    return `
      <div class="proposal-layout">
        <aside class="proposal-toc" aria-label="Proposal sections">
          <div class="proposal-toc-title">The Proposal</div>
          ${tocHtml}
          <div style="margin-top:12px; padding-top:12px; border-top:1px solid var(--border);">
            <button type="button" class="primary small" style="width:100%;" onclick="window.openDemoEnvironment('aldervane', 'ask')">Open Demo →</button>
          </div>
        </aside>

        <div class="proposal-content">
          <section id="proposal-sec-problem" class="card proposal-section">
            <h2>1. The problem</h2>
            <p class="proposal-lead">Cohere's enterprise deployments span hosted clouds, customer VPCs, and air-gapped enclaves, while internal account context stays fragmented.</p>
            <ul class="proposal-list">
              <li>Post-sales knowledge about each customer is scattered across CRM, Slack, Jira, call notes, support tickets, and FDE repositories.</li>
              <li>Handoffs from presales to FDE lose context, and customers end up repeating their architecture, constraints, and commitments.</li>
              <li>Custom FDE work and recurring support pain rarely reach product teams with structured evidence attached.</li>
              <li>Many Cohere customers deploy in their own VPC, on-prem, or air-gapped environments where usage and logs cannot leave, breaking assumptions built into centralized SaaS support and customer success tooling.</li>
            </ul>
          </section>

          <section id="proposal-sec-scope" class="card proposal-section">
            <h2>2. Scope</h2>
            <div class="grid-2">
              <div style="padding:14px; border:1px solid var(--border); border-radius:8px; background:var(--surface-2);">
                <h4 style="margin:0 0 8px; color:var(--accent);">In scope</h4>
                <ul class="proposal-list" style="font-size:13.5px;">
                  <li>Presales and Solutions Architects (discovery, commitments, deployment constraints).</li>
                  <li>FDE and Professional Services (custom skills, audits, handoff briefs).</li>
                  <li>Support Engineering (case context, local diagnostics, escalations, human bypass).</li>
                  <li>Customer Success (account state, adoption where permitted, renewal signals).</li>
                  <li>Structured feedback loops into Product and Vertical teams.</li>
                </ul>
              </div>
              <div style="padding:14px; border:1px solid var(--border); border-radius:8px; background:var(--surface-2);">
                <h4 style="margin:0 0 8px; color:var(--amber);">Out of scope</h4>
                <ul class="proposal-list" style="font-size:13.5px;">
                  <li>Changes to Cohere's core foundation models.</li>
                  <li>Replacing the CRM or ticketing system (the Account Wiki reads from them).</li>
                  <li>Collecting any customer data that the customer's sharing policy has not explicitly approved.</li>
                </ul>
              </div>
            </div>
          </section>

          <section id="proposal-sec-concept" class="card proposal-section">
            <h2>3. The concept: an Account Wiki for every customer</h2>
            <p class="proposal-lead">A living, cited wiki per customer account that captures why they bought, how North is deployed, the people involved, what is happening now, and what Cohere has learned.</p>
            <ul class="proposal-list" style="margin-bottom:14px;">
              <li><strong>Always current and cited:</strong> every claim links back to its underlying CRM record, Slack thread, Jira issue, call note, or approved support artifact.</li>
              <li><strong>Readable by people and agents:</strong> internal teams browse and query via the Web UI; coding and workflow agents read the same index over MCP.</li>
              <li><strong>One shared operating loop:</strong> Presales, FDE, Support, and CS all read from and write to the wiki, producing Deployment Briefs for handoffs and Friction Digests for Product and Verticals.</li>
            </ul>
            ${renderLoopDiagramSvg()}
          </section>

          <section id="proposal-sec-hybrid-support" class="card proposal-section">
            <h2>4. Hybrid support: the agent ships with North</h2>
            <p class="proposal-lead">Because customer data cannot always leave the customer's boundary, an embedded support agent ships with North and runs inside the customer's environment under a customer-controlled sharing policy.</p>

            <div style="overflow-x:auto; margin-bottom:16px;">
              <table>
                <thead>
                  <tr>
                    <th>Tier</th>
                    <th>What the embedded agent does</th>
                    <th>What reaches Cohere</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><span class="badge live">Connected</span></td>
                    <td>Answers locally against the installed North doc pack and logs using the Cohere API.</td>
                    <td>Usage metrics, redacted diagnostic logs, and support tickets sync automatically.</td>
                  </tr>
                  <tr>
                    <td><span class="badge demo">Sovereign (Default)</span></td>
                    <td>Runs inside the customer VPC or on-prem using local models and the versioned doc pack.</td>
                    <td>Only redacted escalations and summaries explicitly approved by a customer admin, with an append-only audit log.</td>
                  </tr>
                  <tr>
                    <td><span class="badge blue">Air-Gapped</span></td>
                    <td>Runs completely offline with a fail-closed network guard blocking all outbound traffic.</td>
                    <td>Zero network traffic. Only manually transferred, Ed25519-signed <code>.bundle</code> files verified against the customer's public key.</td>
                  </tr>
                  <tr>
                    <td><span class="badge warn">Human Bypass</span></td>
                    <td>Stepped around completely whenever a user chooses to talk to a human.</td>
                    <td>A direct human support case routed to Cohere Support Engineering, available in every tier.</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div class="row" style="margin-bottom:12px; gap:8px;">
              <span class="muted" style="font-weight:700; font-size:12.5px;">Simulate Flow:</span>
              <button type="button" class="small ${simMode === "generic" ? "primary" : ""}" onclick="window.setArchSimMode('generic')">Generic</button>
              <button type="button" class="small ${simMode === "connected" ? "primary" : ""}" onclick="window.setArchSimMode('connected')">Connected tier example</button>
              <button type="button" class="small ${simMode === "sovereign" ? "primary" : ""}" onclick="window.setArchSimMode('sovereign')">Sovereign tier example</button>
              <button type="button" class="small ${simMode === "air_gapped" ? "primary" : ""}" onclick="window.setArchSimMode('air_gapped')">Air-gapped tier example</button>
            </div>

            ${renderGenericPlatformArchitectureSvg(simMode)}

            <div style="margin-top:12px; margin-bottom:16px; padding:12px 14px; border:1px solid var(--border); border-radius:8px; background:var(--surface-2);">
              <div class="row" style="justify-content:space-between; margin-bottom:4px;">
                <strong style="font-size:13.5px;">${esc(simMeta.title)}</strong>
                <span class="badge ${simMeta.badge}">${esc(simMode === "generic" ? "All tiers" : tierLabel(simMode))}</span>
              </div>
              <p class="muted" style="margin:0; font-size:13px;">${esc(simMeta.summary)}</p>
            </div>

            <div class="grid-2" style="margin-bottom:16px;">
              ${flowCards.map((fc) => `
                <div style="padding:14px; border:1px solid var(--border); border-radius:8px; background:var(--surface-2);">
                  <div class="row" style="justify-content:space-between; margin-bottom:8px;">
                    <strong style="font-size:14px;">${esc(fc.title)}</strong>
                    <span class="badge ${fc.badge}">${esc(fc.badgeText)}</span>
                  </div>
                  <ol style="margin:0; padding-left:18px; font-size:13px; color:var(--text);">
                    ${fc.steps.map((s) => `<li style="margin-bottom:6px;">${esc(s).replace(/`([^`]+)`/g, "<code>$1</code>")}</li>`).join("")}
                  </ol>
                </div>`).join("")}
            </div>

            <h4 style="margin:0 0 8px;">Design principles</h4>
            <ul class="proposal-list" style="font-size:13.5px;">
              <li>One embedded agent codebase driven by a customer-owned policy file.</li>
              <li>Human bypass is always available in every deployment tier.</li>
              <li>The customer previews, approves, and audits everything that leaves their boundary.</li>
              <li>Air-gapped deployments fail closed on any outbound network call.</li>
              <li>Documentation packs are versioned with each North release so answers match what is actually installed.</li>
            </ul>
          </section>

          <section id="proposal-sec-how-it-runs" class="card proposal-section">
            <h2>5. How it runs on Cohere</h2>
            <p class="proposal-lead">The system runs on North and Cohere models: Cohere Embed indexes tier-allowed account chunks into per-customer vector collections, Cohere Rerank orders candidate evidence, and Cohere Command synthesizes cited answers for both the Web UI and MCP clients.</p>
            <div class="mermaid" style="margin-bottom:12px;">${esc(PROPOSAL_PIPELINE_MERMAID)}</div>
            <ul class="proposal-list" style="font-size:13.5px;">
              <li><strong>Models:</strong> Cohere Embed (<code>embed-v5.0-fast</code>), Rerank (<code>rerank-v5.0-fast</code>), and Command (<code>command-a-03-2025</code>) on Cohere Cloud; local open-weight models (Ollama / vLLM) or local RAG inside customer boundaries.</li>
              <li><strong>Isolation &amp; provenance:</strong> per-customer Qdrant vector collections where every chunk carries its sharing tier and provenance tag (<code>cohere_internal</code>, <code>auto_telemetry</code>, <code>customer_approved</code>, <code>air_gapped_bundle</code>, <code>human_bypass</code>).</li>
              <li><strong>Agent access:</strong> a stdio MCP server exposes the same cited wiki pages, Q&amp;A, Deployment Briefs, and Friction Digests to North agents, Devin, or Claude.</li>
            </ul>
          </section>

          <section id="proposal-sec-what-it-improves" class="card proposal-section">
            <h2>6. What it improves</h2>
            <ul class="proposal-list">
              <li>Faster time to first value when customers move from presales into implementation.</li>
              <li>Fewer rediscovery calls because commitments, architecture constraints, and prior decisions stay cited in one place.</li>
              <li>More support tickets resolved with full account context on first touch, without violating customer data boundaries.</li>
              <li>Repeated FDE work surfaced to product teams with linked evidence so common workarounds become core product features.</li>
              <li>Earlier visibility into renewal risk by connecting open escalations, contractual promises, and permitted adoption signals.</li>
            </ul>
          </section>

          <section id="proposal-sec-see-it-working" class="card proposal-section proposal-cta">
            <h2>7. See it working</h2>
            <p class="proposal-lead" style="margin-bottom:14px;">Explore the live interactive demo with three simulated deployments across Connected, Sovereign (default), and Air-Gapped tiers — including cited Q&amp;A, Deployment Briefs, Friction Digests, the Support Console, and cryptographic bundle verification.</p>
            <div class="row" style="gap:14px;">
              <button type="button" class="primary" style="padding:10px 18px; font-size:14px;" onclick="window.openDemoEnvironment('aldervane', 'ask')">
                Open Demo Environment (Aldervane · Sovereign) →
              </button>
              <span class="muted">Note: all three demo customers (Aldervane Therapeutics, Northgate Mutual, and Halberd Defense Systems) are fictional.</span>
            </div>
          </section>
        </div>
      </div>
    `;
  }

  function renderTierComparisonView() {
    const data = wikiState.customersData || { customers: [] };
    const cards = (data.customers || []).map((c) => `
      <div class="card" style="margin-bottom:0; border-top:3px solid ${c.tier === "connected" ? "var(--accent)" : c.tier === "sovereign" ? "var(--amber)" : "var(--blue)"};">
        <div class="row" style="justify-content:space-between; margin-bottom:6px;">
          <strong>${esc(c.account_name)}</strong>
          <span class="badge ${tierBadgeClass(c.tier)}">${esc(tierLabel(c.tier))}</span>
        </div>
        <div class="muted" style="margin-bottom:8px; word-break:break-word;">North <code>${esc(c.north_version)}</code> · Model: <code>${esc(c.model_backend)}/${esc(c.model_id)}</code> · Agent: <code>:${c.agent_port}</code></div>
        <div style="font-size:12.5px; margin-bottom:8px;"><strong>Visibility Badge:</strong> <span class="pill">${esc(c.visibility_badge)}</span></div>
        <div style="font-size:12.5px; margin-bottom:6px;"><strong>Cohere Account Wiki Sees:</strong><ul style="margin:4px 0 0 18px;">${(c.cohere_sees || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
        <div style="font-size:12.5px; margin-bottom:10px;"><strong>Stays Inside Customer Boundary:</strong><ul style="margin:4px 0 0 18px;">${(c.stays_local || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
        <div class="row">
          <button type="button" class="small secondary" onclick="window.selectCustomer('${esc(c.customer_id)}')">Inspect Wiki</button>
          <a href="${esc(c.agent_url || `/agents/${encodeURIComponent(c.customer_id)}/`)}" target="_blank" rel="noopener" style="font-size:12px; color:var(--blue);">Open Embedded Agent ↗</a>
        </div>
      </div>`).join("");

    return `
      <div class="card">
        <div class="row" style="justify-content:space-between; margin-bottom:6px;">
          <div>
            <h3 style="margin:0 0 2px;">Side-by-Side Sharing Tier Comparison</h3>
            <p class="muted" style="margin:0;">What Cohere can and cannot see across all three simulated customer deployments — one embedded agent codebase configured via <code>deployments/&lt;customer&gt;/profile.yaml</code>.</p>
          </div>
          <a href="#proposal/hybrid-support" onclick="window.openProposalSection('hybrid-support'); return false;" style="font-size:12.5px; color:var(--blue); text-decoration:none;">Architecture diagram in Proposal ↗</a>
        </div>
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(300px, 1fr)); gap:14px; margin-top:12px;">${cards}</div>
      </div>`;
  }

  function renderSupportConsoleView() {
    const cases = wikiState.casesData || [];
    const rows = cases.map((c) => `
      <div class="card" style="margin-bottom:10px; border-left:3px solid ${c.origin === "bypass" ? "var(--amber)" : c.origin === "bundle_import" ? "var(--blue)" : "var(--accent)"};">
        <div class="row" style="justify-content:space-between; margin-bottom:6px;">
          <div>
            <strong>${esc(c.case_id)}</strong> · ${esc(c.subject)}
            <span class="badge ${tierBadgeClass(c.tier)}" style="margin-left:6px;">${esc(tierLabel(c.tier))}</span>
            <span class="pill" style="margin-left:4px;">origin: ${esc(c.origin)}</span>
            <span class="pill" style="margin-left:4px;">provenance: ${esc(c.provenance)}</span>
          </div>
          <span class="muted">${esc(c.severity)} · ${esc(c.status)} · ${esc(c.created_at)}</span>
        </div>
        <div style="font-size:13px; margin-bottom:6px;"><strong>Customer:</strong> ${esc(c.customer_name)} · <strong>Reporter:</strong> ${esc(c.reporter)}</div>
        <div style="font-size:13px; margin-bottom:8px;">${esc(c.description)}</div>
        ${c.visibility ? `<div class="muted" style="font-size:12px;">Account Wiki Visibility: <strong>${esc(c.visibility.visibility_badge)}</strong> · <button type="button" class="small secondary" onclick="window.selectCustomer('${esc(c.customer_id)}')">Open Customer Wiki</button></div>` : ""}
      </div>`).join("") || '<div class="muted">No support cases yet.</div>';

    return `
      <div class="card">
        <div class="row" style="justify-content:space-between; margin-bottom:10px;">
          <div>
            <h3 style="margin:0 0 2px;">Cohere Support Engineer Console</h3>
            <div class="muted">Unified queue of direct Bypass cases, Sovereign customer-approved escalations, and Air-gapped imported bundles — paired with each customer's Account Wiki visibility.</div>
          </div>
          <button type="button" class="small secondary" onclick="window.refreshSupportCases()">Refresh Cases</button>
        </div>
        <div class="grid-2" style="margin-top:10px;">
          <div>
            <h4 style="margin-top:0;">Incoming Support Cases (${cases.length})</h4>
            ${rows}
          </div>
          <div class="card" style="margin-bottom:0; background:var(--surface-2);">
            <h4 style="margin-top:0;">Open Direct Bypass Case (Skip AI Agent)</h4>
            <div style="display:flex; flex-direction:column; gap:8px;">
              <select id="scCustomer">
                <option value="aldervane">Aldervane Therapeutics (Sovereign)</option>
                <option value="northgate">Northgate Mutual (Connected)</option>
                <option value="halberd">Halberd Defense Systems (Air-Gapped)</option>
              </select>
              <input id="scReporter" type="text" placeholder="Reporter name" value="Grace Okafor" />
              <input id="scSubject" type="text" placeholder="Subject" value="Need human support on SharePoint P2 ETA" />
              <textarea id="scDesc" rows="3" placeholder="Describe the issue..."></textarea>
              <button type="button" class="primary" onclick="window.submitSupportConsoleCase()">Open Bypass Case</button>
            </div>
          </div>
        </div>
      </div>`;
  }

  function renderBundleImportView() {
    const res = wikiState.bundleResult;
    return `
      <div class="card">
        <h3 style="margin:0 0 4px;">Air-Gapped Signed Bundle Import (Ed25519 + SHA-256)</h3>
        <p class="muted" style="margin:0 0 12px;">Air-gapped deployments like <strong>Halberd Defense Systems</strong> never connect to Cohere over the network. Admins export a cryptographically signed <code>.bundle</code> file and transfer it out-of-band for manual verification and ingestion.</p>
        <div class="row" style="margin-bottom:12px;">
          <input id="bundleFileInput" type="file" accept=".bundle,.json" />
          <button type="button" class="primary" onclick="window.uploadSignedBundle()">Verify &amp; Import .bundle</button>
          <button type="button" class="secondary" onclick="window.importHalberdSampleBundle(false)">Import Halberd Sample Signed Bundle</button>
          <button type="button" onclick="window.importHalberdSampleBundle(true)">Test Tampered Bundle (Should Reject)</button>
        </div>
        ${res ? `<div class="card" style="background:var(--surface-2); border-left:3px solid ${res.ok ? "var(--accent)" : "var(--red)"};">
          <strong>${res.ok ? "Signature Verified & Ingested" : "Verification Rejected"}</strong>
          <pre class="aw-source-pre" style="margin-top:8px;">${esc(JSON.stringify(res.data, null, 2))}</pre>
        </div>` : ""}
      </div>`;
  }

  function renderRoot() {
    const root = document.getElementById("accountWikiRoot");
    if (!root) return;
    syncModeChrome();

    if (wikiState.appMode !== "demo") {
      root.innerHTML = renderProposalView();
      renderMermaidBlocks();
      return;
    }

    if (!wikiState.initialized || !wikiState.wikiData) {
      root.innerHTML = `<div class="card">Loading ${esc(wikiState.customer)} Account Wiki...</div>`;
      return;
    }

    const st = wikiState.statusData || {};
    const opp = (wikiState.wikiData && wikiState.wikiData.structured && wikiState.wikiData.structured.opportunity) || {};
    const vis = (wikiState.wikiData && wikiState.wikiData.visibility) || st.visibility || null;
    const customers = (wikiState.customersData && wikiState.customersData.customers) || [];

    let bodyHtml = "";
    if (wikiState.activeView === "ask") bodyHtml = renderAskView();
    else if (wikiState.activeView === "wiki") bodyHtml = renderWikiPagesView();
    else if (wikiState.activeView === "brief") bodyHtml = renderBriefView();
    else if (wikiState.activeView === "digest") bodyHtml = renderDigestView();
    else if (wikiState.activeView === "console") bodyHtml = renderSupportConsoleView();
    else if (wikiState.activeView === "bundle") bodyHtml = renderBundleImportView();
    else if (wikiState.activeView === "tiers") bodyHtml = renderTierComparisonView();
    else if (wikiState.activeView === "mcp") bodyHtml = renderMcpView();

    const custSwitcher = customers.map((c) => `
      <button type="button" class="small ${c.customer_id === wikiState.customer ? "primary" : ""}" onclick="window.selectCustomer('${esc(c.customer_id)}')">
        ${esc(c.account_name)} · ${esc(tierLabel(c.tier))}
      </button>`).join("");

    const latestWau = (wikiState.wikiData && wikiState.wikiData.structured && wikiState.wikiData.structured.usage_series && wikiState.wikiData.structured.usage_series.length)
      ? wikiState.wikiData.structured.usage_series[wikiState.wikiData.structured.usage_series.length - 1]
      : null;

    const accountName = opp.account_name || st.account_name || "Aldervane Therapeutics";

    root.innerHTML = `
      <div class="card" style="padding:12px 16px; margin-bottom:12px;">
        <div class="row" style="justify-content:space-between;">
          <div class="row">
            <span class="muted" style="font-weight:700;">Customer:</span>
            ${custSwitcher}
          </div>
          ${vis ? `<span class="badge ${tierBadgeClass(vis.tier)}">${esc(vis.visibility_badge)}</span>` : ""}
        </div>
      </div>

      <div class="card aw-hero">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:12px;">
          <div>
            <div style="display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
              <h2 style="margin:0; font-size:20px;">${esc(accountName)} — Account Wiki</h2>
              <span class="badge ${tierBadgeClass(st.tier || "sovereign")}">${esc(tierLabel(st.tier || "sovereign"))}</span>
              <span class="badge blue">${esc(opp.product || "North")}</span>
              ${vis ? `<a href="${esc(vis.agent_url || `/agents/${encodeURIComponent(wikiState.customer)}/`)}" target="_blank" rel="noopener" class="badge live" style="text-decoration:none;">Open Embedded Agent ↗</a>` : ""}
            </div>
            <div style="font-size:12.5px; color:var(--muted); margin-top:4px;">
              ${st.chunk_count || 0} indexed chunks in ${esc(st.vector_store || "Qdrant")} · North <code>${esc(vis ? vis.north_version : "2.4")}</code> · Cohere Embed + Rerank + Command
            </div>
          </div>
          <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
            <button type="button" class="secondary small" onclick="window.openCustomerProductArchitecture()">View ${esc(accountName)} Product Architecture →</button>
            <button id="awRebuildBtn" type="button" class="secondary small" onclick="window.rebuildAccountWiki()">Rebuild Wiki</button>
          </div>
        </div>
        <div class="aw-kpi-row">
          <div class="aw-kpi"><div class="lbl">Contract ARR</div><div class="val">$${((opp.arr_usd || 2400000) / 1e6).toFixed(2)}M</div><div class="muted">Renews ${esc(opp.renewal_date || "2029-09-30")}</div></div>
          <div class="aw-kpi"><div class="lbl">Deployment Day</div><div class="val">Day ${esc(opp.current_day || 75)} / 90</div><div class="muted">Gate: ${esc(opp.day_90_checkpoint_date || "2026-12-29")}</div></div>
          <div class="aw-kpi"><div class="lbl">Weekly Active Users</div><div class="val" style="color:${st.tier === "air_gapped" ? "var(--blue)" : "var(--amber)"};">${st.tier === "air_gapped" ? "No Telemetry" : (latestWau ? `${latestWau.total_wau} / ${latestWau.target_wau}` : "210 / 300")}</div><div class="muted">${st.tier === "air_gapped" ? "Air-gapped: zero egress" : "Tracked per sharing policy"}</div></div>
          <div class="aw-kpi"><div class="lbl">Renewal Risk</div><div class="val" style="color:var(--red);">${esc(opp.renewal_risk || "Medium")}</div><div class="muted">${esc((vis && vis.external_items_ingested) ? `${vis.external_items_ingested} approved/imported item(s)` : "Tier-scoped visibility")}</div></div>
        </div>
      </div>

      <div class="aw-subnav">
        <button type="button" data-tab="ask" class="${wikiState.activeView === "ask" ? "active" : ""}" onclick="window.switchWikiView('ask')">1. Ask the Account</button>
        <button type="button" data-tab="wiki" class="${wikiState.activeView === "wiki" ? "active" : ""}" onclick="window.switchWikiView('wiki')">2. Wiki Pages (7)</button>
        <button type="button" data-tab="brief" class="${wikiState.activeView === "brief" ? "active" : ""}" onclick="window.switchWikiView('brief')">3. Deployment Brief</button>
        <button type="button" data-tab="digest" class="${wikiState.activeView === "digest" ? "active" : ""}" onclick="window.switchWikiView('digest')">4. Friction Digest</button>
        <button type="button" data-tab="console" class="${wikiState.activeView === "console" ? "active" : ""}" onclick="window.switchWikiView('console')">5. Support Console (${(wikiState.casesData || []).length})</button>
        <button type="button" data-tab="bundle" class="${wikiState.activeView === "bundle" ? "active" : ""}" onclick="window.switchWikiView('bundle')">6. Bundle Import</button>
        <button type="button" data-tab="tiers" class="${wikiState.activeView === "tiers" ? "active" : ""}" onclick="window.switchWikiView('tiers')">7. Tier Comparison</button>
        <button type="button" data-tab="mcp" class="${wikiState.activeView === "mcp" ? "active" : ""}" onclick="window.switchWikiView('mcp')">8. MCP &amp; Agent Access</button>
      </div>

      ${bodyHtml}

      <div id="awCitationDrawer" class="aw-modal-backdrop" style="display:none;" onclick="if(event.target===this) window.closeWikiCitation()">
        <div class="aw-modal-card" id="awCitationDrawerBody"></div>
      </div>
    `;
    renderMermaidBlocks();
  }

  async function ensureDemoLoaded() {
    if (wikiState.initialized && wikiState.wikiData) {
      renderRoot();
      return;
    }
    const root = document.getElementById("accountWikiRoot");
    if (root && wikiState.appMode === "demo") {
      root.innerHTML = `<div class="card">Loading ${esc(wikiState.customer)} Account Wiki...</div>`;
    }
    try {
      const qs = `?customer=${encodeURIComponent(wikiState.customer)}${isForceDemo() ? "&force_demo=true" : ""}`;
      const [stRes, pgRes, custRes, caseRes] = await Promise.all([
        fetch(`/api/account-wiki/status${qs}`, { headers: wikiHeaders() }),
        fetch(`/api/account-wiki/pages${qs}`, { headers: wikiHeaders() }),
        fetch("/api/account-wiki/customers", { headers: wikiHeaders() }),
        fetch("/api/account-wiki/cases", { headers: wikiHeaders() }),
      ]);
      wikiState.statusData = await stRes.json();
      wikiState.wikiData = await pgRes.json();
      wikiState.customersData = await custRes.json();
      const casesJson = await caseRes.json();
      wikiState.casesData = casesJson.cases || [];
      wikiState.initialized = true;
      renderRoot();
    } catch (err) {
      if (root && wikiState.appMode === "demo") {
        root.innerHTML = `<div class="card">Failed to load Account Wiki: ${esc(err.message)}</div>`;
      }
    }
  }

  window.setAppMode = async function (mode) {
    if (mode === "demo") {
      wikiState.appMode = "demo";
      updateHash(`#demo/${wikiState.customer}/${wikiState.activeView}`);
      syncModeChrome();
      await ensureDemoLoaded();
      window.scrollTo({ top: 0, behavior: "auto" });
    } else {
      wikiState.appMode = "proposal";
      updateHash("#proposal");
      renderRoot();
      window.scrollTo({ top: 0, behavior: "auto" });
    }
  };

  window.openProposalSection = function (sectionId) {
    const validSec = PROPOSAL_SECTIONS.some((s) => s.id === sectionId) ? sectionId : "problem";
    wikiState.appMode = "proposal";
    wikiState.proposalSection = validSec;
    updateHash(`#proposal/${validSec}`);
    renderRoot();
    const el = document.getElementById(`proposal-sec-${validSec}`);
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  window.openDemoEnvironment = async function (customerId, tab) {
    const cust = VALID_CUSTOMERS.includes(customerId) ? customerId : "aldervane";
    const view = VALID_DEMO_TABS.includes(tab) ? tab : "ask";
    const customerChanged = cust !== wikiState.customer;
    wikiState.appMode = "demo";
    wikiState.customer = cust;
    wikiState.activeView = view;
    if (customerChanged) {
      wikiState.askHistory = [];
      wikiState.briefData = null;
      wikiState.digestData = null;
      wikiState.initialized = false;
    }
    updateHash(`#demo/${cust}/${view}`);
    syncModeChrome();
    await ensureDemoLoaded();
    window.scrollTo({ top: 0, behavior: "auto" });
  };

  window.switchWikiView = function (view) {
    if (!VALID_DEMO_TABS.includes(view)) return;
    wikiState.activeView = view;
    updateHash(`#demo/${wikiState.customer}/${view}`);
    renderRoot();
  };

  window.selectWikiSection = function (sectionId) {
    wikiState.activeSection = sectionId;
    renderRoot();
  };

  window.setArchSimMode = function (mode) {
    wikiState.archSimMode = mode || "generic";
    renderRoot();
  };

  window.openCustomerProductArchitecture = function () {
    wikiState.appMode = "demo";
    wikiState.activeView = "wiki";
    wikiState.activeSection = "deployment";
    updateHash(`#demo/${wikiState.customer}/wiki`);
    renderRoot();
  };

  window.askAccountWiki = async function (presetQuestion) {
    const input = document.getElementById("awAskInput");
    const q = (presetQuestion || (input ? input.value : "")).trim();
    if (!q) return;
    if (input) input.value = q;
    const btn = document.getElementById("awAskBtn");
    if (btn) { btn.disabled = true; btn.textContent = "Searching & citing..."; }
    try {
      const res = await fetch("/api/account-wiki/ask", {
        method: "POST",
        headers: wikiHeaders(),
        body: JSON.stringify({ question: q, customer: wikiState.customer, force_demo: isForceDemo() }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Ask failed");
      wikiState.askHistory.unshift(data);
      renderRoot();
    } catch (err) {
      alert("Account Wiki Ask error: " + err.message);
      if (btn) { btn.disabled = false; btn.textContent = "Ask"; }
    }
  };

  window.generateDeploymentBrief = async function () {
    const btn = document.getElementById("awGenBriefBtn");
    if (btn) { btn.disabled = true; btn.textContent = "Generating brief..."; }
    try {
      const res = await fetch("/api/account-wiki/deployment-brief", {
        method: "POST",
        headers: wikiHeaders(),
        body: JSON.stringify({ customer: wikiState.customer, force_demo: isForceDemo() }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Brief generation failed");
      wikiState.briefData = data;
      renderRoot();
    } catch (err) {
      alert("Deployment Brief error: " + err.message);
      if (btn) { btn.disabled = false; btn.textContent = "Generate Deployment Brief"; }
    }
  };

  window.generateFrictionDigest = async function () {
    const btn = document.getElementById("awGenDigestBtn");
    if (btn) { btn.disabled = true; btn.textContent = "Clustering 40 tickets..."; }
    try {
      const res = await fetch("/api/account-wiki/friction-digest", {
        method: "POST",
        headers: wikiHeaders(),
        body: JSON.stringify({ customer: wikiState.customer, force_demo: isForceDemo() }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Friction digest failed");
      wikiState.digestData = data;
      renderRoot();
    } catch (err) {
      alert("Friction Digest error: " + err.message);
      if (btn) { btn.disabled = false; btn.textContent = "Generate Friction Digest"; }
    }
  };

  window.rebuildAccountWiki = async function () {
    const btn = document.getElementById("awRebuildBtn");
    if (btn) { btn.disabled = true; btn.textContent = "Rebuilding..."; }
    try {
      const res = await fetch("/api/account-wiki/rebuild", {
        method: "POST",
        headers: wikiHeaders(),
        body: JSON.stringify({ customer: wikiState.customer, force_demo: isForceDemo(), force_rebuild: true }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Rebuild failed");
      wikiState.wikiData = data;
      wikiState.statusData = Object.assign({}, wikiState.statusData || {}, data.stats || {});
      renderRoot();
    } catch (err) {
      alert("Rebuild error: " + err.message);
      if (btn) { btn.disabled = false; btn.textContent = "Rebuild Wiki"; }
    }
  };

  window.copyWikiMarkdown = function (which) {
    const src = which === "brief" ? wikiState.briefData : wikiState.digestData;
    if (!src || !src.markdown) return;
    navigator.clipboard.writeText(src.markdown).catch(() => {});
  };

  window.selectCustomer = async function (customerId) {
    if (!VALID_CUSTOMERS.includes(customerId)) return;
    wikiState.appMode = "demo";
    wikiState.customer = customerId;
    wikiState.askHistory = [];
    wikiState.briefData = null;
    wikiState.digestData = null;
    wikiState.initialized = false;
    updateHash(`#demo/${wikiState.customer}/${wikiState.activeView}`);
    await ensureDemoLoaded();
  };

  window.refreshSupportCases = async function () {
    const r = await fetch("/api/account-wiki/cases", { headers: wikiHeaders() });
    const d = await r.json();
    wikiState.casesData = d.cases || [];
    renderRoot();
  };

  window.submitSupportConsoleCase = async function () {
    const customer_id = document.getElementById("scCustomer").value;
    const reporter = document.getElementById("scReporter").value.trim() || "Customer User";
    const subject = document.getElementById("scSubject").value.trim() || "Direct human support request";
    const description = document.getElementById("scDesc").value.trim() || "Bypassed embedded agent.";
    const r = await fetch("/api/account-wiki/cases", {
      method: "POST",
      headers: wikiHeaders(),
      body: JSON.stringify({ customer_id, origin: "bypass", reporter, subject, description }),
    });
    if (!r.ok) { alert("Failed to open case"); return; }
    await window.refreshSupportCases();
  };

  window.uploadSignedBundle = async function () {
    const input = document.getElementById("bundleFileInput");
    if (!input || !input.files || !input.files.length) {
      alert("Select a .bundle file first or click 'Import Halberd Sample Signed Bundle'.");
      return;
    }
    const fd = new FormData();
    fd.append("file", input.files[0]);
    const r = await fetch("/api/account-wiki/import-bundle", { method: "POST", body: fd });
    const data = await r.json();
    wikiState.bundleResult = { ok: r.ok, data };
    if (r.ok) {
      await window.refreshSupportCases();
      const cRes = await fetch("/api/account-wiki/customers");
      wikiState.customersData = await cRes.json();
    }
    renderRoot();
  };

  window.importHalberdSampleBundle = async function (tamper) {
    const sRes = await fetch("/api/account-wiki/sample-bundle/halberd");
    const sample = await sRes.json();
    const bundleObj = sample.bundle;
    if (tamper) {
      bundleObj.payload.escalation.summary = "TAMPERED PAYLOAD AFTER SIGNING";
    }
    const r = await fetch("/api/account-wiki/import-bundle", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(bundleObj),
    });
    const data = await r.json();
    wikiState.bundleResult = { ok: r.ok, data };
    if (r.ok) {
      await window.refreshSupportCases();
      const cRes = await fetch("/api/account-wiki/customers");
      wikiState.customersData = await cRes.json();
    }
    renderRoot();
  };

  async function applyRouteFromHash() {
    const route = parseLocationHash();
    if (route.appMode === "demo") {
      const custChanged = route.customer !== wikiState.customer;
      wikiState.appMode = "demo";
      wikiState.customer = route.customer;
      wikiState.activeView = route.activeView;
      if (custChanged) {
        wikiState.askHistory = [];
        wikiState.briefData = null;
        wikiState.digestData = null;
        wikiState.initialized = false;
      }
      syncModeChrome();
      await ensureDemoLoaded();
    } else {
      wikiState.appMode = "proposal";
      wikiState.proposalSection = route.proposalSection || "problem";
      renderRoot();
      if (window.location.hash && window.location.hash.startsWith("#proposal/")) {
        const el = document.getElementById(`proposal-sec-${wikiState.proposalSection}`);
        if (el) el.scrollIntoView({ behavior: "auto", block: "start" });
      }
    }
  }

  window.initAccountWiki = async function () {
    await applyRouteFromHash();
  };

  window.addEventListener("hashchange", () => {
    applyRouteFromHash();
  });
})();
