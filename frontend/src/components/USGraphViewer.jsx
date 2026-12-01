import React, { useEffect, useMemo, useState, useCallback } from 'react';
import ReactFlow, {
  Background,
  Controls,
  MiniMap,
  Handle,
  Position,
  MarkerType,
} from 'reactflow';
import 'reactflow/dist/style.css';
import dagre from 'dagre';
import {
  Search,
  GitBranch,
  CheckCircle2,
  X,
  ArrowLeft,
  ArrowRight,
  Layers,
  AlertTriangle,
  RefreshCw,
} from 'lucide-react';
import { API_BASE } from '../api/apiClient';

const GRADE_BANDS = {
  'K-3': ['K', '1', '2', '3'],
  '4-6': ['4', '5', '6'],
  '7-8': ['7', '8'],
  HS: ['HS'],
  ALL: ['K', '1', '2', '3', '4', '5', '6', '7', '8', 'HS'],
};

const ALL_GRADES = ['K', '1', '2', '3', '4', '5', '6', '7', '8', 'HS'];

const GRADE_COLORS = {
  K: '#f59e0b',
  '1': '#10b981',
  '2': '#14b8a6',
  '3': '#06b6d4',
  '4': '#3b82f6',
  '5': '#6366f1',
  '6': '#8b5cf6',
  '7': '#a855f7',
  '8': '#d946ef',
  HS: '#ec4899',
};

function USGraphNode({ data }) {
  const hasMatatag = data.matatag_matches && data.matatag_matches.length > 0;
  const gradeColor = GRADE_COLORS[data.grade] || '#64748b';

  let borderColor = hasMatatag ? 'rgba(16, 185, 129, 0.75)' : 'rgba(148, 163, 184, 0.3)';
  let boxShadow = hasMatatag
    ? '0 4px 16px rgba(16, 185, 129, 0.16)'
    : '0 4px 12px rgba(0, 0, 0, 0.25)';

  if (data.isSelected) {
    borderColor = '#a78bfa';
    boxShadow = '0 0 0 2px #a78bfa, 0 8px 24px rgba(139, 92, 246, 0.35)';
  } else if (data.highlightRole === 'upstream') {
    borderColor = '#f59e0b';
    boxShadow = '0 0 0 2px rgba(245, 158, 11, 0.7)';
  } else if (data.highlightRole === 'downstream') {
    borderColor = '#06b6d4';
    boxShadow = '0 0 0 2px rgba(6, 182, 212, 0.7)';
  }

  return (
    <div
      style={{
        width: 310,
        background: data.dimmed ? 'rgba(15, 23, 42, 0.55)' : 'rgba(15, 23, 42, 0.94)',
        opacity: data.dimmed ? 0.35 : 1,
        border: `1.5px solid ${borderColor}`,
        borderRadius: 12,
        padding: '10px 12px',
        color: '#f8fafc',
        fontSize: 12,
        boxShadow,
        transition: 'opacity 0.15s ease, border-color 0.15s ease',
      }}
    >
      <Handle
        type="target"
        position={data.layoutDir === 'TB' ? Position.Top : Position.Left}
        style={{ background: '#8b5cf6', width: 7, height: 7, border: 'none' }}
      />

      {/* Header Row */}
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6, marginBottom: 6 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <span style={{ fontWeight: 800, fontSize: 13, color: '#f8fafc', fontFamily: 'monospace' }}>
            {data.id}
          </span>
          <span
            style={{
              fontSize: 10,
              fontWeight: 700,
              padding: '1px 6px',
              borderRadius: 999,
              background: `${gradeColor}28`,
              color: gradeColor,
              border: `1px solid ${gradeColor}55`,
            }}
          >
            {data.grade === 'K' || data.grade === 'HS' ? data.grade : `G${data.grade}`}
          </span>
          {data.level === 'Sub-standard' && (
            <span
              style={{
                fontSize: 9.5,
                padding: '1px 5px',
                borderRadius: 4,
                background: 'rgba(148,163,184,0.16)',
                color: '#cbd5e1',
              }}
            >
              Sub
            </span>
          )}
        </div>
        <span style={{ fontSize: 10, color: '#94a3b8', fontWeight: 600 }}>{data.domain}</span>
      </div>

      {/* US Standard Description */}
      <div
        style={{
          fontSize: 11.5,
          lineHeight: 1.38,
          color: '#cbd5e1',
          display: '-webkit-box',
          WebkitLineClamp: 3,
          WebkitBoxOrient: 'vertical',
          overflow: 'hidden',
          marginBottom: hasMatatag ? 8 : 0,
        }}
      >
        {data.description}
      </div>

      {/* Corresponding MATATAG Math Nodes & Written Competencies */}
      {hasMatatag && (
        <div
          style={{
            marginTop: 6,
            padding: '7px 8px',
            borderRadius: 8,
            background: 'rgba(16, 185, 129, 0.12)',
            border: '1px solid rgba(16, 185, 129, 0.35)',
          }}
        >
          <div
            style={{
              fontSize: 10,
              fontWeight: 800,
              color: '#34d399',
              letterSpacing: '0.04em',
              marginBottom: 4,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
            }}
          >
            <span>MATATAG MATCH ({data.matatag_matches.length})</span>
          </div>
          {data.matatag_matches.slice(0, 2).map((m) => (
            <div
              key={m.lc_id}
              style={{
                marginBottom: 4,
                paddingBottom: 4,
                borderBottom: '1px solid rgba(16, 185, 129, 0.18)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 5, marginBottom: 2 }}>
                <span
                  style={{
                    fontFamily: 'monospace',
                    fontSize: 10.5,
                    fontWeight: 700,
                    color: '#6ee7b7',
                  }}
                >
                  {m.lc_id}
                </span>
                <span style={{ fontSize: 9.5, color: '#a7f3d0' }}>
                  G{m.grade} Q{m.quarter}
                </span>
              </div>
              <div
                style={{
                  fontSize: 11,
                  lineHeight: 1.32,
                  color: '#ecfdf5',
                  display: '-webkit-box',
                  WebkitLineClamp: 2,
                  WebkitBoxOrient: 'vertical',
                  overflow: 'hidden',
                }}
              >
                {m.competency}
              </div>
            </div>
          ))}
          {data.matatag_matches.length > 2 && (
            <div style={{ fontSize: 10, color: '#6ee7b7', fontWeight: 600 }}>
              +{data.matatag_matches.length - 2} more MATATAG LCs (click to view all)
            </div>
          )}
        </div>
      )}

      <Handle
        type="source"
        position={data.layoutDir === 'TB' ? Position.Bottom : Position.Right}
        style={{ background: '#10b981', width: 7, height: 7, border: 'none' }}
      />
    </div>
  );
}

const nodeTypes = { usNode: USGraphNode };

function estimateNodeHeight(node) {
  const matches = node.matatag_matches || [];
  if (matches.length === 0) return 115;
  const shown = Math.min(matches.length, 2);
  return 135 + shown * 64 + (matches.length > 2 ? 18 : 0);
}

function layoutWithDagre(rawNodes, rawEdges, direction = 'LR') {
  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({
    rankdir: direction,
    nodesep: direction === 'LR' ? 28 : 40,
    ranksep: direction === 'LR' ? 110 : 75,
    marginx: 30,
    marginy: 30,
  });

  rawNodes.forEach((n) => {
    g.setNode(n.id, { width: 310, height: estimateNodeHeight(n.data) });
  });

  // Use builds_towards and part_of for Dagre hierarchy layout
  rawEdges.forEach((e) => {
    if (e.data?.relation !== 'relates_to') {
      g.setEdge(e.source, e.target);
    }
  });

  dagre.layout(g);

  return rawNodes.map((n) => {
    const pos = g.node(n.id);
    const h = estimateNodeHeight(n.data);
    return {
      ...n,
      position: {
        x: (pos?.x ?? 0) - 155,
        y: (pos?.y ?? 0) - h / 2,
      },
    };
  });
}

export default function USGraphViewer() {
  const [graphData, setGraphData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Filters
  const [gradeBand, setGradeBand] = useState('K-3');
  const [singleGrade, setSingleGrade] = useState('');
  const [domainFilter, setDomainFilter] = useState('ALL');
  const [matchFilter, setMatchFilter] = useState('ALL'); // ALL | MATCHED | UNMATCHED
  const [searchQuery, setSearchQuery] = useState('');
  const [layoutDir, setLayoutDir] = useState('LR');
  const [showPrereqs, setShowPrereqs] = useState(true);
  const [showPartOf, setShowPartOf] = useState(true);
  const [showRelated, setShowRelated] = useState(false);

  // Selected node for inspector
  const [selectedNodeId, setSelectedNodeId] = useState(null);
  const [showComponents, setShowComponents] = useState(false);

  const fetchGraph = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetch(`${API_BASE}/parent/us-graph`);
      if (!res.ok) {
        const text = await res.text();
        throw new Error(`HTTP ${res.status}: ${text}`);
      }
      const data = await res.json();
      setGraphData(data);
    } catch (err) {
      setError(err.message || 'Failed to load US Math Knowledge Graph');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchGraph();
  }, [fetchGraph]);

  const nodeMap = useMemo(() => {
    if (!graphData) return {};
    const m = {};
    for (const n of graphData.nodes) m[n.id] = n;
    return m;
  }, [graphData]);

  // Adjacency for upstream/downstream inspection across the FULL graph
  const adjacency = useMemo(() => {
    const incoming = {};
    const outgoing = {};
    const related = {};
    if (!graphData) return { incoming, outgoing, related };
    for (const e of graphData.edges) {
      if (e.relation === 'builds_towards') {
        (outgoing[e.source] ||= []).push(e.target);
        (incoming[e.target] ||= []).push(e.source);
      } else if (e.relation === 'relates_to') {
        (related[e.source] ||= []).push(e.target);
      }
    }
    return { incoming, outgoing, related };
  }, [graphData]);

  const availableDomains = useMemo(() => {
    if (!graphData) return [];
    const allowedGrades = singleGrade
      ? new Set([singleGrade])
      : new Set(GRADE_BANDS[gradeBand] || ALL_GRADES);
    const set = new Set();
    for (const n of graphData.nodes) {
      if (allowedGrades.has(n.grade)) set.add(n.domain);
    }
    return Array.from(set).sort();
  }, [graphData, gradeBand, singleGrade]);

  const { flowNodes, flowEdges, visibleCount, visibleMatchedCount } = useMemo(() => {
    if (!graphData) {
      return { flowNodes: [], flowEdges: [], visibleCount: 0, visibleMatchedCount: 0 };
    }

    const allowedGrades = singleGrade
      ? new Set([singleGrade])
      : new Set(GRADE_BANDS[gradeBand] || ALL_GRADES);
    const q = searchQuery.trim().toLowerCase();

    const filtered = graphData.nodes.filter((n) => {
      if (!allowedGrades.has(n.grade)) return false;
      if (domainFilter !== 'ALL' && n.domain !== domainFilter) return false;
      const hasMatch = n.matatag_matches && n.matatag_matches.length > 0;
      if (matchFilter === 'MATCHED' && !hasMatch) return false;
      if (matchFilter === 'UNMATCHED' && hasMatch) return false;
      if (q) {
        const hay = [
          n.id,
          n.lc_code || '',
          n.domain || '',
          n.description || '',
          ...(n.hs_courses_traditional || []),
          ...(n.matatag_matches || []).flatMap((m) => [m.lc_id, m.competency, m.domain_name]),
        ]
          .join(' ')
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const visibleIds = new Set(filtered.map((n) => n.id));
    const upstreamSet = new Set(selectedNodeId ? adjacency.incoming[selectedNodeId] || [] : []);
    const downstreamSet = new Set(selectedNodeId ? adjacency.outgoing[selectedNodeId] || [] : []);

    const rawEdges = [];
    for (const e of graphData.edges) {
      if (!visibleIds.has(e.source) || !visibleIds.has(e.target)) continue;
      if (e.relation === 'builds_towards' && !showPrereqs) continue;
      if (e.relation === 'part_of' && !showPartOf) continue;
      if (e.relation === 'relates_to' && !showRelated) continue;

      const isIncident =
        selectedNodeId && (e.source === selectedNodeId || e.target === selectedNodeId);
      let stroke = '#8b5cf6';
      let strokeDasharray;
      if (e.relation === 'part_of') {
        stroke = '#64748b';
        strokeDasharray = '5 4';
      } else if (e.relation === 'relates_to') {
        stroke = '#f59e0b';
        strokeDasharray = '2 4';
      } else if (selectedNodeId) {
        if (e.target === selectedNodeId) stroke = '#f59e0b';
        else if (e.source === selectedNodeId) stroke = '#06b6d4';
      }

      rawEdges.push({
        id: `${e.source}->${e.target}:${e.relation}`,
        source: e.source,
        target: e.target,
        type: 'smoothstep',
        animated: Boolean(isIncident && e.relation === 'builds_towards'),
        data: { relation: e.relation },
        style: {
          stroke,
          strokeWidth: isIncident ? 2.6 : 1.4,
          strokeDasharray,
          opacity: selectedNodeId ? (isIncident ? 1 : 0.16) : 0.65,
        },
        markerEnd:
          e.relation === 'relates_to'
            ? undefined
            : { type: MarkerType.ArrowClosed, color: stroke, width: 15, height: 15 },
      });
    }

    const rawNodes = filtered.map((n) => {
      let highlightRole = null;
      if (selectedNodeId) {
        if (upstreamSet.has(n.id)) highlightRole = 'upstream';
        else if (downstreamSet.has(n.id)) highlightRole = 'downstream';
      }
      const dimmed =
        Boolean(selectedNodeId) &&
        n.id !== selectedNodeId &&
        !upstreamSet.has(n.id) &&
        !downstreamSet.has(n.id);

      return {
        id: n.id,
        type: 'usNode',
        position: { x: 0, y: 0 },
        data: {
          ...n,
          layoutDir,
          isSelected: n.id === selectedNodeId,
          highlightRole,
          dimmed,
        },
      };
    });

    const positioned = layoutWithDagre(rawNodes, rawEdges, layoutDir);
    return {
      flowNodes: positioned,
      flowEdges: rawEdges,
      visibleCount: filtered.length,
      visibleMatchedCount: filtered.filter((n) => n.matatag_matches?.length > 0).length,
    };
  }, [
    graphData,
    gradeBand,
    singleGrade,
    domainFilter,
    matchFilter,
    searchQuery,
    layoutDir,
    showPrereqs,
    showPartOf,
    showRelated,
    selectedNodeId,
    adjacency,
  ]);

  const selectedNode = selectedNodeId ? nodeMap[selectedNodeId] : null;

  const jumpToNode = (targetId) => {
    const target = nodeMap[targetId];
    if (!target) return;
    setSelectedNodeId(targetId);
    setShowComponents(false);
    // Ensure target node's grade is visible
    const allowedGrades = singleGrade
      ? new Set([singleGrade])
      : new Set(GRADE_BANDS[gradeBand] || ALL_GRADES);
    if (!allowedGrades.has(target.grade)) {
      setSingleGrade('');
      setGradeBand('ALL');
    }
    if (domainFilter !== 'ALL' && target.domain !== domainFilter) {
      setDomainFilter('ALL');
    }
  };

  if (loading) {
    return (
      <div className="glass-card" style={{ padding: 40, textAlign: 'center', color: '#cbd5e1' }}>
        <RefreshCw className="w-6 h-6 animate-spin" style={{ margin: '0 auto 12px' }} />
        <div>Loading US CCSS Math Knowledge Graph &amp; MATATAG Crosswalk…</div>
      </div>
    );
  }

  if (error) {
    return (
      <div
        className="glass-card"
        style={{
          padding: 28,
          border: '1px solid rgba(239, 68, 68, 0.4)',
          background: 'rgba(239, 68, 68, 0.08)',
          color: '#fecaca',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10, fontWeight: 700 }}>
          <AlertTriangle className="w-5 h-5" />
          <span>Failed to load US Graph</span>
        </div>
        <div style={{ fontSize: 13, fontFamily: 'monospace', marginBottom: 14 }}>{error}</div>
        <button className="btn-secondary" onClick={fetchGraph} style={{ padding: '8px 14px', fontSize: 13 }}>
          Retry
        </button>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {/* Top Controls & Summary Bar */}
      <div className="glass-card" style={{ padding: '16px 18px' }}>
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: 12,
            marginBottom: 12,
          }}
        >
          <div>
            <h3 style={{ margin: 0, fontSize: 18, display: 'flex', alignItems: 'center', gap: 8 }}>
              <GitBranch className="w-5 h-5" style={{ color: '#a78bfa' }} />
              US CCSS Math Knowledge Graph ↔ MATATAG Crosswalk
            </h3>
            <div style={{ fontSize: 12.5, color: 'hsl(var(--text-muted))', marginTop: 4 }}>
              Showing <strong style={{ color: '#f8fafc' }}>{visibleCount}</strong> US nodes (
              <strong style={{ color: '#34d399' }}>{visibleMatchedCount}</strong> with MATATAG matches) • Total graph:{' '}
              {graphData.summary.total_us_nodes} US nodes, {graphData.summary.matched_us_nodes} matched to{' '}
              {graphData.summary.total_matatag_links} MATATAG LCs, {graphData.summary.total_edges} edges.
            </div>
          </div>

          {/* Grade Band Preset Buttons */}
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {Object.keys(GRADE_BANDS).map((band) => {
              const active = !singleGrade && gradeBand === band;
              return (
                <button
                  key={band}
                  onClick={() => {
                    setSingleGrade('');
                    setGradeBand(band);
                    setDomainFilter('ALL');
                  }}
                  style={{
                    padding: '6px 12px',
                    borderRadius: 8,
                    fontSize: 12,
                    fontWeight: 700,
                    cursor: 'pointer',
                    border: active ? '1px solid #a78bfa' : '1px solid rgba(255,255,255,0.1)',
                    background: active ? 'rgba(139, 92, 246, 0.28)' : 'rgba(255,255,255,0.04)',
                    color: active ? '#f5f3ff' : '#cbd5e1',
                  }}
                >
                  {band === 'ALL' ? 'All (509)' : band}
                </button>
              );
            })}
          </div>
        </div>

        {/* Filter Row */}
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
          {/* Search */}
          <div style={{ position: 'relative', flex: '1 1 240px', minWidth: 200 }}>
            <Search
              className="w-4 h-4"
              style={{ position: 'absolute', left: 10, top: '50%', transform: 'translateY(-50%)', color: '#94a3b8' }}
            />
            <input
              type="text"
              className="premium-input"
              placeholder="Search US code, MATATAG ID, or competency…"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              style={{ width: '100%', padding: '7px 10px 7px 32px', fontSize: 13 }}
            />
          </div>

          {/* Single Grade Select */}
          <select
            className="premium-input"
            value={singleGrade}
            onChange={(e) => {
              setSingleGrade(e.target.value);
              setDomainFilter('ALL');
            }}
            style={{ padding: '7px 10px', fontSize: 12.5, width: 'auto' }}
          >
            <option value="">Band: {gradeBand}</option>
            {ALL_GRADES.map((g) => (
              <option key={g} value={g}>
                Only {g === 'K' || g === 'HS' ? g : `Grade ${g}`}
              </option>
            ))}
          </select>

          {/* Domain Select */}
          <select
            className="premium-input"
            value={domainFilter}
            onChange={(e) => setDomainFilter(e.target.value)}
            style={{ padding: '7px 10px', fontSize: 12.5, width: 'auto' }}
          >
            <option value="ALL">All Domains</option>
            {availableDomains.map((d) => (
              <option key={d} value={d}>
                Domain: {d}
              </option>
            ))}
          </select>

          {/* MATATAG Match Filter */}
          <select
            className="premium-input"
            value={matchFilter}
            onChange={(e) => setMatchFilter(e.target.value)}
            style={{ padding: '7px 10px', fontSize: 12.5, width: 'auto' }}
          >
            <option value="ALL">All Nodes</option>
            <option value="MATCHED">MATATAG Matched Only</option>
            <option value="UNMATCHED">US Only (Unmatched)</option>
          </select>

          {/* Layout Direction */}
          <button
            className="btn-secondary"
            onClick={() => setLayoutDir((d) => (d === 'LR' ? 'TB' : 'LR'))}
            style={{ padding: '7px 11px', fontSize: 12 }}
            title="Toggle graph flow direction"
          >
            Flow: {layoutDir === 'LR' ? 'Left → Right' : 'Top → Bottom'}
          </button>

          {/* Edge Toggles */}
          <label style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 12, color: '#cbd5e1', cursor: 'pointer' }}>
            <input type="checkbox" checked={showPrereqs} onChange={(e) => setShowPrereqs(e.target.checked)} />
            <span style={{ color: '#a78bfa' }}>Prerequisites</span>
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 12, color: '#cbd5e1', cursor: 'pointer' }}>
            <input type="checkbox" checked={showPartOf} onChange={(e) => setShowPartOf(e.target.checked)} />
            <span style={{ color: '#94a3b8' }}>Sub-standards</span>
          </label>
          <label style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 12, color: '#cbd5e1', cursor: 'pointer' }}>
            <input type="checkbox" checked={showRelated} onChange={(e) => setShowRelated(e.target.checked)} />
            <span style={{ color: '#fbbf24' }}>Related</span>
          </label>
        </div>
      </div>

      {/* Main Split: Graph Canvas + Node Inspector */}
      <div style={{ display: 'flex', gap: 14, height: '72vh', minHeight: 540 }}>
        {/* ReactFlow Canvas */}
        <div
          style={{
            flex: 1,
            borderRadius: 14,
            overflow: 'hidden',
            border: '1px solid rgba(255,255,255,0.08)',
            background: '#0b1120',
            position: 'relative',
          }}
        >
          <ReactFlow
            nodes={flowNodes}
            edges={flowEdges}
            nodeTypes={nodeTypes}
            onNodeClick={(_, node) => {
              setSelectedNodeId(node.id);
              setShowComponents(false);
            }}
            onPaneClick={() => setSelectedNodeId(null)}
            fitView
            fitViewOptions={{ padding: 0.15 }}
            minZoom={0.12}
            maxZoom={1.6}
          >
            <Background color="#1e293b" gap={20} />
            <Controls />
            <MiniMap
              nodeColor={(n) =>
                n.data?.matatag_matches?.length > 0 ? '#10b981' : GRADE_COLORS[n.data?.grade] || '#475569'
              }
              maskColor="rgba(15, 23, 42, 0.72)"
              style={{ background: '#0f172a', border: '1px solid rgba(255,255,255,0.1)' }}
            />
          </ReactFlow>

          {/* Legend overlay */}
          <div
            style={{
              position: 'absolute',
              top: 10,
              left: 10,
              background: 'rgba(15, 23, 42, 0.88)',
              border: '1px solid rgba(255,255,255,0.1)',
              borderRadius: 8,
              padding: '6px 10px',
              fontSize: 11,
              color: '#cbd5e1',
              display: 'flex',
              gap: 12,
              pointerEvents: 'none',
            }}
          >
            <span style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
              <span style={{ width: 10, height: 10, borderRadius: 3, background: '#10b981', display: 'inline-block' }} />
              MATATAG Match
            </span>
            <span style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
              <span style={{ width: 10, height: 10, borderRadius: 3, background: '#f59e0b', display: 'inline-block' }} />
              Upstream Prereq
            </span>
            <span style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
              <span style={{ width: 10, height: 10, borderRadius: 3, background: '#06b6d4', display: 'inline-block' }} />
              Downstream Next
            </span>
          </div>
        </div>

        {/* Side Inspector Panel */}
        {selectedNode && (
          <div
            className="glass-card"
            style={{
              width: 390,
              flexShrink: 0,
              padding: 18,
              overflowY: 'auto',
              display: 'flex',
              flexDirection: 'column',
              gap: 14,
              border: '1px solid rgba(139, 92, 246, 0.35)',
            }}
          >
            {/* Header */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <span style={{ fontFamily: 'monospace', fontSize: 18, fontWeight: 800, color: '#f8fafc' }}>
                    {selectedNode.id}
                  </span>
                  <span
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      padding: '2px 8px',
                      borderRadius: 999,
                      background: `${GRADE_COLORS[selectedNode.grade] || '#64748b'}30`,
                      color: GRADE_COLORS[selectedNode.grade] || '#cbd5e1',
                    }}
                  >
                    {selectedNode.grade === 'K' || selectedNode.grade === 'HS'
                      ? selectedNode.grade
                      : `Grade ${selectedNode.grade}`}
                  </span>
                  <span style={{ fontSize: 11, color: '#94a3b8' }}>{selectedNode.domain}</span>
                </div>
                {selectedNode.cluster_type && (
                  <div style={{ fontSize: 11, color: '#a78bfa', marginTop: 3, textTransform: 'capitalize' }}>
                    {selectedNode.cluster_type} • {selectedNode.level}
                  </div>
                )}
                {selectedNode.hs_courses_traditional?.length > 0 && (
                  <div style={{ fontSize: 11, color: '#f472b6', marginTop: 3 }}>
                    HS Pathway: {selectedNode.hs_courses_traditional.join(', ')}
                  </div>
                )}
              </div>
              <button
                onClick={() => setSelectedNodeId(null)}
                style={{
                  background: 'rgba(255,255,255,0.06)',
                  border: 'none',
                  borderRadius: 6,
                  padding: 5,
                  color: '#cbd5e1',
                  cursor: 'pointer',
                }}
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* US Description */}
            <div
              style={{
                fontSize: 12.5,
                lineHeight: 1.5,
                color: '#e2e8f0',
                background: 'rgba(255,255,255,0.03)',
                padding: 10,
                borderRadius: 8,
                border: '1px solid rgba(255,255,255,0.06)',
              }}
            >
              {selectedNode.description}
            </div>

            {/* Corresponding MATATAG Learning Competencies */}
            <div>
              <div
                style={{
                  fontSize: 11.5,
                  fontWeight: 800,
                  color: '#34d399',
                  letterSpacing: '0.05em',
                  marginBottom: 8,
                  display: 'flex',
                  alignItems: 'center',
                  gap: 6,
                }}
              >
                <CheckCircle2 className="w-4 h-4" />
                CORRESPONDING MATATAG MATH NODES ({selectedNode.matatag_matches?.length || 0})
              </div>

              {selectedNode.matatag_matches?.length > 0 ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {selectedNode.matatag_matches.map((m) => (
                    <div
                      key={m.lc_id}
                      style={{
                        padding: '10px 11px',
                        borderRadius: 9,
                        background: 'rgba(16, 185, 129, 0.1)',
                        border: '1px solid rgba(16, 185, 129, 0.35)',
                      }}
                    >
                      <div
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          gap: 6,
                          marginBottom: 5,
                        }}
                      >
                        <span style={{ fontFamily: 'monospace', fontWeight: 800, fontSize: 12.5, color: '#6ee7b7' }}>
                          {m.lc_id}
                        </span>
                        <span style={{ fontSize: 10.5, color: '#a7f3d0', fontWeight: 600 }}>
                          G{m.grade} Q{m.quarter} • {m.confidence}
                        </span>
                      </div>
                      <div style={{ fontSize: 11, color: '#94a3b8', marginBottom: 4 }}>{m.domain_name}</div>
                      <div style={{ fontSize: 12.5, lineHeight: 1.45, color: '#f0fdf4' }}>{m.competency}</div>
                    </div>
                  ))}
                </div>
              ) : (
                <div style={{ fontSize: 12, color: '#94a3b8', fontStyle: 'italic' }}>
                  No direct MATATAG Math competency matched to this US node.
                </div>
              )}
            </div>

            {/* Upstream Prerequisites */}
            <div>
              <div
                style={{
                  fontSize: 11,
                  fontWeight: 700,
                  color: '#fbbf24',
                  letterSpacing: '0.05em',
                  marginBottom: 6,
                  display: 'flex',
                  alignItems: 'center',
                  gap: 5,
                }}
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                PREREQUISITES ({(adjacency.incoming[selectedNode.id] || []).length})
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {(adjacency.incoming[selectedNode.id] || []).length === 0 ? (
                  <span style={{ fontSize: 11.5, color: '#64748b' }}>None</span>
                ) : (
                  (adjacency.incoming[selectedNode.id] || []).map((pid) => (
                    <button
                      key={pid}
                      onClick={() => jumpToNode(pid)}
                      style={{
                        fontFamily: 'monospace',
                        fontSize: 11.5,
                        padding: '3px 8px',
                        borderRadius: 6,
                        background: 'rgba(245, 158, 11, 0.14)',
                        border: '1px solid rgba(245, 158, 11, 0.4)',
                        color: '#fde68a',
                        cursor: 'pointer',
                      }}
                    >
                      {pid}
                    </button>
                  ))
                )}
              </div>
            </div>

            {/* Downstream Builds Towards */}
            <div>
              <div
                style={{
                  fontSize: 11,
                  fontWeight: 700,
                  color: '#22d3ee',
                  letterSpacing: '0.05em',
                  marginBottom: 6,
                  display: 'flex',
                  alignItems: 'center',
                  gap: 5,
                }}
              >
                <ArrowRight className="w-3.5 h-3.5" />
                BUILDS TOWARDS ({(adjacency.outgoing[selectedNode.id] || []).length})
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                {(adjacency.outgoing[selectedNode.id] || []).length === 0 ? (
                  <span style={{ fontSize: 11.5, color: '#64748b' }}>None</span>
                ) : (
                  (adjacency.outgoing[selectedNode.id] || []).map((tid) => (
                    <button
                      key={tid}
                      onClick={() => jumpToNode(tid)}
                      style={{
                        fontFamily: 'monospace',
                        fontSize: 11.5,
                        padding: '3px 8px',
                        borderRadius: 6,
                        background: 'rgba(6, 182, 212, 0.14)',
                        border: '1px solid rgba(6, 182, 212, 0.4)',
                        color: '#a5f3fc',
                        cursor: 'pointer',
                      }}
                    >
                      {tid}
                    </button>
                  ))
                )}
              </div>
            </div>

            {/* Collapsible Learning Commons Atomic Components */}
            {selectedNode.learning_components?.length > 0 && (
              <div>
                <button
                  onClick={() => setShowComponents((v) => !v)}
                  style={{
                    width: '100%',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    background: 'rgba(255,255,255,0.04)',
                    border: '1px solid rgba(255,255,255,0.08)',
                    borderRadius: 8,
                    padding: '7px 10px',
                    color: '#cbd5e1',
                    fontSize: 11.5,
                    fontWeight: 700,
                    cursor: 'pointer',
                  }}
                >
                  <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <Layers className="w-3.5 h-3.5" />
                    Learning Components ({selectedNode.learning_components.length})
                  </span>
                  <span>{showComponents ? 'Hide' : 'Show'}</span>
                </button>
                {showComponents && (
                  <ul style={{ margin: '8px 0 0', paddingLeft: 18, fontSize: 11.5, color: '#cbd5e1', lineHeight: 1.45 }}>
                    {selectedNode.learning_components.map((c) => (
                      <li key={c.id} style={{ marginBottom: 4 }}>
                        {c.description}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
