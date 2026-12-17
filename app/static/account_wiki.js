/* Account Wiki ('DeepWiki for Customer Accounts') — Aldervane Therapeutics Demo UI */
(function () {
  "use strict";

  let wikiState = {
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
    const k = sessionStorage.getItem("cohere_api_key");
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

  async function renderMermaidBlocks() {
    if (!window.mermaid) return;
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
      <svg viewBox="0 0 880 390" style="width:100%; height:auto; display:block; background:#0f1419; border:1px solid var(--border); border-radius:10px;">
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
        <rect x="28" y="34" width="188" height="72" rx="10" fill="#171e26" stroke="#58a6ff" stroke-width="1.5"/>
        <text x="122" y="63" text-anchor="middle" fill="#e8eef5" font-size="13" font-weight="700">Presales &amp; SAs</text>
        <text x="122" y="83" text-anchor="middle" fill="#93a4b8" font-size="11">Discovery · Promises · VPC Spec</text>

        <rect x="28" y="276" width="188" height="72" rx="10" fill="#171e26" stroke="#39d399" stroke-width="1.5"/>
        <text x="122" y="305" text-anchor="middle" fill="#e8eef5" font-size="13" font-weight="700">FDE &amp; Services</text>
        <text x="122" y="325" text-anchor="middle" fill="#93a4b8" font-size="11">Custom Skills · Audits · Jira</text>

        <rect x="266" y="22" width="194" height="64" rx="10" fill="#171e26" stroke="#f2b84b" stroke-width="1.5"/>
        <text x="363" y="49" text-anchor="middle" fill="#e8eef5" font-size="13" font-weight="700">Customer Success</text>
        <text x="363" y="68" text-anchor="middle" fill="#93a4b8" font-size="11">QBRs · WAU Adoption · Renewal</text>

        <rect x="266" y="300" width="194" height="64" rx="10" fill="#171e26" stroke="#ff7b72" stroke-width="1.5"/>
        <text x="363" y="327" text-anchor="middle" fill="#e8eef5" font-size="13" font-weight="700">Support Engineering</text>
        <text x="363" y="346" text-anchor="middle" fill="#93a4b8" font-size="11">P2 Escalations · Root Causes</text>

        <!-- Center Hub: Account Wiki -->
        <rect x="242" y="138" width="242" height="108" rx="14" fill="rgba(57,211,153,0.12)" stroke="#39d399" stroke-width="2.5"/>
        <text x="363" y="172" text-anchor="middle" fill="#39d399" font-size="16" font-weight="800">ACCOUNT WIKI</text>
        <text x="363" y="194" text-anchor="middle" fill="#e8eef5" font-size="12">Cohere Embed · Rerank · Command</text>
        <text x="363" y="213" text-anchor="middle" fill="#93a4b8" font-size="11">Always-current · Cited · Web UI + MCP</text>
        <text x="363" y="232" text-anchor="middle" fill="#93a4b8" font-size="10">Read &amp; Write by Humans + Agents</text>

        <!-- Bidirectional Read/Write connectors -->
        <line x1="216" y1="86" x2="262" y2="140" stroke="#58a6ff" stroke-width="2" marker-end="url(#awArrowBlue)"/>
        <line x1="216" y1="292" x2="262" y2="244" stroke="#39d399" stroke-width="2" marker-end="url(#awArrowGreen)"/>
        <line x1="363" y1="86" x2="363" y2="134" stroke="#f2b84b" stroke-width="2" marker-end="url(#awArrowAmber)"/>
        <line x1="363" y1="300" x2="363" y2="250" stroke="#ff7b72" stroke-width="2" marker-end="url(#awArrowGreen)"/>

        <!-- Outputs on the Right -->
        <rect x="598" y="64" width="252" height="92" rx="12" fill="#171e26" stroke="#58a6ff" stroke-width="2"/>
        <text x="724" y="92" text-anchor="middle" fill="#58a6ff" font-size="13" font-weight="800">OUTPUT 1: DEPLOYMENT BRIEFS</text>
        <text x="724" y="114" text-anchor="middle" fill="#e8eef5" font-size="11.5">Zero-loss Presales → FDE handoff</text>
        <text x="724" y="133" text-anchor="middle" fill="#93a4b8" font-size="11">Promises, VPC guardrails, risks cited</text>

        <rect x="598" y="224" width="252" height="102" rx="12" fill="#171e26" stroke="#39d399" stroke-width="2"/>
        <text x="724" y="252" text-anchor="middle" fill="#39d399" font-size="13" font-weight="800">OUTPUT 2: PRODUCT &amp; VERTICALS</text>
        <text x="724" y="274" text-anchor="middle" fill="#e8eef5" font-size="11.5">Weekly Friction Digest (ARR at risk)</text>
        <text x="724" y="293" text-anchor="middle" fill="#93a4b8" font-size="11">Reusable FDE skills → Core Roadmap</text>
        <text x="724" y="311" text-anchor="middle" fill="#f2b84b" font-size="10.5">(e.g. PubMed + Chunker = $6.1M Pharma ARR)</text>

        <!-- Arrows out from Account Wiki to Outputs -->
        <path d="M 484 176 C 538 176, 542 110, 594 110" fill="none" stroke="#58a6ff" stroke-width="2.4" marker-end="url(#awArrowBlue)"/>
        <path d="M 484 210 C 538 210, 542 274, 594 274" fill="none" stroke="#39d399" stroke-width="2.4" marker-end="url(#awArrowGreen)"/>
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
            <h4 style="margin:0 0 10px;">Aldervane Therapeutics Stakeholders</h4>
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

  function renderLoopView() {
    const pipeline = (wikiState.wikiData && wikiState.wikiData.structured && wikiState.wikiData.structured.diagrams.pipeline) || "";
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
        <h3 style="margin:0 0 4px;">The Account Wiki Operating Loop</h3>
        <p class="subtitle" style="margin:0 0 12px;">Presales/SAs, FDE &amp; Services, Customer Success, and Support continuously read from and write to the Account Wiki — producing zero-loss <strong>Deployment Briefs</strong> and ARR-ranked <strong>Product &amp; Verticals</strong> evidence.</p>
        ${renderLoopDiagramSvg()}
      </div>
      <div class="card" style="margin-top:14px;">
        <h3 style="margin:0 0 4px;">End-to-End Cohere RAG &amp; Serving Architecture</h3>
        <p class="subtitle" style="margin:0 0 10px;">Ingest → Cohere Embed (<code>embed-v5.0-fast</code>) → Qdrant → Cohere Rerank (<code>rerank-v5.0-fast</code>) → Cohere Command (<code>command-a-03-2025</code>) → Wiki / Web UI / MCP.</p>
        <div class="mermaid">${esc(pipeline)}</div>
      </div>
      <div class="card" style="margin-top:14px;">
        <h3 style="margin:0 0 6px;">Agent Access via MCP Server</h3>
        <p class="subtitle" style="margin:0 0 10px;">Any MCP client (Devin, Claude Desktop, or a North 2 agent) can query Aldervane's wiki using 4 stdio tools: <code>ask_account(question)</code>, <code>get_wiki_page(section)</code>, <code>get_deployment_brief()</code>, and <code>get_friction_digest()</code>.</p>
        <pre class="aw-source-pre">${esc(mcpSnippet)}</pre>
      </div>
    `;
  }

  function renderGenericPlatformArchitectureSvg(simMode) {
    const isAll = simMode === "generic";
    const opConn = isAll || simMode === "connected" ? 1 : 0.22;
    const opSov = isAll || simMode === "sovereign" ? 1 : 0.22;
    const opAir = isAll || simMode === "air_gapped" ? 1 : 0.22;
    const wConn = simMode === "connected" ? 3.2 : 2.1;
    const wSov = simMode === "sovereign" ? 3.2 : 2.1;
    const wAir = simMode === "air_gapped" ? 3.2 : 2.1;

    return `
      <svg viewBox="0 0 1120 530" style="width:100%; height:auto; display:block; background:#0b1016; border:1px solid var(--border); border-radius:12px;">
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
        <rect x="18" y="18" width="430" height="494" rx="14" fill="rgba(88,166,255,0.04)" stroke="#304156" stroke-width="1.8" stroke-dasharray="6 4"/>
        <text x="36" y="44" fill="#58a6ff" font-size="12.5" font-weight="800" letter-spacing="0.6">CUSTOMER ENVIRONMENT BOUNDARY</text>
        <text x="36" y="61" fill="#93a4b8" font-size="10.5">Hosted Model Vault · Private VPC · On-Prem Air-Gapped Enclave</text>

        <!-- Product User -->
        <rect x="36" y="78" width="166" height="58" rx="9" fill="#171e26" stroke="#58a6ff" stroke-width="1.5"/>
        <text x="119" y="102" text-anchor="middle" fill="#e8eef5" font-size="12.5" font-weight="700">Product User</text>
        <text x="119" y="120" text-anchor="middle" fill="#93a4b8" font-size="10.5">In-Product North Workspace</text>

        <!-- Local Assets -->
        <rect x="220" y="78" width="210" height="58" rx="9" fill="#171e26" stroke="#3b4d63" stroke-width="1.4"/>
        <text x="325" y="101" text-anchor="middle" fill="#e8eef5" font-size="12" font-weight="700">Versioned Doc Pack + Logs</text>
        <text x="325" y="119" text-anchor="middle" fill="#93a4b8" font-size="10">docpacks/north-2.x.tar · local_logs/</text>

        <!-- Embedded Support Agent (Single Codebase) -->
        <rect x="36" y="164" width="394" height="74" rx="11" fill="rgba(57,211,153,0.10)" stroke="#39d399" stroke-width="2"/>
        <text x="233" y="189" text-anchor="middle" fill="#39d399" font-size="13.5" font-weight="800">EMBEDDED SUPPORT AGENT (1 Codebase · Config-Driven)</text>
        <text x="233" y="208" text-anchor="middle" fill="#e8eef5" font-size="11">Local RAG Retrieval · Version Drift Detection · Inline Log &amp; Doc Citations</text>
        <text x="233" y="225" text-anchor="middle" fill="#93a4b8" font-size="10">Model Backend: Cohere API (Connected) or Local Ollama / vLLM / Zero-Network RAG</text>

        <!-- Arrows into Embedded Agent -->
        <line x1="119" y1="136" x2="119" y2="160" stroke="#7d8fa4" stroke-width="1.6" marker-end="url(#archArrowMuted)"/>
        <line x1="325" y1="136" x2="325" y2="160" stroke="#7d8fa4" stroke-width="1.6" marker-end="url(#archArrowMuted)"/>

        <!-- Policy Gate & Redactor -->
        <rect x="36" y="264" width="394" height="62" rx="10" fill="#171e26" stroke="#f5b951" stroke-width="1.8"/>
        <text x="233" y="288" text-anchor="middle" fill="#f5b951" font-size="12.5" font-weight="800">POLICY GATE &amp; REDACTOR (profile.yaml)</text>
        <text x="233" y="307" text-anchor="middle" fill="#e8eef5" font-size="10.8">Allowed/Blocked Categories · PII / Email / Host / IP / Token / Doc Redaction · Fail-Closed Air-Gap Guard</text>
        <line x1="233" y1="238" x2="233" y2="260" stroke="#7d8fa4" stroke-width="1.6" marker-end="url(#archArrowMuted)"/>

        <!-- Approval Queue + Audit Log -->
        <rect x="36" y="352" width="190" height="68" rx="9" fill="#171e26" stroke="#f5b951" stroke-width="1.5" opacity="${opSov}"/>
        <text x="131" y="376" text-anchor="middle" fill="#e8eef5" font-size="12" font-weight="700">Admin Approval Queue</text>
        <text x="131" y="393" text-anchor="middle" fill="#93a4b8" font-size="10">Preview · Edit · Approve/Reject</text>
        <text x="131" y="408" text-anchor="middle" fill="#f5b951" font-size="10">Append-Only SHA-256 Audit Log</text>

        <!-- Offline Signed Bundle -->
        <rect x="240" y="352" width="190" height="68" rx="9" fill="#171e26" stroke="#58a6ff" stroke-width="1.5" opacity="${opAir}"/>
        <text x="335" y="376" text-anchor="middle" fill="#e8eef5" font-size="12" font-weight="700">Offline Signed .bundle</text>
        <text x="335" y="393" text-anchor="middle" fill="#93a4b8" font-size="10">Ed25519 Private Key (0600)</text>
        <text x="335" y="408" text-anchor="middle" fill="#58a6ff" font-size="10">Zero Outbound Network Calls</text>

        <line x1="150" y1="326" x2="136" y2="348" stroke="#f5b951" stroke-width="1.5" opacity="${opSov}" marker-end="url(#archArrowAmber)"/>
        <line x1="316" y1="326" x2="330" y2="348" stroke="#58a6ff" stroke-width="1.5" opacity="${opAir}" marker-end="url(#archArrowBlue)"/>

        <!-- Human Bypass Control -->
        <rect x="36" y="444" width="394" height="50" rx="9" fill="rgba(248,113,113,0.10)" stroke="#f87171" stroke-width="1.6"/>
        <text x="233" y="466" text-anchor="middle" fill="#f87171" font-size="12" font-weight="800">HUMAN BYPASS PATH (Available in Every Tier)</text>
        <text x="233" y="483" text-anchor="middle" fill="#e8eef5" font-size="10.5">Any user can skip the AI agent and open a standard human support case directly</text>

        <!-- CENTER TRUST BOUNDARY DIVIDER -->
        <line x1="560" y1="24" x2="560" y2="508" stroke="#2c3847" stroke-width="1.5" stroke-dasharray="4 6"/>
        <rect x="498" y="20" width="124" height="22" rx="11" fill="#171e26" stroke="#2c3847"/>
        <text x="560" y="35" text-anchor="middle" fill="#93a4b8" font-size="10" font-weight="700">SHARING POLICY</text>

        <!-- RIGHT BOUNDARY: COHERE CLOUD -->
        <rect x="672" y="18" width="430" height="494" rx="14" fill="rgba(57,211,153,0.04)" stroke="#2c4a3e" stroke-width="1.8" stroke-dasharray="6 4"/>
        <text x="690" y="44" fill="#39d399" font-size="12.5" font-weight="800" letter-spacing="0.6">COHERE CLOUD BOUNDARY</text>
        <text x="690" y="61" fill="#93a4b8" font-size="10.5">Account Wiki · Provenance-Aware RAG · Support &amp; Product Loop</text>

        <!-- Internal Cohere Account Sources -->
        <rect x="690" y="78" width="394" height="58" rx="9" fill="#171e26" stroke="#3b4d63" stroke-width="1.4"/>
        <text x="887" y="101" text-anchor="middle" fill="#e8eef5" font-size="12" font-weight="700">Cohere Internal Account Corpus</text>
        <text x="887" y="119" text-anchor="middle" fill="#93a4b8" font-size="10">CRM · Presales · Slack · Jira · Calls · FDE Skills (cohere_internal provenance)</text>

        <!-- Account Wiki Core Hub -->
        <rect x="690" y="164" width="394" height="96" rx="12" fill="rgba(57,211,153,0.13)" stroke="#39d399" stroke-width="2.4"/>
        <text x="887" y="191" text-anchor="middle" fill="#39d399" font-size="14.5" font-weight="800">COHERE ACCOUNT WIKI</text>
        <text x="887" y="211" text-anchor="middle" fill="#e8eef5" font-size="11.5">Cohere Embed v5 · Per-Customer Qdrant · Rerank v5 · Command A</text>
        <text x="887" y="230" text-anchor="middle" fill="#93a4b8" font-size="10.5">Tier- &amp; Provenance-Tagged Chunks · Inline Citations · 7 Cited Wiki Pages</text>
        <text x="887" y="247" text-anchor="middle" fill="#39d399" font-size="10">Provenance: cohere_internal | auto_telemetry | customer_approved | air_gapped_bundle</text>
        <line x1="887" y1="136" x2="887" y2="160" stroke="#7d8fa4" stroke-width="1.6" marker-end="url(#archArrowMuted)"/>

        <!-- Bundle Verifier -->
        <rect x="690" y="286" width="190" height="68" rx="9" fill="#171e26" stroke="#58a6ff" stroke-width="1.6" opacity="${opAir}"/>
        <text x="785" y="310" text-anchor="middle" fill="#58a6ff" font-size="11.8" font-weight="800">Bundle Verifier</text>
        <text x="785" y="327" text-anchor="middle" fill="#e8eef5" font-size="10">Ed25519 + SHA-256 Check</text>
        <text x="785" y="342" text-anchor="middle" fill="#93a4b8" font-size="9.5">Read-Only public.pem · Rejects Tamper</text>
        <line x1="785" y1="286" x2="785" y2="264" stroke="#58a6ff" stroke-width="1.6" opacity="${opAir}" marker-end="url(#archArrowBlue)"/>

        <!-- Support Engineer Console -->
        <rect x="894" y="286" width="190" height="68" rx="9" fill="#171e26" stroke="#f87171" stroke-width="1.6"/>
        <text x="989" y="310" text-anchor="middle" fill="#e8eef5" font-size="11.8" font-weight="800">Support Console</text>
        <text x="989" y="327" text-anchor="middle" fill="#93a4b8" font-size="10">Cases + Approved Context</text>
        <text x="989" y="342" text-anchor="middle" fill="#f87171" font-size="9.5">Bypass · Escalation · Bundle Cases</text>
        <line x1="989" y1="286" x2="989" y2="264" stroke="#39d399" stroke-width="1.6" marker-end="url(#archArrowGreen)"/>

        <!-- Operating Loop Outputs -->
        <rect x="690" y="384" width="124" height="110" rx="9" fill="#171e26" stroke="#58a6ff" stroke-width="1.4"/>
        <text x="752" y="410" text-anchor="middle" fill="#58a6ff" font-size="11.2" font-weight="800">Deployment</text>
        <text x="752" y="425" text-anchor="middle" fill="#58a6ff" font-size="11.2" font-weight="800">Briefs</text>
        <text x="752" y="448" text-anchor="middle" fill="#93a4b8" font-size="9.5">Presales → FDE</text>
        <text x="752" y="463" text-anchor="middle" fill="#93a4b8" font-size="9.5">Zero-loss handoff</text>
        <text x="752" y="478" text-anchor="middle" fill="#93a4b8" font-size="9.5">Cited promises</text>

        <rect x="825" y="384" width="124" height="110" rx="9" fill="#171e26" stroke="#39d399" stroke-width="1.4"/>
        <text x="887" y="410" text-anchor="middle" fill="#39d399" font-size="11.2" font-weight="800">Friction</text>
        <text x="887" y="425" text-anchor="middle" fill="#39d399" font-size="11.2" font-weight="800">Digest</text>
        <text x="887" y="448" text-anchor="middle" fill="#93a4b8" font-size="9.5">ARR-ranked themes</text>
        <text x="887" y="463" text-anchor="middle" fill="#93a4b8" font-size="9.5">Support → Product</text>
        <text x="887" y="478" text-anchor="middle" fill="#93a4b8" font-size="9.5">Roadmap signal</text>

        <rect x="960" y="384" width="124" height="110" rx="9" fill="#171e26" stroke="#b392f0" stroke-width="1.4"/>
        <text x="1022" y="410" text-anchor="middle" fill="#b392f0" font-size="11.2" font-weight="800">MCP Server</text>
        <text x="1022" y="425" text-anchor="middle" fill="#b392f0" font-size="11.2" font-weight="800">&amp; Ask API</text>
        <text x="1022" y="448" text-anchor="middle" fill="#93a4b8" font-size="9.5">Devin · Claude</text>
        <text x="1022" y="463" text-anchor="middle" fill="#93a4b8" font-size="9.5">North Agents</text>
        <text x="1022" y="478" text-anchor="middle" fill="#93a4b8" font-size="9.5">4 stdio tools</text>

        <line x1="752" y1="354" x2="752" y2="380" stroke="#58a6ff" stroke-width="1.3" opacity="0.6" marker-end="url(#archArrowBlue)"/>
        <line x1="887" y1="260" x2="887" y2="380" stroke="#39d399" stroke-width="1.5" marker-end="url(#archArrowGreen)"/>
        <line x1="1022" y1="354" x2="1022" y2="380" stroke="#b392f0" stroke-width="1.3" opacity="0.7" marker-end="url(#archArrowMuted)"/>

        <!-- 4 CROSS-BOUNDARY FLOWS -->
        <!-- 1. Connected Auto-Sync -->
        <g opacity="${opConn}">
          <path d="M 430 280 C 520 280, 560 194, 686 194" fill="none" stroke="#39d399" stroke-width="${wConn}" marker-end="url(#archArrowGreen)"/>
          <rect x="468" y="180" width="184" height="32" rx="7" fill="#0f1419" stroke="#39d399" stroke-width="1.2"/>
          <text x="560" y="194" text-anchor="middle" fill="#39d399" font-size="10.2" font-weight="800">1. CONNECTED TIER</text>
          <text x="560" y="207" text-anchor="middle" fill="#e8eef5" font-size="9.2">Auto usage, redacted logs &amp; tickets</text>
        </g>

        <!-- 2. Sovereign Approved Escalation -->
        <g opacity="${opSov}">
          <path d="M 226 386 C 455 386, 515 228, 686 228" fill="none" stroke="#f5b951" stroke-width="${wSov}" marker-end="url(#archArrowAmber)"/>
          <rect x="468" y="246" width="184" height="32" rx="7" fill="#0f1419" stroke="#f5b951" stroke-width="1.2"/>
          <text x="560" y="260" text-anchor="middle" fill="#f5b951" font-size="10.2" font-weight="800">2. SOVEREIGN TIER</text>
          <text x="560" y="273" text-anchor="middle" fill="#e8eef5" font-size="9.2">Admin-approved redacted summaries</text>
        </g>

        <!-- 3. Air-Gapped Manual Signed Bundle -->
        <g opacity="${opAir}">
          <path d="M 430 386 C 520 386, 560 320, 686 320" fill="none" stroke="#58a6ff" stroke-width="${wAir}" stroke-dasharray="7 4" marker-end="url(#archArrowBlue)"/>
          <rect x="468" y="314" width="184" height="32" rx="7" fill="#0f1419" stroke="#58a6ff" stroke-width="1.2"/>
          <text x="560" y="328" text-anchor="middle" fill="#58a6ff" font-size="10.2" font-weight="800">3. AIR-GAPPED TIER</text>
          <text x="560" y="341" text-anchor="middle" fill="#e8eef5" font-size="9.2">Manual offline Ed25519 .bundle</text>
        </g>

        <!-- 4. Human Bypass -->
        <g>
          <path d="M 430 469 C 560 469, 600 368, 989 356" fill="none" stroke="#f87171" stroke-width="2.2" marker-end="url(#archArrowRed)"/>
          <rect x="468" y="438" width="184" height="32" rx="7" fill="#0f1419" stroke="#f87171" stroke-width="1.2"/>
          <text x="560" y="452" text-anchor="middle" fill="#f87171" font-size="10.2" font-weight="800">4. HUMAN BYPASS</text>
          <text x="560" y="465" text-anchor="middle" fill="#e8eef5" font-size="9.2">Skip AI → Direct Support Case</text>
        </g>
      </svg>
    `;
  }

  function renderArchitectureView() {
    const pipelineDiagram =
      (wikiState.wikiData && wikiState.wikiData.structured && wikiState.wikiData.structured.diagrams && wikiState.wikiData.structured.diagrams.pipeline) ||
      "";
    const customers = (wikiState.customersData && wikiState.customersData.customers) || [];
    const simMode = wikiState.archSimMode || "generic";
    const activeCust = customers.find((c) => c.customer_id === wikiState.customer) || customers[0];

    const simMeta = {
      generic: {
        title: "Generic Platform View (All Tiers Active)",
        badge: "blue",
        summary: "Showing the complete reference architecture for Cohere Product & Engineering: one config-driven Embedded Support Agent inside the customer boundary connected by policy to Cohere's provenance-aware Account Wiki.",
        sampleCustomer: null,
      },
      connected: {
        title: "Simulated Flow: Connected Tier (e.g. Northgate Mutual)",
        badge: "live",
        summary: "Embedded Agent calls Cohere API (Command A) over Hosted Model Vault. Policy Gate redacts emails/tokens, then auto-syncs usage metrics, diagnostic logs, and support tickets into Account Wiki (auto_telemetry provenance).",
        sampleCustomer: customers.find((c) => c.tier === "connected"),
      },
      sovereign: {
        title: "Simulated Flow: Sovereign Tier (e.g. Aldervane Therapeutics)",
        badge: "demo",
        summary: "Embedded Agent runs inside the customer's private VPC using local models (Ollama/vLLM) + versioned doc pack. Nothing leaves the VPC until a customer admin reviews the redacted draft in the Approval Queue and clicks Approve & Send (customer_approved provenance + SHA-256 audit log).",
        sampleCustomer: customers.find((c) => c.tier === "sovereign"),
      },
      air_gapped: {
        title: "Simulated Flow: Air-Gapped Tier (e.g. Halberd Defense)",
        badge: "blue",
        summary: "Embedded Agent runs in a zero-egress enclave (fail-closed network guard blocks all outbound calls with HTTP 403). ISSO exports an Ed25519 + SHA-256 signed .bundle offline; Cohere Support imports and cryptographically verifies it against public.pem (air_gapped_bundle provenance).",
        sampleCustomer: customers.find((c) => c.tier === "air_gapped"),
      },
    }[simMode] || {};

    const flowCards = [
      {
        title: "1. Connected Tier (Automatic Sync)",
        badge: "live",
        badgeText: "Hosted Vault / Cloud",
        steps: [
          "Product user queries the Embedded Agent using Cohere API (`command-a-03-2025`) grounded in the deployment's versioned doc pack + local logs.",
          "Policy Gate (`PolicyRedactor`) strips emails, tokens, and secrets before telemetry or drafts cross the boundary.",
          "Usage trends, redacted logs, and tickets auto-sync into Cohere's Account Wiki with `auto_telemetry` provenance.",
        ],
      },
      {
        title: "2. Sovereign Tier (Admin Approval Queue)",
        badge: "demo",
        badgeText: "Private VPC / On-Prem",
        steps: [
          "Embedded Agent answers locally using Ollama/vLLM (or zero-network RAG) over local logs and the installed North version doc pack.",
          "Draft Escalation redacts names, emails, hostnames, IPs, tokens, and document snippets before staging in the Admin Approval Queue.",
          "Customer Admin previews/edits and approves — writes an append-only SHA-256 audit entry and pushes only approved context (`customer_approved`).",
        ],
      },
      {
        title: "3. Air-Gapped Tier (Signed Offline Bundles)",
        badge: "blue",
        badgeText: "Zero-Egress Enclave",
        steps: [
          "Embedded Agent runs completely offline; `assert_network_allowed` fails closed (`AirGapViolationError` / HTTP 403) on any network call.",
          "ISSO exports a redacted, Ed25519 + SHA-256 signed `.bundle` file using an enclave-only `0600` private key.",
          "Out-of-band transfer to Cohere Cloud — Bundle Import verifies the Ed25519 signature against read-only `public.pem` and rejects any 1-byte tamper (`air_gapped_bundle`).",
        ],
      },
      {
        title: "4. Human Bypass (Any Tier)",
        badge: "warn",
        badgeText: "No AI Gating",
        steps: [
          "Any user in any deployment tier can click **Bypass** to skip the embedded AI agent completely.",
          "Creates a standard support case (`origin: bypass`, `provenance: human_bypass`) routed directly to Cohere Support Engineering.",
          "Support Console surfaces the case alongside the account's tier-allowed Account Wiki pages and approved diagnostics.",
        ],
      },
    ];

    const stackRows = [
      ["API & Multi-Service Runtime", "FastAPI, Uvicorn, Pydantic, HTTPX", "app/main.py, embedded_agent/server.py", "Serves Account Wiki (:8001) and one config-driven Embedded Agent codebase across customer deployments."],
      ["Vector Search & Retrieval", "Qdrant (in-memory/local), NumPy", "app/account_wiki/ingest.py, rag.py, embedded_agent/retrieval.py", "Per-customer Qdrant collections tagged with tier & provenance; local docpack + log-line retrieval inside customer boundary."],
      ["Cloud & Local Models", "Cohere SDK (Command A, Embed v5, Rerank v5), Ollama, vLLM", "app/cohere_service.py, embedded_agent/llm.py", "Cohere API for Connected tier; local open-weight models (command-r7b, North-Mini-Code-1.0, qwen2.5:3b) + zero-network RAG fallback."],
      ["Policy Gate & Redaction", "Regex + term redactor, category allow/block lists, RLock queue", "embedded_agent/policy/redactor.py, queue.py, network_guard.py", "Redacts PII/hostnames/IPs/tokens/docs before queueing; enforces allowed/blocked categories; fail-closed air-gap network guard."],
      ["Cryptography & Audit", "Ed25519 (cryptography), SHA-256 JSONL audit log", "embedded_agent/policy/bundle.py, audit.py", "Signs offline .bundle exports with 0600 private keys isolated per enclave; verifies against read-only public_keys; append-only audit trail."],
      ["Versioned Doc Packs", "Tar archives (docpacks/north-2.x.tar) + drift detector", "embedded_agent/docpack.py, docpacks/", "Matches embedded answers to installed North version and surfaces version drift notices against latest release."],
      ["Agent Protocol (MCP)", "JSON-RPC stdio MCP server", "app/account_wiki/mcp_server.py", "Exposes ask_account, get_wiki_page, get_deployment_brief, and get_friction_digest to Devin, Claude, or North agents."],
      ["Orchestration & Containers", "Makefile, Python launcher, Docker Compose", "Makefile, scripts/run_demo.py, docker-compose.yml", "Single-command make demo startup; isolated Compose volumes (public-keys :ro, private-keys & exports isolated per agent)."],
    ];

    return `
      <div class="card">
        <div class="row" style="justify-content:space-between; align-items:flex-start; margin-bottom:10px;">
          <div>
            <div class="row" style="gap:8px; margin-bottom:4px;">
              <h3 style="margin:0;">Generic Platform Architecture — Account Wiki + Hybrid Support</h3>
              <span class="badge blue">For Cohere Product &amp; Engineering</span>
            </div>
            <p class="muted" style="margin:0;">System-level blueprint of how Cohere builds and operates the Account Wiki + Embedded Support Agent across all sharing tiers. Toggle a tier below to simulate how a customer flows through this architecture.</p>
          </div>
          <button type="button" class="secondary small" onclick="window.openCustomerProductArchitecture()">
            View ${esc(activeCust ? activeCust.account_name : "Customer")} Product Architecture →
          </button>
        </div>

        <div class="row" style="margin-bottom:12px; gap:8px;">
          <span class="muted" style="font-weight:700; font-size:12px;">Simulate Flow:</span>
          <button type="button" class="small ${simMode === "generic" ? "primary" : ""}" onclick="window.setArchSimMode('generic')">Generic System (All Tiers)</button>
          <button type="button" class="small ${simMode === "connected" ? "primary" : ""}" onclick="window.setArchSimMode('connected')">Connected (Northgate)</button>
          <button type="button" class="small ${simMode === "sovereign" ? "primary" : ""}" onclick="window.setArchSimMode('sovereign')">Sovereign (Aldervane)</button>
          <button type="button" class="small ${simMode === "air_gapped" ? "primary" : ""}" onclick="window.setArchSimMode('air_gapped')">Air-Gapped (Halberd)</button>
        </div>

        ${renderGenericPlatformArchitectureSvg(simMode)}

        <div style="margin-top:12px; padding:12px 14px; border:1px solid var(--border); border-radius:8px; background:var(--surface-2);">
          <div class="row" style="justify-content:space-between; margin-bottom:4px;">
            <strong style="font-size:13.5px;">${esc(simMeta.title)}</strong>
            <div class="row" style="gap:8px;">
              <span class="badge ${simMeta.badge}">${esc(simMode === "generic" ? "Reference Blueprint" : tierLabel(simMode))}</span>
              ${simMeta.sampleCustomer ? `<a href="http://127.0.0.1:${simMeta.sampleCustomer.agent_port}" target="_blank" rel="noopener" class="badge live" style="text-decoration:none;">Open Simulated Agent (:${simMeta.sampleCustomer.agent_port}) ↗</a>` : ""}
            </div>
          </div>
          <p class="muted" style="margin:0; font-size:12.5px;">${esc(simMeta.summary)}</p>
        </div>
      </div>

      <div class="card">
        <h3 style="margin:0 0 10px;">Generic Sharing &amp; Escalation Flows</h3>
        <div class="grid-2">
          ${flowCards.map((fc) => `
            <div style="padding:14px; border:1px solid var(--border); border-radius:8px; background:var(--surface-2);">
              <div class="row" style="justify-content:space-between; margin-bottom:8px;">
                <strong style="font-size:14px;">${esc(fc.title)}</strong>
                <span class="badge ${fc.badge}">${esc(fc.badgeText)}</span>
              </div>
              <ol style="margin:0; padding-left:18px; font-size:12.5px; color:var(--text);">
                ${fc.steps.map((s) => `<li style="margin-bottom:6px;">${esc(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>")}</li>`).join("")}
              </ol>
            </div>`).join("")}
        </div>
      </div>

      <div class="card">
        <h3 style="margin:0 0 4px;">Account Wiki RAG, Provenance &amp; Serving Pipeline</h3>
        <p class="muted" style="margin:0 0 10px;">Tier-filtered ingestion into per-customer Qdrant collections, Cohere Embed + Rerank + Command synthesis with inline citations, and multi-channel serving (Web UI, REST API, MCP).</p>
        <div class="mermaid">${esc(pipelineDiagram)}</div>
      </div>

      <div class="card">
        <h3 style="margin:0 0 10px;">Technology Stack &amp; Component Map</h3>
        <div style="overflow-x:auto;">
          <table>
            <thead>
              <tr><th>Layer</th><th>Technologies</th><th>Key Files</th><th>Role in Platform</th></tr>
            </thead>
            <tbody>
              ${stackRows.map(([layer, tech, files, role]) => `
                <tr>
                  <td><strong>${esc(layer)}</strong></td>
                  <td>${esc(tech)}</td>
                  <td><code>${esc(files)}</code></td>
                  <td style="font-size:12.5px;">${esc(role)}</td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  function renderTierComparisonView() {
    const data = wikiState.customersData || { customers: [], hybrid_architecture_diagram: "" };
    const cards = (data.customers || []).map((c) => `
      <div class="card" style="margin-bottom:0; border-top:3px solid ${c.tier === "connected" ? "var(--accent)" : c.tier === "sovereign" ? "var(--amber)" : "var(--blue)"};">
        <div class="row" style="justify-content:space-between; margin-bottom:6px;">
          <strong>${esc(c.account_name)}</strong>
          <span class="badge ${tierBadgeClass(c.tier)}">${esc(tierLabel(c.tier))}</span>
        </div>
        <div class="muted" style="margin-bottom:8px;">North <code>${esc(c.north_version)}</code> · Model: <code>${esc(c.model_backend)}/${esc(c.model_id)}</code> · Agent Port: <code>:${c.agent_port}</code></div>
        <div style="font-size:12.5px; margin-bottom:8px;"><strong>Visibility Badge:</strong> <span class="pill">${esc(c.visibility_badge)}</span></div>
        <div style="font-size:12.5px; margin-bottom:6px;"><strong>Cohere Account Wiki Sees:</strong><ul style="margin:4px 0 0 18px;">${(c.cohere_sees || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
        <div style="font-size:12.5px; margin-bottom:10px;"><strong>Stays Inside Customer Boundary:</strong><ul style="margin:4px 0 0 18px;">${(c.stays_local || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
        <div class="row">
          <button type="button" class="small secondary" onclick="window.selectCustomer('${esc(c.customer_id)}')">Inspect Wiki</button>
          <a href="http://127.0.0.1:${c.agent_port}" target="_blank" rel="noopener" style="font-size:12px; color:var(--blue);">Open Embedded Agent (:${c.agent_port}) ↗</a>
        </div>
      </div>`).join("");

    return `
      <div class="card">
        <h3 style="margin:0 0 4px;">Side-by-Side Sharing Tier Comparison</h3>
        <p class="muted" style="margin:0 0 12px;">One embedded agent codebase across all three customers — only <code>deployments/&lt;customer&gt;/profile.yaml</code> changes.</p>
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(300px, 1fr)); gap:14px;">${cards}</div>
      </div>
      <div class="card">
        <h3 style="margin:0 0 4px;">Two-Boundary Hybrid Support Architecture</h3>
        <p class="muted" style="margin:0 0 10px;">Customer Environment (Embedded Agent + Policy Gate) ↔ Cohere Environment (Account Wiki + Support Console + Bypass).</p>
        <div class="mermaid">${esc(data.hybrid_architecture_diagram || "")}</div>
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
    const st = wikiState.statusData || {};
    const opp = (wikiState.wikiData && wikiState.wikiData.structured && wikiState.wikiData.structured.opportunity) || {};
    const vis = (wikiState.wikiData && wikiState.wikiData.visibility) || st.visibility || null;
    const customers = (wikiState.customersData && wikiState.customersData.customers) || [];

    let bodyHtml = "";
    if (wikiState.activeView === "ask") bodyHtml = renderAskView();
    else if (wikiState.activeView === "wiki") bodyHtml = renderWikiPagesView();
    else if (wikiState.activeView === "brief") bodyHtml = renderBriefView();
    else if (wikiState.activeView === "digest") bodyHtml = renderDigestView();
    else if (wikiState.activeView === "loop") bodyHtml = renderLoopView();
    else if (wikiState.activeView === "tiers") bodyHtml = renderTierComparisonView();
    else if (wikiState.activeView === "console") bodyHtml = renderSupportConsoleView();
    else if (wikiState.activeView === "bundle") bodyHtml = renderBundleImportView();
    else if (wikiState.activeView === "architecture") bodyHtml = renderArchitectureView();

    const custSwitcher = customers.map((c) => `
      <button type="button" class="small ${c.customer_id === wikiState.customer ? "primary" : ""}" onclick="window.selectCustomer('${esc(c.customer_id)}')">
        ${esc(c.account_name)} · ${esc(tierLabel(c.tier))}
      </button>`).join("");

    const latestWau = (wikiState.wikiData && wikiState.wikiData.structured && wikiState.wikiData.structured.usage_series && wikiState.wikiData.structured.usage_series.length)
      ? wikiState.wikiData.structured.usage_series[wikiState.wikiData.structured.usage_series.length - 1]
      : null;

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
              <h2 style="margin:0; font-size:20px;">${esc(opp.account_name || st.account_name || "Aldervane Therapeutics")} — Account Wiki</h2>
              <span class="badge ${tierBadgeClass(st.tier || "sovereign")}">${esc(tierLabel(st.tier || "sovereign"))}</span>
              <span class="badge blue">${esc(opp.product || "North")}</span>
              ${vis ? `<a href="http://127.0.0.1:${vis.agent_port}" target="_blank" rel="noopener" class="badge live" style="text-decoration:none;">Open Embedded Agent (:${vis.agent_port}) ↗</a>` : ""}
            </div>
            <div style="font-size:12.5px; color:var(--muted); margin-top:4px;">
              ${st.chunk_count || 0} indexed chunks in ${esc(st.vector_store || "Qdrant")} · North <code>${esc(vis ? vis.north_version : "2.4")}</code> · Cohere Embed + Rerank + Command
            </div>
          </div>
          <div style="display:flex; gap:8px; align-items:center;">
            <button id="awRebuildBtn" type="button" class="secondary" onclick="window.rebuildAccountWiki()">Rebuild Wiki</button>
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
        <button type="button" class="${wikiState.activeView === "ask" ? "active" : ""}" onclick="window.switchWikiView('ask')">1. Ask the Account</button>
        <button type="button" class="${wikiState.activeView === "wiki" ? "active" : ""}" onclick="window.switchWikiView('wiki')">2. Wiki Pages (7)</button>
        <button type="button" class="${wikiState.activeView === "brief" ? "active" : ""}" onclick="window.switchWikiView('brief')">3. Deployment Brief</button>
        <button type="button" class="${wikiState.activeView === "digest" ? "active" : ""}" onclick="window.switchWikiView('digest')">4. Friction Digest</button>
        <button type="button" class="${wikiState.activeView === "loop" ? "active" : ""}" onclick="window.switchWikiView('loop')">5. Feedback Loop &amp; MCP</button>
        <button type="button" class="${wikiState.activeView === "tiers" ? "active" : ""}" onclick="window.switchWikiView('tiers')">6. Tier Comparison</button>
        <button type="button" class="${wikiState.activeView === "console" ? "active" : ""}" onclick="window.switchWikiView('console')">7. Support Console (${(wikiState.casesData || []).length})</button>
        <button type="button" class="${wikiState.activeView === "bundle" ? "active" : ""}" onclick="window.switchWikiView('bundle')">8. Bundle Import</button>
        <button type="button" class="${wikiState.activeView === "architecture" ? "active" : ""}" onclick="window.switchWikiView('architecture')">9. Architecture</button>
      </div>

      ${bodyHtml}

      <div id="awCitationDrawer" class="aw-modal-backdrop" style="display:none;" onclick="if(event.target===this) window.closeWikiCitation()">
        <div class="aw-modal-card" id="awCitationDrawerBody"></div>
      </div>
    `;
    renderMermaidBlocks();
  }

  window.switchWikiView = function (view) {
    wikiState.activeView = view;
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
    wikiState.activeView = "wiki";
    wikiState.activeSection = "deployment";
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
    wikiState.customer = customerId;
    wikiState.askHistory = [];
    wikiState.briefData = null;
    wikiState.digestData = null;
    wikiState.initialized = false;
    await window.initAccountWiki();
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

  window.initAccountWiki = async function () {
    if (wikiState.initialized && wikiState.wikiData) {
      renderRoot();
      return;
    }
    const root = document.getElementById("accountWikiRoot");
    if (root) root.innerHTML = `<div class="card">Loading ${esc(wikiState.customer)} Account Wiki...</div>`;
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
      if (root) root.innerHTML = `<div class="card">Failed to load Account Wiki: ${esc(err.message)}</div>`;
    }
  };

  if (window.location.hash === "#account-wiki") {
    if (typeof window.switchTab === "function") window.switchTab("account-wiki");
    window.initAccountWiki();
  }
})();
