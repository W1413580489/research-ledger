"""Single-file self-contained Research Review window UI (zero CDN, zero <form>, zero localStorage).

Three read-only direct-entry views sharing the authoritative ledger:
1. Roadmap Evolution: Full-canvas 2D SVG branch graph with pan/zoom/back-to-mainline,
   compact title boxes next to typed markers (mainline, branch, supersedes, pivot, stopped, current),
   secondary-record folding, explicit unlinked bar, and right-side detail/provenance drawer
   (separating baseline usage status from decision record status).
2. Experiments Panorama & Unified Comparison:
   - True equal-width time axis (Day / Week / Month) preserving empty gaps, explicit recorded_at label,
     sticky lane headers & time headers, low-density cards vs high-density expandable aggregates,
     separated execution & citation legends, hidden-selection indicator, and synchronized Table mode.
   - Single unified comparison table sharing column grid & scroll between Conditions and Results,
     scannable per-batch comparability vs citation-restriction notices, switchable baseline preserving
     focus, Diff-only toggle keeping missing fields, and safe same-group bar charts.
3. Research Timeline Replay:
   - Split vertical timeline (1/3 left consecutive year-month groups in strict ledger_seq order,
     2/3 right point-in-time reading pane) with independent scrolling, auto-selected latest node,
     clear 'State at #seq' vs 'Later Changes' with jump-and-return history, and narrow-screen master/detail flow.
"""

from __future__ import annotations

import json
from typing import Any

from .errors import ValidationError
from .mcp_apps import (
    APP_BRIDGE,
    BINDING_WIDGET_CSS,
    BINDING_WIDGET_JS,
    LOCAL_HTTP_BRIDGE,
    PANEL_PALETTE,
    PANEL_THEME_JS,
    panel_html,
    render_app_bridge,
)
from .vocab import DEFAULT_VOCAB

_RESEARCH_REVIEW_UI_TEMPLATE = r"""<!doctype html>
<html lang="__HTML_LANG__">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>__PANEL_TITLE__</title>
<style>
__PALETTE__
  * { scrollbar-width: thin; scrollbar-color: var(--color-border-primary) transparent; }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 12px 16px;
    background: var(--color-background-primary, #0d1117);
    color: var(--color-text-primary, #e6edf3);
    font-family: var(--font-sans, system-ui, -apple-system, "Segoe UI", "Microsoft YaHei UI", sans-serif);
    font-size: 14px; line-height: 1.6;
  }
  #appShell { width: 100%; max-width: 1520px; margin: 0 auto; }

  /* Topbar */
  .topbar {
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
    padding-bottom: 10px; margin-bottom: 12px;
    border-bottom: 1px solid var(--color-border-primary, #30363d);
  }
  .topbar-left, .topbar-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  h2 { margin: 0; font-size: 18px; font-weight: 650; }
  h3 { margin: 0 0 8px; font-size: 15px; font-weight: 650; }
  .sub-badge {
    font-size: 11px; padding: 2px 8px; border-radius: 999px;
    background: var(--color-background-secondary, #161b22);
    border: 1px solid var(--color-border-primary, #30363d);
    color: var(--color-text-secondary, #8b949e); white-space: nowrap;
  }

  /* Semantic Pills */
  .pill {
    display: inline-flex; align-items: center; gap: 4px;
    font-size: 11px; padding: 2px 8px; border-radius: 999px; font-weight: 550;
    border: 1px solid var(--color-border-primary, #30363d);
    background: var(--color-background-primary, #0d1117);
    color: var(--color-text-secondary, #c9d1d9); white-space: nowrap;
  }
  .pill-ok, .pill-muted, .pill-info, #readonlyBadge, .sub-badge {
    border-color: transparent; background: transparent; color: var(--color-text-secondary);
    padding: 2px 4px; font-size: 12px;
  }
  .pill-restricted { color: var(--freeze); border-style: dashed; }
  .pill-int { color: var(--paused); }
  .pill-purple { color: var(--mixed); }
  .pill-warn { color: var(--pivot); }
  .pill-danger { color: var(--stopped); }
  #stopLocalBtn:not(:hover) { color: var(--color-text-secondary); background: transparent; border-color: transparent; }
  .topbar .nav-tabs {
    order: 3; flex-basis: 100%; border: none; padding: 0; gap: 16px; background: transparent;
  }
  .topbar { padding-bottom: 0; margin-bottom: 16px; }
  .topbar .nav-tab { padding: 8px 4px 10px; font-size: 15px; border-radius: 0; }
  .topbar .nav-tab.active { color: var(--record); background: transparent; border-color: transparent; border-bottom: 2px solid currentColor; }
  .topbar .nav-tab:hover { border-color: transparent; border-bottom-color: var(--record); }
  .topbar-left { flex: 1; min-width: 220px; }
  #projectBadge { font-size: 15px; font-weight: 600; color: var(--color-text-primary); white-space: normal; overflow-wrap: anywhere; }
  #themeBtn { padding: 4px 9px; font-size: 16px; line-height: 1.25; }
  @media(max-width: 560px) {
    .topbar .nav-tabs { gap: 6px; }
    .topbar .nav-tab { font-size: 12px; }
  }

  /* Controls */
  button {
    border: 1px solid var(--color-border-primary, #30363d);
    background: var(--color-background-tertiary, #21262d);
    color: var(--color-text-primary, #e6edf3);
    border-radius: 7px; padding: 5px 10px; font-size: 12px; font-weight: 500;
    cursor: pointer; transition: opacity .15s, border-color .15s, background .15s;
  }
  button:hover:not(:disabled) { border-color: #58a6ff; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
  button:focus-visible, [tabindex="0"]:focus-visible { outline: 2px solid #58a6ff; outline-offset: 2px; }
  .btn-primary { background: var(--record); border-color: var(--record); color: var(--color-background-primary); font-weight: 600; }
  .btn-accent { background: rgba(56, 139, 253, 0.18); border-color: #388bfd; color: var(--record); }
  .btn-danger { background: rgba(248, 81, 73, 0.15); border-color: #f85149; color: var(--stopped); }
  .btn-sm { padding: 3px 9px; font-size: 11.5px; }
  .btn-toggle.active { background: rgba(56,139,253,.12); border-color: var(--record); color: var(--record); }
  .btn-link {
    background: transparent; border: 1px dashed var(--color-border-primary, #30363d);
    color: var(--record); padding: 2px 7px; font-size: 11px; border-radius: 6px;
  }
  .btn-link:hover { border-style: solid; border-color: #58a6ff; }
  .hidden { display: none !important; }

  .nav-tabs, .seg-tabs {
    display: inline-flex; gap: 3px; flex-wrap: wrap;
    background: var(--color-background-secondary, #161b22);
    border: 1px solid var(--color-border-primary, #30363d);
    border-radius: 9px; padding: 3px;
  }
  .nav-tab, .seg-tab {
    border: 1px solid transparent; background: transparent;
    color: var(--color-text-secondary, #8b949e);
    border-radius: 6px; padding: 5px 12px; font-size: 12.5px; font-weight: 550;
  }
  .seg-tab { padding: 3px 9px; font-size: 12px; }
  .nav-tab.active, .seg-tab.active {
    background: rgba(56, 139, 253, 0.2); border-color: #388bfd; color: var(--record);
  }

  .banner {
    padding: 8px 12px; border-radius: 8px; font-size: 12.5px; margin-bottom: 10px;
    border: 1px solid var(--color-border-primary, #30363d); display: none;
  }
  .banner.ok { display: block; background: rgba(46, 160, 67, 0.14); border-color: #2ea043; color: var(--current); }
  .banner.warn { display: block; background: rgba(210, 153, 34, 0.14); border-color: #d29922; color: var(--pivot); }
  .banner.err { display: block; background: rgba(248, 81, 73, 0.14); border-color: #f85149; color: var(--stopped); }

  .panel {
    background: var(--color-background-secondary, #161b22);
    border: 1px solid var(--color-border-primary, #30363d);
    border-radius: 10px; padding: 12px 14px; margin-bottom: 12px;
  }
  .panel-flush { padding: 0; overflow: hidden; }
  .panel-bar {
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
    padding: 10px 14px; border-bottom: 1px solid var(--color-border-primary, #30363d);
  }
  .panel-foot {
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
    padding: 9px 14px; border-top: 1px solid var(--color-border-primary, #30363d);
  }
  .muted { color: var(--color-text-secondary, #8b949e); }
  .mono { font-family: ui-monospace, Consolas, monospace; font-size: 11.5px; }
  .legend-row {
    display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
    font-size: 11.5px; color: var(--color-text-secondary, #8b949e);
  }
  .legend-item { display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; }

  /* =========================================================
     VIEW 1: FULL-CANVAS 2D SVG ROADMAP + RIGHT DETAIL DRAWER
     ========================================================= */
  .roadmap-layout {
    display: grid; grid-template-columns: 1fr; gap: 14px; align-items: start;
  }
  .roadmap-layout.has-detail {
    grid-template-columns: minmax(0, 1.45fr) minmax(340px, 0.95fr);
  }
  @media (max-width: 960px) {
    .roadmap-layout.has-detail { grid-template-columns: 1fr; }
  }
  .discussion-handoff {
    max-height: 180px;
    overflow: auto;
    overflow-wrap: anywhere;
    border-bottom: 1px solid var(--color-border-primary, #30363d);
    background: rgba(139, 148, 158, 0.04);
    padding: 4px 0 8px;
  }
  .discussion-handoff:empty { display: none; }
  .discussion-handoff details {
    padding: 6px 14px;
    border-bottom: 1px solid var(--color-border-secondary, rgba(139, 148, 158, 0.16));
  }
  .discussion-handoff details:last-child { border-bottom: none; }
  .discussion-handoff summary { cursor: pointer; font-size: 13px; line-height: 1.5; }
  .discussion-handoff p { margin: 6px 0 2px 16px; font-size: 12.5px; line-height: 1.55; color: var(--color-text-secondary); }
  .roadmap-canvas-wrap {
    position: relative;
    overflow: auto;
    height: min(68vh, 620px);
    min-height: 360px;
    background-color: var(--color-background-primary, #0d1117);
    background-image: radial-gradient(rgba(139, 148, 158, 0.22) 1px, transparent 1px);
    background-size: 22px 22px;
    cursor: grab;
  }
  .roadmap-canvas-wrap.dragging { cursor: grabbing; user-select: none; }
  .roadmap-svg { display: block; margin-inline: auto; }
  .rm-node-group { cursor: pointer; outline: none; }
  .rm-node-group .rm-box {
    fill: var(--color-background-secondary); stroke: var(--color-border-primary);
    transition: stroke .14s, stroke-width .14s;
  }
  .rm-node-group text { fill: var(--color-text-primary); }
  .rm-node-group:hover .rm-box { stroke: var(--color-text-secondary); }
  .rm-node-group.is-selected .rm-box, .rm-node-group:focus-visible .rm-box {
    stroke: var(--color-text-primary); stroke-width: 2;
  }
  .rm-node-group.is-selected text { font-weight: 700; }
  .rm-node-group.is-dimmed { opacity: .72; }
  .rm-edge.is-dimmed { opacity: .45; }
  #roadmapLegend .legend-item span { font-size: 16px; line-height: 1; }
  .rm-edge.is-highlighted { stroke-opacity: 1 !important; }
  .rm-zoom-group { display: inline-flex; align-items: center; gap: 4px; }
  .rm-zoom-val { min-width: 44px; text-align: center; font-size: 11.5px; font-variant-numeric: tabular-nums; }

  .unlinked-drawer {
    border-top: 1px solid var(--color-border-primary, #30363d);
    padding: 8px 14px;
    background: rgba(139, 148, 158, 0.04);
  }
  .unlinked-toggle {
    background: transparent; border: none; padding: 3px 0;
    color: var(--color-text-primary, #e6edf3); font-weight: 600; font-size: 12.5px;
    display: inline-flex; align-items: center; gap: 6px;
  }
  .unlinked-toggle:hover { color: var(--record); }
  .unlinked-list { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
  .unlinked-row {
    display: inline-flex; align-items: center; gap: 8px;
    padding: 5px 10px; border-radius: 7px; cursor: pointer; font-size: 12px;
    background: var(--color-background-primary, #0d1117);
    border: 1px solid var(--color-border-primary, #30363d);
  }
  .unlinked-row:hover, .unlinked-row.selected { border-color: #58a6ff; background: rgba(56, 139, 253, 0.1); }

  .detail-drawer { position: sticky; top: 10px; max-height: calc(100vh - 96px); overflow-y: auto; }
  .drawer-head {
    display: flex; justify-content: space-between; align-items: flex-start; gap: 8px;
    padding-bottom: 8px; margin-bottom: 10px;
    border-bottom: 1px solid var(--color-border-primary, #30363d);
  }
  .detail-kv { display: flex; flex-direction: column; gap: 6px; margin: 8px 0; }
  .detail-line {
    display: grid; grid-template-columns: 96px 1fr; gap: 8px;
    padding: 6px 9px; border-radius: 7px;
    background: var(--color-background-primary, #0d1117);
    border: 1px solid var(--color-border-secondary, #21262d);
    font-size: 12.5px;
  }
  .detail-k { color: var(--color-text-secondary, #8b949e); font-size: 11.5px; }
  .detail-v { word-break: break-word; }
  .sub-list-item {
    padding: 7px 10px; border-radius: 7px; margin-bottom: 6px;
    background: var(--color-background-primary, #0d1117);
    border: 1px solid var(--color-border-secondary, #21262d);
    font-size: 12px;
  }
  .ref-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
  .prov-box {
    margin-top: 12px; padding-top: 8px;
    border-top: 1px solid var(--color-border-secondary, #21262d);
  }
  .prov-toggle {
    background: transparent; border: none; padding: 2px 0;
    color: var(--color-text-secondary, #8b949e); font-size: 12px; font-weight: 550;
  }
  .prov-toggle:hover { color: var(--record); }

  /* =========================================================
     VIEW 2: TRUE TIME-AXIS PANORAMA + TABLE + UNIFIED COMPARE
     ========================================================= */
  .exp-topbar {
    display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
    margin-bottom: 10px;
  }
  .filter-bar { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
  .exp-mode-controls { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  select, input[type="text"] {
    background: var(--color-background-primary, #0d1117);
    color: var(--color-text-primary, #e6edf3);
    border: 1px solid var(--color-border-primary, #30363d);
    border-radius: 7px; padding: 5px 8px; font-family: inherit; font-size: 12px; outline: none;
  }
  select:focus, input[type="text"]:focus { border-color: #388bfd; }

  .exp-workspace { display: grid; grid-template-columns: 1fr; gap: 14px; align-items: start; }
  .exp-workspace.has-detail { grid-template-columns: minmax(0, 1.55fr) minmax(320px, 0.95fr); }
  @media (max-width: 980px) { .exp-workspace.has-detail { grid-template-columns: 1fr; } }

  /* Panorama Grid with sticky top & left headers and equal-width time slots */
  .pano-wrap {
    overflow: auto;
    max-height: min(58vh, 520px);
    border: 1px solid var(--color-border-primary, #30363d);
    border-radius: 9px;
    background: var(--color-background-primary, #0d1117);
  }
  table.pano-grid {
    border-collapse: separate; border-spacing: 0;
    table-layout: fixed; width: max-content; min-width: 100%;
  }
  table.pano-grid th, table.pano-grid td {
    border-bottom: 1px solid var(--color-border-secondary, #21262d);
    border-right: 1px dashed rgba(48, 54, 61, 0.55);
    padding: 8px 7px; vertical-align: middle;
  }
  table.pano-grid thead th {
    position: sticky; top: 0; z-index: 3;
    background: var(--color-background-tertiary, #21262d);
    font-size: 11.5px; font-weight: 600; color: var(--color-text-secondary, #c9d1d9);
    text-align: center; white-space: nowrap;
    border-bottom: 1px solid var(--color-border-primary, #30363d);
  }
  table.pano-grid th.lane-head-col {
    position: sticky; left: 0; z-index: 4;
    text-align: left; width: 175px; min-width: 175px; max-width: 175px;
    border-right: 1px solid var(--color-border-primary, #30363d);
  }
  table.pano-grid th.time-col { width: 158px; min-width: 158px; }
  table.pano-grid th.time-col-unknown { border-left: 1px solid var(--color-border-primary, #30363d); }
  td.lane-label-cell {
    position: sticky; left: 0; z-index: 2;
    background: var(--color-background-secondary, #161b22);
    font-weight: 600; font-size: 12px;
    width: 175px; min-width: 175px; max-width: 175px;
    overflow-wrap: anywhere;
    border-right: 1px solid var(--color-border-primary, #30363d) !important;
  }
  td.lane-label-cell.is-unlinked { color: var(--color-text-secondary, #8b949e); font-style: italic; }
  td.pano-cell { width: 158px; min-width: 158px; height: 74px; text-align: center; }
  td.pano-cell-unknown { border-left: 1px solid var(--color-border-primary, #30363d); }
  .pano-cell-nodes { display: flex; flex-direction: column; gap: 5px; align-items: stretch; }
  .pano-card {
    display: flex; align-items: flex-start; gap: 5px; text-align: left;
    padding: 8px; border-radius: 7px;
    background: var(--color-background-secondary, #161b22);
    border: 1px solid var(--color-border-primary);
    cursor: pointer; transition: border-color .12s, background .12s;
  }
  .pano-card:hover { border-color: #58a6ff; }
  .pano-card.selected { background: rgba(56, 139, 253, 0.18); border-color: #388bfd; }
  .pano-card.inspected { box-shadow: 0 0 0 2px #58a6ff; }
  /* Color only the status glyph, not the batch title, border or summary. */
  .cit-citable, .pano-sym-ok { --mark: var(--current); }
  .cit-restricted { --mark: var(--freeze); }
  .cit-warn { --mark: var(--pivot); }
  .cit-mixed { --mark: var(--mixed); }
  .cit-danger, .pano-sym-fail { --mark: var(--stopped); }
  .cit-muted, .pano-sym-unknown { --mark: var(--history); }
  .pano-sym-run { --mark: var(--record); }
  .pano-sym-int { --mark: var(--paused); }
  .pano-card-body { min-width: 0; flex: 1; }
  .pano-card-top { display: flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; }
  .pano-card-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pano-card-sub {
    font-size: 12px; color: var(--color-text-secondary);
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; margin-top: 1px;
  }
  .pano-sym {
    display: inline-grid; place-items: center; flex: 0 0 21px; width: 21px; height: 22px;
    font: 700 19px/1 "Segoe UI Symbol", sans-serif; color: var(--mark);
  }
  .pano-sym-fail.pano-sym { font-size: 23px; }
  .pano-citation { display: flex; align-items: center; gap: 5px; font-size: 12px; color: var(--color-text-secondary); }
  .pano-citation .pano-sym { font-size: 18px; }
  .pano-check { width: 15px; height: 15px; margin: 4px 0 0; cursor: pointer; accent-color: var(--record); flex-shrink: 0; }
  .pano-agg-btn {
    width: 100%; padding: 7px 8px; border-radius: 7px; font-size: 12px; font-weight: 600;
    background: var(--color-background-tertiary, #21262d);
    border: 1px solid var(--color-border-primary, #30363d);
    color: var(--color-text-primary, #e6edf3);
    display: flex; flex-direction: column; align-items: center; gap: 2px;
  }
  .pano-agg-btn:hover { border-color: #58a6ff; }
  .pano-agg-meta {
    display: flex; align-items: center; justify-content: center; flex-wrap: wrap;
    gap: 2px 9px; font-size: 12px; font-weight: 500; color: var(--color-text-secondary);
  }
  .pano-agg-meta > span { display: inline-flex; align-items: center; }
  .pano-fold-bar { display: flex; justify-content: flex-end; margin-bottom: 2px; }
  .pano-legend-bar {
    display: grid; gap: 7px; margin-top: 12px; border-top: 1px solid var(--color-border-primary); padding-top: 12px;
  }
  .pano-legend-bar .legend-row { gap: 5px 15px; font-size: 12.5px; }
  .pano-legend-bar .legend-item { color: var(--mark); gap: 3px; }
  .pano-legend-bar .legend-row > span:first-child { color: var(--color-text-secondary); }

  /* Table Mode */
  .table-wrap { overflow: auto; }
  table.exp-tbl {
    width: 100%; border-collapse: collapse; font-size: 12px;
    border: 1px solid var(--color-border-primary, #30363d);
    background: var(--color-background-primary, #0d1117);
  }
  table.exp-tbl th, table.exp-tbl td {
    padding: 7px 9px; text-align: left; vertical-align: middle;
    border-bottom: 1px solid var(--color-border-secondary, #21262d);
  }
  table.exp-tbl th {
    background: var(--color-background-tertiary, #21262d);
    color: var(--color-text-secondary, #8b949e); font-size: 11.5px; white-space: nowrap;
  }
  table.exp-tbl th.sortable { cursor: pointer; }
  table.exp-tbl th.sortable:hover { color: var(--record); }
  table.exp-tbl tbody tr { cursor: pointer; }
  table.exp-tbl tbody tr:hover { background: rgba(56, 139, 253, 0.08); }
  table.exp-tbl tbody tr.row-checked { background: rgba(56, 139, 253, 0.16); }

  /* Selection Tray */
  .sel-tray {
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
    margin-top: 10px; padding: 8px 12px; border-radius: 9px;
    background: var(--color-background-primary, #0d1117);
    border: 1px solid var(--color-border-primary, #30363d);
  }
  .sel-chips { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
  .sel-chip {
    display: inline-flex; align-items: center; gap: 5px;
    padding: 3px 9px; border-radius: 999px; font-size: 12px; font-weight: 550;
    background: rgba(56, 139, 253, 0.18); border: 1px solid #388bfd; color: var(--record);
  }
  .sel-chip.is-hidden-run {
    border-style: dashed; background: rgba(210, 153, 34, 0.14); border-color: #d29922; color: var(--pivot);
  }
  .sel-chip-x { background: none; border: none; color: inherit; padding: 0 2px; font-size: 13px; cursor: pointer; }

  /* Unified Comparison Table */
  .compare-head {
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
    margin-bottom: 10px;
  }
  .compare-notices {
    display: flex; flex-direction: column; gap: 8px; margin-bottom: 12px;
  }
  .compare-notice-card {
    padding: 9px 12px; border-radius: 8px; font-size: 12px;
    border: 1px solid var(--color-border-primary); background: var(--color-background-primary);
  }
  .compare-notice-title { font-weight: 650; color: var(--pivot); margin-bottom: 3px; }
  .compare-notice-line { display: flex; gap: 8px; margin-top: 2px; }
  .compare-notice-k { color: var(--color-text-secondary, #8b949e); min-width: 68px; flex-shrink: 0; }
  .compare-scroll {
    overflow: auto; max-height: 68vh;
    border: 1px solid var(--color-border-primary, #30363d); border-radius: 8px;
  }
  table.diff-tbl {
    border-collapse: separate; border-spacing: 0;
    table-layout: fixed; width: max-content; min-width: 100%; font-size: 12.5px;
  }
  table.diff-tbl th, table.diff-tbl td {
    border-right: 1px solid var(--color-border-primary, #30363d);
    border-bottom: 1px solid var(--color-border-primary, #30363d);
    padding: 8px 10px; text-align: left; vertical-align: top;
    overflow-wrap: anywhere;
  }
  table.diff-tbl thead th {
    position: sticky; top: 0; z-index: 3;
    background: var(--color-background-tertiary, #21262d); font-weight: 600;
  }
  table.diff-tbl th.sticky-field, table.diff-tbl td.sticky-field {
    position: sticky; left: 0; z-index: 2;
    width: 176px; min-width: 176px; max-width: 176px;
    background: var(--color-background-secondary, #161b22);
  }
  table.diff-tbl thead th.sticky-field { z-index: 4; background: var(--color-background-tertiary, #21262d); }
  table.diff-tbl th.batch-col, table.diff-tbl td.batch-col { width: 192px; min-width: 192px; }
  table.diff-tbl th.col-baseline { border-top: 2px solid var(--record); }
  table.diff-tbl th.col-noncomp { border-top: 2px solid var(--color-border-primary); }
  table.diff-tbl tr.band td {
    background: var(--color-background-tertiary); color: var(--color-text-primary); font-weight: 650;
    padding: 6px 10px;
  }
  table.diff-tbl td.cell-changed { font-weight: 650; color: var(--color-text-primary); }
  table.diff-tbl td.cell-changed::before { content: "≠ "; color: var(--color-text-secondary); }
  table.diff-tbl tr.row-delta td:not(.sticky-field) { background: rgba(56, 139, 253, 0.06); font-weight: 600; }
  .cell-missing { color: var(--color-text-secondary, #8b949e); font-style: italic; }

  .bar-chart-box {
    margin-top: 10px; padding: 10px 12px; border-radius: 8px;
    background: var(--color-background-primary, #0d1117);
    border: 1px solid var(--color-border-secondary, #21262d);
  }
  .bar-row {
    display: grid; grid-template-columns: 155px 1fr 84px; gap: 10px; align-items: center;
    margin-bottom: 6px; font-size: 12px;
  }
  .bar-row:last-child { margin-bottom: 0; }
  .bar-track {
    height: 12px; border-radius: 999px; overflow: hidden;
    background: var(--color-background-tertiary, #21262d);
  }
  .bar-fill { height: 100%; border-radius: 999px; background: #388bfd; }
  .bar-fill.is-base { background: #2ea043; }

  /* =========================================================
     VIEW 3: SPLIT VERTICAL DECISION TIMELINE REPLAY
     ========================================================= */
  .tl-split-panel {
    display: grid; grid-template-columns: minmax(306px, 35%) minmax(0, 1fr);
    border: 1px solid var(--color-border-primary, #30363d);
    border-radius: 10px; background: var(--color-background-secondary, #161b22);
    overflow: hidden;
    height: min(76vh, 720px); min-height: 440px;
  }
  .tl-left {
    border-right: 1px solid var(--color-border-primary, #30363d);
    background: var(--color-background-primary, #0d1117);
    display: flex; flex-direction: column; min-height: 0;
  }
  .tl-left-head {
    display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
    padding: 10px 12px; border-bottom: 1px solid var(--color-border-secondary, #21262d);
    flex-shrink: 0;
  }
  .tl-overview-title { margin:0 0 4px; font-size:20px; overflow-wrap:anywhere; }
  .tl-totals { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:9px; margin:16px 0; }
  .tl-stat { background:var(--color-background-secondary); padding:10px 14px; border-radius:9px; border:1px solid var(--color-border-primary); }
  .tl-stat b { display:block; font-size:23px; }
  .tl-section { border-top:1px solid var(--color-border-primary); margin-top:14px; padding-top:12px; }
  .tl-run-list { display:flex; flex-wrap:wrap; gap:7px; margin-top:8px; }
  .tl-run-list button { font-size:13px; padding:5px 10px; white-space:normal; overflow-wrap:anywhere; }
  .tl-actions { display:grid; grid-template-columns:1fr 1fr; gap:6px; }
  .tl-actions button { white-space:normal; }
  .tl-handoff-line { display:flex; align-items:center; flex-wrap:wrap; gap:4px; margin-top:6px; }
  #tlHistoryDialog { width:min(670px,90vw); max-height:80vh; box-sizing:border-box; padding:0;
    background:var(--color-background-primary); color:var(--color-text-primary);
    border:1px solid var(--color-border-secondary); border-radius:14px; overflow-wrap:anywhere; }
  #tlHistoryDialog::backdrop { background:rgba(12,22,40,.42); }
  .tl-history-head { position:sticky; top:0; display:flex; justify-content:space-between; align-items:center;
    padding:14px 18px; background:var(--color-background-primary); border-bottom:1px solid var(--color-border-secondary); }
  #tlHistoryBody { padding:0 18px 18px; line-height:1.6; font-size:13px; }
  #tlHistoryBody details { margin-top:10px; padding:11px 12px; background:var(--color-background-secondary); border-radius:10px; }
  #tlHistoryBody summary { cursor:pointer; font-weight:600; display:flex; align-items:center; flex-wrap:wrap; gap:6px; list-style:none; }
  #tlHistoryBody summary::-webkit-details-marker { display:none; }
  #tlHistoryBody summary::before { content:"▸"; color:var(--color-text-secondary); font-size:11px; margin-right:2px; }
  #tlHistoryBody details[open] > summary::before { content:"▾"; }
  #tlHistoryBody button { margin:6px 6px 0 0; white-space:normal; overflow-wrap:anywhere; max-width:100%; }
  .tl-hist-bar { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin:10px 0 6px; }
  .tl-hist-bar input[type="search"] { flex:1; min-width:180px; padding:5px 9px; font-size:12.5px; border-radius:7px; border:1px solid var(--color-border-primary); background:var(--color-background-secondary); color:var(--color-text-primary); }
  .tl-hist-badge { font-size:11px; font-weight:600; padding:1px 7px; border-radius:999px; }
  .tl-hist-badge.exc { background:rgba(248,81,73,.14); color:var(--stopped); border:1px solid rgba(248,81,73,.35); }
  .tl-hist-badge.pend { background:rgba(210,153,34,.12); color:var(--pivot); border:1px solid rgba(210,153,34,.3); }
  .tl-hist-meta { font-size:12px; color:var(--color-text-secondary); margin:4px 0 2px; }
  .tl-hist-cmd { width:100%; margin-top:6px; padding:5px 8px; font-size:11.5px; border-radius:6px; border:1px solid var(--color-border-primary); background:var(--color-background-primary); color:var(--color-text-primary); }
  .tl-page { display:flex; align-items:center; justify-content:space-between; gap:4px; width:100%;
    padding:6px; box-sizing:border-box; flex-wrap:wrap; font-size:12px; }
  .tl-controls { padding: 10px 12px 0; display: grid; gap: 8px; }
  .tl-modes { display:flex; gap:3px; background:var(--color-background-secondary); padding:3px; border-radius:8px; }
  .tl-modes button { flex:1; padding:6px 2px; font-size:13px; background:transparent; color:var(--color-text-secondary); border:0; white-space:normal; }
  .tl-modes button[aria-pressed="true"] { color:var(--record); background:var(--color-background-primary); font-weight:650; box-shadow:0 1px 4px #1112; }
  #tlSearch { background:var(--color-background-secondary); color:var(--color-text-primary); border:1px solid var(--color-border-primary); border-radius:7px; width:100%; min-width:0; font-size:13px; padding:7px 10px; }
  #tlHint { font-size:11.5px; line-height:1.5; }
  .tl-branch { border:1px solid var(--color-border-primary); border-radius:9px; margin:7px 0; background:var(--color-background-secondary); }
  .tl-branch.selected { border-color:var(--record); }
  .tl-branch summary { cursor:pointer; list-style:none; padding:10px; line-height:1.55; overflow-wrap:anywhere; }
  .tl-branch summary::before { content:"▸"; float:left; margin-right:6px; color:var(--record); }
  .tl-branch[open] > summary::before { content:"▾"; }
  .tl-branch strong { font-size:15px; }
  .tl-branch small { display:block; color:var(--color-text-secondary); font-size:12px; }
  .tl-branch .tl-warning { color:var(--stopped); font-weight:600; }
  .tl-branch .tl-branch { margin:0 8px 5px; border:0; border-top:1px solid var(--color-border-primary); border-radius:0; }
  .tl-branch .tl-branch summary { padding:7px 4px; }
  .tl-branch .tl-branch strong { font-size:13px; }
  .tl-branch .tl-item { width:calc(100% - 18px); margin:3px 9px; }
  .tl-branch .tl-item::before { display:none; }
  .tl-left-scroll { min-height:0; flex: 1; overflow-y: auto; padding: 10px 12px; }
  .tl-month-group { margin-bottom: 10px; }
  .tl-month-btn {
    width: 100%; text-align: left; background: transparent; border: none;
    padding: 4px 2px; font-size: 12px; font-weight: 650;
    color: var(--color-text-secondary, #8b949e);
    display: flex; align-items: center; justify-content: space-between;
  }
  .tl-month-btn:hover { color: var(--record); }
  .tl-events {
    border-left: 2px solid var(--color-border-primary, #30363d);
    margin: 4px 0 6px 8px; padding-left: 12px;
  }
  .tl-item {
    position: relative; width: 100%; text-align: left;
    display: block; padding: 7px 9px; margin: 5px 0; border-radius: 7px;
    background: transparent; border: 1px solid transparent;
    color: var(--color-text-primary, #e6edf3);
    font-size: 12.5px; line-height: 1.45;
    white-space: normal; word-break: break-word;
  }
  .tl-item::before {
    content: ""; position: absolute; left: -19px; top: 13px;
    width: 11px; height: 11px; border-radius: 50%;
    background: var(--event-color, var(--record)); border: 2px solid var(--color-background-primary);
  }
  #timelineView .pill-ok { color: var(--current); }
  #timelineView .pill-info { color: var(--record); }
  .tl-item.dot-pivot { --event-color: var(--pivot); }
  .tl-item.dot-freeze { --event-color: var(--freeze); }
  .tl-item.dot-ok { --event-color: var(--current); }
  .tl-item.dot-danger { --event-color: var(--stopped); }
  .tl-item.dot-plan { --event-color: var(--mixed); }
  .tl-item.dot-admin { --event-color: var(--history); }
  .tl-item .tl-kind { color: var(--event-color, var(--record)); font-weight: 550; }
  .tl-item .tl-item-meta { flex-wrap: wrap; font-size: 12px; }
  .tl-item .tl-item-title { font-size: 15px; overflow-wrap:anywhere; }
  .tl-item:hover { background: rgba(56, 139, 253, 0.08); border-color: rgba(56, 139, 253, 0.25); }
  .tl-item.active {
    background: rgba(56,139,253,.12); border-color: var(--record); color: var(--color-text-primary);
  }
  .tl-item.active::before { transform: scale(1.25); box-shadow: 0 0 0 3px rgba(56, 139, 253, 0.3); }
  .tl-item-meta {
    display: flex; align-items: center; gap: 6px; font-size: 11px;
    color: var(--color-text-secondary, #8b949e); margin-bottom: 2px;
  }
  .tl-item-title { font-weight: 550; }

  .tl-right {
    display: flex; flex-direction: column; min-height: 0;
    background: var(--color-background-secondary, #161b22);
  }
  .tl-right-bar {
    display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
    padding: 10px 16px; border-bottom: 1px solid var(--color-border-primary, #30363d);
    flex-shrink: 0;
  }
  .tl-right-scroll { flex: 1; overflow-y: auto; padding: 14px 18px; }
  .tl-box {
    padding: 12px 14px; border-radius: 9px; margin: 12px 0;
    border: 1px solid var(--color-border-primary, #30363d);
    background: var(--color-background-primary, #0d1117);
  }
  .tl-box-later {
    border-color: #d29922; background: rgba(210, 153, 34, 0.07);
  }
  .tl-box-unrec {
    border-style: dashed; border-color: var(--color-border-primary, #30363d);
    background: rgba(139, 148, 158, 0.06);
  }
  .tl-kv-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin: 8px 0; }
  .tl-kv-item {
    padding: 7px 9px; border-radius: 7px;
    background: var(--color-background-secondary, #161b22);
    border: 1px solid var(--color-border-secondary, #21262d);
  }
  .tl-kv-k { font-size: 11px; color: var(--color-text-secondary, #8b949e); margin-bottom: 2px; }
  .tl-kv-v { font-size: 12.5px; word-break: break-word; }
  .tl-mobile-back { display: none; }

  @media (max-width: 760px) {
    body { padding: 8px 10px; }
    .tl-split-panel { grid-template-columns: 1fr; height: auto; min-height: 400px; }
    .tl-left { border-right: none; max-height: 75vh; }
    .tl-right { max-height: none; }
    .tl-split-panel.mobile-detail .tl-left { display: none; }
    .tl-split-panel:not(.mobile-detail) .tl-right { display: none; }
    .tl-mobile-back { display: inline-flex; }
    .tl-kv-grid { grid-template-columns: 1fr; }
  }

  .empty {
    padding: 24px 14px; text-align: center; color: var(--color-text-secondary, #8b949e);
    border: 1px dashed var(--color-border-primary, #30363d); border-radius: 9px;
  }

  /* Read-Only Trace Source Modal */
  .modal-backdrop {
    position: fixed; inset: 0; z-index: 100;
    background: rgba(0, 0, 0, 0.62);
    display: flex; align-items: center; justify-content: center; padding: 16px;
  }
  .modal-dialog {
    width: 100%; max-width: 820px; max-height: 85vh;
    display: flex; flex-direction: column; gap: 10px;
    background: var(--color-background-secondary, #161b22);
    border: 1px solid var(--color-border-primary, #30363d);
    border-radius: 12px; padding: 16px 18px;
    box-shadow: 0 14px 36px rgba(0, 0, 0, 0.5);
  }
  .modal-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .source-pre {
    flex: 1; overflow: auto; margin: 0;
    background: var(--color-background-primary, #0d1117);
    border: 1px solid var(--color-border-secondary, #21262d);
    border-radius: 8px; padding: 10px 12px;
    font-family: ui-monospace, Consolas, monospace;
    font-size: 12px; line-height: 1.55;
    white-space: pre-wrap; word-break: break-word;
  }
__BINDING_CSS__
</style>
</head>
<body>
<div id="appShell">
  <div class="topbar">
    <div class="topbar-left">
      <h2 id="appTitle">__PANEL_TITLE__</h2>
      <span id="bindingMount"></span>
      <span id="projectBadge" class="sub-badge hidden"></span>
      <span id="seqBadge" class="sub-badge hidden"></span>
      <span id="readonlyBadge" class="pill pill-info">只读</span>
    </div>
    <div class="nav-tabs" role="tablist">
      <button type="button" id="tabRoadmap" class="nav-tab active" role="tab">研究路线演进图</button>
      <button type="button" id="tabTimeline" class="nav-tab" role="tab">研究时间线回放</button>
      <button type="button" id="tabExperiments" class="nav-tab" role="tab">实验全景与横向对比</button>
    </div>
    <div class="topbar-right">
      <button type="button" id="themeBtn" class="hidden"></button>
      <button type="button" id="refreshBtn" class="btn-sm">刷新</button>
      <button type="button" id="stopLocalBtn" class="btn-sm btn-danger hidden">停止服务</button>
    </div>
  </div>

  <div id="localReconnectBar" class="banner err hidden">
    <span id="localReconnectMsg"></span>
    <button type="button" id="reconnectLocalBtn" class="btn-sm btn-accent" style="margin-left:8px">重新连接并核实项目</button>
  </div>
  <div id="statusBanner" class="banner"></div>

  <!-- VIEW 1: RESEARCH ROADMAP EVOLUTION -->
  <div id="roadmapView">
    <div id="roadmapLayout" class="roadmap-layout">
      <div class="panel panel-flush" style="margin-bottom:0">
        <div class="panel-bar">
          <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
            <strong id="roadmapGraphHeading" style="font-size:14px">研究路线演进</strong>
            <div id="roadmapLegend" class="legend-row"></div>
          </div>
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
            <button type="button" id="rmToggleFoldBtn" class="btn-sm hidden"></button>
            <div class="rm-zoom-group">
              <button type="button" id="rmZoomOutBtn" class="btn-sm" aria-label="Zoom out">−</button>
              <span id="rmZoomLabel" class="rm-zoom-val mono">100%</span>
              <button type="button" id="rmZoomInBtn" class="btn-sm" aria-label="Zoom in">＋</button>
            </div>
            <button type="button" id="rmBackMainlineBtn" class="btn-sm">回到主线</button>
            <span id="roadmapOpen08Wrap"></span>
          </div>
        </div>
        <div id="discussionHandoff" class="discussion-handoff"></div>
        <div id="roadmapGraph" class="roadmap-canvas-wrap"></div>
        <div id="unlinkedSection" class="unlinked-drawer hidden">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
            <button type="button" id="unlinkedToggleBtn" class="unlinked-toggle">▸ 未关联记录 0</button>
            <span id="roadmapClickHint" class="muted" style="font-size:11.5px">选中节点 → 右侧展示前后方案、原因及原始记录</span>
          </div>
          <div id="unlinkedBody" class="hidden">
            <div id="unlinkedNotice" class="muted" style="font-size:11.5px;margin-top:4px"></div>
            <div id="unlinkedList" class="unlinked-list"></div>
          </div>
        </div>
        <div id="roadmapFootHint" class="panel-foot">
          <span class="muted" style="font-size:11.5px" id="roadmapFootText">选中节点 → 右侧展示完整标题、转向前后内容、已记录原因及原始依据</span>
        </div>
      </div>
      <div id="roadmapDetail" class="panel detail-drawer hidden"></div>
    </div>
  </div>

  <!-- VIEW 2: EXPERIMENTS PANORAMA & UNIFIED COMPARISON -->
  <div id="experimentsView" class="hidden">
    <div class="panel">
      <div class="exp-topbar">
        <div class="filter-bar">
          <select id="groupBySelect"></select>
          <select id="filterPlan"></select>
          <select id="filterExec"></select>
          <select id="filterClaim"></select>
          <input type="text" id="filterSince" placeholder="起始日期" style="width:105px" />
          <input type="text" id="filterUntil" placeholder="结束日期" style="width:105px" />
          <input type="text" id="filterQuery" placeholder="搜索批次/参数/指标..." style="width:155px" />
          <button type="button" id="applyFiltersBtn" class="btn-sm btn-accent">筛选</button>
          <button type="button" id="clearFiltersBtn" class="btn-sm">重置</button>
        </div>
        <div class="exp-mode-controls">
          <div id="granularityTabs" class="seg-tabs">
            <button type="button" id="granDay" class="seg-tab">日</button>
            <button type="button" id="granWeek" class="seg-tab">周</button>
            <button type="button" id="granMonth" class="seg-tab active">月</button>
          </div>
          <div class="seg-tabs">
            <button type="button" id="expModePanorama" class="seg-tab active">全景</button>
            <button type="button" id="expModeTable" class="seg-tab">表格</button>
          </div>
        </div>
      </div>

      <div id="expWorkspace" class="exp-workspace">
        <div>
          <div id="experimentsList"></div>
          <div id="panoLegend" class="pano-legend-bar"></div>
          <div id="selectionTray" class="sel-tray">
            <div id="selectionChips" class="sel-chips"></div>
            <div style="display:flex;align-items:center;gap:6px">
              <button type="button" id="clearCompareBtn" class="btn-sm hidden">清空</button>
              <button type="button" id="startCompareBtn" class="btn-sm btn-primary" disabled>开始对比</button>
            </div>
          </div>
        </div>
        <div id="expDetailDrawer" class="panel detail-drawer hidden" style="margin-bottom:0"></div>
      </div>
    </div>

    <div id="comparisonPanel" class="panel hidden">
      <div class="compare-head">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
          <h3 id="comparisonHeading" style="margin:0">实验横向对比</h3>
          <span id="baselineBadge" class="pill pill-ok"></span>
        </div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
          <span id="diffHiddenInfo" class="muted" style="font-size:11.5px"></span>
          <button type="button" id="diffOnlyToggle" class="btn-sm btn-toggle active">仅显示差异：开</button>
          <button type="button" id="closeCompareBtn" class="btn-sm">收起对比 ↑</button>
        </div>
      </div>
      <div id="comparisonNotices" class="compare-notices"></div>
      <div id="comparisonContent"></div>
    </div>
  </div>

  <!-- VIEW 3: VERTICAL DECISION TIMELINE REPLAY -->
  <div id="timelineView" class="hidden">
    <div id="tlEmptyState" class="empty hidden"></div>
    <div id="tlSplitPanel" class="tl-split-panel">
      <div id="tlLeftPane" class="tl-left">
        <div class="tl-left-head">
          <div style="display:flex;align-items:center;gap:8px">
            <strong id="tlRailHeading" style="font-size:15px">研究时间线</strong>
            <span id="tlStepCounter" class="sub-badge"></span>
          </div>
          <button type="button" id="tlToggleMonthsBtn" class="btn-sm hidden"></button>
        </div>
        <div class="tl-controls">
          <div class="tl-modes" role="group" id="tlModes">
            <button type="button" id="tlTasks"></button>
            <button type="button" id="tlGroups"></button>
            <button type="button" id="tlAll"></button>
          </div>
          <input type="search" id="tlSearch" autocomplete="off">
          <div class="tl-actions">
            <button type="button" class="btn-sm" id="tlHandoffBtn"></button>
            <button type="button" class="btn-sm" id="tlHistoryBtn"></button>
          </div>
          <dialog id="tlHistoryDialog" aria-labelledby="tlHistoryTitle">
            <div class="tl-history-head"><strong id="tlHistoryTitle"></strong>
              <button type="button" class="btn-sm" id="tlHistoryClose"></button></div>
            <div id="tlHistoryBody"></div>
          </dialog>
          <div class="muted" id="tlHint" aria-live="polite"></div>
        </div>
        <div id="tlRail" class="tl-left-scroll"></div>
      </div>
      <div id="tlRightPane" class="tl-right">
        <div class="tl-right-bar">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
            <button type="button" id="tlMobileBackBtn" class="btn-sm tl-mobile-back">← 返回时间线</button>
            <button type="button" id="tlJumpBackBtn" class="btn-sm btn-accent hidden"></button>
            <span id="tlSelectedMeta" class="muted mono"></span>
          </div>
          <div style="display:flex;align-items:center;gap:6px">
            <button type="button" id="tlPrevBtn" class="btn-sm">↑ 上一项</button>
            <button type="button" id="tlNextBtn" class="btn-sm">↓ 下一项</button>
          </div>
        </div>
        <div id="tlRightScroll" class="tl-right-scroll">
          <div id="tlSnapshotPanel"></div>
          <div id="tlLaterPanel"></div>
        </div>
      </div>
    </div>
  </div>
</div>

<!-- Read-Only Trace Source Modal -->
<div id="sourceModal" class="modal-backdrop hidden">
  <div class="modal-dialog" role="dialog" aria-modal="true" aria-labelledby="sourceModalTitle">
    <div class="modal-head">
      <div>
        <h3 id="sourceModalTitle" style="margin:0">原始依据</h3>
        <div id="sourceModalMeta" class="muted mono" style="margin-top:2px"></div>
      </div>
      <button type="button" id="closeSourceModalBtn" class="btn-sm">关闭</button>
    </div>
    <div id="sourceModalNotice" class="banner warn hidden" style="margin:0"></div>
    <pre id="sourceModalBody" class="source-pre"></pre>
  </div>
</div>

<script>
(() => {
  const UI_LANG = "__UI_LANG__" === "en" ? "en" : "zh";
  const IS_EN = UI_LANG === "en";
  const VOCAB = __VOCAB_JSON__;
  const vEnum = (dom, key) => (VOCAB.enums[dom] && VOCAB.enums[dom][key]) || `${key}${IS_EN ? " (unrecognized)" : "（未识别）"}`;
  const vDisp = (dom, key) => (VOCAB.display_terms[dom] && VOCAB.display_terms[dom][key]) || `${key}${IS_EN ? " (unrecognized)" : "（未识别）"}`;

  const T = IS_EN ? {
    readonly: "Read-Only",
    tabRoadmap: "Roadmap",
    tabTimeline: "Research Timeline",
    tabExperiments: "Experiments & Compare",
    refresh: "Refresh",
    stopService: "Stop Service",
    reconnectBtn: "Reconnect & Verify",
    reconnecting: "Verifying...",
    reconnectOk: "Reconnected and verified project.",
    reconnectFail: "Reconnect failed: ",
    serviceStopped: "Local service stopped.",
    disconnectedHint: "Local service disconnected or session expired. ",
    open08: "Current progress",
    graphHeading: "Research Route Evolution",
    roadmapClickHint: "Select a node → inspect before/after, rationale, and original records",
    backToMainline: "Back to Mainline",
    expandSecondary: (n) => `Expand secondary (${n})`,
    foldSecondary: "Fold secondary",
    foldedBadge: (n) => `+${n} secondary`,
    unlinkedCount: (n, open) => `${open ? "▾" : "▸"} Unlinked Records  ${n}`,
    close: "Close",
    sourceRefs: "Original Records & Provenance",
    batchesLabel: "Linked Batches",
    failuresLabel: "Linked Failures / Abandonment",
    legendMain: "Mainline",
    legendBranch: "Branch",
    legendSupersedes: "Supersedes",
    legendPivot: "Pivot",
    legendStopped: "Stopped",
    legendCurrent: "Current",
    baselineUsage: "Baseline Usage (08)",
    decisionValidity: "Decision Record (07)",
    inUseTag: vDisp("review_baseline_item", "in_use"),
    historicalTag: vDisp("review_baseline_item", "historical"),
    unconfirmedTag: vDisp("review_baseline_item", "unconfirmed"),
    beforePivot: "Before Pivot",
    afterPivot: "After Pivot",
    supersedesPlan: vDisp("review_relation", "supersedes"),
    approvalContext: "Objective Context at Approval",
    fieldLabels: {
      ledger_seq: "Ledger Seq",
      occurred_at: "Timestamp",
      decision_id: "Decision ID",
      receipt_id: "Receipt",
      dataset_ref: "Dataset",
      protocol_ref: "Protocol",
      abandon_reason: "Abandon Reason",
      notes: "Notes",
      initial_objective: "Initial Objective",
      initial_plan: "Initial Plan",
      previous_objective: "Previous Objective",
      previous_plan: "Previous Plan",
      objective_summary: "Updated Objective",
      plan_summary: "Updated Plan",
      summary: "Rationale",
      grant_scope: "Scope",
      actor: "Actor",
    },
    groupByRoute: "By Route",
    groupByDataset: "By Dataset",
    groupByCitation: "By Citability",
    allPlans: "All Routes",
    allExec: "All Execution",
    allClaims: "All Citability",
    sincePh: "From YYYY-MM-DD",
    untilPh: "To YYYY-MM-DD",
    searchPh: "Search batch/summary/metrics...",
    filterBtn: "Filter",
    resetBtn: "Reset",
    granDay: "Day",
    granWeek: "Week",
    granMonth: "Month",
    modePano: "Panorama",
    modeTable: "Table",
    recordedAxis: "Recorded At →",
    unlinkedLane: vDisp("review_display", "unlinked"),
    unknownTime: vDisp("review_display", "unknown_time"),
    multiResults: "Multiple metrics",
    noClaimsShort: vDisp("review_citation_summary", "no_claims"),
    failedShort: vEnum("execution_status", "failed_tech"),
    runningShort: vEnum("execution_status", "running"),
    interruptedShort: vEnum("execution_status", "interrupted"),
    aggLabel: (n) => `${n} runs  Expand ▾`,
    aggSelected: (k) => `${k} selected`,
    collapseCell: "Collapse ▴",
    noRuns: "No experiment runs match the current filters.",
    execLegendTitle: "Execution:",
    citLegendTitle: "Citation:",
    legFinished: vEnum("execution_status", "finished"),
    legFailed: vEnum("execution_status", "failed_tech"),
    legRunning: vEnum("execution_status", "running"),
    legInterrupted: vEnum("execution_status", "interrupted"),
    legCitable: vEnum("claim_status", "citable"),
    legRestricted: vEnum("claim_status", "citable_restricted"),
    legHold: vEnum("claim_status", "citation_hold"),
    legMixed: vDisp("review_citation_summary", "mixed"),
    legRevoked: vEnum("claim_status", "revoked"),
    legUnconfirmed: `${vEnum("claim_status", "unapproved")} / ${vDisp("review_citation_summary", "no_claims")}`,
    selectedLabel: (n) => `Selected ${n}`,
    hiddenSelected: (n) => `(${n} hidden by filter)`,
    hiddenChipTag: "hidden",
    noneSelected: "Select 2+ concrete batches to compare (aggregates cannot be compared directly)",
    clearBtn: "Clear",
    startCompare: "Compare",
    addToCompare: "Select for Compare",
    removeFromCompare: "Remove from Compare",
    compareHeading: (n) => `Compare ${n} Batches`,
    baselineTag: "Baseline",
    setBaseline: "Set Baseline",
    diffOnlyOn: "Diff Only: ON",
    diffOnlyOff: "Diff Only: OFF",
    diffHidden: (n) => n > 0 ? `${n} identical condition row${n === 1 ? "" : "s"} hidden` : "",
    closeCompare: "Hide Compare ↑",
    condBand: "Run Conditions",
    resultBand: "Results & Citability",
    deltaRow: "Delta vs Baseline",
    notRecorded: vDisp("review_value_source", "missing"),
    notComputed: vDisp("review_display", "not_computed"),
    planRecordLabel: vDisp("review_value_source", "plan"),
    batchRecordLabel: vDisp("review_value_source", "batch"),
    scopeDiffLabel: "Scope",
    citLimitLabel: "Citation",
    cannotComputeTitle: (bid, base) => `${bid} vs ${base}: delta not computed`,
    baseInsufficientTitle: (base) => `Baseline ${base}: insufficient info for delta`,
    allComparableBanner: "Selected batches meet automatic delta conditions. Deltas are computed against baseline without ranking.",
    sameGroupBars: "Comparable Group Chart",
    tlRailHeading: "Research Timeline",
    tlEmpty: "No milestones recorded in this project yet.",
    tlExpandAll: "Expand All",
    tlCollapseOthers: "Focus Current Month",
    tlMobileBack: "← Back to Timeline",
    tlJumpBack: (seq) => `← Return to #${seq}`,
    tlPrev: "↑ Prev",
    tlNext: "↓ Next",
    tlStep: (i, total) => `${i} / ${total}`,
    tlRecordLabel: "Recorded summary",
    tlRationaleLabel: "Rationale at the time",
    tlRationaleMissing: `${vDisp("review_display", "cannot_reconstruct")}: no detailed rationale was recorded in this event.`,
    tlStateTitle: (seq) => `State at that moment  up to #${seq}`,
    tlLaterTitle: "Later Changes",
    tlNoLater: "No later revisions or downgrades recorded after this event.",
    tlJumpTo: (seq) => `View event #${seq} →`,
    tlUnrecTitle: `${vDisp("review_display", "cannot_reconstruct")} at This Historical Point`,
    tlCurrentFileNote: "(current file only — not historical)",
    tlGoals: "Objective & Frozen Baseline",
    tlClaims: "Claims & Citability",
    tlConflicts: "Open Conflicts",
    tlEvidence: "Visible Evidence",
    tlProvenance: "Original Records & Approval Info",
    noItems: "None recorded at that moment.",
    sourceLoading: "Loading authorized source...",
    loadFailed: "Load failed: ",
  } : {
    readonly: "只读",
    tabRoadmap: "研究路线演进图",
    tabTimeline: "研究时间线回放",
    tabExperiments: "实验全景与横向对比",
    refresh: "刷新",
    stopService: "停止服务",
    reconnectBtn: "重新连接并核实项目",
    reconnecting: "正在核实项目...",
    reconnectOk: "已重新连接并核实为同一项目。",
    reconnectFail: "重新连接失败：",
    serviceStopped: "本机服务已停止。",
    disconnectedHint: "本机服务已断开或会话已过期。",
    open08: "查看当前进度",
    graphHeading: "研究路线演进",
    roadmapClickHint: "选中节点 → 右侧展示前后方案、原因及原始记录",
    backToMainline: "回到主线",
    expandSecondary: (n) => `展开次级 (${n})`,
    foldSecondary: "折叠次级",
    foldedBadge: (n) => `+${n} 项次级记录`,
    unlinkedCount: (n, open) => `${open ? "▾" : "▸"} ${vDisp("review_display", "unlinked")}  ${n}`,
    close: "关闭",
    sourceRefs: "原始记录与溯源信息",
    batchesLabel: "关联实验批次",
    failuresLabel: "关联失败与放弃记录",
    legendMain: "主线",
    legendBranch: "分支",
    legendSupersedes: vDisp("review_relation", "supersedes"),
    legendPivot: vDisp("review_relation", "objective_shift"),
    legendStopped: "停止",
    legendCurrent: "当前",
    baselineUsage: "当前使用状态（核对 08）",
    decisionValidity: "决策记录状态（07）",
    inUseTag: vDisp("review_baseline_item", "in_use"),
    historicalTag: vDisp("review_baseline_item", "historical"),
    unconfirmedTag: vDisp("review_baseline_item", "unconfirmed"),
    beforePivot: "转向前",
    afterPivot: "转向后",
    supersedesPlan: vDisp("review_relation", "supersedes"),
    approvalContext: "定稿时目标背景",
    fieldLabels: {
      ledger_seq: "台账序号",
      occurred_at: "发生时间",
      decision_id: "决策编号",
      receipt_id: "审批凭据",
      dataset_ref: "数据集版本",
      protocol_ref: "评测协议",
      abandon_reason: "放弃原因",
      notes: "补充说明",
      initial_objective: "初始研究目标",
      initial_plan: "初始研究计划",
      previous_objective: "转向前目标",
      previous_plan: "转向前计划",
      objective_summary: "转向后目标",
      plan_summary: "转向后计划",
      summary: "已记录原因",
      grant_scope: "授权范围",
      actor: "执行/审批者",
    },
    groupByRoute: "按研究路线",
    groupByDataset: "按数据集版本",
    groupByCitation: "按引用状态",
    allPlans: "全部路线",
    allExec: "运行状态",
    allClaims: "引用状态",
    sincePh: "起始日期",
    untilPh: "结束日期",
    searchPh: "搜索批次/摘要/指标...",
    filterBtn: "筛选",
    resetBtn: "重置",
    granDay: "日",
    granWeek: "周",
    granMonth: "月",
    modePano: "全景",
    modeTable: "表格",
    recordedAxis: "入账时间 →",
    unlinkedLane: vDisp("review_display", "unlinked"),
    unknownTime: vDisp("review_display", "unknown_time"),
    multiResults: "多项结果",
    noClaimsShort: vDisp("review_citation_summary", "no_claims"),
    failedShort: vEnum("execution_status", "failed_tech"),
    runningShort: vEnum("execution_status", "running"),
    interruptedShort: vEnum("execution_status", "interrupted"),
    aggLabel: (n) => `${n} 批  展开 ▾`,
    aggSelected: (k) => `含已选 ${k}`,
    collapseCell: "收起 ▴",
    noRuns: "当前筛选条件下没有实验记录。",
    execLegendTitle: "运行状态：",
    citLegendTitle: "引用状态：",
    legFinished: vEnum("execution_status", "finished"),
    legFailed: vEnum("execution_status", "failed_tech"),
    legRunning: vEnum("execution_status", "running"),
    legInterrupted: vEnum("execution_status", "interrupted"),
    legCitable: vEnum("claim_status", "citable"),
    legRestricted: vEnum("claim_status", "citable_restricted"),
    legHold: vEnum("claim_status", "citation_hold"),
    legMixed: vDisp("review_citation_summary", "mixed"),
    legRevoked: vEnum("claim_status", "revoked"),
    legUnconfirmed: `${vEnum("claim_status", "unapproved")}/${vDisp("review_citation_summary", "no_claims")}`,
    selectedLabel: (n) => `已选 ${n} 项`,
    hiddenSelected: (n) => `（其中 ${n} 项被筛选隐藏）`,
    hiddenChipTag: "已隐藏",
    noneSelected: "勾选至少 2 个具体批次后即可开始对比（聚合点不直接参与）",
    clearBtn: "清空",
    startCompare: "开始对比",
    addToCompare: "选入对比",
    removeFromCompare: "移出对比",
    compareHeading: (n) => `对比 ${n} 个批次`,
    baselineTag: "基准",
    setBaseline: "设为基准",
    diffOnlyOn: "仅显示差异：开",
    diffOnlyOff: "仅显示差异：关",
    diffHidden: (n) => n > 0 ? `已隐藏 ${n} 项完全相同的条件` : "",
    closeCompare: "收起对比 ↑",
    condBand: "运行条件",
    resultBand: "结果与引用状态",
    deltaRow: "与基准相差",
    notRecorded: vDisp("review_value_source", "missing"),
    notComputed: vDisp("review_display", "not_computed"),
    planRecordLabel: vDisp("review_value_source", "plan"),
    batchRecordLabel: vDisp("review_value_source", "batch"),
    scopeDiffLabel: "口径差异",
    citLimitLabel: "引用限制",
    cannotComputeTitle: (bid, base) => `${bid} 与 ${base} 不自动计算差值`,
    baseInsufficientTitle: (base) => `基准 ${base} 信息不足，暂不自动计算差值`,
    allComparableBanner: "所选批次满足自动差值计算条件，已按基准计算差值（不自动排名）。",
    sameGroupBars: "同口径可比结果条形图",
    tlRailHeading: "研究时间线",
    tlEmpty: "当前项目尚未记录任何里程碑。",
    tlExpandAll: "展开全部",
    tlCollapseOthers: "仅展开当前月",
    tlMobileBack: "← 返回时间线",
    tlJumpBack: (seq) => `← 返回事件 #${seq}`,
    tlPrev: "↑ 上一项",
    tlNext: "↓ 下一项",
    tlStep: (i, total) => `${i} / ${total}`,
    tlRecordLabel: "记录摘要",
    tlRationaleLabel: "当时理由",
    tlRationaleMissing: `${vDisp("review_display", "cannot_reconstruct")}：该事件当时未记录详细理由，不依据后续结果倒推。`,
    tlStateTitle: (seq) => `当时现场　截至 #${seq}`,
    tlLaterTitle: "后来发生的变化",
    tlNoLater: "该事件之后暂无针对当时记录的修订、替代或降级。",
    tlJumpTo: (seq) => `查看事件 #${seq} →`,
    tlUnrecTitle: `${vDisp("review_display", "cannot_reconstruct")}的历史项（不以当前文件替代）`,
    tlCurrentFileNote: "（仅为当前文件，非历史版本）",
    tlGoals: "当时目标与冻结基线",
    tlClaims: "当时结论与引用状态",
    tlConflicts: "当时未决争议",
    tlEvidence: "当时已有可见证据",
    tlProvenance: "原始记录与审批信息",
    noItems: "当时无记录。",
    sourceLoading: "正在读取授权原始记录...",
    loadFailed: "加载失败：",
  };

  function fmtDateShort(iso) {
    if (!iso) return "";
    const s = String(iso);
    return s.length >= 10 ? s.slice(0, 10) : s;
  }

  function fmtMonthDay(iso) {
    const d = fmtDateShort(iso);
    return d.length === 10 ? d.slice(5, 10) : "";
  }

  function fmtDateTime(iso) {
    if (!iso) return "";
    const s = String(iso).replace("T", " ");
    return s.length >= 16 ? s.slice(0, 16) : s;
  }

  function fmtMonthHeading(monthKey) {
    if (!monthKey || monthKey === "unknown") return T.unknownTime;
    const parts = monthKey.split("-");
    if (parts.length !== 2) return monthKey;
    const y = Number(parts[0]), m = Number(parts[1]);
    if (IS_EN) {
      const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
      return `${names[(m - 1) % 12] || m} ${y}`;
    }
    return `${y} 年 ${m} 月`;
  }

  function applyStaticI18n() {
    document.documentElement.lang = IS_EN ? "en" : "zh-CN";
    document.getElementById("readonlyBadge").textContent = T.readonly;
    document.getElementById("tabRoadmap").textContent = T.tabRoadmap;
    document.getElementById("tabTimeline").textContent = T.tabTimeline;
    document.getElementById("tabExperiments").textContent = T.tabExperiments;
    document.getElementById("refreshBtn").textContent = T.refresh;
    if (IS_LOCAL_HTTP) {
      const btn = document.getElementById("themeBtn");
      btn.classList.remove("hidden");
      const setMode = (light) => {
        document.documentElement.setAttribute("data-theme", light ? "light" : "dark");
        btn.textContent = light ? "☾" : "☀";
        btn.title = IS_EN ? (light ? "Use dark theme" : "Use light theme") : (light ? "切换深色" : "切换浅色");
        btn.setAttribute("aria-label", btn.title);
        btn.onclick = () => setMode(!light);
      };
      setMode(true);
    }
    document.getElementById("stopLocalBtn").textContent = T.stopService;
    document.getElementById("reconnectLocalBtn").textContent = T.reconnectBtn;
    document.getElementById("roadmapGraphHeading").textContent = T.graphHeading;
    document.getElementById("roadmapClickHint").textContent = T.roadmapClickHint;
    document.getElementById("roadmapFootText").textContent = T.roadmapClickHint;
    document.getElementById("rmBackMainlineBtn").textContent = T.backToMainline;
    document.getElementById("granDay").textContent = T.granDay;
    document.getElementById("granWeek").textContent = T.granWeek;
    document.getElementById("granMonth").textContent = T.granMonth;
    document.getElementById("expModePanorama").textContent = T.modePano;
    document.getElementById("expModeTable").textContent = T.modeTable;
    document.getElementById("filterSince").placeholder = T.sincePh;
    document.getElementById("filterUntil").placeholder = T.untilPh;
    document.getElementById("filterQuery").placeholder = T.searchPh;
    document.getElementById("applyFiltersBtn").textContent = T.filterBtn;
    document.getElementById("clearFiltersBtn").textContent = T.resetBtn;
    document.getElementById("clearCompareBtn").textContent = T.clearBtn;
    document.getElementById("startCompareBtn").textContent = T.startCompare;
    document.getElementById("closeCompareBtn").textContent = T.closeCompare;
    document.getElementById("tlRailHeading").textContent = T.tlRailHeading;
    document.getElementById("tlMobileBackBtn").textContent = T.tlMobileBack;
    document.getElementById("tlPrevBtn").textContent = T.tlPrev;
    document.getElementById("tlNextBtn").textContent = T.tlNext;
    document.getElementById("closeSourceModalBtn").textContent = T.close;

    const grpSel = document.getElementById("groupBySelect");
    grpSel.replaceChildren();
    for (const [v, lbl] of [["route", T.groupByRoute], ["dataset", T.groupByDataset], ["citation", T.groupByCitation]]) {
      const opt = document.createElement("option");
      opt.value = v; opt.textContent = lbl;
      grpSel.appendChild(opt);
    }

    // Build Roadmap Legend with explicit symbols (not color alone)
    const rmLeg = document.getElementById("roadmapLegend");
    rmLeg.replaceChildren();
    const legItems = [
      ["●", "var(--record)", IS_EN ? "Record" : "研究记录"],
      ["━", "var(--current)", T.legendMain],
      ["─", "var(--history)", T.legendBranch],
      ["┄", "var(--pivot)", T.legendSupersedes],
      ["◆", "var(--pivot)", T.legendPivot],
      ["⊗", "var(--stopped)", vEnum("plan_status", "abandoned")],
      ["◎", "var(--current)", T.legendCurrent],
    ];
    for (const [sym, col, txt] of legItems) {
      const sp = document.createElement("span");
      sp.className = "legend-item";
      const s = document.createElement("span");
      s.style.color = col; s.style.fontWeight = "700";
      s.textContent = sym;
      sp.appendChild(s);
      sp.appendChild(document.createTextNode(txt));
      rmLeg.appendChild(sp);
    }

    // Build Panorama Legend separating all 4 Execution symbols vs distinct Citation indicators (P0-1, P0-2)
    const pLeg = document.getElementById("panoLegend");
    pLeg.replaceChildren();
    const leftLeg = document.createElement("div");
    leftLeg.className = "legend-row";
    const exTitle = document.createElement("span");
    exTitle.style.fontWeight = "600"; exTitle.textContent = T.execLegendTitle;
    leftLeg.appendChild(exTitle);
    for (const code of ["finished", "running", "interrupted", "failed_tech"]) {
      appendMarkLegend(leftLeg, executionVisualFor(code));
    }
    const rightLeg = document.createElement("div");
    rightLeg.className = "legend-row";
    const ciTitle = document.createElement("span");
    ciTitle.style.fontWeight = "600"; ciTitle.textContent = T.citLegendTitle;
    rightLeg.appendChild(ciTitle);
    for (const code of ["citable", "citable_restricted", "citation_hold", "mixed", "revoked", "other"]) {
      appendMarkLegend(rightLeg, citationVisualFor(code));
    }
    pLeg.appendChild(leftLeg);
    pLeg.appendChild(rightLeg);
  }

  __APP_BRIDGE__

  let activeView = "roadmap";

  // View 1 state (Roadmap)
  let roadmapData = null;
  let selectedRoadmapNodeId = null;
  let roadmapZoom = 1.0;
  let roadmapFoldSecondary = null; // null = auto (fold when > 16 nodes), boolean once toggled
  const roadmapExpandedFolds = new Set();
  let roadmapUnlinkedOpen = false;
  let roadmapProvOpen = false;
  let roadmapLastViewport = null;
  let roadmapLastFocusId = null;
  let roadmapMainlinePoint = null;
  let roadmapRootPoint = null;
  let roadmapInitialCentered = false;

  // View 2 state (Experiments & Unified Compare)
  let experimentsData = null;
  let expSubMode = "panorama"; // "panorama" | "table"
  let expGroupBy = "route";    // "route" | "dataset" | "citation"
  let expGranularity = null;   // null = auto ("day" | "week" | "month")
  let expSortKey = "recorded_at";
  let expSortAsc = true;
  let inspectedBatchId = null;
  const selectedCompareIds = [];
  let baselineBatchId = null;
  let compareOpen = false;
  let diffOnlyMode = true;
  const expandedCells = new Set();
  let pendingBaselineFocusBid = null;

  // View 3 state (Vertical Timeline Replay)
  let timelineData = null;
  let selectedSeq = null;
  const tlCollapsedSegments = new Set();
  let tlSegmentsInitialized = false;
  let tlNavSeq = null;
  let tlMode = "tasks", tlQuery = "", tlReveal = false;
  let tlMatches = [], tlOverview = true, tlRequest = 0;
  const tlExpanded = new Set();
  let tlMobileDetail = false;
  let tlLeftScrollSaved = 0;
  let tlProvOpen = false;
  const tlJumpHistory = [];

__PANEL_THEME__
  function onToolResult(_sc) {}

  function onLocalConnectionChange(disconnected, detail) {
    const bar = document.getElementById("localReconnectBar");
    const msg = document.getElementById("localReconnectMsg");
    if (!bar || !msg) return;
    if (disconnected) {
      msg.textContent = detail === "stopped"
        ? T.serviceStopped
        : (T.disconnectedHint + (detail ? `(${detail})` : ""));
      bar.classList.remove("hidden");
    } else {
      bar.classList.add("hidden");
      msg.textContent = "";
    }
  }

  function reviewError() {
    return IS_EN ? "Operation failed. Check the service, connection and access permissions."
                 : "操作未完成，请检查服务、连接和访问权限。";
  }

  function showBanner(msg, kind) {
    const el = document.getElementById("statusBanner");
    if (!msg) {
      el.className = "banner";
      el.textContent = "";
      return;
    }
    el.textContent = kind === "err" ? reviewError() : msg;
    el.className = "banner " + (kind || "ok");
  }

  async function callTool(name, args) {
    const res = await postRpc("tools/call", { name, arguments: args || {} });
    if (res && res.isError) throw new Error(IS_EN ? "Check the connection and access permissions." : "请检查连接和访问权限。");
    return res && res.structuredContent ? res.structuredContent : res;
  }

  function executionVisualFor(status) {
    // P0-1: Strict 4-value execution_status mapping; unknown values NEVER fall into finished/success!
    if (status === "finished") return { sym: "●", cls: "pano-sym-ok", label: T.legFinished };
    if (status === "running") return { sym: "◐", cls: "pano-sym-run", label: T.legRunning };
    if (status === "interrupted") return { sym: "Ⅱ", cls: "pano-sym-int", label: T.legInterrupted };
    if (status === "failed_tech") return { sym: "×", cls: "pano-sym-fail", label: T.legFailed };
    return {
      sym: "?",
      cls: "pano-sym-unknown",
      label: `${status || ""}${IS_EN ? " (unrecognized)" : "（未识别）"}`,
    };
  }

  function makeStatusMark(vis) {
    const mark = document.createElement("span");
    mark.className = "pano-sym " + vis.cls;
    mark.textContent = vis.sym;
    mark.setAttribute("aria-label", vis.label);
    mark.title = vis.label;
    return mark;
  }

  function appendMarkLegend(row, vis) {
    const item = document.createElement("span");
    item.className = "legend-item " + vis.cls;
    const symbol = makeStatusMark(vis);
    symbol.setAttribute("aria-hidden", "true");
    item.appendChild(symbol);
    item.appendChild(document.createTextNode(vis.label));
    row.appendChild(item);
  }

  function citationVisualFor(code) {
    const cls = citationCardClass(code);
    const markers = {
      "cit-citable": ["✓", T.legCitable],
      "cit-restricted": ["◇", T.legRestricted],
      "cit-warn": ["△", T.legHold],
      "cit-mixed": ["≋", T.legMixed],
      "cit-danger": ["⊘", T.legRevoked],
      "cit-muted": ["–", T.legUnconfirmed + " / " + vEnum("claim_status", "superseded")],
    };
    const [sym, label] = markers[cls];
    return { cls, sym, label };
  }

  function citationCardClass(code) {
    // P0-2: Distinct visual classes for citable vs citable_restricted vs mixed vs citation_hold vs revoked
    if (code === "citable") return "cit-citable";
    if (code === "citable_restricted") return "cit-restricted";
    if (code === "citation_hold" || code === "mixed_with_hold") return "cit-warn";
    if (code === "mixed") return "cit-mixed";
    if (code === "revoked") return "cit-danger";
    return "cit-muted";
  }

  function pillClassForStatus(status) {
    if (
      status === "citable" || status === "verified" || status === "finished" ||
      status === "active" || status === "closed" ||
      status === "current_baseline" || status === "current_dataset" || status === "current_protocol" ||
      status === "in_use"
    ) return "pill pill-ok";
    if (status === "citable_restricted") return "pill pill-restricted";
    if (status === "interrupted") return "pill pill-int";
    if (status === "mixed") return "pill pill-purple";
    if (status === "frozen" || status === "running") return "pill pill-info";
    if (
      status === "citation_hold" || status === "mixed_with_hold" || status === "superseded" ||
      status === "pending_verify" || status === "open" ||
      status === "partial_dataset_only" || status === "partial_protocol_only" || status === "unconfirmed"
    ) return "pill pill-warn";
    if (status === "revoked" || status === "abandoned" || status === "failed_tech" || status === "verify_failed") return "pill pill-danger";
    return "pill pill-muted";
  }

  function makePill(text, cls) {
    const span = document.createElement("span");
    span.className = cls || "pill";
    span.textContent = text;
    return span;
  }

  function makeSourceButton(ref, customLabel) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn-link";
    if (ref.kind === "evidence") {
      btn.textContent = customLabel || ref.uri || ref.evidence_id;
      btn.onclick = (e) => {
        e.stopPropagation();
        openSourceModal({ evidence_ref: ref.uri || ref.evidence_id });
      };
    } else {
      const label = customLabel || (ref.record_id ? `${ref.filename} (${ref.record_id})` : (ref.filename || ref.doc_id));
      btn.textContent = label;
      btn.onclick = (e) => {
        e.stopPropagation();
        openSourceModal({ doc_id: ref.doc_id, record_id: ref.record_id });
      };
    }
    return btn;
  }

  async function openSourceModal(reqArgs) {
    const modal = document.getElementById("sourceModal");
    const title = document.getElementById("sourceModalTitle");
    const meta = document.getElementById("sourceModalMeta");
    const notice = document.getElementById("sourceModalNotice");
    const body = document.getElementById("sourceModalBody");
    title.textContent = reqArgs.evidence_ref || reqArgs.doc_id || "Source";
    meta.textContent = "";
    notice.className = "banner warn hidden";
    notice.textContent = "";
    body.textContent = T.sourceLoading;
    modal.classList.remove("hidden");
    try {
      const res = await callTool("review_source", reqArgs);
      if (res.kind === "evidence") {
        title.textContent = res.uri || reqArgs.evidence_ref;
        meta.textContent = `SHA-256: ${(res.sha256 || "").slice(0, 16)} · v${res.version || 1} · ${res.availability || ""}`;
        if (res.boundary_notice || res.notice) {
          notice.textContent = [res.boundary_notice, res.notice].filter(Boolean).join(" — ");
          notice.className = "banner warn";
        }
        body.textContent = res.content !== undefined ? res.content : JSON.stringify(res.summary || res, null, 2);
      } else {
        title.textContent = `${res.filename} · ${res.title || ""}`;
        meta.textContent = `doc=${res.doc_id} · rule=${res.write_rule || ""}` + (res.record_id ? ` · record=${res.record_id}` : "");
        body.textContent = res.matched_excerpt || res.content || (res.exists === false ? "(File not present on disk)" : "(Empty)");
      }
    } catch (err) {
      body.textContent = reviewError();
    }
  }

  function closeSourceModal() {
    document.getElementById("sourceModal").classList.add("hidden");
  }

  // =========================================================
  // VIEW 1: FULL-CANVAS 2D SVG ROADMAP
  // =========================================================

  function wrapSvgTitle(text, maxUnits, maxLines) {
    const raw = String(text || "").trim();
    if (!raw) return [""];
    const units = (str) => Array.from(str).reduce((w, c) => w + (c.codePointAt(0) > 255 ? 1.85 : 1), 0);
    const lines = [];
    let cur = "";
    // Keep words together; only split identifiers that cannot fit on one line.
    for (const token of raw.match(/[A-Za-z0-9_-]+|\s+|./gu) || []) {
      for (const part of units(token) > maxUnits ? Array.from(token) : [token]) {
        if (units(cur + part) > maxUnits && cur) {
          if (lines.length + 1 === maxLines) {
            const tail = Array.from(cur.trimEnd());
            while (tail.length && units(tail.join("")) + 1.85 > maxUnits) tail.pop();
            return [...lines, tail.join("").trimEnd() + "…"];
          }
          lines.push(cur.trimEnd());
          cur = "";
        }
        cur += cur ? part : part.trimStart();
      }
    }
    if (cur) lines.push(cur.trimEnd());
    return lines;
  }

  function computeGitGraphLayout(nodes, edges, foldEnabled, expandedFoldParents) {
    const orderedAll = [...nodes].sort((a, b) => {
      const sa = a.ledger_seq === null || a.ledger_seq === undefined ? 999999 : Number(a.ledger_seq);
      const sb = b.ledger_seq === null || b.ledger_seq === undefined ? 999999 : Number(b.ledger_seq);
      return sa - sb;
    });

    const outgoingByFrom = {};
    const incomingByTo = {};
    for (const ed of edges) {
      (outgoingByFrom[ed.from] = outgoingByFrom[ed.from] || []).push(ed);
      (incomingByTo[ed.to] = incomingByTo[ed.to] || []).push(ed);
    }

    // Identify secondary foldable leaf nodes (explicitly parented, non-mainline historical freezes or exploratory leaves)
    const foldableByParent = {};
    const freezeCount = orderedAll.filter((n) => n.kind === "dataset_protocol_freeze").length;
    for (const n of orderedAll) {
      if (n.is_mainline || n.kind === "root_objective" || n.kind === "objective_shift") continue;
      if ((outgoingByFrom[n.id] || []).length > 0) continue;
      const inc = incomingByTo[n.id] || [];
      if (inc.length !== 1) continue;
      const isSecondaryFreeze = n.kind === "dataset_protocol_freeze" && n.baseline_usage_status === "historical_version" && freezeCount > 2;
      const isSecondaryLeafPlan = n.kind === "plan_branch" && n.is_exploratory && n.status !== "abandoned";
      if (isSecondaryFreeze || isSecondaryLeafPlan) {
        const pid = inc[0].from;
        (foldableByParent[pid] = foldableByParent[pid] || []).push(n);
      }
    }

    const totalFoldableCount = Object.values(foldableByParent).reduce((acc, arr) => acc + (arr.length >= 2 ? arr.length : 0), 0);
    const shouldFold = foldEnabled && totalFoldableCount > 0;
    const hiddenNodeIds = new Set();
    const foldPills = [];

    if (shouldFold) {
      for (const [pid, children] of Object.entries(foldableByParent)) {
        if (children.length < 2) continue;
        if (expandedFoldParents && expandedFoldParents.has(pid)) continue;
        for (const ch of children) hiddenNodeIds.add(ch.id);
        foldPills.push({
          id: `fold:${pid}`,
          kind: "fold_pill",
          parentId: pid,
          count: children.length,
          children,
          title: T.foldedBadge(children.length),
          ledger_seq: children[0].ledger_seq,
        });
      }
    }

    const visibleNodes = [
      ...orderedAll.filter((n) => !hiddenNodeIds.has(n.id)),
      ...foldPills,
    ].sort((a, b) => {
      const sa = a.ledger_seq === null || a.ledger_seq === undefined ? 999999 : Number(a.ledger_seq);
      const sb = b.ledger_seq === null || b.ledger_seq === undefined ? 999999 : Number(b.ledger_seq);
      return sa - sb;
    });

    const visibleIdSet = new Set(visibleNodes.map((n) => n.id));
    const visibleEdges = [
      ...edges.filter((e) => visibleIdSet.has(e.from) && visibleIdSet.has(e.to)),
      ...foldPills.map((fp) => ({ from: fp.parentId, to: fp.id, relation: "folded_group", label: "" })),
    ];

    const parentEdgesByTo = {};
    for (const ed of visibleEdges) {
      (parentEdgesByTo[ed.to] = parentEdgesByTo[ed.to] || []).push(ed);
    }

    // Assign signed lanes: 0 = mainline spine, +1 = freeze column.
    // Keep at most 2 left columns (-1, -2) so mainline always sits cleanly in the first desktop viewport;
    // additional routes expand cleanly to the right (+2, +3, ...).
    const laneById = {};
    const usedLanes = new Set([0]);
    let nextLeft = -1;
    let nextRight = 2;

    const allocBranchLane = (preferLeftSide) => {
      if (preferLeftSide && nextLeft >= -2) {
        while (usedLanes.has(nextLeft)) nextLeft--;
        if (nextLeft >= -2) {
          usedLanes.add(nextLeft);
          return nextLeft--;
        }
      }
      while (usedLanes.has(nextRight)) nextRight++;
      usedLanes.add(nextRight);
      return nextRight++;
    };

    for (const n of visibleNodes) {
      if (n.kind === "root_objective" || n.kind === "objective_shift") {
        laneById[n.id] = 0;
      } else if (n.kind === "dataset_protocol_freeze") {
        laneById[n.id] = 1;
        usedLanes.add(1);
      } else if (n.kind === "fold_pill") {
        laneById[n.id] = allocBranchLane(false);
      } else if (n.kind === "plan_branch") {
        const inc = parentEdgesByTo[n.id] || [];
        const supEdge = inc.find((e) => e.relation === "supersedes");
        const derEdge = inc.find((e) => e.relation === "derived_from");
        if (supEdge && laneById[supEdge.from] !== undefined) {
          laneById[n.id] = laneById[supEdge.from];
        } else if (derEdge && laneById[derEdge.from] !== undefined) {
          laneById[n.id] = allocBranchLane(laneById[derEdge.from] < 0);
        } else {
          laneById[n.id] = allocBranchLane(nextLeft >= -1);
        }
      } else {
        laneById[n.id] = allocBranchLane(false);
      }
    }

    const rawLanes = visibleNodes.map((n) => laneById[n.id] || 0);
    const minLane = rawLanes.length > 0 ? Math.min(...rawLanes) : 0;
    const maxLane = rawLanes.length > 0 ? Math.max(...rawLanes) : 0;
    const colById = {};
    for (const n of visibleNodes) colById[n.id] = (laneById[n.id] || 0) - minLane;
    const laneCount = maxLane - minLane + 1;

    // Compact row packing: preserve ledger_seq order, parent row < child row, no same-row same-column clash
    const rowById = {};
    const occupiedOnRow = {};
    let curRow = 0;
    for (let i = 0; i < visibleNodes.length; i++) {
      const n = visibleNodes[i];
      const col = colById[n.id];
      const inc = parentEdgesByTo[n.id] || [];
      let minRow = i === 0 ? 0 : curRow;
      for (const e of inc) {
        if (rowById[e.from] !== undefined) minRow = Math.max(minRow, rowById[e.from] + 1);
      }
      if (n.kind === "objective_shift" && i > 0 && occupiedOnRow[minRow] && occupiedOnRow[minRow].size > 0) {
        minRow = Math.max(minRow, curRow + 1);
      }
      while (occupiedOnRow[minRow] && occupiedOnRow[minRow].has(col)) {
        minRow++;
      }
      rowById[n.id] = minRow;
      if (!occupiedOnRow[minRow]) occupiedOnRow[minRow] = new Set();
      occupiedOnRow[minRow].add(col);
      curRow = minRow;
    }

    const rowCount = visibleNodes.reduce((m, n) => Math.max(m, (rowById[n.id] || 0) + 1), 1);
    return {
      ordered: visibleNodes,
      visibleEdges,
      rowById,
      colById,
      laneById,
      parentEdgesByTo,
      laneCount,
      rowCount,
      totalFoldableCount,
    };
  }

  function svgEl(tag, attrs) {
    const el = document.createElementNS ? document.createElementNS("http://www.w3.org/2000/svg", tag) : document.createElement(tag);
    if (attrs && el.setAttribute) {
      for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    }
    return el;
  }

  function computeHighlightSet(selectedId, edges) {
    if (!selectedId) return null;
    const nodeSet = new Set([selectedId]);
    const edgeSet = new Set();
    // Walk ancestors
    const qUp = [selectedId];
    while (qUp.length > 0) {
      const cur = qUp.shift();
      for (const e of edges) {
        if (e.to === cur) {
          edgeSet.add(e);
          if (!nodeSet.has(e.from)) { nodeSet.add(e.from); qUp.push(e.from); }
        }
      }
    }
    // Walk descendants
    const qDown = [selectedId];
    while (qDown.length > 0) {
      const cur = qDown.shift();
      for (const e of edges) {
        if (e.from === cur) {
          edgeSet.add(e);
          if (!nodeSet.has(e.to)) { nodeSet.add(e.to); qDown.push(e.to); }
        }
      }
    }
    return { nodeSet, edgeSet };
  }

  function saveRoadmapViewport() {
    const wrap = document.getElementById("roadmapGraph");
    if (wrap) roadmapLastViewport = { left: wrap.scrollLeft || 0, top: wrap.scrollTop || 0 };
  }

  function restoreRoadmapViewport() {
    const wrap = document.getElementById("roadmapGraph");
    if (wrap && roadmapLastViewport) {
      wrap.scrollLeft = roadmapLastViewport.left;
      wrap.scrollTop = roadmapLastViewport.top;
    }
  }

  function scrollRoadmapToPoint(pt, xRatio, yRatio) {
    const wrap = document.getElementById("roadmapGraph");
    if (!wrap || !pt) return;
    const vw = wrap.clientWidth || 900;
    const vh = wrap.clientHeight || 460;
    wrap.scrollLeft = Math.max(0, Math.round(pt.x * roadmapZoom - vw * xRatio));
    wrap.scrollTop = Math.max(0, Math.round(pt.y * roadmapZoom - vh * yRatio));
  }

  function scrollRoadmapToMainline() {
    scrollRoadmapToPoint(roadmapMainlinePoint || roadmapRootPoint, 0.36, 0.45);
  }

  function renderRoadmap() {
    if (!roadmapData) return;
    const ml = roadmapData.mainline || {};
    const projBadge = document.getElementById("projectBadge");
    if (ml.project_name) {
      projBadge.textContent = ml.project_name;
      projBadge.classList.remove("hidden");
      document.getElementById("roadmapGraphHeading").textContent = ml.project_name;
    }
    projBadge.title = ml.authority_label || "";

    const open08Wrap = document.getElementById("roadmapOpen08Wrap");
    open08Wrap.replaceChildren();
    if (ml.source_ref) {
      open08Wrap.appendChild(makeSourceButton({ ...ml.source_ref, filename: T.open08 }));
    }

    const handoff = document.getElementById("discussionHandoff");
    handoff.replaceChildren();
    const labels = IS_EN
      ? {pending:"Pending user confirmation", discussing:"Discussing", confirmed:"User confirmed", declined:"Declined"}
      : {pending:"待用户确认", discussing:"讨论中", confirmed:"用户已确认", declined:"未采纳"};
    for (const d of roadmapData.discussions || []) {
      const row = document.createElement("details");
      const title = document.createElement("summary");
      const source = d.source === "agent_proposal" ? (IS_EN ? "AI suggestion" : "AI 建议")
                                                    : (IS_EN ? "Joint discussion" : "共同讨论");
      title.textContent = [source, labels[d.confirmation], d.title,
                           IS_EN ? "No execution authorization" : "不构成执行授权"].join(" · ");
      row.appendChild(title);
      const description = document.createElement("p");
      description.textContent = d.summary;
      row.appendChild(description);
      handoff.appendChild(row);
    }

    const nodes = roadmapData.nodes || [];
    const edges = roadmapData.edges || [];
    const nodeById = {};
    for (const n of nodes) nodeById[n.id] = n;
    for (const p of ((roadmapData.unlinked && roadmapData.unlinked.plans) || [])) nodeById[p.id] = p;

    const foldAuto = roadmapFoldSecondary === null ? nodes.length > 16 : roadmapFoldSecondary;
    const layout = computeGitGraphLayout(nodes, edges, foldAuto, roadmapExpandedFolds);

    const foldBtn = document.getElementById("rmToggleFoldBtn");
    if (layout.totalFoldableCount > 0) {
      foldBtn.classList.remove("hidden");
      const anyFolded = layout.ordered.some((n) => n.kind === "fold_pill");
      foldBtn.textContent = anyFolded ? T.expandSecondary(layout.totalFoldableCount) : T.foldSecondary;
      foldBtn.onclick = () => {
        saveRoadmapViewport();
        if (anyFolded) {
          roadmapFoldSecondary = false;
        } else {
          roadmapFoldSecondary = true;
          roadmapExpandedFolds.clear();
        }
        renderRoadmap();
        restoreRoadmapViewport();
      };
    } else {
      foldBtn.classList.add("hidden");
    }

    document.getElementById("rmZoomLabel").textContent = `${Math.round(roadmapZoom * 100)}%`;

    const hasDetail = Boolean(selectedRoadmapNodeId && nodeById[selectedRoadmapNodeId]);
    document.getElementById("roadmapLayout").classList.toggle("has-detail", hasDetail);
    const detailBox = document.getElementById("roadmapDetail");
    detailBox.classList.toggle("hidden", !hasDetail);

    const graphHost = document.getElementById("roadmapGraph");
    const prevScroll = { left: graphHost.scrollLeft || 0, top: graphHost.scrollTop || 0 };
    graphHost.replaceChildren();

    const colStep = 226;
    const rowStep = 84;
    const padX = 40;
    const padY = 44;
    const boxW = 176;
    const boxH = 44;
    const rawW = Math.max(760, padX + (layout.laneCount - 1) * colStep + boxW + 64);
    const rawH = Math.max(360, padY + (layout.rowCount - 1) * rowStep + 64);
    const scaledW = Math.round(rawW * roadmapZoom);
    const scaledH = Math.round(rawH * roadmapZoom);

    const svg = svgEl("svg", {
      width: scaledW,
      height: scaledH,
      viewBox: `0 0 ${rawW} ${rawH}`,
      class: "roadmap-svg",
      role: "img",
      "aria-label": ml.project_name || T.graphHeading,
    });

    const posById = {};
    const colRowsMap = {};
    for (const n of layout.ordered) {
      const col = layout.colById[n.id] || 0;
      const row = layout.rowById[n.id] || 0;
      posById[n.id] = { x: padX + col * colStep, y: padY + row * rowStep, col, row };
      (colRowsMap[col] = colRowsMap[col] || []).push(row);
    }

    // Track mainline root & tip for initial framing and "Back to Mainline" button
    const rootNode = layout.ordered.find((n) => n.kind === "root_objective") || layout.ordered[0];
    const mlNodes = layout.ordered.filter((n) => n.is_mainline || n.kind === "root_objective");
    const mlTip = mlNodes.length > 0 ? mlNodes[mlNodes.length - 1] : rootNode;
    roadmapRootPoint = rootNode ? posById[rootNode.id] : { x: padX, y: padY };
    roadmapMainlinePoint = mlTip ? posById[mlTip.id] : roadmapRootPoint;

    const hl = computeHighlightSet(selectedRoadmapNodeId, layout.visibleEdges);

    // 1. Draw explicit edges FIRST (connectors terminate at circle centers, routed in clear row gaps)
    for (const ed of layout.visibleEdges) {
      const p1 = posById[ed.from];
      const p2 = posById[ed.to];
      if (!p1 || !p2) continue;
      const srcN = nodeById[ed.from];
      const dstN = nodeById[ed.to];
      const isMainEdge = (ed.relation === "objective_shift") ||
        Boolean(srcN && dstN && (srcN.kind === "root_objective" || srcN.kind === "objective_shift") && dstN.kind === "objective_shift");
      const isSupersedes = ed.relation === "supersedes";

      let dStr;
      if (p1.x === p2.x) {
        // Check if another node sits on the same column strictly between p1.row and p2.row
        const blockers = (colRowsMap[p1.col] || []).filter((r) => r > p1.row && r < p2.row);
        if (blockers.length > 0) {
          const gx = p1.x - 18;
          dStr = `M ${p1.x} ${p1.y} Q ${gx} ${p1.y + 12} ${gx} ${p1.y + 24} V ${p2.y - 24} Q ${gx} ${p2.y - 12} ${p2.x} ${p2.y}`;
        } else {
          dStr = `M ${p1.x} ${p1.y} L ${p2.x} ${p2.y}`;
        }
      } else {
        const dir = p2.x > p1.x ? 1 : -1;
        const r = 14;
        const midY = p2.y - rowStep * 0.46;
        dStr = `M ${p1.x} ${p1.y} V ${midY - r} Q ${p1.x} ${midY} ${p1.x + dir * r} ${midY} H ${p2.x - dir * r} Q ${p2.x} ${midY} ${p2.x} ${midY + r} V ${p2.y}`;
      }

      let stroke = "var(--history)";
      if (dstN && dstN.status === "abandoned") stroke = "var(--stopped)";
      else if (isSupersedes) stroke = "var(--pivot)";
      else if (isMainEdge || (dstN && dstN.is_mainline)) stroke = "var(--current)";

      const isEdgeDim = hl && !hl.edgeSet.has(ed);
      const isEdgeHl = hl && hl.edgeSet.has(ed);
      const attrs = {
        d: dStr,
        fill: "none",
        stroke,
        "stroke-width": isMainEdge ? "3.6" : (isEdgeHl ? "2.8" : "2"),
        "stroke-linecap": "round",
        "stroke-opacity": isMainEdge ? "0.95" : "0.82",
        class: "rm-edge" + (isEdgeDim ? " is-dimmed" : "") + (isEdgeHl ? " is-highlighted" : ""),
      };
      if (isSupersedes) attrs["stroke-dasharray"] = "6 4";
      svg.appendChild(svgEl("path", attrs));
    }

    // 2. Draw node markers & compact adjacent title boxes (max 2 lines, no clutter)
    let focusTargetEl = null;
    for (const n of layout.ordered) {
      const pos = posById[n.id];
      const isSel = n.id === selectedRoadmapNodeId;
      const isDim = hl && !hl.nodeSet.has(n.id);

      const g = svgEl("g", {
        transform: `translate(${pos.x} ${pos.y})`,
        "aria-pressed": String(isSel),
        class: "rm-node-group" + (isSel ? " is-selected" : "") + (isDim ? " is-dimmed" : ""),
        tabindex: "0",
        role: "button",
        "aria-label": n.title,
        "data-node-id": n.id,
      });

      const titleTag = svgEl("title", {});
      const statusHint = n.baseline_usage_label || n.status_label || "";
      titleTag.textContent = statusHint ? `${n.title} — ${statusHint}` : n.title;
      g.appendChild(titleTag);

      if (n.kind === "fold_pill") {
        g.appendChild(svgEl("circle", { r: 7, fill: "#21262d", stroke: "#8b949e", "stroke-width": "2" }));
        g.appendChild(svgEl("rect", {
          x: 16, y: -17, width: 150, height: 34, rx: 17,
          "stroke-dasharray": "4 3", class: "rm-box",
        }));
        const tx = svgEl("text", { x: 30, y: 5, "font-size": "12.5", "font-weight": "600" });
        tx.textContent = n.title + " ▾";
        g.appendChild(tx);
        const expandFn = () => {
          saveRoadmapViewport();
          roadmapExpandedFolds.add(n.parentId);
          renderRoadmap();
          restoreRoadmapViewport();
        };
        g.onclick = expandFn;
        g.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); expandFn(); } };
        svg.appendChild(g);
        continue;
      }

      // Node shape by semantics: Pivot=Diamond, Stopped=Red Cross Circle, Current=Double Ring, Historical/Superseded=Muted Hollow
      const isCurrentTip = Boolean(
        n.is_mainline && (
          n.kind === "plan_branch" ||
          (n.kind === "dataset_protocol_freeze" && n.is_mainline) ||
          (n.kind === "objective_shift" && n.is_mainline) ||
          (n.kind === "root_objective" && n.is_mainline)
        )
      );
      const isHistoricalFreeze = n.kind === "dataset_protocol_freeze" && !n.is_mainline;
      const isPartialFreeze = n.kind === "dataset_protocol_freeze" &&
        (n.baseline_usage_status === "partial_dataset_only" || n.baseline_usage_status === "partial_protocol_only");

      const canvas = "var(--color-background-primary)";
      if (n.kind === "objective_shift") {
        g.appendChild(svgEl("polygon", {
          points: "0,-12 12,0 0,12 -12,0",
          fill: "var(--pivot)", stroke: canvas, "stroke-width": "2.5",
        }));
      } else if (n.status === "abandoned") {
        g.appendChild(svgEl("circle", { r: 10, fill: "var(--stopped)", stroke: canvas, "stroke-width": "2.5" }));
        g.appendChild(svgEl("path", {
          d: "M -4 -4 L 4 4 M -4 4 L 4 -4",
          stroke: canvas, "stroke-width": "2", "stroke-linecap": "round",
        }));
      } else if (isCurrentTip) {
        g.appendChild(svgEl("circle", { r: 12.5, fill: canvas, stroke: "var(--current)", "stroke-width": "2.5" }));
        g.appendChild(svgEl("circle", { r: 6.5, fill: "var(--current)" }));
      } else if (isPartialFreeze) {
        g.appendChild(svgEl("circle", { r: 9.5, fill: canvas, stroke: "var(--pivot)", "stroke-width": "2.5" }));
        g.appendChild(svgEl("circle", { r: 4, fill: "var(--pivot)" }));
      } else if (isHistoricalFreeze || n.status === "superseded") {
        g.appendChild(svgEl("circle", { r: 8.5, fill: canvas, stroke: "var(--history)", "stroke-width": "2.2" }));
      } else {
        g.appendChild(svgEl("circle", { r: 8.5, fill: "var(--record)", stroke: canvas, "stroke-width": "2.5" }));
      }

      const lines = wrapSvgTitle(n.title, 20, 2);
      const curBoxH = lines.length > 1 ? 48 : 38;
      const boxY = -curBoxH / 2;
      g.appendChild(svgEl("rect", {
        x: 18, y: boxY, width: boxW, height: curBoxH, rx: 7,
        "stroke-width": "1.3", class: "rm-box",
      }));

      const textEl = svgEl("text", {
        x: 28,
        y: lines.length > 1 ? -4 : 5,
        "font-size": "13",
        "font-weight": isCurrentTip || n.kind === "objective_shift" ? "600" : "500",
      });
      if (lines.length === 1) {
        textEl.textContent = lines[0];
      } else {
        lines.forEach((ln, idx) => {
          const ts = svgEl("tspan", { x: 28, dy: idx === 0 ? "0" : "16" });
          ts.textContent = ln;
          textEl.appendChild(ts);
        });
      }
      g.appendChild(textEl);

      const selectFn = () => {
        saveRoadmapViewport();
        if (selectedRoadmapNodeId === n.id) {
          roadmapLastFocusId = n.id;
          selectedRoadmapNodeId = null;
          renderRoadmap();
          restoreRoadmapViewport();
        } else {
          roadmapLastFocusId = n.id;
          selectedRoadmapNodeId = n.id;
          renderRoadmap();
          // Ensure selected node is clearly visible in the narrowed canvas
          scrollRoadmapToPoint(posById[n.id], 0.28, 0.38);
        }
      };
      g.onclick = selectFn;
      g.onkeydown = (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectFn(); }
      };
      svg.appendChild(g);
      if (roadmapLastFocusId === n.id) focusTargetEl = g;
    }

    graphHost.appendChild(svg);
    if (!roadmapInitialCentered && roadmapRootPoint) {
      roadmapInitialCentered = true;
      scrollRoadmapToPoint(roadmapRootPoint, 0.36, 0.14);
    } else {
      graphHost.scrollLeft = prevScroll.left;
      graphHost.scrollTop = prevScroll.top;
    }

    // Unlinked bar at bottom of roadmap panel
    const unl = roadmapData.unlinked || {};
    const unlPlans = unl.plans || [];
    const unlBatches = unl.batches || [];
    const unlFails = unl.failures || [];
    const unlCount = unlPlans.length + unlBatches.length + unlFails.length;
    const unlSec = document.getElementById("unlinkedSection");
    const footHint = document.getElementById("roadmapFootHint");
    unlSec.classList.toggle("hidden", unlCount === 0);
    footHint.classList.toggle("hidden", unlCount > 0);
    if (unlCount > 0) {
      const toggleBtn = document.getElementById("unlinkedToggleBtn");
      toggleBtn.textContent = T.unlinkedCount(unlCount, roadmapUnlinkedOpen);
      document.getElementById("unlinkedBody").classList.toggle("hidden", !roadmapUnlinkedOpen);
      document.getElementById("unlinkedNotice").textContent = unl.notice || "";
      const unlList = document.getElementById("unlinkedList");
      unlList.replaceChildren();
      for (const p of unlPlans) {
        const r = document.createElement("button");
        r.type = "button";
        r.className = "unlinked-row" + (selectedRoadmapNodeId === p.id ? " selected" : "");
        const left = document.createElement("span");
        left.textContent = `${p.title} (${p.plan_id})`;
        r.appendChild(left);
        r.appendChild(makePill(p.status_label || p.status, "pill pill-muted"));
        r.onclick = () => {
          saveRoadmapViewport();
          selectedRoadmapNodeId = (selectedRoadmapNodeId === p.id) ? null : p.id;
          renderRoadmap();
          restoreRoadmapViewport();
        };
        unlList.appendChild(r);
      }
      for (const b of unlBatches) {
        const r = document.createElement("div");
        r.className = "unlinked-row";
        r.textContent = `${b.batch_id} (${b.plan_id}) · ${b.execution_label} / ${b.verification_label}`;
        unlList.appendChild(r);
      }
      for (const f of unlFails) {
        const r = document.createElement("div");
        r.className = "unlinked-row";
        r.textContent = `[${f.failure_kind_label}] ${f.summary}`;
        unlList.appendChild(r);
      }
    }

    if (hasDetail) {
      renderRoadmapDetail(nodeById[selectedRoadmapNodeId]);
    } else if (focusTargetEl && typeof focusTargetEl.focus === "function") {
      try { focusTargetEl.focus({ preventScroll: true }); } catch (_e) {}
    }
  }

  function renderRoadmapDetail(n) {
    const box = document.getElementById("roadmapDetail");
    box.replaceChildren();

    const head = document.createElement("div");
    head.className = "drawer-head";
    const hLeft = document.createElement("div");
    const h = document.createElement("h3");
    h.style.margin = "0 0 6px";
    h.textContent = n.title;
    hLeft.appendChild(h);

    const pillWrap = document.createElement("div");
    pillWrap.style.display = "flex"; pillWrap.style.flexWrap = "wrap"; pillWrap.style.gap = "6px";
    if (n.kind === "dataset_protocol_freeze") {
      // Strictly separate baseline usage vs decision validity!
      pillWrap.appendChild(makePill(
        `${T.baselineUsage}: ${n.baseline_usage_label || n.status_label}`,
        pillClassForStatus(n.baseline_usage_status || "unconfirmed")
      ));
      pillWrap.appendChild(makePill(
        `${T.decisionValidity}: ${n.decision_status_label || n.status}`,
        pillClassForStatus(n.decision_status || n.status)
      ));
    } else {
      pillWrap.appendChild(makePill(n.status_label || n.status || "", pillClassForStatus(n.status)));
    }
    hLeft.appendChild(pillWrap);
    head.appendChild(hLeft);

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn-sm";
    closeBtn.textContent = "× " + T.close;
    closeBtn.onclick = () => {
      saveRoadmapViewport();
      roadmapLastFocusId = selectedRoadmapNodeId;
      selectedRoadmapNodeId = null;
      renderRoadmap();
      restoreRoadmapViewport();
    };
    head.appendChild(closeBtn);
    box.appendChild(head);

    const kv = document.createElement("div");
    kv.className = "detail-kv";
    const FL = T.fieldLabels;
    const addLine = (k, v, badgeText, badgeCls) => {
      const ln = document.createElement("div");
      ln.className = "detail-line";
      const ke = document.createElement("span"); ke.className = "detail-k"; ke.textContent = k;
      const ve = document.createElement("span"); ve.className = "detail-v";
      ve.textContent = v || T.notRecorded;
      if (!v) ve.classList.add("cell-missing");
      if (badgeText) {
        ve.appendChild(document.createTextNode(" "));
        ve.appendChild(makePill(badgeText, badgeCls));
      }
      ln.appendChild(ke); ln.appendChild(ve);
      kv.appendChild(ln);
    };

    if (n.kind === "dataset_protocol_freeze") {
      const d = n.details || {};
      const stateBadge = (st) => {
        if (st === "in_use") return [T.inUseTag, "pill pill-ok"];
        if (st === "historical") return [T.historicalTag, "pill pill-muted"];
        if (st === "unconfirmed") return [T.unconfirmedTag, "pill pill-warn"];
        return [null, null];
      };
      if (d.dataset_ref) {
        const [bt, bc] = stateBadge(n.dataset_usage_state);
        addLine(FL.dataset_ref, d.dataset_ref, bt, bc);
      }
      if (d.protocol_ref) {
        const [bt, bc] = stateBadge(n.protocol_usage_state);
        addLine(FL.protocol_ref, d.protocol_ref, bt, bc);
      }
      addLine(FL.summary, d.summary || "");
    } else if (n.kind === "objective_shift") {
      const d = n.details || {};
      if (d.previous_objective) addLine(FL.previous_objective, d.previous_objective);
      if (d.objective_summary) addLine(FL.objective_summary, d.objective_summary);
      if (d.previous_plan) addLine(FL.previous_plan, d.previous_plan);
      if (d.plan_summary) addLine(FL.plan_summary, d.plan_summary);
      addLine(FL.summary, d.summary || "");
    } else if (n.kind === "root_objective") {
      const d = n.details || {};
      addLine(FL.initial_objective, d.initial_objective || "");
      addLine(FL.initial_plan, d.initial_plan || "");
    } else {
      if (n.supersedes_plan_id) {
        addLine(T.supersedesPlan, n.supersedes_plan_title ? `${n.supersedes_plan_title} (${n.supersedes_plan_id})` : n.supersedes_plan_id);
      }
      if (n.approval_context_objective_title) {
        addLine(T.approvalContext, n.approval_context_objective_title);
      }
      if (n.dataset_ref) addLine(FL.dataset_ref, n.dataset_ref);
      if (n.protocol_ref) addLine(FL.protocol_ref, n.protocol_ref);
      if (n.summary) addLine(FL.summary, n.summary);
      if (n.abandon_reason) addLine(FL.abandon_reason, n.abandon_reason);
      if (n.notes) addLine(FL.notes, n.notes);
      if (!n.summary && !n.abandon_reason && !n.notes) addLine(FL.summary, "");
    }
    box.appendChild(kv);

    if (Array.isArray(n.batches) && n.batches.length > 0) {
      const bh = document.createElement("h3");
      bh.style.marginTop = "12px"; bh.textContent = `${T.batchesLabel} (${n.batches.length})`;
      box.appendChild(bh);
      for (const b of n.batches) {
        const it = document.createElement("div");
        it.className = "sub-list-item";
        const top = document.createElement("div");
        top.style.display = "flex"; top.style.gap = "6px"; top.style.flexWrap = "wrap"; top.style.alignItems = "center";
        const nm = document.createElement("strong"); nm.textContent = b.batch_id;
        top.appendChild(nm);
        top.appendChild(makePill(b.execution_label, pillClassForStatus(b.execution_status)));
        top.appendChild(makePill(b.verification_label, pillClassForStatus(b.verification_status)));
        it.appendChild(top);
        const sm = document.createElement("div");
        sm.className = "muted mono"; sm.style.marginTop = "4px";
        sm.textContent = IS_EN
          ? `Config ${b.config_version} · ${b.claim_count} claims · ${b.citable_count} citable · ${b.hold_count} on hold`
          : `配置 ${b.config_version} · ${b.claim_count} 项结论 · ${b.citable_count} 项可引用 · ${b.hold_count} 项暂缓`;
        it.appendChild(sm);
        box.appendChild(it);
      }
    }

    if (Array.isArray(n.failures) && n.failures.length > 0) {
      const fh = document.createElement("h3");
      fh.style.marginTop = "12px"; fh.textContent = T.failuresLabel;
      box.appendChild(fh);
      for (const f of n.failures) {
        const it = document.createElement("div");
        it.className = "sub-list-item";
        it.appendChild(makePill(f.failure_kind_label, "pill pill-danger"));
        const sp = document.createElement("span");
        sp.style.marginLeft = "6px"; sp.textContent = f.summary;
        it.appendChild(sp);
        box.appendChild(it);
      }
    }

    // Collapsible Provenance section (ledger_seq, timestamp, decision_id, receipt_id, source buttons)
    const prov = document.createElement("div");
    prov.className = "prov-box";
    const pToggle = document.createElement("button");
    pToggle.type = "button"; pToggle.className = "prov-toggle";
    pToggle.textContent = (roadmapProvOpen ? "▾ " : "▸ ") + T.sourceRefs;
    const pBody = document.createElement("div");
    pBody.className = roadmapProvOpen ? "" : "hidden";
    pBody.style.marginTop = "6px";
    pToggle.onclick = () => {
      roadmapProvOpen = !roadmapProvOpen;
      pToggle.textContent = (roadmapProvOpen ? "▾ " : "▸ ") + T.sourceRefs;
      pBody.classList.toggle("hidden", !roadmapProvOpen);
    };
    prov.appendChild(pToggle);

    const pKv = document.createElement("div");
    pKv.className = "detail-kv";
    const provPairs = [];
    if (n.ledger_seq !== null && n.ledger_seq !== undefined) provPairs.push([FL.ledger_seq, `#${n.ledger_seq}`]);
    if (n.occurred_at) provPairs.push([FL.occurred_at, fmtDateTime(n.occurred_at)]);
    if (n.decision_id) provPairs.push([FL.decision_id, n.decision_id]);
    if (n.receipt_id) provPairs.push([FL.receipt_id, n.receipt_id]);
    if (n.grant_scope) provPairs.push([FL.grant_scope, n.grant_scope]);
    if (n.details && n.details.actor) provPairs.push([FL.actor, n.details.actor]);
    for (const [pk, pv] of provPairs) {
      const ln = document.createElement("div");
      ln.className = "detail-line";
      const ke = document.createElement("span"); ke.className = "detail-k"; ke.textContent = pk;
      const ve = document.createElement("span"); ve.className = "detail-v mono"; ve.textContent = pv;
      ln.appendChild(ke); ln.appendChild(ve);
      pKv.appendChild(ln);
    }
    if (provPairs.length > 0) pBody.appendChild(pKv);
    if (Array.isArray(n.source_refs) && n.source_refs.length > 0) {
      const refRow = document.createElement("div");
      refRow.className = "ref-row";
      for (const r of n.source_refs) refRow.appendChild(makeSourceButton(r));
      pBody.appendChild(refRow);
    }
    prov.appendChild(pBody);
    box.appendChild(prov);
  }

  // =========================================================
  // VIEW 2: TRUE TIME-AXIS PANORAMA + TABLE + UNIFIED COMPARE
  // =========================================================

  function populateFilterSelect(selId, defaultLabel, items, valueKey, labelKey, currentVal) {
    const sel = document.getElementById(selId);
    sel.replaceChildren();
    const def = document.createElement("option");
    def.value = ""; def.textContent = defaultLabel;
    sel.appendChild(def);
    for (const it of items || []) {
      const opt = document.createElement("option");
      opt.value = it[valueKey]; opt.textContent = it[labelKey];
      if (opt.value === currentVal) opt.selected = true;
      sel.appendChild(opt);
    }
  }

  function toggleCompareId(bid) {
    const idx = selectedCompareIds.indexOf(bid);
    if (idx >= 0) {
      selectedCompareIds.splice(idx, 1);
      if (baselineBatchId === bid) baselineBatchId = selectedCompareIds[0] || null;
      if (selectedCompareIds.length < 2) compareOpen = false;
    } else {
      selectedCompareIds.push(bid);
      if (!baselineBatchId) baselineBatchId = bid;
    }
  }

  function parseUtcDate(iso) {
    const d = fmtDateShort(iso);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(d)) return null;
    const parts = d.split("-").map(Number);
    const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
    if (dt.getUTCFullYear() !== parts[0] || dt.getUTCMonth() !== parts[1] - 1 || dt.getUTCDate() !== parts[2]) return null;
    return dt;
  }

  function fmtUtcYMD(dt) {
    const y = dt.getUTCFullYear();
    const m = String(dt.getUTCMonth() + 1).padStart(2, "0");
    const d = String(dt.getUTCDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }

  function mondayOf(dt) {
    const copy = new Date(dt.getTime());
    const day = copy.getUTCDay(); // 0=Sun..6=Sat
    const diff = (day === 0 ? -6 : 1 - day);
    copy.setUTCDate(copy.getUTCDate() + diff);
    return copy;
  }

  function buildTimeAxisColumns(runs, granularity) {
    let minDt = null;
    let maxDt = null;
    let hasUnknown = false;

    for (const r of runs) {
      const dt = parseUtcDate(r.recorded_at);
      if (!dt) { hasUnknown = true; continue; }
      if (!minDt || dt < minDt) minDt = dt;
      if (!maxDt || dt > maxDt) maxDt = dt;
    }

    const cols = [];
    if (minDt && maxDt) {
      if (granularity === "month") {
        let y = minDt.getUTCFullYear();
        let m = minDt.getUTCMonth();
        const endY = maxDt.getUTCFullYear();
        const endM = maxDt.getUTCMonth();
        const multiYear = y !== endY;
        const enMonths = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
        let first = true;
        while (y < endY || (y === endY && m <= endM)) {
          const key = `${y}-${String(m + 1).padStart(2, "0")}`;
          const showYear = first || m === 0 || (multiYear && m === 0);
          const lbl = IS_EN
            ? (showYear ? `${enMonths[m]} ${y}` : enMonths[m])
            : (showYear ? `${y}年${m + 1}月` : `${m + 1}月`);
          cols.push({ key, label: lbl, isUnknown: false });
          first = false;
          m++;
          if (m > 11) { m = 0; y++; }
        }
      } else if (granularity === "week") {
        let cur = mondayOf(minDt);
        const endMon = mondayOf(maxDt);
        let prevYear = null;
        while (cur <= endMon) {
          const sun = new Date(cur.getTime());
          sun.setUTCDate(sun.getUTCDate() + 6);
          const key = fmtUtcYMD(cur);
          const y1 = cur.getUTCFullYear();
          const p1 = `${String(cur.getUTCMonth() + 1).padStart(2, "0")}/${String(cur.getUTCDate()).padStart(2, "0")}`;
          const p2 = `${String(sun.getUTCMonth() + 1).padStart(2, "0")}/${String(sun.getUTCDate()).padStart(2, "0")}`;
          const lbl = prevYear !== y1 ? `${y1} ${p1}–${p2}` : `${p1}–${p2}`;
          cols.push({ key, label: lbl, isUnknown: false });
          prevYear = y1;
          cur = new Date(cur.getTime());
          cur.setUTCDate(cur.getUTCDate() + 7);
        }
      } else {
        // Day granularity: consecutive calendar days
        let cur = new Date(minDt.getTime());
        let prevYear = null;
        while (cur <= maxDt) {
          const key = fmtUtcYMD(cur);
          const y1 = cur.getUTCFullYear();
          const md = `${String(cur.getUTCMonth() + 1).padStart(2, "0")}-${String(cur.getUTCDate()).padStart(2, "0")}`;
          const lbl = prevYear !== y1 ? `${y1}-${md}` : md;
          cols.push({ key, label: lbl, isUnknown: false });
          prevYear = y1;
          cur = new Date(cur.getTime());
          cur.setUTCDate(cur.getUTCDate() + 1);
        }
      }
    }

    if (hasUnknown) {
      cols.push({ key: "__unknown__", label: T.unknownTime, isUnknown: true });
    }
    return cols;
  }

  function bucketKeyForRun(run, granularity) {
    const dt = parseUtcDate(run.recorded_at);
    if (!dt) return "__unknown__";
    if (granularity === "month") {
      return `${dt.getUTCFullYear()}-${String(dt.getUTCMonth() + 1).padStart(2, "0")}`;
    }
    if (granularity === "week") {
      return fmtUtcYMD(mondayOf(dt));
    }
    return fmtUtcYMD(dt);
  }

  function pickAutoGranularity(runs) {
    let minDt = null, maxDt = null;
    for (const r of runs) {
      const dt = parseUtcDate(r.recorded_at);
      if (!dt) continue;
      if (!minDt || dt < minDt) minDt = dt;
      if (!maxDt || dt > maxDt) maxDt = dt;
    }
    if (!minDt || !maxDt) return "month";
    const spanDays = Math.round((maxDt - minDt) / 86400000);
    if (spanDays <= 14) return "day";
    if (spanDays <= 65) return "week";
    return "month";
  }

  function laneKeyAndLabel(run) {
    if (expGroupBy === "dataset") {
      return run.dataset_ref
        ? { key: "ds:" + run.dataset_ref, label: run.dataset_ref, unlinked: false }
        : { key: "ds:missing", label: T.notRecorded, unlinked: true };
    }
    if (expGroupBy === "citation") {
      return { key: "cit:" + run.citation_summary_code, label: run.citation_summary_label, unlinked: false };
    }
    if (run.is_unlinked_route) {
      return { key: "route:__unlinked__", label: T.unlinkedLane, unlinked: true };
    }
    return { key: "route:" + run.plan_id, label: run.plan_title || run.plan_id, unlinked: false };
  }

  function renderSelectionTray(visibleRunIds) {
    const chips = document.getElementById("selectionChips");
    chips.replaceChildren();
    const clearBtn = document.getElementById("clearCompareBtn");
    const startBtn = document.getElementById("startCompareBtn");

    if (selectedCompareIds.length === 0) {
      const m = document.createElement("span");
      m.className = "muted";
      m.style.fontSize = "12px";
      m.textContent = T.noneSelected;
      chips.appendChild(m);
    } else {
      const hiddenCount = selectedCompareIds.filter((id) => !visibleRunIds.has(id)).length;
      const lbl = document.createElement("span");
      lbl.style.fontSize = "12px"; lbl.style.fontWeight = "600";
      lbl.textContent = T.selectedLabel(selectedCompareIds.length);
      chips.appendChild(lbl);
      if (hiddenCount > 0) {
        const hm = document.createElement("span");
        hm.className = "pill pill-warn";
        hm.textContent = T.hiddenSelected(hiddenCount);
        chips.appendChild(hm);
      }
      for (const bid of selectedCompareIds) {
        const isHidden = !visibleRunIds.has(bid);
        const chip = document.createElement("span");
        chip.className = "sel-chip" + (isHidden ? " is-hidden-run" : "");
        chip.appendChild(document.createTextNode(isHidden ? `${bid} (${T.hiddenChipTag})` : bid));
        const x = document.createElement("button");
        x.type = "button"; x.className = "sel-chip-x"; x.textContent = "×";
        x.setAttribute("aria-label", `Remove ${bid}`);
        x.onclick = async () => {
          toggleCompareId(bid);
          await loadExperiments();
        };
        chip.appendChild(x);
        chips.appendChild(chip);
      }
    }
    clearBtn.classList.toggle("hidden", selectedCompareIds.length === 0);
    startBtn.disabled = selectedCompareIds.length < 2;
  }

  function renderExperiments() {
    if (!experimentsData) return;
    const facets = experimentsData.facets || {};
    const runs = experimentsData.runs || [];
    const hasAnyDataset = runs.some((r) => Boolean(r.dataset_ref));
    const grpSel = document.getElementById("groupBySelect");
    if (!hasAnyDataset && expGroupBy === "dataset") expGroupBy = "route";
    grpSel.replaceChildren();
    const grpOpts = hasAnyDataset
      ? [["route", T.groupByRoute], ["dataset", T.groupByDataset], ["citation", T.groupByCitation]]
      : [["route", T.groupByRoute], ["citation", T.groupByCitation]];
    for (const [v, lbl] of grpOpts) {
      const opt = document.createElement("option");
      opt.value = v; opt.textContent = lbl;
      if (v === expGroupBy) opt.selected = true;
      grpSel.appendChild(opt);
    }
    populateFilterSelect("filterPlan", T.allPlans, facets.plans, "plan_id", "title", document.getElementById("filterPlan").value);
    populateFilterSelect("filterExec", T.allExec, facets.execution_statuses, "value", "label", document.getElementById("filterExec").value);
    populateFilterSelect("filterClaim", T.allClaims, facets.claim_statuses, "value", "label", document.getElementById("filterClaim").value);
    if (expGranularity === null) {
      expGranularity = pickAutoGranularity(runs);
    }

    document.getElementById("granDay").classList.toggle("active", expGranularity === "day");
    document.getElementById("granWeek").classList.toggle("active", expGranularity === "week");
    document.getElementById("granMonth").classList.toggle("active", expGranularity === "month");
    document.getElementById("granularityTabs").classList.toggle("hidden", expSubMode !== "panorama");
    document.getElementById("expModePanorama").classList.toggle("active", expSubMode === "panorama");
    document.getElementById("expModeTable").classList.toggle("active", expSubMode === "table");
    document.getElementById("panoLegend").classList.toggle("hidden", expSubMode !== "panorama");

    const byId = {};
    const visibleRunIds = new Set();
    for (const r of runs) { byId[r.batch_id] = r; visibleRunIds.add(r.batch_id); }

    const hasDetail = Boolean(inspectedBatchId && byId[inspectedBatchId]);
    document.getElementById("expWorkspace").classList.toggle("has-detail", hasDetail);
    document.getElementById("expDetailDrawer").classList.toggle("hidden", !hasDetail);
    if (hasDetail) renderExpDetailDrawer(byId[inspectedBatchId]);

    const listEl = document.getElementById("experimentsList");
    listEl.replaceChildren();

    if (runs.length === 0) {
      const emp = document.createElement("div");
      emp.className = "empty";
      emp.textContent = T.noRuns;
      listEl.appendChild(emp);
    } else if (expSubMode === "panorama") {
      renderPanoramaGrid(listEl, runs);
    } else {
      renderExperimentsTable(listEl, runs);
    }

    renderSelectionTray(visibleRunIds);
    if (compareOpen && experimentsData.comparison) {
      renderComparison(experimentsData.comparison);
    } else if (!compareOpen) {
      document.getElementById("comparisonPanel").classList.add("hidden");
    }
  }

  function formatConditionWithSource(r, kind) {
    const src = kind === "dataset" ? r.dataset_source : r.protocol_source;
    const act = kind === "dataset" ? r.actual_dataset_ref : r.actual_protocol_ref;
    const des = kind === "dataset" ? r.design_dataset_ref : r.design_protocol_ref;
    const diff = kind === "dataset" ? r.dataset_differs_from_design : r.protocol_differs_from_design;
    if (src === "batch") {
      if (diff) return `${T.batchRecordLabel}: ${act} / ${T.planRecordLabel}: ${des}`;
      return act || T.notRecorded;
    }
    if (src === "plan") {
      return IS_EN
        ? `${des} (${T.planRecordLabel}; not recorded on batch)`
        : `${des}（${T.planRecordLabel}，批次未记录）`;
    }
    return T.notRecorded;
  }

  function makePanoRunCard(r) {
    const isSel = selectedCompareIds.includes(r.batch_id);
    const isInsp = inspectedBatchId === r.batch_id;
    const card = document.createElement("div");
    card.className = "pano-card" + (isSel ? " selected" : "") + (isInsp ? " inspected" : "");
    card.tabIndex = 0;

    const exVis = executionVisualFor(r.execution_status);
    const breakdownHint = (r.citation_breakdown || []).map((b) => `${b.label}×${b.count}`).join(" · ");
    const metricHint = (r.claims || []).map((cl) => `${cl.metric_name}: ${cl.value_text} (${cl.status_label})`).join("\n");
    card.title = `${r.batch_id}${r.run_name ? " · " + r.run_name : ""}\n${fmtDateTime(r.recorded_at) || T.unknownTime}\n${r.execution_label || exVis.label} / ${r.verification_label} / ${breakdownHint || r.citation_summary_label}` + (metricHint ? `\n${metricHint}` : "");

    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.className = "pano-check";
    cb.checked = isSel;
    cb.setAttribute("aria-label", r.batch_id);
    cb.onclick = (e) => { e.stopPropagation(); };
    cb.onchange = async () => {
      toggleCompareId(r.batch_id);
      await loadExperiments();
    };
    card.appendChild(cb);

    const body = document.createElement("div");
    body.className = "pano-card-body";

    const top = document.createElement("div");
    top.className = "pano-card-top";
    top.appendChild(makeStatusMark(exVis));

    // P1-1: Primary identifier is ALWAYS batch_id; run_name is auxiliary info
    const nm = document.createElement("span");
    nm.className = "pano-card-name";
    nm.textContent = r.batch_id;
    top.appendChild(nm);
    body.appendChild(top);

    const subParts = [];
    if (r.run_name) subParts.push(r.run_name);
    if (r.execution_status !== "finished") {
      subParts.push(r.execution_label || exVis.label);
    }
    if (r.claims && r.claims.length === 1) {
      subParts.push(r.claims[0].value_text);
    } else if (r.claims && r.claims.length > 1) {
      subParts.push(T.multiResults);
    }
    if (subParts.length) {
      const sub = document.createElement("div");
      sub.className = "pano-card-sub";
      sub.textContent = subParts.join(" · ");
      body.appendChild(sub);
    }

    // Only the symbol carries the hue. Keep the exact ledger label legible, including mixed claims.
    const citation = citationVisualFor(r.citation_summary_code);
    const line = document.createElement("div");
    line.className = "pano-citation";
    const label = r.citation_summary_label || r.citation_summary_code || T.notRecorded;
    line.appendChild(makeStatusMark({ ...citation, label }));
    line.appendChild(document.createTextNode(label));
    body.appendChild(line);

    card.appendChild(body);
    const openDetail = () => {
      inspectedBatchId = (inspectedBatchId === r.batch_id) ? null : r.batch_id;
      renderExperiments();
    };
    card.onclick = openDetail;
    card.onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openDetail(); }
    };
    return card;
  }

  function renderPanoramaGrid(container, runs) {
    const cols = buildTimeAxisColumns(runs, expGranularity);

    const laneMap = new Map();
    for (const r of runs) {
      const info = laneKeyAndLabel(r);
      if (!laneMap.has(info.key)) laneMap.set(info.key, { ...info, cells: {} });
      const lane = laneMap.get(info.key);
      const ck = bucketKeyForRun(r, expGranularity);
      if (!lane.cells[ck]) lane.cells[ck] = [];
      lane.cells[ck].push(r);
    }
    const lanes = Array.from(laneMap.values()).sort((a, b) => {
      if (a.unlinked !== b.unlinked) return a.unlinked ? 1 : -1;
      return a.label.localeCompare(b.label);
    });

    const wrap = document.createElement("div");
    wrap.className = "pano-wrap";
    const tbl = document.createElement("table");
    tbl.className = "pano-grid";

    const thead = document.createElement("thead");
    const htr = document.createElement("tr");
    const thLane = document.createElement("th");
    thLane.className = "lane-head-col";
    thLane.textContent = T.recordedAxis;
    htr.appendChild(thLane);
    for (const c of cols) {
      const th = document.createElement("th");
      th.className = "time-col" + (c.isUnknown ? " time-col-unknown" : "");
      th.textContent = c.label;
      htr.appendChild(th);
    }
    thead.appendChild(htr);
    tbl.appendChild(thead);

    const tbody = document.createElement("tbody");
    for (const lane of lanes) {
      const tr = document.createElement("tr");
      const tdL = document.createElement("td");
      tdL.className = "lane-label-cell" + (lane.unlinked ? " is-unlinked" : "");
      tdL.textContent = lane.label;
      tr.appendChild(tdL);

      for (const c of cols) {
        const td = document.createElement("td");
        td.className = "pano-cell" + (c.isUnknown ? " pano-cell-unknown" : "");
        const cellRuns = lane.cells[c.key] || [];
        if (cellRuns.length > 0) {
          const cellId = `${expGranularity}@@${lane.key}@@${c.key}`;
          const isExpanded = expandedCells.has(cellId);

          if (cellRuns.length >= 3 && !isExpanded) {
            // High density: aggregate pill (NO direct compare checkbox!)
            const aggBtn = document.createElement("button");
            aggBtn.type = "button";
            aggBtn.className = "pano-agg-btn";
            const topTxt = document.createElement("span");
            topTxt.textContent = T.aggLabel(cellRuns.length);
            aggBtn.appendChild(topTxt);

            const selInCell = cellRuns.filter((r) => selectedCompareIds.includes(r.batch_id)).length;
            const meta = document.createElement("span");
            meta.className = "pano-agg-meta";
            if (selInCell) meta.appendChild(document.createTextNode(T.aggSelected(selInCell)));
            // Use the same marks for collapsed batches, individual cards and the legend.
            const counts = new Map();
            const addMark = (vis) => {
              const item = counts.get(vis.cls) || { vis, count: 0 };
              item.count++;
              counts.set(vis.cls, item);
            };
            for (const run of cellRuns) {
              addMark(executionVisualFor(run.execution_status));
              const cite = citationVisualFor(run.citation_summary_code);
              if (cite.cls !== "cit-citable" && cite.cls !== "cit-muted") addMark(cite);
            }
            for (const { vis, count } of counts.values()) {
              const item = document.createElement("span");
              item.appendChild(makeStatusMark(vis));
              item.appendChild(document.createTextNode(String(count)));
              meta.appendChild(item);
            }
            aggBtn.appendChild(meta);
            aggBtn.onclick = () => {
              expandedCells.add(cellId);
              renderExperiments();
            };
            td.appendChild(aggBtn);
          } else {
            const wrapNodes = document.createElement("div");
            wrapNodes.className = "pano-cell-nodes";
            if (cellRuns.length >= 3 && isExpanded) {
              const fbar = document.createElement("div");
              fbar.className = "pano-fold-bar";
              const colBtn = document.createElement("button");
              colBtn.type = "button"; colBtn.className = "btn-sm";
              colBtn.style.padding = "1px 6px"; colBtn.style.fontSize = "10.5px";
              colBtn.textContent = `${cellRuns.length} ${T.collapseCell}`;
              colBtn.onclick = () => {
                expandedCells.delete(cellId);
                renderExperiments();
              };
              fbar.appendChild(colBtn);
              wrapNodes.appendChild(fbar);
            }
            for (const r of cellRuns) wrapNodes.appendChild(makePanoRunCard(r));
            td.appendChild(wrapNodes);
          }
        }
        tr.appendChild(td);
      }
      tbody.appendChild(tr);
    }
    tbl.appendChild(tbody);
    wrap.appendChild(tbl);
    container.appendChild(wrap);
  }

  function renderExperimentsTable(container, runs) {
    const sorted = [...runs].sort((a, b) => {
      const va = String(a[expSortKey] || "");
      const vb = String(b[expSortKey] || "");
      return expSortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
    });

    const wrap = document.createElement("div");
    wrap.className = "table-wrap";
    const tbl = document.createElement("table");
    tbl.className = "exp-tbl";

    const headers = [
      { key: null, label: "" },
      { key: "batch_id", label: IS_EN ? "Batch" : "批次" },
      { key: "plan_title", label: IS_EN ? "Route / Plan" : "研究路线" },
      { key: "recorded_at", label: IS_EN ? "Recorded At" : "入账时间" },
      { key: "dataset_ref", label: IS_EN ? "Dataset" : "数据集" },
      { key: "execution_status", label: IS_EN ? "Execution" : "运行状态" },
      { key: "verification_status", label: IS_EN ? "Verification" : "校验" },
      { key: "citation_summary_code", label: IS_EN ? "Citability" : "引用状态" },
      { key: null, label: IS_EN ? "Metrics" : "结果指标" },
    ];
    const thead = document.createElement("thead");
    const htr = document.createElement("tr");
    for (const h of headers) {
      const th = document.createElement("th");
      th.textContent = h.label + (h.key && h.key === expSortKey ? (expSortAsc ? " ↑" : " ↓") : "");
      if (h.key) {
        th.className = "sortable";
        th.onclick = () => {
          if (expSortKey === h.key) expSortAsc = !expSortAsc;
          else { expSortKey = h.key; expSortAsc = true; }
          renderExperiments();
        };
      }
      htr.appendChild(th);
    }
    thead.appendChild(htr);
    tbl.appendChild(thead);

    const tbody = document.createElement("tbody");
    for (const r of sorted) {
      const isSel = selectedCompareIds.includes(r.batch_id);
      const tr = document.createElement("tr");
      if (isSel) tr.className = "row-checked";
      tr.onclick = () => {
        inspectedBatchId = (inspectedBatchId === r.batch_id) ? null : r.batch_id;
        renderExperiments();
      };

      const td0 = document.createElement("td");
      const cb = document.createElement("input");
      cb.type = "checkbox"; cb.checked = isSel;
      cb.onclick = (e) => { e.stopPropagation(); };
      cb.onchange = async () => {
        toggleCompareId(r.batch_id);
        await loadExperiments();
      };
      td0.appendChild(cb);
      tr.appendChild(td0);

      const td1 = document.createElement("td"); td1.style.fontWeight = "600";
      td1.textContent = r.run_name ? `${r.batch_id} · ${r.run_name}` : r.batch_id;
      tr.appendChild(td1);
      const td2 = document.createElement("td"); td2.textContent = r.is_unlinked_route ? `${T.unlinkedLane} (${r.plan_id})` : r.plan_title; tr.appendChild(td2);
      const td3 = document.createElement("td"); td3.className = "mono"; td3.style.whiteSpace = "nowrap"; td3.textContent = fmtDateShort(r.recorded_at) || T.unknownTime; tr.appendChild(td3);
      const td4 = document.createElement("td"); td4.className = "mono"; td4.textContent = formatConditionWithSource(r, "dataset"); tr.appendChild(td4);
      const td5 = document.createElement("td"); td5.appendChild(makePill(r.execution_label, pillClassForStatus(r.execution_status))); tr.appendChild(td5);
      const td6 = document.createElement("td"); td6.appendChild(makePill(r.verification_label, pillClassForStatus(r.verification_status))); tr.appendChild(td6);
      const td7 = document.createElement("td");
      if (r.citation_breakdown && r.citation_breakdown.length > 1) {
        const wrapP = document.createElement("div");
        wrapP.style.display = "flex"; wrapP.style.flexWrap = "wrap"; wrapP.style.gap = "4px";
        wrapP.appendChild(makePill(r.citation_summary_label, pillClassForStatus(r.citation_summary_code)));
        for (const cbItem of r.citation_breakdown) {
          wrapP.appendChild(makePill(`${cbItem.label}×${cbItem.count}`, pillClassForStatus(cbItem.status)));
        }
        td7.appendChild(wrapP);
      } else {
        td7.appendChild(makePill(r.citation_summary_label, pillClassForStatus(r.citation_summary_code)));
      }
      tr.appendChild(td7);

      const td8 = document.createElement("td");
      if (r.claims && r.claims.length > 0) {
        td8.textContent = r.claims.map((c) => `${c.metric_name}: ${c.value_text}`).join(" · ");
      } else {
        td8.className = "cell-missing"; td8.textContent = T.notRecorded;
      }
      tr.appendChild(td8);
      tbody.appendChild(tr);
    }
    tbl.appendChild(tbody);
    wrap.appendChild(tbl);
    container.appendChild(wrap);
  }

  function renderExpDetailDrawer(r) {
    const box = document.getElementById("expDetailDrawer");
    box.replaceChildren();

    const head = document.createElement("div");
    head.className = "drawer-head";
    const hLeft = document.createElement("div");
    const h = document.createElement("h3");
    h.style.margin = "0 0 4px";
    h.textContent = r.batch_id;
    hLeft.appendChild(h);
    const sub = document.createElement("div");
    sub.className = "muted"; sub.style.fontSize = "12px";
    sub.textContent = [
      r.run_name ? `${r.run_name}${r.run_name_source ? " (" + r.run_name_source + ")" : ""}` : "",
      r.is_unlinked_route ? `${T.unlinkedLane} · ${r.plan_id}` : r.plan_title,
    ].filter(Boolean).join(" · ");
    hLeft.appendChild(sub);
    head.appendChild(hLeft);

    const hRight = document.createElement("div");
    hRight.style.display = "flex"; hRight.style.gap = "6px";
    const isSel = selectedCompareIds.includes(r.batch_id);
    const cmpBtn = document.createElement("button");
    cmpBtn.type = "button"; cmpBtn.className = "btn-sm " + (isSel ? "btn-danger" : "btn-accent");
    cmpBtn.textContent = isSel ? T.removeFromCompare : T.addToCompare;
    cmpBtn.onclick = async () => {
      toggleCompareId(r.batch_id);
      await loadExperiments();
    };
    const closeBtn = document.createElement("button");
    closeBtn.type = "button"; closeBtn.className = "btn-sm";
    closeBtn.textContent = "× " + T.close;
    closeBtn.onclick = () => {
      inspectedBatchId = null;
      renderExperiments();
    };
    hRight.appendChild(cmpBtn);
    hRight.appendChild(closeBtn);
    head.appendChild(hRight);
    box.appendChild(head);

    const strip = document.createElement("div");
    strip.style.display = "flex"; strip.style.flexWrap = "wrap"; strip.style.gap = "6px"; strip.style.marginBottom = "10px";
    strip.appendChild(makePill((IS_EN ? "Exec: " : "运行：") + r.execution_label, pillClassForStatus(r.execution_status)));
    strip.appendChild(makePill((IS_EN ? "Verify: " : "校验：") + r.verification_label, pillClassForStatus(r.verification_status)));
    strip.appendChild(makePill((IS_EN ? "Cite: " : "引用：") + r.citation_summary_label, pillClassForStatus(r.citation_summary_code)));
    if (r.citation_breakdown && r.citation_breakdown.length > 1) {
      for (const cbItem of r.citation_breakdown) {
        strip.appendChild(makePill(`${cbItem.label}×${cbItem.count}`, pillClassForStatus(cbItem.status)));
      }
    }
    box.appendChild(strip);

    const kv = document.createElement("div");
    kv.className = "detail-kv";
    const dsDisp = formatConditionWithSource(r, "dataset");
    const prDisp = formatConditionWithSource(r, "protocol");
    const rawSummary = r.batch_summary || r.model_params || {};
    const summaryDisp = Object.keys(rawSummary).length > 0
      ? Object.entries(rawSummary).map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ")
      : T.notRecorded;

    for (const [k, v] of [
      [IS_EN ? "Recorded At" : "入账时间", fmtDateTime(r.recorded_at) || T.unknownTime],
      [IS_EN ? "Dataset" : "数据集", dsDisp],
      [IS_EN ? "Protocol" : "评测协议", prDisp],
      [IS_EN ? "Config" : "配置版本", r.config_version || T.notRecorded],
      ...(r.plan_notes ? [[IS_EN ? "Plan Note" : "方案说明", r.plan_notes]] : []),
    ]) {
      const ln = document.createElement("div");
      ln.className = "detail-line";
      const ke = document.createElement("span"); ke.className = "detail-k"; ke.textContent = k;
      const ve = document.createElement("span"); ve.className = "detail-v"; ve.textContent = v;
      ln.appendChild(ke); ln.appendChild(ve);
      kv.appendChild(ln);
    }
    box.appendChild(kv);
    if (Object.keys(rawSummary).length) {
      const details = document.createElement("details");
      const label = document.createElement("summary");
      label.textContent = IS_EN ? "Original run metadata" : "查看批次原始字段";
      const detail = document.createElement("div");
      detail.style.overflowWrap = "anywhere";
      detail.textContent = summaryDisp;
      details.appendChild(label); details.appendChild(detail); box.appendChild(details);
    }

    if (r.claims && r.claims.length > 0) {
      const ch = document.createElement("h3");
      ch.style.marginTop = "10px"; ch.textContent = IS_EN ? "Metrics & Citability" : "结果与引用状态";
      box.appendChild(ch);
      for (const c of r.claims) {
        const it = document.createElement("div");
        it.className = "sub-list-item";
        const top = document.createElement("div");
        top.style.display = "flex"; top.style.justifyContent = "space-between"; top.style.alignItems = "center"; top.style.gap = "6px";
        const nm = document.createElement("strong"); nm.textContent = `${c.metric_name}: ${c.value_text}`;
        top.appendChild(nm);
        top.appendChild(makePill(c.status_label, pillClassForStatus(c.status)));
        it.appendChild(top);
        if (c.boundary_note) {
          const bn = document.createElement("div");
          bn.className = "muted"; bn.style.marginTop = "3px"; bn.textContent = c.boundary_note;
          it.appendChild(bn);
        }
        box.appendChild(it);
      }
    }

    if (r.failures && r.failures.length > 0) {
      const fh = document.createElement("h3");
      fh.style.marginTop = "10px"; fh.textContent = T.failuresLabel;
      box.appendChild(fh);
      for (const f of r.failures) {
        const it = document.createElement("div");
        it.className = "sub-list-item";
        it.appendChild(makePill(f.failure_kind_label, "pill pill-danger"));
        const sp = document.createElement("span"); sp.style.marginLeft = "6px"; sp.textContent = f.summary;
        it.appendChild(sp);
        box.appendChild(it);
      }
    }

    const sh = document.createElement("h3");
    sh.style.marginTop = "10px"; sh.textContent = T.sourceRefs;
    box.appendChild(sh);
    const refs = document.createElement("div");
    refs.className = "ref-row";
    for (const sr of r.source_refs || []) refs.appendChild(makeSourceButton(sr));
    for (const ev of r.evidence || []) refs.appendChild(makeSourceButton({ kind: "evidence", uri: ev.uri }));
    box.appendChild(refs);
    if (r.evidence_access_notice) {
      const evNotice = document.createElement("div");
      evNotice.className = "banner warn";
      evNotice.style.marginTop = "8px";
      evNotice.textContent = r.evidence_access_notice;
      box.appendChild(evNotice);
    }
  }

  function renderComparison(comp) {
    const panel = document.getElementById("comparisonPanel");
    const noticesBox = document.getElementById("comparisonNotices");
    const content = document.getElementById("comparisonContent");
    const toggleBtn = document.getElementById("diffOnlyToggle");
    const hiddenInfo = document.getElementById("diffHiddenInfo");
    const baseBadge = document.getElementById("baselineBadge");
    const heading = document.getElementById("comparisonHeading");
    noticesBox.replaceChildren();
    content.replaceChildren();

    if (!comp || !comp.batch_ids || comp.batch_ids.length < 2) {
      panel.classList.add("hidden");
      return;
    }
    panel.classList.remove("hidden");

    const baseId = comp.baseline_batch_id || comp.batch_ids[0];
    heading.textContent = T.compareHeading(comp.batch_ids.length);
    baseBadge.textContent = `${T.baselineTag}: ${baseId}`;
    toggleBtn.textContent = diffOnlyMode ? T.diffOnlyOn : T.diffOnlyOff;
    toggleBtn.classList.toggle("active", diffOnlyMode);

    // Structured, scannable per-batch comparability & citation notices
    const noticeItems = comp.notice_items || [];
    if (noticeItems.length > 0) {
      for (const item of noticeItems) {
        const card = document.createElement("div");
        card.className = "compare-notice-card";
        const title = document.createElement("div");
        title.className = "compare-notice-title";
        title.textContent = item.is_baseline
          ? T.baseInsufficientTitle(item.batch_id)
          : T.cannotComputeTitle(item.batch_id, item.baseline_batch_id);
        card.appendChild(title);

        if (item.scope_reasons && item.scope_reasons.length > 0) {
          const ln = document.createElement("div");
          ln.className = "compare-notice-line";
          const k = document.createElement("span"); k.className = "compare-notice-k"; k.textContent = T.scopeDiffLabel;
          const v = document.createElement("span"); v.textContent = item.scope_reasons.join("；");
          ln.appendChild(k); ln.appendChild(v);
          card.appendChild(ln);
        }
        if (item.citation_restrictions && item.citation_restrictions.length > 0) {
          const ln = document.createElement("div");
          ln.className = "compare-notice-line";
          const k = document.createElement("span"); k.className = "compare-notice-k"; k.textContent = T.citLimitLabel;
          const v = document.createElement("span"); v.textContent = item.citation_restrictions.join("；");
          ln.appendChild(k); ln.appendChild(v);
          card.appendChild(ln);
        }
        noticesBox.appendChild(card);
      }
    } else if (!comp.comparable && (comp.non_comparable_reasons || []).length > 0) {
      const b = document.createElement("div");
      b.className = "banner warn";
      b.textContent = (comp.non_comparable_reasons || []).join("；");
      noticesBox.appendChild(b);
    } else {
      const b = document.createElement("div");
      b.className = "banner ok";
      b.textContent = T.allComparableBanner;
      noticesBox.appendChild(b);
    }

    const colComp = comp.column_comparability || {};
    const totalCols = 1 + comp.batch_ids.length;

    // ONE unified table so Conditions & Results share exact column widths and horizontal scrolling!
    const scrollWrap = document.createElement("div");
    scrollWrap.className = "compare-scroll";
    const tbl = document.createElement("table");
    tbl.className = "diff-tbl";

    const thead = document.createElement("thead");
    const htr = document.createElement("tr");
    const th0 = document.createElement("th");
    th0.className = "sticky-field";
    th0.textContent = IS_EN ? "Comparison Item" : "对比项";
    htr.appendChild(th0);

    let focusRestoreEl = null;
    for (const bid of comp.batch_ids) {
      const th = document.createElement("th");
      const cc = colComp[bid] || {};
      th.className = "batch-col" + (bid === baseId ? " col-baseline" : (cc.comparable_to_baseline === false ? " col-noncomp" : ""));
      th.tabIndex = -1;

      const top = document.createElement("div");
      top.style.display = "flex"; top.style.alignItems = "center"; top.style.justifyContent = "space-between"; top.style.gap = "6px";
      const nm = document.createElement("span");
      nm.textContent = bid;
      top.appendChild(nm);
      if (bid === baseId) {
        top.appendChild(makePill(T.baselineTag, "pill pill-ok"));
        if (pendingBaselineFocusBid === bid) focusRestoreEl = th;
      } else {
        const btn = document.createElement("button");
        btn.type = "button"; btn.className = "btn-sm";
        btn.style.padding = "1px 6px"; btn.style.fontSize = "10.5px";
        btn.textContent = T.setBaseline;
        btn.onclick = async () => {
          pendingBaselineFocusBid = bid;
          baselineBatchId = bid;
          await loadExperiments();
        };
        top.appendChild(btn);
      }
      th.appendChild(top);
      htr.appendChild(th);
    }
    thead.appendChild(htr);
    tbl.appendChild(thead);

    const tbody = document.createElement("tbody");

    // Band 1: Conditions
    const trBand1 = document.createElement("tr");
    trBand1.className = "band";
    const tdB1 = document.createElement("td");
    tdB1.colSpan = totalCols;
    tdB1.textContent = T.condBand;
    trBand1.appendChild(tdB1);
    tbody.appendChild(trBand1);

    const allCondRows = comp.condition_rows || [];
    const shownCondRows = diffOnlyMode
      ? allCondRows.filter((r) => r.differs || r.has_missing || r.always_show_in_diff_only)
      : allCondRows;
    hiddenInfo.textContent = diffOnlyMode ? T.diffHidden(allCondRows.length - shownCondRows.length) : "";

    for (const row of shownCondRows) {
      const tr = document.createElement("tr");
      if (row.differs) tr.className = "row-diff";
      const td0 = document.createElement("td");
      td0.className = "sticky-field";
      td0.textContent = row.label;
      tr.appendChild(td0);
      for (const bid of comp.batch_ids) {
        const td = document.createElement("td");
        td.className = "batch-col";
        const val = row.values[bid] || T.notRecorded;
        if (val === T.notRecorded) td.classList.add("cell-missing");
        else if (row.differs_from_base && row.differs_from_base[bid]) td.classList.add("cell-changed");
        td.textContent = val;
        tr.appendChild(td);
      }
      tbody.appendChild(tr);
    }

    // Band 2: Results & Citability
    const trBand2 = document.createElement("tr");
    trBand2.className = "band";
    const tdB2 = document.createElement("td");
    tdB2.colSpan = totalCols;
    tdB2.textContent = T.resultBand;
    trBand2.appendChild(tdB2);
    tbody.appendChild(trBand2);

    const metricRows = comp.metric_rows || [];
    if (metricRows.length === 0) {
      const trEmpty = document.createElement("tr");
      const tdE = document.createElement("td");
      tdE.colSpan = totalCols; tdE.className = "cell-missing";
      tdE.textContent = T.notRecorded;
      trEmpty.appendChild(tdE);
      tbody.appendChild(trEmpty);
    }

    for (const mr of metricRows) {
      const trVal = document.createElement("tr");
      const td0 = document.createElement("td");
      td0.className = "sticky-field";
      td0.textContent = `${mr.metric_name} (${mr.pool_id}/${mr.comparison_id})`;
      trVal.appendChild(td0);
      for (const bid of comp.batch_ids) {
        const td = document.createElement("td");
        td.className = "batch-col";
        const list = (mr.cells && mr.cells[bid]) || [];
        if (list.length === 0) {
          td.classList.add("cell-missing");
          td.textContent = T.notRecorded;
        } else {
          for (const c of list) {
            const d = document.createElement("div");
            const vEl = document.createElement("strong");
            vEl.textContent = c.value_text + " ";
            d.appendChild(vEl);
            d.appendChild(makePill(c.status_label, pillClassForStatus(c.status)));
            const evEl = document.createElement("div");
            evEl.className = "muted mono";
            evEl.textContent = [c.evidence_version, c.boundary_note].filter(Boolean).join(" · ");
            d.appendChild(evEl);
            td.appendChild(d);
          }
        }
        trVal.appendChild(td);
      }
      tbody.appendChild(trVal);

      const trDelta = document.createElement("tr");
      trDelta.className = "row-delta";
      const tdd0 = document.createElement("td");
      tdd0.className = "sticky-field";
      tdd0.textContent = `${T.deltaRow}（${mr.metric_name}）`;
      trDelta.appendChild(tdd0);
      for (const bid of comp.batch_ids) {
        const td = document.createElement("td");
        td.className = "batch-col";
        const dInfo = (mr.deltas && mr.deltas[bid]) || { comparable: false, text: T.notComputed };
        if (!dInfo.comparable) td.classList.add("cell-missing");
        if (dInfo.reason && !dInfo.comparable) td.title = dInfo.reason;
        const mainSpan = document.createElement("div");
        mainSpan.textContent = dInfo.text;
        td.appendChild(mainSpan);
        if (!dInfo.comparable && dInfo.reason && dInfo.reason !== dInfo.text) {
          const rNote = document.createElement("div");
          rNote.className = "muted";
          rNote.style.fontSize = "11px";
          rNote.style.fontWeight = "400";
          rNote.textContent = dInfo.reason;
          td.appendChild(rNote);
        }
        trDelta.appendChild(td);
      }
      tbody.appendChild(trDelta);
    }

    tbl.appendChild(tbody);
    scrollWrap.appendChild(tbl);
    content.appendChild(scrollWrap);

    if (focusRestoreEl && typeof focusRestoreEl.focus === "function") {
      try { focusRestoreEl.focus({ preventScroll: true }); } catch (_e) {}
    }
    pendingBaselineFocusBid = null;

    // Safe same-group comparable bar chart (only when all values >= 0, at least one > 0, and fully comparable)
    for (const mr of metricRows) {
      const bars = mr.comparable_bars || [];
      if (bars.length < 2) continue;
      if (bars.some((b) => Number(b.numeric_value) < 0)) continue;
      const maxVal = Math.max(...bars.map((b) => Number(b.numeric_value || 0)), 0);
      if (maxVal <= 0) continue;
      const scaleMax = maxVal <= 1.0 ? 1.0 : maxVal * 1.05;

      const box = document.createElement("div");
      box.className = "bar-chart-box";
      const bh = document.createElement("div");
      bh.style.fontWeight = "600"; bh.style.fontSize = "12px"; bh.style.marginBottom = "8px";
      bh.textContent = `${T.sameGroupBars} · ${mr.metric_name} (${mr.pool_id})`;
      box.appendChild(bh);

      for (const b of bars) {
        const row = document.createElement("div");
        row.className = "bar-row";
        const lbl = document.createElement("span");
        lbl.className = "mono";
        lbl.textContent = b.batch_id + (b.is_baseline ? ` (${T.baselineTag})` : "");
        const track = document.createElement("div");
        track.className = "bar-track";
        const fill = document.createElement("div");
        fill.className = "bar-fill" + (b.is_baseline ? " is-base" : "");
        const numV = Number(b.numeric_value || 0);
        const pct = numV <= 0 ? 0 : Math.min(100, (numV / scaleMax) * 100);
        fill.style.width = pct.toFixed(1) + "%";
        track.appendChild(fill);
        const val = document.createElement("strong");
        val.style.textAlign = "right";
        val.textContent = b.value_text;
        row.appendChild(lbl); row.appendChild(track); row.appendChild(val);
        box.appendChild(row);
      }
      content.appendChild(box);
    }
  }

  // =========================================================
  // VIEW 3: SPLIT VERTICAL DECISION TIMELINE REPLAY
  // =========================================================

  function dotClassForTimelineNode(n) {
    const et = n.event_type || "";
    if (et === "change_active_objective") return "dot-pivot";
    if (et === "activate_dataset_or_protocol") return "dot-freeze";
    if (n.is_downgrade || et === "plan_abandoned" || et === "conflict_opened") return "dot-danger";
    if (et === "adjudicate_claim_status" || et === "conflict_resolved") return "dot-ok";
    if (et === "approve_experiment_plan") return "dot-plan";
    if (et === "authority_migrated") return "dot-admin";
    return "";
  }

  function groupConsecutiveMonths(nodes) {
    // Strictly preserve authoritative ledger_seq order: start a new segment ONLY when month_key changes!
    const segments = [];
    for (const n of nodes) {
      const mk = n.month_key || (fmtDateShort(n.occurred_at).slice(0, 7) || "unknown");
      const last = segments[segments.length - 1];
      if (!last || last.monthKey !== mk) {
        segments.push({ segId: `${segments.length}:${mk}`, monthKey: mk, nodes: [n] });
      } else {
        last.nodes.push(n);
      }
    }
    return segments;
  }

  function timelineRows(nodes, current) {
    const lookup = new Map(nodes.map(n => [n.ledger_seq, n]));
    const tagged = new Set(), matching = new Set(), rows = [];
    const match = (...values) => !tlQuery || values.join(" ").toLowerCase().includes(tlQuery);
    const hit = n => match(n.title, n.summary, n.type_label, "#" + n.ledger_seq, n.date_key);
    function branch(data, children, leaves, parent) {
      const first = lookup.get(leaves[0]), last = lookup.get(leaves[leaves.length - 1]);
      return { ...last, branch: data, parent, children, first, active: leaves.includes(current),
               key: (parent ? "g" : "t") + first.ledger_seq };
    }
    for (const task of timelineData.navigation_tasks || []) {
      const children = [], taskSeq = [];
      for (const group of task.groups) {
        const seqs = group.runs.flatMap(r => r.sequences).filter(s => lookup.has(s)).sort((a,b) => a-b);
        if (!seqs.length) continue;
        const full = match(task.title, task.task_id, task.plan_id, task.dataset_ref, task.protocol_ref,
                           group.title, group.group_id);
        const leaves = [];
        for (const seq of seqs) {
          const n = lookup.get(seq);
          tagged.add(seq);
          if (full || hit(n)) {
            matching.add(seq);
            leaves.push(n);
            if (tlMode === "all") rows.push(n);
          }
        }
        if (!leaves.length || tlMode === "all") continue;
        const row = branch(group, leaves, seqs, task);
        if (tlMode === "groups") rows.push(row);
        else children.push(row);
        taskSeq.push(...seqs);
      }
      if (children.length) rows.push(branch(task, children, taskSeq.sort((a,b) => a-b), null));
    }
    for (const n of nodes) {
      if (!tagged.has(n.ledger_seq) && hit(n)) {
        matching.add(n.ledger_seq);
        rows.push(n);
      }
    }
    tlMatches = nodes.filter(n => matching.has(n.ledger_seq));
    return rows.sort((a,b) => a.ledger_seq-b.ledger_seq);
  }

  // Mount one page per expanded list. Start on the selected item for keyboard replay.
  function timelinePage(parent, items, draw, focus = -1) {
    const size = 60;
    if (items.length <= size) { items.forEach(item => draw(item,parent)); return; }
    const page = document.createElement("div");
    page.style.display = "contents";
    const bar = document.createElement("div");
    bar.className = "tl-page";
    parent.appendChild(bar); parent.appendChild(page);
    const prev = document.createElement("button"), next = document.createElement("button");
    const count = document.createElement("span");
    for (const b of [prev,next]) { b.type = "button"; b.className = "btn-sm"; }
    prev.textContent = IS_EN ? "Previous" : "上一页";
    next.textContent = IS_EN ? "Next" : "下一页";
    bar.appendChild(prev); bar.appendChild(count); bar.appendChild(next);
    let start = Math.floor(Math.max(0,focus)/size)*size;
    function render() {
      const end = Math.min(start+size,items.length);
      count.textContent = (start+1)+"–"+end+" / "+items.length;
      prev.disabled = start===0; next.disabled = end===items.length;
      page.replaceChildren();
      for (let i=start;i<end;i++) draw(items[i],page);
    }
    prev.onclick = () => { start -= size; render(); };
    next.onclick = () => { start += size; render(); };
    render();
  }

  function taskOverview(row) {
    const task = row.parent || row.branch;
    const groups = row.parent ? [row.branch] : task.groups;
    const info = row.branch;
    const panel = document.getElementById("tlSnapshotPanel");
    panel.replaceChildren();
    document.getElementById("tlLaterPanel").replaceChildren();
    document.getElementById("tlSelectedMeta").textContent = IS_EN ? "Current overview" : "当前概览";
    document.getElementById("tlRightScroll").scrollTop = 0;
    function put(parent, tag, text, cls="") {
      const el = document.createElement(tag);
      el.className = cls; el.textContent = text; parent.appendChild(el);
      return el;
    }
    put(panel, "h2", info.title, "tl-overview-title");
    put(panel, "div", [row.parent && task.title, task.plan_id, task.dataset_ref, task.protocol_ref,
      row.first.date_key === row.date_key ? row.date_key : row.first.date_key + " → " + row.date_key
    ].filter(Boolean).join("  ·  "), "muted");
    const stats = put(panel, "div", "", "tl-totals");
    for (const [label,count] of [[IS_EN ? "Runs" : "独立运行",info.run_count],
      [vDisp("timeline_handoff","pending_verify"),info.pending_runs],
      [IS_EN ? "Ever failed or interrupted" : "曾异常或中断",info.exception_runs]]) {
      const cell = put(stats,"div","","tl-stat");
      put(cell,"span",label,"muted");
      put(cell,"b",count,count && stats.children.length === 3 ? "pill-danger" : "");
    }
    put(panel,"div",IS_EN ? "Select a run to replay its latest record. Verification counts are not approval requests." :
      "选择运行可回放该次运行的最后一条记录。工件待校验不等于待审批，运行结束不代表任务完成。","muted");
    timelinePage(panel,groups,(group,groupContainer) => {
      const section = put(groupContainer, "div", "", "tl-section");
      put(section, "strong", group.title);
      put(section, "span", "  ·  " + group.run_count, "muted");
      const list = put(section,"details","");
      const heading = put(list,"summary",IS_EN ? "View runs" : "查看运行");
      heading.style.cursor = "pointer";
      const runs = put(list,"div","","tl-run-list");
      timelinePage(runs,group.runs,(run,container) => {
        const seq = run.sequences[run.sequences.length - 1];
        const btn = put(container,"button",run.batch_id,"btn-sm" + (run.had_exception ? " btn-danger" : ""));
        btn.type = "button";
        if (run.had_exception) btn.textContent = "⚠ " + btn.textContent;
        btn.title = "#" + seq + " · " + vEnum("execution_status",run.execution_status) + " · " + vEnum("verification_status",run.verification_status);
        btn.onclick = () => {
          tlQuery = ""; document.getElementById("tlSearch").value = "";
          selectedSeq = seq; tlReveal = true; tlMobileDetail = true;
          tlJumpHistory.length = 0;
          loadTimeline().catch(e => showBanner(T.loadFailed + e.message, "err"));
        };
      });
    });
  }

  function timelineBranch(row, addLeaf) {
    const data = row.branch;
    const box = document.createElement("details");
    box.className = "tl-branch" + (row.active ? " selected" : "");
    const head = document.createElement("summary");
    function line(text, cls="", tag="small") {
      const el = document.createElement(tag);
      el.className = cls; el.textContent = text; head.appendChild(el);
    }
    line(data.title, "", "strong");
    if (row.parent && tlMode === "groups") line(row.parent.title);
    const dates = row.first.date_key === row.date_key ? row.date_key :
      [row.first.date_key, row.date_key].join(" → ");
    if (!row.parent || tlMode === "groups") line(dates + " · " + (row.parent || data).plan_id);
    const stats = [];
    if (!row.parent) stats.push(IS_EN ? data.groups.length + (data.groups.length === 1 ? " group" : " groups") : data.groups.length + " 组");
    stats.push(IS_EN ? data.run_count + (data.run_count === 1 ? " run" : " runs") : data.run_count + " 次运行");
    if (data.pending_runs) stats.push(vDisp("timeline_handoff","pending_verify") + " " + data.pending_runs);
    line(stats.join(" · "));
    if (data.exception_runs) line(IS_EN ? data.exception_runs + (data.exception_runs === 1 ? " run with exceptions" : " runs with exceptions") :
      data.exception_runs + " 次运行曾异常或中断", "tl-warning");
    head.onclick = () => {
      if (window.innerWidth <= 760) return;
      document.querySelectorAll("#tlRail .selected, #tlRail .active").forEach(el => el.classList.remove("selected", "active"));
      box.classList.add("selected");
      tlOverview = true;
      const target = row.ledger_seq;
      const pos = tlMatches.findIndex(n => n.ledger_seq === target);
      if (pos >= 0) {
        tlNavSeq = target;
        document.getElementById("tlPrevBtn").disabled = pos === 0;
        document.getElementById("tlNextBtn").disabled = pos === tlMatches.length - 1;
      }
      taskOverview(row);
    };
    box.appendChild(head);
    if (tlReveal && row.active) tlExpanded.add(row.key);
    function populate() {
      if (box.children.length > 1) return;
      timelinePage(box,row.children,(child,container) => {
        if (child.branch) container.appendChild(timelineBranch(child, addLeaf));
        else addLeaf(container, child);
      },row.children.findIndex(n => n.active || n.ledger_seq === timelineData.selected_seq));
    }
    box.open = tlQuery ? (tlMatches.length <= 60 || (tlReveal && row.active)) : tlExpanded.has(row.key);
    if (box.open) populate();
    box.ontoggle = () => {
      if (!box.isConnected) return;
      if (box.open) populate();
      if (!tlQuery) {
        if (box.open) tlExpanded.add(row.key);
        else tlExpanded.delete(row.key);
      }
    };
    return box;
  }

  let historyRequest = 0;
  function closeHistory() {
    historyRequest++;
    const dialog = document.getElementById("tlHistoryDialog");
    if (dialog.open) dialog.close();
    document.getElementById("tlHistoryBody").replaceChildren();
  }

  function renderHandoff(data, body, put) {
    const label = key => vDisp("timeline_handoff",key);
    put(body,"p",data.project_uuid + " · #" + data.selected_seq,"muted mono");
    put(body,"p",IS_EN
      ? "Current archive. Counts cover all runs. Up to three links per category. Check original records before citing."
      : "当前档案。统计覆盖全部运行，每类最多列出三个入口。引用前请核对原始记录。");
    put(body,"strong",label("tasks")+" "+data.tasks.length+" · "+label("ungrouped")+" "+data.archive_ungrouped_runs);
    if (data.archive_unassigned_alerts) {
      const alerts = put(body,"div",label("unassigned")+" "+data.archive_unassigned_alerts,"tl-handoff-line");
      for (const seq of data.unassigned_seqs || []) jump(alerts,seq);
    }
    if (!data.tasks.length && !data.ungrouped) {
      put(body,"p",IS_EN ? "No runs recorded." : "尚未登记运行。","muted");
    }
    function jump(parent,seq) {
      const btn = put(parent,"button","#"+seq,"btn-sm");
      btn.type = "button";
      btn.onclick = () => openTimelineSequence(seq);
    }
    for (const [i,t] of [...data.tasks,...(data.ungrouped ? [data.ungrouped] : [])].entries()) {
      const d = put(body,"details",""); d.open = i === 0;
      const parts = [t.title || label("ungrouped"), t.run_count + (IS_EN ? (t.run_count===1 ? " run" : " runs") : " 次运行")];
      if (t.exception_runs) parts.push(label("exceptions")+" "+t.exception_runs);
      for (const key of ["open_conflicts","pending_verify","citation_hold"]) {
        if (t.attention[key]) parts.push(label(key)+" "+t.attention[key].count);
      }
      put(d,"summary",parts.join(" · "));
      if (t.task_id) put(d,"div",[t.plan_id,t.task_id,t.dataset_ref || "—",t.protocol_ref || "—"].join(" / "),"muted mono");
      const span = put(d,"div",t.recorded_from.slice(0,10)+" → "+t.recorded_to.slice(0,10),"tl-handoff-line muted");
      jump(span,t.first_seq);
      if (t.last_seq !== t.first_seq) jump(span,t.last_seq);
      if (t.exception_runs) {
        const row = put(d,"div",label("exceptions")+" "+t.exception_runs,"tl-handoff-line");
        for (const seq of t.exception_seqs) jump(row,seq);
      }
      for (const [kind,item] of Object.entries(t.attention)) {
        const row = put(d,"div",label(kind)+" "+item.count,"tl-handoff-line");
        for (const seq of item.seqs) jump(row,seq);
      }
      const links = put(d,"div",label("evidence")+" "+t.visible_evidence_count,"tl-handoff-line");
      for (const uri of t.evidence_uris) {
        const btn = put(links,"button",uri,"btn-sm");
        btn.type = "button";
        btn.onclick = () => { closeHistory(); openSourceModal({evidence_ref:uri}); };
      }
    }
  }

  function openTimelineSequence(seq) {
    closeHistory(); tlQuery = ""; document.getElementById("tlSearch").value = "";
    tlMode = "all"; selectedSeq = seq; tlReveal = true; tlMobileDetail = true;
    tlSegmentsInitialized = false; tlJumpHistory.length = 0;
    loadTimeline().catch(e => showBanner(T.loadFailed + e.message,"err"));
  }

  async function showHistory(handoff=false) {
    document.getElementById("tlHistoryTitle").textContent = handoff
      ? vDisp("timeline_handoff","handoff") : vDisp("timeline_history","history_preview");
    const request = ++historyRequest;
    const dialog = document.getElementById("tlHistoryDialog");
    const body = document.getElementById("tlHistoryBody");
    body.textContent = IS_EN ? "Loading…" : "正在读取…";
    dialog.showModal();
    try {
      const data = await callTool("review_timeline", handoff ? {handoff:true} : {history_preview:true});
      if (request !== historyRequest || !dialog.open) return;
      if (data.view !== (handoff ? "timeline_handoff" : "history_preview")) throw new Error(IS_EN ? "Update the review service." : "请升级复盘服务。");
      body.replaceChildren();
      function put(parent, tag, text, cls="") {
        const el = document.createElement(tag);
        el.textContent = text; el.className = cls; parent.appendChild(el);
        return el;
      }
      if (handoff) return renderHandoff(data,body,put);
      const label = key => vDisp("timeline_history",key);
      const quoteArg = v => /^[A-Za-z0-9._:/-]+$/.test(String(v)) ? String(v) : '"' + String(v).replace(/["\\]/g, "\\$&") + '"';
      const buildLinkCmd = batches => ["lab", "--expect-project", quoteArg(data.project_uuid), "history-link",
        "--at-seq", String(data.selected_seq), ...batches.flatMap(b => ["--batch", quoteArg(b)])].join(" ");
      const buildUndoCmd = eid => ["lab", "--expect-project", quoteArg(data.project_uuid), "history-link",
        "--at-seq", String(data.selected_seq), "--undo", quoteArg(eid)].join(" ");
      function makeCopyBtn(parent, cmd, text) {
        const btn = put(parent, "button", text, "btn-sm");
        btn.type = "button";
        let fallbackBox = null;
        btn.onclick = async () => {
          let copied = false;
          try {
            if (navigator.clipboard && navigator.clipboard.writeText) {
              await navigator.clipboard.writeText(cmd);
              copied = true;
            }
          } catch (_) {}
          if (!copied) {
            try {
              const ta = document.createElement("textarea");
              ta.value = cmd; ta.style.position = "fixed"; ta.style.opacity = "0";
              document.body.appendChild(ta); ta.select();
              copied = document.execCommand("copy");
              ta.remove();
            } catch (_) {}
          }
          if (copied) {
            btn.textContent = IS_EN ? "Copied" : "已复制";
            setTimeout(() => { btn.textContent = text; }, 1600);
          } else {
            if (!fallbackBox) {
              fallbackBox = document.createElement("input");
              fallbackBox.type = "text"; fallbackBox.readOnly = true;
              fallbackBox.className = "tl-hist-cmd mono"; fallbackBox.value = cmd;
              parent.appendChild(fallbackBox);
            }
            fallbackBox.focus(); fallbackBox.select();
          }
        };
        return btn;
      }

      const projName = data.project_name || (document.getElementById("projectBadge") && document.getElementById("projectBadge").textContent) || (IS_EN ? "Current archive" : "当前档案");
      const headLine = put(body, "p", projName + " · #" + data.selected_seq, "muted");
      headLine.title = "UUID: " + (data.project_uuid || "—");
      put(body, "p", IS_EN
        ? "Read-only preview. Confirm or undo in the local desktop window (lab review --gui), or copy a command below to run locally."
        : "只读预览，不会修改账本。可在本地桌面窗口（lab review --gui）直接勾选确认，或复制下方命令在本地终端执行。");
      const archiveInfo = put(body, "details", "");
      put(archiveInfo, "summary", IS_EN ? "Archive details" : "档案详情");
      put(archiveInfo, "div", "UUID: " + (data.project_uuid || "—") + " · #" + data.selected_seq, "mono tl-hist-meta");

      function member(parent, run) {
        const seq = run.sequences[run.sequences.length - 1];
        const display = (run.run_name && run.run_name !== run.batch_id) ? (run.run_name + " (" + run.batch_id + ")") : run.batch_id;
        const btn = put(parent, "button", (run.had_exception ? "⚠ " : "") + display + " · #" + seq,
          "btn-sm" + (run.had_exception ? " btn-danger" : ""));
        btn.type = "button";
        btn.title = vEnum("execution_status", run.execution_status) + " · " + vEnum("verification_status", run.verification_status);
        btn.onclick = () => openTimelineSequence(seq);
      }

      const scopeLabels = IS_EN
        ? { plan_id: "Plan", dataset_ref: "Dataset", protocol_ref: "Protocol", config_version: "Config" }
        : { plan_id: "所属计划", dataset_ref: "数据集", protocol_ref: "协议", config_version: "配置版本" };

      const candidates = data.candidates || [];
      if (candidates.length) {
        const headRow = put(body, "div", "", "tl-hist-bar");
        const countEl = put(headRow, "strong", (IS_EN ? "Candidates" : "候选组") + " · " + candidates.length);
        const uniqueReasons = [...new Set(candidates.map(g => g.reason).filter(Boolean))];
        if (uniqueReasons.length === 1) {
          put(headRow, "span", label(uniqueReasons[0]), "muted");
        }
        const bar = put(body, "div", "", "tl-hist-bar");
        const filterInput = document.createElement("input");
        filterInput.type = "search";
        filterInput.placeholder = IS_EN ? "Filter candidates, runs, config or date…" : "搜索候选组、批次、配置或日期…";
        filterInput.setAttribute("aria-label", filterInput.placeholder);
        bar.appendChild(filterInput);
        const excCount = candidates.filter(g => g.exception_runs > 0).length;
        let onlyExc = false;
        if (excCount > 0) {
          const excBtn = put(bar, "button", (IS_EN ? "Exceptions only" : "仅看含异常") + " (" + excCount + ")", "btn-sm btn-toggle");
          excBtn.type = "button"; excBtn.style.margin = "0";
          excBtn.onclick = () => { onlyExc = !onlyExc; excBtn.classList.toggle("active", onlyExc); renderCandidates(20); };
        }
        const listWrap = put(body, "div", "");
        function renderCandidates(limit) {
          listWrap.replaceChildren();
          const q = filterInput.value.trim().toLowerCase();
          const filtered = candidates.filter(g => {
            if (onlyExc && !(g.exception_runs > 0)) return false;
            if (!q) return true;
            const hay = [g.display_title, g.date_span, g.plan_title, g.scope.plan_id, g.scope.config_version,
              g.scope.dataset_ref, g.scope.protocol_ref, ...g.members.map(m => m.batch_id + " " + (m.run_name || ""))]
              .filter(Boolean).join(" ").toLowerCase();
            return hay.includes(q);
          });
          countEl.textContent = (IS_EN ? "Candidates" : "候选组") + " · " +
            (filtered.length === candidates.length ? candidates.length : filtered.length + "/" + candidates.length);
          if (!filtered.length) {
            put(listWrap, "p", IS_EN ? "No matching candidates." : "没有匹配的候选组。", "muted");
            return;
          }
          const slice = filtered.slice(0, limit);
          for (const [i, g] of slice.entries()) {
            const d = put(listWrap, "details", "");
            d.open = i === 0 && !q;
            const sum = put(d, "summary", "");
            const titleText = g.display_title || g.scope.config_version || g.scope.plan_id || ("#" + (g.candidate_index || i + 1));
            put(sum, "span", titleText);
            if (g.date_span && !titleText.includes(g.date_span)) {
              put(sum, "span", g.date_span, "muted");
            }
            put(sum, "span", g.run_count + (IS_EN ? (g.run_count === 1 ? " run" : " runs") : " 次运行"), "muted");
            if (g.exception_runs > 0) {
              put(sum, "span", (IS_EN ? "⚠ " + g.exception_runs + " exc" : "⚠ 异常 " + g.exception_runs), "tl-hist-badge exc");
            }
            if (g.pending_runs > 0) {
              put(sum, "span", (vDisp("timeline_handoff","pending_verify") + " " + g.pending_runs), "tl-hist-badge");
            }
            if (uniqueReasons.length > 1 && g.reason) {
              put(d, "div", label(g.reason), "tl-hist-meta");
            }
            const filled = ["plan_id", "dataset_ref", "protocol_ref", "config_version"]
              .filter(k => g.scope[k])
              .map(k => scopeLabels[k] + "：" + g.scope[k]);
            if (filled.length) {
              put(d, "div", filled.join(" · "), "tl-hist-meta");
            }
            const missing = ["dataset_ref", "protocol_ref", "config_version"].filter(k => !g.scope[k]);
            if (missing.length) {
              put(d, "div", (IS_EN ? "Unrecorded: " : "未记录：") + missing.map(k => scopeLabels[k]).join("、"), "tl-hist-meta");
            }
            const runsWrap = put(d, "div", "");
            for (const run of g.members) member(runsWrap, run);
            const actRow = put(d, "div", "");
            makeCopyBtn(actRow, buildLinkCmd(g.members.map(m => m.batch_id)), IS_EN ? "Copy confirm command" : "复制本地确认命令");
          }
          if (filtered.length > limit) {
            const more = put(listWrap, "button", (IS_EN ? "Show more (" : "展开更多（剩余 ") + (filtered.length - limit) + (IS_EN ? ")" : " 组）"), "btn-sm");
            more.type = "button";
            more.onclick = () => renderCandidates(limit + 30);
          }
        }
        filterInput.oninput = () => renderCandidates(20);
        renderCandidates(20);
      } else {
        put(body, "p", IS_EN ? "No unlinked candidate groups right now." : "当前没有待整理的候选分组。", "muted");
      }

      if ((data.unclassified || []).length) {
        const other = put(body, "details", "");
        put(other, "summary", (IS_EN ? "Unclassified" : "未归类") + " · " + data.unclassified.length);
        for (const run of data.unclassified) {
          const line = put(other, "div", ""); member(line, run); put(line, "span", label(run.reason), "muted");
        }
      }
      if ((data.active_links || []).length) {
        const active = put(body, "details", "");
        put(active, "summary", (IS_EN ? "Active links" : "生效中的关联") + " · " + data.active_links.length);
        for (const link of data.active_links) {
          const row = put(active, "div", "");
          row.style.marginTop = "8px";
          const action = link.edit ? label(link.edit.operation) + " · " : "";
          const titleEl = put(row, "div", action + link.timeline_group.task_title + " / " + link.timeline_group.group_title);
          titleEl.style.fontWeight = "600";
          titleEl.title = link.link_event_id;
          put(row, "div", link.batch_ids.slice(0, 8).join(" · ") + (link.batch_ids.length > 8 ? " … (" + link.batch_ids.length + ")" : ""), "tl-hist-meta");
          makeCopyBtn(row, buildUndoCmd(link.link_event_id), IS_EN ? "Copy undo command" : "复制撤销命令");
        }
      }
    } catch (e) {
      if (request === historyRequest) body.textContent = reviewError();
    }
  }

  function resetTimeline() {
    closeHistory();
    tlRequest++; tlOverview = true; tlNavSeq = null;
    timelineData = null; selectedSeq = null; tlMode = "tasks"; tlQuery = "";
    tlMatches = []; tlExpanded.clear(); tlJumpHistory.length = 0;
    tlSegmentsInitialized = false; tlMobileDetail = false; tlReveal = false;
    document.getElementById("tlSearch").value = "";
    for (const id of ["tlRail","tlSnapshotPanel","tlLaterPanel","tlSelectedMeta","tlHint","tlStepCounter"]) {
      document.getElementById(id).replaceChildren();
    }
  }

  function setupTimelineControls() {
    const history = document.getElementById("tlHistoryBtn");
    history.textContent = vDisp("timeline_history","history_preview");
    history.onclick = () => showHistory();
    const handoff = document.getElementById("tlHandoffBtn");
    handoff.textContent = vDisp("timeline_handoff","handoff");
    handoff.onclick = () => showHistory(true);
    const close = document.getElementById("tlHistoryClose");
    close.textContent = IS_EN ? "Close" : "关闭";
    close.onclick = closeHistory;
    for (const [id,mode] of [["tlTasks","tasks"],["tlGroups","groups"],["tlAll","all"]]) {
      const btn = document.getElementById(id);
      btn.textContent = vDisp("timeline_view", mode);
      btn.setAttribute("aria-pressed", String(tlMode === mode));
      btn.onclick = () => {
        tlMode = mode; tlOverview = true; tlSegmentsInitialized = false;
        renderTimeline();
      };
    }
    const search = document.getElementById("tlSearch");
    search.placeholder = IS_EN ? "Search tasks, runs, dates or #sequence" : "搜索任务、批次、日期或 #序号";
    search.setAttribute("aria-label", search.placeholder);
    search.oninput = () => {
      tlQuery = search.value.trim().toLowerCase();
      tlSegmentsInitialized = false;
      renderTimeline();
    };
  }

  function renderTimeline() {
    if (!timelineData) return;
    const nodes = timelineData.timeline_nodes || [];
    const emptyEl = document.getElementById("tlEmptyState");
    const splitEl = document.getElementById("tlSplitPanel");

    if (nodes.length === 0) {
      emptyEl.textContent = T.tlEmpty;
      emptyEl.classList.remove("hidden");
      splitEl.classList.add("hidden");
      return;
    }
    emptyEl.classList.add("hidden");
    splitEl.classList.remove("hidden");
    splitEl.classList.toggle("mobile-detail", tlMobileDetail);

    const curSeq = timelineData.selected_seq;
    tlNavSeq = curSeq;
    setupTimelineControls();
    const rows = timelineRows(nodes, curSeq);
    const curIdx = tlMatches.findIndex(n => n.ledger_seq === curSeq);
    const segments = groupConsecutiveMonths(rows);
    const hint = document.getElementById("tlHint");
    hint.textContent = !rows.length ? (IS_EN ? "No matches. Clear search to see all events." : "没有匹配记录，请清空搜索。")
      : tlQuery ? (IS_EN ? tlMatches.length + " matching events · totals cover full groups" :
                 "匹配 " + tlMatches.length + " 条记录 · 统计保留全组口径")
      : tlMode === "all" ? (IS_EN ? "Original event order" : "按原始事件序号排列")
      : !(timelineData.navigation_tasks || []).length ? (IS_EN ? "No groups yet. Showing original events; see \"History preview\" for past runs." : "尚无分组，按原始记录展示；历史批次可在「历史整理预览」查看建议。")
      : (IS_EN ? "Latest activity · select an event to replay" : "按最近活动排列 · 选择记录回放当时状态");

    // Initialize collapsed state: if many nodes (> 24), collapse segments other than the selected node's segment
    if (!tlSegmentsInitialized) {
      tlCollapsedSegments.clear();
      if (!tlQuery && rows.length > 24) {
        for (const seg of segments) {
          if (!seg.nodes.some((n) => n.active || n.ledger_seq === curSeq)) {
            tlCollapsedSegments.add(seg.segId);
          }
        }
      }
      tlSegmentsInitialized = true;
    } else if (tlReveal) {
      // Reveal keyboard jumps without reopening a month the reader just collapsed.
      for (const seg of segments) {
        if (seg.nodes.some((n) => n.active || n.ledger_seq === curSeq)) {
          tlCollapsedSegments.delete(seg.segId);
        }
      }
    }

    document.getElementById("tlStepCounter").textContent = tlMode === "all" && curIdx >= 0
      ? T.tlStep(curIdx + 1, tlMatches.length)
      : (IS_EN ? rows.length + " entries" : rows.length + " 项");

    document.getElementById("tlPrevBtn").disabled = curIdx <= 0;
    document.getElementById("tlNextBtn").disabled = !tlMatches.length || curIdx >= tlMatches.length - 1;

    const toggleMonthsBtn = document.getElementById("tlToggleMonthsBtn");
    if (segments.length > 1) {
      toggleMonthsBtn.classList.remove("hidden");
      const anyCollapsed = segments.some((s) => tlCollapsedSegments.has(s.segId));
      toggleMonthsBtn.textContent = anyCollapsed ? T.tlExpandAll : T.tlCollapseOthers;
      toggleMonthsBtn.onclick = () => {
        if (anyCollapsed) {
          tlCollapsedSegments.clear();
        } else {
          for (const seg of segments) {
            if (!seg.nodes.some((n) => n.active || n.ledger_seq === curSeq)) tlCollapsedSegments.add(seg.segId);
          }
        }
        renderTimeline();
      };
    } else {
      toggleMonthsBtn.classList.add("hidden");
    }

    // Jump-back button when user followed a Later Change link (e.g. #9 -> #16 -> return to #9)
    const jumpBackBtn = document.getElementById("tlJumpBackBtn");
    if (tlJumpHistory.length > 0) {
      const backSeq = tlJumpHistory[tlJumpHistory.length - 1];
      jumpBackBtn.textContent = T.tlJumpBack(backSeq);
      jumpBackBtn.classList.remove("hidden");
      jumpBackBtn.onclick = () => {
        tlReveal = true;
        selectedSeq = tlJumpHistory.pop();
        loadTimeline().catch((e) => showBanner(T.loadFailed + e.message, "err"));
      };
    } else {
      jumpBackBtn.classList.add("hidden");
    }

    // Render left vertical segmented timeline
    const rail = document.getElementById("tlRail");
    const prevLeftScroll = rail.scrollTop || 0;
    rail.replaceChildren();

    let activeBtnEl = null;
    for (const seg of segments) {
      const grp = document.createElement("div");
      grp.className = "tl-month-group";
      const isCol = tlCollapsedSegments.has(seg.segId);

      const mBtn = document.createElement("button");
      mBtn.type = "button";
      mBtn.className = "tl-month-btn";
      const mLeft = document.createElement("span");
      mLeft.textContent = `${isCol ? "▸" : "▾"}  ${fmtMonthHeading(seg.monthKey)}`;
      const mCnt = document.createElement("span");
      mCnt.className = "mono";
      mCnt.textContent = String(seg.nodes.length);
      mBtn.appendChild(mLeft);
      mBtn.appendChild(mCnt);
      mBtn.onclick = () => {
        if (tlCollapsedSegments.has(seg.segId)) tlCollapsedSegments.delete(seg.segId);
        else tlCollapsedSegments.add(seg.segId);
        renderTimeline();
      };
      grp.appendChild(mBtn);

      if (!isCol) {
        const list = document.createElement("div");
        list.className = "tl-events";
        function addLeaf(list, n) {
          const isAct = n.ledger_seq === curSeq;
          const item = document.createElement("button");
          item.type = "button";
          item.className = "tl-item " + dotClassForTimelineNode(n) + (isAct ? " active" : "");

          const meta = document.createElement("div");
          meta.className = "tl-item-meta";
          const md = fmtMonthDay(n.occurred_at) || T.unknownTime;
          meta.textContent = `${md} · #${n.ledger_seq}`;
          const kind = document.createElement("span");
          kind.className = "tl-kind";
          kind.textContent = n.type_label || (IS_EN ? "Event" : "记录");
          meta.appendChild(kind);
          if (isAct) item.setAttribute("aria-current", "step");
          item.appendChild(meta);

          const ttl = document.createElement("div");
          ttl.className = "tl-item-title";
          ttl.textContent = n.title;
          item.appendChild(ttl);

          item.onclick = () => {
            tlLeftScrollSaved = rail.scrollTop || 0;
            tlJumpHistory.length = 0;
            selectedSeq = n.ledger_seq;
            tlMobileDetail = true;
            loadTimeline().catch((e) => showBanner(T.loadFailed + e.message, "err"));
          };
          list.appendChild(item);
          if (isAct) activeBtnEl = item;
        }
        timelinePage(list,seg.nodes,(n,container) => {
          if (n.branch) {
            const details = timelineBranch(n, addLeaf);
            container.appendChild(details);
            if (n.active && !activeBtnEl) activeBtnEl = details;
          } else addLeaf(container, n);
        },seg.nodes.findIndex(n => n.active || n.ledger_seq === curSeq));
        grp.appendChild(list);
      }
      rail.appendChild(grp);
    }

    tlReveal = false;
    rail.scrollTop = prevLeftScroll;
    if (!tlQuery && activeBtnEl && typeof activeBtnEl.scrollIntoView === "function") {
      try { activeBtnEl.scrollIntoView({ block: "nearest" }); } catch (_e) {}
    }

    const overview = rows.find(row => row.branch && row.active);
    if (tlQuery && curIdx < 0 && !tlMobileDetail) {
      const message = document.createElement("p");
      message.className = "muted";
      message.textContent = rows.length ? (IS_EN ? "Choose a result to replay." : "选择一条搜索结果查看回放。") : hint.textContent;
      document.getElementById("tlSnapshotPanel").replaceChildren(message);
      document.getElementById("tlLaterPanel").replaceChildren();
      document.getElementById("tlSelectedMeta").textContent = "";
      return;
    }
    if (tlOverview && overview && !tlQuery && !tlMobileDetail) {
      taskOverview(overview);
      return;
    }

    // Render right detail reading pane
    const sel = timelineData.selected_node;
    document.getElementById("tlSelectedMeta").textContent = sel
      ? `${fmtDateShort(sel.occurred_at) || T.unknownTime} · #${sel.ledger_seq}`
      : `#${curSeq}`;

    const snapPanel = document.getElementById("tlSnapshotPanel");
    snapPanel.replaceChildren();

    const hTitle = document.createElement("h2");
    hTitle.style.fontSize = "18px"; hTitle.style.margin = "0 0 6px";
    hTitle.textContent = sel ? sel.title : T.tlStateTitle(curSeq);
    snapPanel.appendChild(hTitle);

    if (sel) {
      const ratRow = document.createElement("div");
      ratRow.style.marginBottom = "10px";
      const rLbl = document.createElement("span");
      rLbl.className = "muted"; rLbl.style.marginRight = "8px"; rLbl.textContent = sel.record_summary != null ? T.tlRecordLabel : T.tlRationaleLabel;
      ratRow.appendChild(rLbl);
      if (sel.rationale_missing) {
        ratRow.appendChild(makePill(T.tlRationaleMissing, "pill pill-warn"));
      } else {
        const rTxt = document.createElement("span");
        rTxt.textContent = sel.record_summary ?? (sel.rationale || sel.title);
        ratRow.appendChild(rTxt);
      }
      snapPanel.appendChild(ratRow);
    }

    // Box 1: State at #seq (zero future leakage)
    const stateBox = document.createElement("div");
    stateBox.className = "tl-box";
    const sbHead = document.createElement("div");
    sbHead.style.fontWeight = "650"; sbHead.style.color = "var(--record)"; sbHead.style.marginBottom = "8px";
    sbHead.textContent = T.tlStateTitle(curSeq);
    stateBox.appendChild(sbHead);

    const st = timelineData.state_at_seq || {};
    const m = st.meta || {};
    const kv = document.createElement("div");
    kv.className = "tl-kv-grid";
    for (const [k, v] of [
      [IS_EN ? "Active Objective" : "研究目标", m.active_objective || T.notRecorded],
      [IS_EN ? "Active Plan" : "研究计划", m.active_plan || T.notRecorded],
      [IS_EN ? "Frozen Dataset" : "冻结数据集", m.active_dataset || T.notRecorded],
      [IS_EN ? "Frozen Protocol" : "冻结协议", m.active_protocol || T.notRecorded],
    ]) {
      const item = document.createElement("div");
      item.className = "tl-kv-item";
      const ke = document.createElement("div"); ke.className = "tl-kv-k"; ke.textContent = k;
      const ve = document.createElement("div"); ve.className = "tl-kv-v";
      ve.textContent = /^待补充（已完成研究档案注册，后续填入(核心研究目标|初始研究计划摘要)）$/.test(v)
        ? (IS_EN ? "Pending" : "待补充") : v;
      item.appendChild(ke); item.appendChild(ve);
      kv.appendChild(item);
    }
    stateBox.appendChild(kv);

    const renderSnapList = (heading, items, fmtFn) => {
      if (items?.length && (heading === T.tlClaims || heading === T.tlEvidence)) {
        const section = document.createElement("details");
        const label = document.createElement("summary");
        label.style.cssText = "font-size:14px;font-weight:600;cursor:pointer;padding:10px 0";
        label.textContent = heading + " · " + items.length;
        section.appendChild(label);
        stateBox.appendChild(section);
        section.addEventListener("toggle", () => {
          if (!section.open || section.childElementCount > 1) return;
          timelinePage(section,items,(it,container) => container.appendChild(fmtFn(it)));
        });
        return;
      }
      const hh = document.createElement("div");
      hh.style.fontWeight = "600"; hh.style.fontSize = "14px"; hh.style.margin = "10px 0 5px";
      hh.textContent = heading;
      stateBox.appendChild(hh);
      if (!items || items.length === 0) {
        const p = document.createElement("div");
        p.className = "muted"; p.style.fontSize = "12px"; p.textContent = T.noItems;
        stateBox.appendChild(p);
        return;
      }
      timelinePage(stateBox,items,(it,container) => container.appendChild(fmtFn(it)));
    };

    renderSnapList(T.tlClaims, st.claims, (c) => {
      const d = document.createElement("div");
      d.className = "sub-list-item";
      d.style.display = "flex"; d.style.justifyContent = "space-between"; d.style.alignItems = "center"; d.style.gap = "8px";
      const s = document.createElement("span");
      s.textContent = `${c.pool_id} / ${c.metric_name}: ${c.value_text}`;
      d.appendChild(s);
      d.appendChild(makePill(c.status_label, pillClassForStatus(c.status)));
      return d;
    });

    if (st.open_conflicts && st.open_conflicts.length > 0) {
      renderSnapList(T.tlConflicts, st.open_conflicts, (cf) => {
        const d = document.createElement("div");
        d.className = "sub-list-item";
        d.textContent = `${cf.conflict_id} (${cf.scope_key}) · ${cf.status_label}`;
        return d;
      });
    }

    renderSnapList(T.tlEvidence, st.evidence, (ev) => {
      const d = document.createElement("div");
      d.className = "sub-list-item";
      d.style.display = "flex"; d.style.alignItems = "center"; d.style.gap = "8px";
      d.appendChild(makeSourceButton({ kind: "evidence", uri: ev.uri }));
      const s = document.createElement("span");
      s.className = "muted mono";
      s.textContent = `v${ev.version} · ${ev.availability_label}`;
      d.appendChild(s);
      return d;
    });

    snapPanel.appendChild(stateBox);

    // Box 2: Later Changes (placed IMMEDIATELY below State at #seq so both are visible above the fold!)
    const laterPanel = document.getElementById("tlLaterPanel");
    laterPanel.replaceChildren();
    const laterBox = document.createElement("div");
    laterBox.className = "tl-box tl-box-later";
    const lh = document.createElement("div");
    lh.style.fontWeight = "650"; lh.style.color = "var(--pivot)"; lh.style.marginBottom = "8px";
    lh.textContent = T.tlLaterTitle;
    laterBox.appendChild(lh);

    const later = timelineData.later_changes || [];
    if (later.length === 0) {
      const p = document.createElement("div");
      p.className = "muted"; p.style.fontSize = "12px"; p.textContent = T.tlNoLater;
      laterBox.appendChild(p);
    } else {
      for (const ch of later) {
        const row = document.createElement("div");
        row.className = "sub-list-item";
        const top = document.createElement("div");
        top.style.display = "flex"; top.style.alignItems = "center"; top.style.justifyContent = "space-between"; top.style.gap = "8px"; top.style.flexWrap = "wrap";
        const left = document.createElement("div");
        left.style.display = "flex"; left.style.gap = "6px"; left.style.alignItems = "center"; left.style.flexWrap = "wrap";
        const dt = document.createElement("span");
        dt.className = "mono muted";
        dt.textContent = fmtDateShort(ch.occurred_at) || `#${ch.ledger_seq}`;
        left.appendChild(dt);
        const changeTone = {
          claim_downgrade: "danger", conflict_downgrade: "danger", plan_abandoned: "danger",
          objective_revised: "warn", baseline_revised: "restricted", plan_superseded: "purple",
          conflict_resolved: "ok", claim_revision: "ok",
        }[ch.change_kind] || "muted";
        left.appendChild(makePill(ch.change_label, "pill pill-" + changeTone));
        top.appendChild(left);

        const jumpBtn = document.createElement("button");
        jumpBtn.type = "button";
        jumpBtn.className = "btn-link";
        jumpBtn.textContent = T.tlJumpTo(ch.ledger_seq);
        jumpBtn.onclick = () => {
          tlReveal = true;
          tlQuery = ""; document.getElementById("tlSearch").value = "";
          tlJumpHistory.push(curSeq);
          selectedSeq = ch.ledger_seq;
          loadTimeline().catch((e) => showBanner(T.loadFailed + e.message, "err"));
        };
        top.appendChild(jumpBtn);
        row.appendChild(top);

        const desc = document.createElement("div");
        desc.style.marginTop = "4px";
        desc.textContent = ch.summary || ch.target_id || "";
        row.appendChild(desc);

        if (ch.source_ref) {
          const rr = document.createElement("div");
          rr.className = "ref-row";
          rr.appendChild(makeSourceButton(ch.source_ref));
          row.appendChild(rr);
        }
        laterBox.appendChild(row);
      }
    }
    laterPanel.appendChild(laterBox);

    // Box 3: Unreconstructible historical items (explicitly never substituted by current working file)
    const unrec = timelineData.unreconstructible_items || [];
    if (unrec.length > 0) {
      const ubox = document.createElement("details");
      ubox.className = "tl-box tl-box-unrec";
      const uh = document.createElement("summary");
      uh.style.cursor = "pointer";
      uh.style.fontWeight = "600"; uh.style.fontSize = "12.5px"; uh.style.marginBottom = "6px";
      uh.textContent = T.tlUnrecTitle + " · " + unrec.length;
      ubox.appendChild(uh);
      for (const u of unrec) {
        const line = document.createElement("div");
        line.style.marginBottom = "5px"; line.style.fontSize = "12px";
        line.appendChild(makePill(IS_EN ? "Cannot Reconstruct" : "无法还原", "pill pill-warn"));
        const sp = document.createElement("span");
        sp.style.marginLeft = "6px"; sp.textContent = u.reason;
        line.appendChild(sp);
        if (u.doc_id && u.doc_id !== "07") {
          const btnWrap = document.createElement("span");
          btnWrap.style.marginLeft = "6px";
          btnWrap.appendChild(makeSourceButton(
            { kind: "doc", doc_id: u.doc_id, filename: u.filename },
            `${u.filename} ${T.tlCurrentFileNote}`
          ));
          line.appendChild(btnWrap);
        }
        ubox.appendChild(line);
      }
      laterPanel.appendChild(ubox);
    }

    // Collapsible Provenance & Approval Info
    if (sel) {
      const prov = document.createElement("div");
      prov.className = "prov-box";
      const pToggle = document.createElement("button");
      pToggle.type = "button"; pToggle.className = "prov-toggle";
      pToggle.textContent = (tlProvOpen ? "▾ " : "▸ ") + T.tlProvenance;
      const pBody = document.createElement("div");
      pBody.className = tlProvOpen ? "" : "hidden";
      pBody.style.marginTop = "6px";
      pToggle.onclick = () => {
        tlProvOpen = !tlProvOpen;
        pToggle.textContent = (tlProvOpen ? "▾ " : "▸ ") + T.tlProvenance;
        pBody.classList.toggle("hidden", !tlProvOpen);
      };
      prov.appendChild(pToggle);

      const metaLine = document.createElement("div");
      metaLine.className = "muted mono";
      metaLine.style.marginBottom = "6px";
      metaLine.textContent = [
        fmtDateTime(sel.occurred_at),
        `seq=#${sel.ledger_seq}`,
        sel.actor ? `actor=${sel.actor}` : "",
        sel.grant_scope ? `scope=${sel.grant_scope}` : "",
        sel.receipt_id ? `receipt=${sel.receipt_id}` : "",
      ].filter(Boolean).join(" · ");
      pBody.appendChild(metaLine);
      if (sel.source_refs && sel.source_refs.length > 0) {
        const rr = document.createElement("div");
        rr.className = "ref-row";
        for (const r of sel.source_refs) rr.appendChild(makeSourceButton(r));
        pBody.appendChild(rr);
      }
      prov.appendChild(pBody);
      laterPanel.appendChild(prov);
    }

    // Reset right pane scroll to top when switching decisions
    const rightScroll = document.getElementById("tlRightScroll");
    if (rightScroll) rightScroll.scrollTop = 0;
  }

  // ---------------- LOADING & NAVIGATION ----------------

  async function loadRoadmap() {
    roadmapData = await callTool("review_roadmap", {});
    renderRoadmap();
  }

  async function loadExperiments() {
    const args = {};
    const p = document.getElementById("filterPlan").value;
    const ex = document.getElementById("filterExec").value;
    const cl = document.getElementById("filterClaim").value;
    const since = document.getElementById("filterSince").value.trim();
    const until = document.getElementById("filterUntil").value.trim();
    const q = document.getElementById("filterQuery").value.trim();
    if (p) args.plan_id = p;
    if (ex) args.execution_status = ex;
    if (cl) args.claim_status = cl;
    if (since) args.since = since;
    if (until) args.until = until;
    if (q) args.query = q;
    if (selectedCompareIds.length >= 2) {
      args.compare_batch_ids = [...selectedCompareIds];
      if (baselineBatchId) args.baseline_batch_id = baselineBatchId;
    }
    experimentsData = await callTool("review_experiments", args);
    renderExperiments();
  }

  async function loadTimeline() {
    const args = { navigation: true };
    if (selectedSeq !== null && selectedSeq !== undefined) args.at_seq = selectedSeq;
    const req = ++tlRequest;
    const result = await callTool("review_timeline", args);
    if (req !== tlRequest) return;
    tlOverview = args.at_seq === undefined;
    timelineData = result;
    selectedSeq = timelineData.selected_seq;
    renderTimeline();
  }

  async function switchView(viewName) {
    closeHistory();
    activeView = viewName;
    document.getElementById("roadmapView").classList.toggle("hidden", viewName !== "roadmap");
    document.getElementById("experimentsView").classList.toggle("hidden", viewName !== "experiments");
    document.getElementById("timelineView").classList.toggle("hidden", viewName !== "timeline");
    document.getElementById("tabRoadmap").classList.toggle("active", viewName === "roadmap");
    document.getElementById("tabExperiments").classList.toggle("active", viewName === "experiments");
    document.getElementById("tabTimeline").classList.toggle("active", viewName === "timeline");
    try {
      showBanner("", "");
      if (viewName === "roadmap") await loadRoadmap();
      else if (viewName === "experiments") await loadExperiments();
      else if (viewName === "timeline") await loadTimeline();
    } catch (err) {
      showBanner(T.loadFailed + (err.message || err), "err");
    }
  }

  function stepTimeline(delta) {
    if (!timelineData) return;
    const nodes = tlMatches;
    const idx = nodes.findIndex((n) => n.ledger_seq === tlNavSeq);
    const nextIdx = idx + delta;
    if (nextIdx >= 0 && nextIdx < nodes.length) {
      tlReveal = true;
      tlJumpHistory.length = 0;
      selectedSeq = nodes[nextIdx].ledger_seq;
      loadTimeline().catch((e) => showBanner(T.loadFailed + e.message, "err"));
    }
  }

  // Roadmap Pan (mouse drag) + Zoom controls
  (() => {
    const wrap = document.getElementById("roadmapGraph");
    let drag = null;
    if (wrap && wrap.addEventListener) {
      wrap.addEventListener("mousedown", (e) => {
        if (e.button !== 0 || (e.target && e.target.closest && e.target.closest(".rm-node-group"))) return;
        drag = { x: e.clientX, y: e.clientY, left: wrap.scrollLeft, top: wrap.scrollTop };
        wrap.classList.add("dragging");
      });
      window.addEventListener("mousemove", (e) => {
        if (!drag) return;
        wrap.scrollLeft = drag.left - (e.clientX - drag.x);
        wrap.scrollTop = drag.top - (e.clientY - drag.y);
      });
      window.addEventListener("mouseup", () => {
        if (!drag) return;
        drag = null;
        wrap.classList.remove("dragging");
      });
    }
  })();

  document.getElementById("rmZoomInBtn").onclick = () => {
    roadmapZoom = Math.min(1.6, Math.round((roadmapZoom + 0.15) * 100) / 100);
    renderRoadmap();
  };
  document.getElementById("rmZoomOutBtn").onclick = () => {
    roadmapZoom = Math.max(0.7, Math.round((roadmapZoom - 0.15) * 100) / 100);
    renderRoadmap();
  };
  document.getElementById("rmBackMainlineBtn").onclick = () => {
    roadmapZoom = 1.0;
    renderRoadmap();
    scrollRoadmapToMainline();
  };
  document.getElementById("unlinkedToggleBtn").onclick = () => {
    roadmapUnlinkedOpen = !roadmapUnlinkedOpen;
    renderRoadmap();
  };

  document.getElementById("tabRoadmap").onclick = () => switchView("roadmap");
  document.getElementById("tabExperiments").onclick = () => switchView("experiments");
  document.getElementById("tabTimeline").onclick = () => switchView("timeline");
  document.getElementById("refreshBtn").onclick = () => switchView(activeView);

  document.getElementById("groupBySelect").onchange = () => {
    expGroupBy = document.getElementById("groupBySelect").value;
    renderExperiments();
  };
  document.getElementById("granDay").onclick = () => { expGranularity = "day"; renderExperiments(); };
  document.getElementById("granWeek").onclick = () => { expGranularity = "week"; renderExperiments(); };
  document.getElementById("granMonth").onclick = () => { expGranularity = "month"; renderExperiments(); };
  document.getElementById("expModePanorama").onclick = () => { expSubMode = "panorama"; renderExperiments(); };
  document.getElementById("expModeTable").onclick = () => { expSubMode = "table"; renderExperiments(); };
  document.getElementById("applyFiltersBtn").onclick = () => loadExperiments().catch((e) => showBanner(T.loadFailed + e.message, "err"));
  document.getElementById("clearFiltersBtn").onclick = () => {
    document.getElementById("filterPlan").value = "";
    document.getElementById("filterExec").value = "";
    document.getElementById("filterClaim").value = "";
    document.getElementById("filterSince").value = "";
    document.getElementById("filterUntil").value = "";
    document.getElementById("filterQuery").value = "";
    loadExperiments().catch((e) => showBanner(T.loadFailed + e.message, "err"));
  };
  document.getElementById("clearCompareBtn").onclick = () => {
    selectedCompareIds.length = 0;
    baselineBatchId = null;
    compareOpen = false;
    loadExperiments().catch((e) => showBanner(T.loadFailed + e.message, "err"));
  };
  document.getElementById("startCompareBtn").onclick = async () => {
    if (selectedCompareIds.length < 2) return;
    compareOpen = true;
    await loadExperiments();
  };
  document.getElementById("closeCompareBtn").onclick = () => {
    compareOpen = false;
    document.getElementById("comparisonPanel").classList.add("hidden");
  };
  document.getElementById("diffOnlyToggle").onclick = () => {
    diffOnlyMode = !diffOnlyMode;
    if (experimentsData && compareOpen) renderComparison(experimentsData.comparison);
  };

  document.getElementById("tlPrevBtn").onclick = () => stepTimeline(-1);
  document.getElementById("tlNextBtn").onclick = () => stepTimeline(1);
  document.getElementById("tlMobileBackBtn").onclick = () => {
    tlMobileDetail = false;
    renderTimeline();
    const rail = document.getElementById("tlRail");
    if (rail) rail.scrollTop = tlLeftScrollSaved;
  };
  document.getElementById("closeSourceModalBtn").onclick = closeSourceModal;
  document.getElementById("sourceModal").onclick = (e) => {
    if (e.target === document.getElementById("sourceModal")) closeSourceModal();
  };
  window.addEventListener("keydown", (e) => {
    const tag = e.target && e.target.tagName ? e.target.tagName.toUpperCase() : "";
    const inInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
    if (e.key === "Escape") {
      if (!document.getElementById("sourceModal").classList.contains("hidden")) closeSourceModal();
      else if (activeView === "roadmap" && selectedRoadmapNodeId) {
        saveRoadmapViewport();
        roadmapLastFocusId = selectedRoadmapNodeId;
        selectedRoadmapNodeId = null;
        renderRoadmap();
        restoreRoadmapViewport();
      }
      else if (activeView === "experiments" && inspectedBatchId) { inspectedBatchId = null; renderExperiments(); }
    } else if (document.getElementById("tlHistoryDialog").open) {
      return;
    } else if (!inInput && activeView === "timeline" && (e.key === "ArrowUp" || e.key === "ArrowLeft")) {
      e.preventDefault();
      stepTimeline(-1);
    } else if (!inInput && activeView === "timeline" && (e.key === "ArrowDown" || e.key === "ArrowRight")) {
      e.preventDefault();
      stepTimeline(1);
    }
  });

  if (IS_LOCAL_HTTP) {
    const stopBtn = document.getElementById("stopLocalBtn");
    const recBtn = document.getElementById("reconnectLocalBtn");
    if (stopBtn) {
      stopBtn.classList.remove("hidden");
      stopBtn.onclick = async () => {
        stopBtn.disabled = true;
        try {
          await stopLocalService();
          showBanner(T.serviceStopped, "ok");
        } catch (err) {
          showBanner(err.message || String(err), "err");
          stopBtn.disabled = false;
        }
      };
    }
    if (recBtn) {
      recBtn.onclick = async () => {
        recBtn.disabled = true;
        recBtn.textContent = T.reconnecting;
        try {
          await reconnectLocalService();
          showBanner(T.reconnectOk, "ok");
          if (stopBtn) stopBtn.disabled = false;
          await switchView(activeView);
        } catch (err) {
          showBanner(T.reconnectFail + (err.message || err), "err");
        } finally {
          recBtn.disabled = false;
          recBtn.textContent = T.reconnectBtn;
        }
      };
    }
  }

  applyStaticI18n();
  const initialHash = (typeof location !== "undefined" && location.hash) ? location.hash.replace("#", "").toLowerCase() : "";
  const startView = (initialHash === "experiments" || initialHash === "timeline") ? initialHash : "roadmap";
  initializePanel("research-ledger-review-workbench", "0.3.0").then(async () => {
    const rBtn = document.getElementById("refreshBtn");
    await rlBindingInit({
      mountButtonEl: document.getElementById("bindingMount"),
      onBound: async () => {
        if (rBtn) rBtn.disabled = false;
        roadmapData = null;
        experimentsData = null;
        resetTimeline();
        await switchView(activeView || startView);
      },
      onUnbound: () => {
        resetTimeline();
        if (rBtn) rBtn.disabled = true;
        showBanner(IS_EN ? "Select a research ledger to view." : "请先选择要查看的研究账本。", "warn");
      }
    });
  }).catch((err) => {
    showBanner(T.loadFailed + (err.message || err), "err");
  });
})();
</script>
</body>
</html>
"""


def _build_ui_vocab_payload(ui_lang: str) -> dict[str, Any]:
    """Serialize authoritative core enums and read-only display_terms for `ui_lang` from DEFAULT_VOCAB."""
    enums_out: dict[str, dict[str, str]] = {}
    for domain, entries in DEFAULT_VOCAB.enums.items():
        enums_out[domain] = {k: DEFAULT_VOCAB.label(domain, k, lang=ui_lang) for k in entries}
    disp_out: dict[str, dict[str, str]] = {}
    for domain, entries in DEFAULT_VOCAB.display_terms.items():
        disp_out[domain] = {k: DEFAULT_VOCAB.display_label(domain, k, lang=ui_lang) for k in entries}
    return {"version": DEFAULT_VOCAB.version, "lang": ui_lang, "enums": enums_out, "display_terms": disp_out}


def render_research_review_html(
    *,
    lang: str = "zh",
    transport: str = "local_http",
    local_config: dict[str, Any] | None = None,
    binding_config: dict[str, Any] | None = None,
) -> str:
    """Return single-file self-contained Research Review HTML for loopback HTTP or MCP Apps."""
    ui_lang = "en" if str(lang or "zh").strip().lower().startswith("en") else "zh"
    if transport == "local_http":
        cfg_json = json.dumps(local_config or {}, ensure_ascii=False).replace("</", "<\\/")
        bridge = LOCAL_HTTP_BRIDGE.replace("__LOCAL_CONFIG__", cfg_json) + "\n" + BINDING_WIDGET_JS
    elif transport == "mcp_app":
        bridge = render_app_bridge(binding_config) + "\n" + BINDING_WIDGET_JS
    else:
        raise ValidationError(f"Unsupported Research Review UI transport: {transport!r}")
    vocab_json = json.dumps(_build_ui_vocab_payload(ui_lang), ensure_ascii=False).replace("</", "<\\/")
    return (
        panel_html(_RESEARCH_REVIEW_UI_TEMPLATE, "review", ui_lang).replace("__UI_LANG__", ui_lang)
        .replace("__VOCAB_JSON__", vocab_json)
        .replace("__PALETTE__", PANEL_PALETTE)
        .replace("__BINDING_CSS__", BINDING_WIDGET_CSS)
        .replace("__PANEL_THEME__", PANEL_THEME_JS)
        .replace("__APP_BRIDGE__", bridge)
    )
