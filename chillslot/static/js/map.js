/* Interactive architectural SVG campus corridor schematic */

import { escapeHtml } from "./format.js";

function edgeKey(a, b) {
  return [a, b].sort().join("|");
}

export function renderCampusMapSvg(campus, activeRoute, originId, destId) {
  const nodes = campus.nodes || [];
  const edges = campus.edges || [];
  const nodeMap = Object.fromEntries(nodes.map((n) => [n.id, n]));

  const activeEdges = new Map();
  if (activeRoute && activeRoute.segments) {
    for (const seg of activeRoute.segments) {
      activeEdges.set(edgeKey(seg.src, seg.dst), seg);
    }
  }

  // Soft architectural building footprint behind indoor heated spine
  const footprint = `
    <rect x="234" y="96" width="500" height="242" rx="10" fill="#eef1ed" stroke="#ced5ce" stroke-width="1.2"/>
    <text x="722" y="114" text-anchor="end" font-family="IBM Plex Sans, sans-serif" font-size="9.5" font-weight="600" letter-spacing="0.06em" fill="#63706a">ENCLOSED CLINIC BUILDING</text>
    <rect x="16" y="34" width="160" height="302" rx="8" fill="#efeae0" fill-opacity="0.55" stroke="#d9d1c2" stroke-width="1" stroke-dasharray="4,4"/>
    <text x="26" y="49" font-family="IBM Plex Sans, sans-serif" font-size="9" font-weight="600" letter-spacing="0.06em" fill="#7a7467">ARRIVAL / OUTDOOR ZONE</text>
  `;

  // Render non-active edges first, then active edges on top
  let baseEdgesSvg = "";
  let activeEdgesSvg = "";

  for (const e of edges) {
    const a = nodeMap[e.src];
    const b = nodeMap[e.dst];
    if (!a || !b) continue;
    const isAct = activeEdges.has(edgeKey(e.src, e.dst));
    const isOutdoor = e.outdoor_sec > 0;
    const isHeavy = e.door_type === "heavy_pull";
    const mx = (a.x + b.x) / 2;
    const my = (a.y + b.y) / 2;

    if (!isAct) {
      baseEdgesSvg += `
        <line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"
          stroke="${isOutdoor ? "#c9b2aa" : "#c5cdc7"}"
          stroke-width="${isHeavy ? 2.2 : 1.7}"
          stroke-dasharray="${isOutdoor ? "5,4" : "none"}"
          stroke-linecap="round"/>
      `;
    } else {
      const color = isHeavy ? "#9b2f26" : isOutdoor ? "#9c5d18" : "#1a4d4f";
      activeEdgesSvg += `
        <line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"
          stroke="${color}" stroke-opacity="0.22" stroke-width="10" stroke-linecap="round"/>
        <line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"
          stroke="${color}" stroke-width="3.4"
          stroke-dasharray="${isOutdoor ? "7,4" : "none"}"
          stroke-linecap="round"/>
        ${isHeavy
          ? `<rect x="${mx - 22}" y="${my - 10}" width="44" height="16" rx="3" fill="#9b2f26"/>
             <text x="${mx}" y="${my + 1.5}" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="8.5" font-weight="600" fill="#fff">${Math.round(e.pull_force_n)}N</text>`
          : isOutdoor
            ? `<rect x="${mx - 22}" y="${my - 10}" width="44" height="16" rx="3" fill="#9c5d18"/>
               <text x="${mx}" y="${my + 1.5}" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="8.5" font-weight="600" fill="#fff">${Math.round(e.outdoor_sec)}s out</text>`
            : ""
        }
      `;
    }
  }

  let nodesSvg = "";
  for (const n of nodes) {
    const isOrigin = n.id === originId;
    const isDest = n.id === destId;
    const onPath = activeRoute && activeRoute.node_ids && activeRoute.node_ids.includes(n.id);

    let fill = "#fffdf9";
    let stroke = "#8a9490";
    let sw = 1.6;
    if (isOrigin) {
      fill = "#2f5a7b";
      stroke = "#1d3d56";
      sw = 2.2;
    } else if (isDest) {
      fill = "#1a4d4f";
      stroke = "#103233";
      sw = 2.2;
    } else if (n.kind === "hold") {
      fill = "#f8efe0";
      stroke = "#9c5d18";
      sw = onPath ? 2.4 : 1.7;
    } else if (!n.heated && n.indoor) {
      fill = "#f2f4f6";
      stroke = "#6a7d8c";
    } else if (onPath) {
      fill = "#e3efef";
      stroke = "#1a4d4f";
      sw = 2.2;
    }

    const textCol = isOrigin || isDest ? "#ffffff" : "#1a2023";
    const subCol = isOrigin || isDest ? "#dce8ea" : "#5e696f";
    const w = 104;
    const h = 34;

    nodesSvg += `
      <g class="map-node" data-node-id="${escapeHtml(n.id)}" data-node-kind="${escapeHtml(n.kind)}" role="button" tabindex="0" aria-label="${escapeHtml(n.label)}">
        <rect x="${n.x - w / 2}" y="${n.y - h / 2}" width="${w}" height="${h}" rx="5" fill="${fill}" stroke="${stroke}" stroke-width="${sw}"/>
        <text x="${n.x}" y="${n.y - 2}" text-anchor="middle" font-family="IBM Plex Sans, sans-serif" font-size="10.5" font-weight="600" fill="${textCol}">${escapeHtml(n.short_label)}</text>
        <text x="${n.x}" y="${n.y + 11}" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="8.7" fill="${subCol}">${escapeHtml(n.level)} · ${n.heated ? "heated" : n.indoor ? "drafty" : "open"}</text>
        <title>${escapeHtml(n.label)} — ${escapeHtml(n.shelter_note)}</title>
      </g>
    `;
  }

  return `
    <svg class="map-svg" viewBox="0 0 760 364" role="img" aria-label="Interactive clinic campus indoor corridor map">
      ${footprint}
      ${baseEdgesSvg}
      ${activeEdgesSvg}
      ${nodesSvg}
    </svg>
  `;
}
