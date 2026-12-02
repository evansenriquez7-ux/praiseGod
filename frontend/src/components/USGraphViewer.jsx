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

// Fixed geometry for every US node so the graph shape is 100% independent of MATATAG matches
const NODE_W = 280;
const NODE_H = 166;

const ASPECT_META = {
  'Conceptual Understanding': {
    short: 'Conceptual',
    label: 'Conceptual Understanding',
    color: '#818cf8',
    bg: 'rgba(129, 140, 248, 0.16)',
    border: 'rgba(129, 140, 248, 0.45)',
  },
  'Procedural Skill and Fluency': {
    short: 'Fluency',
    label: 'Procedural Skill & Fluency',
    color: '#fbbf24',
    bg: 'rgba(251, 191, 36, 0.16)',
    border: 'rgba(251, 191, 36, 0.45)',
  },
  Application: {
    short: 'Application',
    label: 'Application',
    color: '#2dd4bf',
    bg: 'rgba(45, 212, 191, 0.16)',
    border: 'rgba(45, 212, 191, 0.45)',
  },
};

function USGraphNode({ data }) {
  const hasMatatag = data.matatag_matches && data.matatag_matches.length > 0;
  const firstMatch = hasMatatag ? data.matatag_matches[0] : null;
  const gradeColor = GRADE_COLORS[data.grade] || '#64748b';
  const aspects = Array.isArray(data.aspects) ? data.aspects : [];
  const isModeling = Boolean(data.modeling);
  const isPlus = Boolean(data.is_plus);
  const isSubStandard = data.level === 'Sub-standard';

  let borderColor = hasMatatag ? 'rgba(16, 185, 129, 0.8)' : 'rgba(148, 163, 184, 0.35)';
  let boxShadow = hasMatatag
    ? '0 4px 14px rgba(16, 185, 129, 0.16)'
    : '0 4px 12px rgba(0, 0, 0, 0.28)';

  if (data.isSelected) {
    borderColor = '#c4b5fd';
    boxShadow = '0 0 0 3px #8b5cf6, 0 8px 26px rgba(139, 92, 246, 0.45)';
  } else if (data.highlightRole === 'upstream') {
    borderColor = '#f59e0b';
    boxShadow = '0 0 0 2.5px rgba(245, 158, 11, 0.8)';
  } else if (data.highlightRole === 'downstream') {
    borderColor = '#06b6d4';
    boxShadow = '0 0 0 2.5px rgba(6, 182, 212, 0.8)';
  }

  return (
    <div
      style={{
        width: NODE_W,
        height: NODE_H,
        boxSizing: 'border-box',
        background: data.dimmed ? 'rgba(15, 23, 42, 0.45)' : 'rgba(15, 23, 42, 0.96)',
        opacity: data.dimmed ? 0.22 : 1,
        border: `1.5px solid ${borderColor}`,
        borderRadius: 11,
        padding: '9px 11px',
        color: '#f8fafc',
        fontSize: 12,
        boxShadow,
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        overflow: 'hidden',
        transition: 'opacity 0.15s ease, border-color 0.15s ease',
      }}
    >
      <Handle
        type="target"
        position={Position.Top}
        style={{ background: '#a78bfa', width: 8, height: 8, border: 'none' }}
      />

      {/* Header Row */}
      <div>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 6,
            marginBottom: 4,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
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
          </div>
          <span style={{ fontSize: 10, color: '#94a3b8', fontWeight: 600 }}>{data.domain}</span>
        </div>

        {/* US Standard Description (2-line clamp) */}
        <div
          style={{
            fontSize: 11,
            lineHeight: 1.3,
            color: '#cbd5e1',
            display: '-webkit-box',
            WebkitLineClamp: 2,
            WebkitBoxOrient: 'vertical',
            overflow: 'hidden',
          }}
        >
          {data.description}
        </div>

        {/* Compact Rigor / Modeling / Plus / Sub-standard Pills */}
        {(aspects.length > 0 || isModeling || isPlus || isSubStandard) && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 4 }}>
            {aspects.map((asp) => {
              const meta = ASPECT_META[asp];
              if (!meta) return null;
              return (
                <span
                  key={asp}
                  style={{
                    fontSize: 9,
                    fontWeight: 700,
                    padding: '1px 5px',
                    borderRadius: 4,
                    background: meta.bg,
                    color: meta.color,
                    border: `1px solid ${meta.border}`,
                    lineHeight: 1.3,
                  }}
                >
                  {meta.short}
                </span>
              );
            })}
            {isModeling && (
              <span
                style={{
                  fontSize: 9,
                  fontWeight: 700,
                  padding: '1px 5px',
                  borderRadius: 4,
                  background: 'rgba(244, 114, 182, 0.16)',
                  color: '#f472b6',
                  border: '1px solid rgba(244, 114, 182, 0.45)',
                  lineHeight: 1.3,
                }}
              >
                Modeling ★
              </span>
            )}
            {isPlus && (
              <span
                title="CCSSM (+) STEM Extension Standard"
                style={{
                  fontSize: 9,
                  fontWeight: 700,
                  padding: '1px 5px',
                  borderRadius: 4,
                  background: 'rgba(251, 146, 60, 0.16)',
                  color: '#fb923c',
                  border: '1px solid rgba(251, 146, 60, 0.45)',
                  lineHeight: 1.3,
                }}
              >
                (+) STEM
              </span>
            )}
            {isSubStandard && (
              <span
                style={{
                  fontSize: 9,
                  fontWeight: 700,
                  padding: '1px 5px',
                  borderRadius: 4,
                  background: 'rgba(148, 163, 184, 0.14)',
                  color: '#94a3b8',
                  border: '1px solid rgba(148, 163, 184, 0.3)',
                  lineHeight: 1.3,
                }}
              >
                Sub
              </span>
            )}
          </div>
        )}
      </div>

      {/* Fixed-height MATATAG correspondence footer */}
      {firstMatch ? (
        <div
          style={{
            padding: '5px 7px',
            borderRadius: 7,
            background: 'rgba(16, 185, 129, 0.14)',
            border: '1px solid rgba(16, 185, 129, 0.4)',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 4,
              marginBottom: 2,
            }}
          >
            <span style={{ fontFamily: 'monospace', fontSize: 10.5, fontWeight: 800, color: '#6ee7b7' }}>
              {firstMatch.lc_id}
            </span>
            <span style={{ fontSize: 9.5, fontWeight: 700, color: '#a7f3d0' }}>
              G{firstMatch.grade} Q{firstMatch.quarter}
              {data.matatag_matches.length > 1 ? ` (+${data.matatag_matches.length - 1})` : ''}
            </span>
          </div>
          <div
            style={{
              fontSize: 10.5,
              lineHeight: 1.25,
              color: '#ecfdf5',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
            }}
          >
            {firstMatch.competency}
          </div>
        </div>
      ) : (
        <div
          style={{
            fontSize: 10,
            color: '#475569',
            borderTop: '1px solid rgba(255,255,255,0.05)',
            paddingTop: 4,
          }}
        >
          US standard only (no MATATAG match)
        </div>
      )}

      <Handle
        type="source"
        position={Position.Bottom}
        style={{ background: '#38bdf8', width: 8, height: 8, border: 'none' }}
      />
    </div>
  );
}

const nodeTypes = { usNode: USGraphNode };

/**
 * Pure Dagre Top-to-Bottom Sugiyama DAG layout:
 * - Prerequisites always sit above the standards they build towards.
 * - Uses fixed NODE_W x NODE_H so the graph shape is 100% independent of MATATAG.
 * - No arbitrary column wrapping: Dagre minimizes edge crossings across rows.
 * - Isolated (0-edge) nodes sit neatly in a separate row at the bottom.
 */
function layoutPureDagreTB(rawNodes, rawEdges) {
  const dagEdges = rawEdges.filter((e) => e.data?.relation !== 'relates_to');
  const connectedIds = new Set();
  for (const e of dagEdges) {
    connectedIds.add(e.source);
    connectedIds.add(e.target);
  }

  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({
    rankdir: 'TB',
    ranker: 'network-simplex',
    nodesep: 48,
    ranksep: 135,
    edgesep: 24,
    marginx: 40,
    marginy: 40,
  });

  const connectedNodes = [];
  const isolatedNodes = [];
  for (const n of rawNodes) {
    if (connectedIds.has(n.id)) {
      connectedNodes.push(n);
      g.setNode(n.id, { width: NODE_W, height: NODE_H });
    } else {
      isolatedNodes.push(n);
    }
  }

  for (const e of dagEdges) {
    g.setEdge(e.source, e.target);
  }

  if (connectedNodes.length > 0) {
    dagre.layout(g);
  }

  let maxY = 40;
  const positioned = connectedNodes.map((n) => {
    const pos = g.node(n.id);
    const x = (pos?.x ?? 0) - NODE_W / 2;
    const y = (pos?.y ?? 0) - NODE_H / 2;
    if (y + NODE_H > maxY) maxY = y + NODE_H;
    return { ...n, position: { x, y } };
  });

  // Place isolated (0-edge) nodes neatly in a row below the main DAG so they don't clutter Row 0
  if (isolatedNodes.length > 0) {
    isolatedNodes.sort((a, b) => a.id.localeCompare(b.id));
    const trayY = connectedNodes.length > 0 ? maxY + 180 : 40;
    isolatedNodes.forEach((n, idx) => {
      positioned.push({
        ...n,
        position: {
          x: 40 + idx * (NODE_W + 40),
          y: trayY,
        },
      });
    });
  }

  return positioned;
}

/**
 * Leak-free upstream traversal (part_of-aware):
 * - A sub-standard inherits ONLY direct prerequisites of its parent (NEVER siblings' prerequisites).
 * - A parent standard rolls up its direct prerequisites AND its sub-standards' prerequisites.
 */
function collectUpstream(startId, adjacency) {
  const { incoming, partOfParent, partOfChildren } = adjacency;
  const visited = new Set();
  const stack = [];
  const enqueue = (id, viaChild) => {
    if (id !== startId && !visited.has(id)) {
      visited.add(id);
      stack.push({ id, viaChild });
    }
  };

  for (const src of incoming[startId] || []) enqueue(src, false);
  const startParent = partOfParent[startId];
  if (startParent) {
    for (const src of incoming[startParent] || []) enqueue(src, false);
  } else {
    for (const childId of partOfChildren[startId] || []) enqueue(childId, true);
  }

  while (stack.length > 0) {
    const { id: curr, viaChild } = stack.pop();
    for (const src of incoming[curr] || []) enqueue(src, false);
    const parentId = partOfParent[curr];
    if (parentId) {
      for (const src of incoming[parentId] || []) enqueue(src, false);
    } else if (!viaChild) {
      for (const childId of partOfChildren[curr] || []) enqueue(childId, true);
    }
  }
  return visited;
}

/**
 * Full downstream traversal (part_of-aware):
 * - A sub-standard reaches its own outgoing targets AND its parent's outgoing targets.
 * - A parent standard reaches its own outgoing targets AND its sub-standards' external targets.
 */
function collectDownstream(startId, adjacency) {
  const { outgoing, partOfParent, partOfChildren } = adjacency;
  const visited = new Set();
  const stack = [];
  const enqueue = (id) => {
    if (id !== startId && !visited.has(id)) {
      visited.add(id);
      stack.push(id);
    }
  };

  for (const tgt of outgoing[startId] || []) enqueue(tgt);
  const startParent = partOfParent[startId];
  if (startParent) {
    for (const tgt of outgoing[startParent] || []) enqueue(tgt);
  } else {
    for (const childId of partOfChildren[startId] || []) {
      for (const tgt of outgoing[childId] || []) enqueue(tgt);
    }
  }

  while (stack.length > 0) {
    const curr = stack.pop();
    for (const tgt of outgoing[curr] || []) enqueue(tgt);
    const parentId = partOfParent[curr];
    if (parentId) {
      for (const tgt of outgoing[parentId] || []) enqueue(tgt);
    } else {
      for (const childId of partOfChildren[curr] || []) {
        for (const tgt of outgoing[childId] || []) enqueue(tgt);
      }
    }
  }
  return visited;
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
  const [aspectFilter, setAspectFilter] = useState('ALL'); // ALL | Conceptual Understanding | Procedural Skill and Fluency | Application | MODELING | UNTAGGED
  const [searchQuery, setSearchQuery] = useState('');
  const [showPrereqs, setShowPrereqs] = useState(true);
  const [showTransitive, setShowTransitive] = useState(false);
  const [showPartOf, setShowPartOf] = useState(true);
  const [showRelated, setShowRelated] = useState(false);

  // Selected node for full-path highlighting & inspector
  const [selectedNodeId, setSelectedNodeId] = useState(null);
  const [showComponents, setShowComponents] = useState(true);
  const [rfInstance, setRfInstance] = useState(null);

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

  // Adjacency for leak-free upstream/downstream traversal across the FULL graph (part_of-aware)
  const adjacency = useMemo(() => {
    const incoming = {};
    const outgoing = {};
    const partOfParent = {};
    const partOfChildren = {};
    const related = {};
    if (!graphData) {
      return { incoming, outgoing, partOfParent, partOfChildren, related };
    }
    const pushUnique = (map, k, v) => {
      const list = (map[k] ||= []);
      if (!list.includes(v)) list.push(v);
    };
    for (const e of graphData.edges) {
      if (e.relation === 'builds_towards') {
        pushUnique(outgoing, e.source, e.target);
        pushUnique(incoming, e.target, e.source);
      } else if (e.relation === 'part_of') {
        // e.source is Sub-standard, e.target is Parent standard
        partOfParent[e.source] = e.target;
        pushUnique(partOfChildren, e.target, e.source);
      } else if (e.relation === 'relates_to') {
        pushUnique(related, e.source, e.target);
      }
    }
    return { incoming, outgoing, partOfParent, partOfChildren, related };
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

  // 1. Compute base US graph layout strictly from grade/domain/search (independent of MATATAG)
  const { flowNodes, flowEdges, visibleCount, visibleMatchedCount, translateExtent } = useMemo(() => {
    if (!graphData) {
      return {
        flowNodes: [],
        flowEdges: [],
        visibleCount: 0,
        visibleMatchedCount: 0,
        translateExtent: [[-500, -500], [2000, 1500]],
      };
    }

    const allowedGrades = singleGrade
      ? new Set([singleGrade])
      : new Set(GRADE_BANDS[gradeBand] || ALL_GRADES);
    const q = searchQuery.trim().toLowerCase();

    const filtered = graphData.nodes.filter((n) => {
      if (!allowedGrades.has(n.grade)) return false;
      if (domainFilter !== 'ALL' && n.domain !== domainFilter) return false;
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

    // Full transitive ancestor & descendant path highlighting when a node is selected (leak-free part_of-aware)
    const upstreamSet = selectedNodeId ? collectUpstream(selectedNodeId, adjacency) : new Set();
    const downstreamSet = selectedNodeId ? collectDownstream(selectedNodeId, adjacency) : new Set();

    const rawEdges = [];
    for (const e of graphData.edges) {
      if (!visibleIds.has(e.source) || !visibleIds.has(e.target)) continue;
      if (e.relation === 'builds_towards' && !showPrereqs) continue;
      if (e.relation === 'builds_towards' && e.is_transitive && !showTransitive) continue;
      if (e.relation === 'part_of' && !showPartOf) continue;
      if (e.relation === 'relates_to' && !showRelated) continue;

      // Flip part_of visually so parent sits above sub-standard (all progression flows top -> bottom)
      const visualSource = e.relation === 'part_of' ? e.target : e.source;
      const visualTarget = e.relation === 'part_of' ? e.source : e.target;

      const onUpstreamPath =
        selectedNodeId &&
        (visualTarget === selectedNodeId || upstreamSet.has(visualTarget)) &&
        upstreamSet.has(visualSource);
      const onDownstreamPath =
        selectedNodeId &&
        (visualSource === selectedNodeId || downstreamSet.has(visualSource)) &&
        downstreamSet.has(visualTarget);
      const isHighlighted = Boolean(onUpstreamPath || onDownstreamPath);

      let stroke = '#a78bfa';
      let strokeDasharray;
      if (e.relation === 'part_of') {
        stroke = onUpstreamPath ? '#f59e0b' : onDownstreamPath ? '#22d3ee' : '#64748b';
        strokeDasharray = '6 4';
      } else if (e.relation === 'relates_to') {
        stroke = '#f59e0b';
        strokeDasharray = '2 4';
      } else if (onUpstreamPath) {
        stroke = '#f59e0b';
      } else if (onDownstreamPath) {
        stroke = '#22d3ee';
      }

      rawEdges.push({
        id: `${visualSource}->${visualTarget}:${e.relation}`,
        source: visualSource,
        target: visualTarget,
        type: 'default',
        animated: Boolean(isHighlighted && e.relation === 'builds_towards'),
        data: { relation: e.relation },
        style: {
          stroke,
          strokeWidth: isHighlighted ? 4.0 : e.relation === 'builds_towards' ? 2.4 : 1.6,
          strokeDasharray,
          opacity: selectedNodeId ? (isHighlighted ? 0.95 : 0.08) : 0.78,
        },
        markerEnd:
          e.relation === 'relates_to'
            ? undefined
            : { type: MarkerType.ArrowClosed, color: stroke, width: 16, height: 16 },
      });
    }

    const rawNodes = filtered.map((n) => {
      const hasMatch = n.matatag_matches && n.matatag_matches.length > 0;
      let highlightRole = null;
      if (selectedNodeId) {
        if (upstreamSet.has(n.id)) highlightRole = 'upstream';
        else if (downstreamSet.has(n.id)) highlightRole = 'downstream';
      }

      // MATATAG & Rigor filters dim non-matching nodes instead of removing them, preserving US graph shape!
      let dimmed = false;
      if (selectedNodeId) {
        dimmed = n.id !== selectedNodeId && !upstreamSet.has(n.id) && !downstreamSet.has(n.id);
      } else {
        if (matchFilter === 'MATCHED' && !hasMatch) dimmed = true;
        else if (matchFilter === 'UNMATCHED' && hasMatch) dimmed = true;

        if (!dimmed && aspectFilter !== 'ALL') {
          const nodeAspects = Array.isArray(n.aspects) ? n.aspects : [];
          if (aspectFilter === 'MODELING') dimmed = !n.modeling;
          else if (aspectFilter === 'UNTAGGED') dimmed = nodeAspects.length > 0 || Boolean(n.modeling);
          else dimmed = !nodeAspects.includes(aspectFilter);
        }
      }

      return {
        id: n.id,
        type: 'usNode',
        position: { x: 0, y: 0 },
        data: {
          ...n,
          isSelected: n.id === selectedNodeId,
          highlightRole,
          dimmed,
        },
      };
    });

    const positioned = layoutPureDagreTB(rawNodes, rawEdges);

    // Clamp pan/MiniMap boundaries tightly around the graph so viewport can never veer into empty space
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const n of positioned) {
      if (n.position.x < minX) minX = n.position.x;
      if (n.position.y < minY) minY = n.position.y;
      if (n.position.x + NODE_W > maxX) maxX = n.position.x + NODE_W;
      if (n.position.y + NODE_H > maxY) maxY = n.position.y + NODE_H;
    }
    const padX = 450;
    const padY = 350;
    const extent =
      positioned.length > 0
        ? [
            [minX - padX, minY - padY],
            [maxX + padX, maxY + padY],
          ]
        : [
            [-500, -500],
            [2000, 1500],
          ];

    return {
      flowNodes: positioned,
      flowEdges: rawEdges,
      visibleCount: filtered.length,
      visibleMatchedCount: filtered.filter((n) => n.matatag_matches?.length > 0).length,
      translateExtent: extent,
    };
  }, [
    graphData,
    gradeBand,
    singleGrade,
    domainFilter,
    matchFilter,
    aspectFilter,
    searchQuery,
    showPrereqs,
    showTransitive,
    showPartOf,
    showRelated,
    selectedNodeId,
    adjacency,
  ]);

  const selectedNode = selectedNodeId ? nodeMap[selectedNodeId] : null;

  // Auto-recenter whenever the active slice changes so the graph is always in view
  useEffect(() => {
    if (!rfInstance || flowNodes.length === 0) return;
    const t = setTimeout(() => {
      rfInstance.fitView({ padding: 0.08, duration: 220 });
    }, 30);
    return () => clearTimeout(t);
  }, [rfInstance, gradeBand, singleGrade, domainFilter, searchQuery, flowNodes.length]);

  const jumpToNode = (targetId) => {
    const target = nodeMap[targetId];
    if (!target) return;
    setSelectedNodeId(targetId);
    setShowComponents(true);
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
              Pure top-to-bottom US prerequisite DAG ({visibleCount} US nodes,{' '}
              <strong style={{ color: '#34d399' }}>{visibleMatchedCount}</strong> with MATATAG matches). Click any node
              to light up its full prerequisite &amp; progression path.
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

          {/* MATATAG Highlight Filter (dims rather than altering graph shape) */}
          <select
            className="premium-input"
            value={matchFilter}
            onChange={(e) => setMatchFilter(e.target.value)}
            style={{ padding: '7px 10px', fontSize: 12.5, width: 'auto' }}
          >
            <option value="ALL">Highlight: All Nodes</option>
            <option value="MATCHED">Highlight: MATATAG Matched</option>
            <option value="UNMATCHED">Highlight: US Only</option>
          </select>

          {/* Aspects of Rigor & Modeling Filter */}
          <select
            className="premium-input"
            value={aspectFilter}
            onChange={(e) => setAspectFilter(e.target.value)}
            style={{ padding: '7px 10px', fontSize: 12.5, width: 'auto' }}
          >
            <option value="ALL">Rigor: All</option>
            <option value="Conceptual Understanding">Rigor: Conceptual</option>
            <option value="Procedural Skill and Fluency">Rigor: Fluency</option>
            <option value="Application">Rigor: Application</option>
            <option value="MODELING">Rigor: Modeling ★</option>
            <option value="UNTAGGED">Rigor: Untagged</option>
          </select>

          {/* Edge Toggles */}
          <label style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 12, color: '#cbd5e1', cursor: 'pointer' }}>
            <input type="checkbox" checked={showPrereqs} onChange={(e) => setShowPrereqs(e.target.checked)} />
            <span style={{ color: '#a78bfa' }}>Prerequisites</span>
          </label>
          <label
            title="Show transitively redundant shortcut edges in addition to Hasse cover edges"
            style={{ display: 'flex', alignItems: 'center', gap: 5, fontSize: 12, color: '#cbd5e1', cursor: 'pointer' }}
          >
            <input type="checkbox" checked={showTransitive} onChange={(e) => setShowTransitive(e.target.checked)} />
            <span style={{ color: '#c4b5fd' }}>Shortcuts</span>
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
      <div style={{ display: 'flex', gap: 14, height: '74vh', minHeight: 560 }}>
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
            onInit={setRfInstance}
            onNodeClick={(_, node) => {
              setSelectedNodeId(node.id);
              setShowComponents(true);
            }}
            onPaneClick={() => setSelectedNodeId(null)}
            translateExtent={translateExtent}
            fitView
            fitViewOptions={{ padding: 0.08 }}
            minZoom={0.03}
            maxZoom={1.6}
          >
            <Background color="#1e293b" gap={24} />
            <Controls />
            <MiniMap
              pannable
              zoomable
              nodeColor={(n) =>
                n.data?.matatag_matches?.length > 0 ? '#10b981' : GRADE_COLORS[n.data?.grade] || '#475569'
              }
              maskColor="rgba(15, 23, 42, 0.72)"
              style={{ background: '#0f172a', border: '1px solid rgba(255,255,255,0.1)', cursor: 'grab' }}
            />
          </ReactFlow>

          {/* Legend overlay */}
          <div
            style={{
              position: 'absolute',
              top: 10,
              left: 10,
              background: 'rgba(15, 23, 42, 0.9)',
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
              Prereq Path (Top)
            </span>
            <span style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
              <span style={{ width: 10, height: 10, borderRadius: 3, background: '#22d3ee', display: 'inline-block' }} />
              Next Path (Bottom)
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
                {(selectedNode.aspects?.length > 0 || selectedNode.modeling) && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, marginTop: 6 }}>
                    {(selectedNode.aspects || []).map((asp) => {
                      const meta = ASPECT_META[asp];
                      if (!meta) return null;
                      return (
                        <span
                          key={asp}
                          style={{
                            fontSize: 10.5,
                            fontWeight: 700,
                            padding: '2px 7px',
                            borderRadius: 6,
                            background: meta.bg,
                            color: meta.color,
                            border: `1px solid ${meta.border}`,
                          }}
                        >
                          {meta.label}
                        </span>
                      );
                    })}
                    {selectedNode.modeling && (
                      <span
                        style={{
                          fontSize: 10.5,
                          fontWeight: 700,
                          padding: '2px 7px',
                          borderRadius: 6,
                          background: 'rgba(244, 114, 182, 0.16)',
                          color: '#f472b6',
                          border: '1px solid rgba(244, 114, 182, 0.45)',
                        }}
                      >
                        Modeling ★
                      </span>
                    )}
                  </div>
                )}
                {selectedNode.hs_courses_traditional?.length > 0 && (
                  <div style={{ fontSize: 11, color: '#f472b6', marginTop: 4 }}>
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

            {/* Learning Components + Matched MATATAG Learning Competencies */}
            {(() => {
              const components = [...(selectedNode.learning_components || [])].sort(
                (a, b) => (a.order_index ?? 0) - (b.order_index ?? 0)
              );
              const matatagMatches = selectedNode.matatag_matches || [];
              const matchesByLcId = new Map();
              for (const m of matatagMatches) {
                if (!m.best_learning_component_id) continue;
                const list = matchesByLcId.get(m.best_learning_component_id) || [];
                list.push(m);
                matchesByLcId.set(m.best_learning_component_id, list);
              }
              const lcNumberById = new Map();
              components.forEach((c, idx) => lcNumberById.set(c.id, idx + 1));

              const ownCount = components.length;
              const rolledUp = selectedNode.rolled_up_component_count || ownCount;
              const matchedComponentCount = components.filter((c) => matchesByLcId.has(c.id)).length;

              return (
                <>
                  {/* Learning Components (Expanded by Default) */}
                  <div>
                    <button
                      type="button"
                      onClick={() => setShowComponents((v) => !v)}
                      style={{
                        width: '100%',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 8,
                        background: 'rgba(139, 92, 246, 0.1)',
                        border: '1px solid rgba(139, 92, 246, 0.3)',
                        borderRadius: 8,
                        padding: '7px 10px',
                        color: '#ddd6fe',
                        fontSize: 11.5,
                        fontWeight: 800,
                        letterSpacing: '0.04em',
                        cursor: 'pointer',
                      }}
                    >
                      <span style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', textAlign: 'left' }}>
                        <Layers className="w-3.5 h-3.5" style={{ color: '#a78bfa', flexShrink: 0 }} />
                        <span>
                          LEARNING COMPONENTS ({ownCount}
                          {rolledUp > ownCount ? ` • ${rolledUp} w/ sub-standards` : ''})
                        </span>
                        {ownCount > 0 && matchedComponentCount > 0 && (
                          <span
                            style={{
                              fontSize: 10,
                              fontWeight: 700,
                              padding: '1px 6px',
                              borderRadius: 999,
                              background: 'rgba(16, 185, 129, 0.18)',
                              color: '#6ee7b7',
                              border: '1px solid rgba(16, 185, 129, 0.4)',
                              letterSpacing: 0,
                            }}
                          >
                            {matchedComponentCount}/{ownCount} MATATAG-matched
                          </span>
                        )}
                      </span>
                      <span style={{ fontSize: 11, fontWeight: 600, color: '#c4b5fd', flexShrink: 0 }}>
                        {showComponents ? 'Hide' : 'Show'}
                      </span>
                    </button>

                    {showComponents && (
                      ownCount > 0 ? (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 7, marginTop: 8 }}>
                          {components.map((c, idx) => {
                            const linkedMatches = matchesByLcId.get(c.id) || [];
                            const isMatched = linkedMatches.length > 0;
                            return (
                              <div
                                key={c.id}
                                style={{
                                  padding: '8px 10px',
                                  borderRadius: 8,
                                  background: isMatched
                                    ? 'rgba(16, 185, 129, 0.08)'
                                    : 'rgba(255, 255, 255, 0.03)',
                                  border: isMatched
                                    ? '1px solid rgba(16, 185, 129, 0.32)'
                                    : '1px solid rgba(255, 255, 255, 0.08)',
                                }}
                              >
                                <div style={{ display: 'flex', alignItems: 'flex-start', gap: 7 }}>
                                  <span
                                    style={{
                                      fontFamily: 'monospace',
                                      fontSize: 10.5,
                                      fontWeight: 800,
                                      color: isMatched ? '#6ee7b7' : '#a78bfa',
                                      background: isMatched
                                        ? 'rgba(16, 185, 129, 0.16)'
                                        : 'rgba(139, 92, 246, 0.16)',
                                      padding: '1px 5px',
                                      borderRadius: 4,
                                      flexShrink: 0,
                                      marginTop: 1,
                                    }}
                                  >
                                    #{idx + 1}
                                  </span>
                                  <div style={{ flex: 1, minWidth: 0 }}>
                                    <div style={{ fontSize: 12, lineHeight: 1.4, color: '#e2e8f0' }}>
                                      {c.description}
                                    </div>
                                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, marginTop: 5 }}>
                                      {c.assessable_mode === 'classroom_observational' && (
                                        <span
                                          style={{
                                            fontSize: 9.5,
                                            fontWeight: 700,
                                            padding: '1px 6px',
                                            borderRadius: 4,
                                            background: 'rgba(251, 191, 36, 0.14)',
                                            color: '#fcd34d',
                                            border: '1px solid rgba(251, 191, 36, 0.35)',
                                          }}
                                        >
                                          Classroom Observational
                                        </span>
                                      )}
                                      {linkedMatches.map((m) => (
                                        <span
                                          key={m.lc_id}
                                          title={m.competency}
                                          style={{
                                            fontFamily: 'monospace',
                                            fontSize: 10,
                                            fontWeight: 700,
                                            padding: '1px 6px',
                                            borderRadius: 4,
                                            background: 'rgba(16, 185, 129, 0.18)',
                                            color: '#6ee7b7',
                                            border: '1px solid rgba(16, 185, 129, 0.42)',
                                          }}
                                        >
                                          ↔ {m.lc_id} (G{m.grade} Q{m.quarter})
                                        </span>
                                      ))}
                                    </div>
                                  </div>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      ) : (
                        <div style={{ fontSize: 12, color: '#94a3b8', fontStyle: 'italic', marginTop: 8 }}>
                          No learning components listed for this node.
                        </div>
                      )
                    )}
                  </div>

                  {/* Matched MATATAG Learning Competencies */}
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
                      MATCHED MATATAG LEARNING COMPETENCIES ({matatagMatches.length})
                    </div>

                    {matatagMatches.length > 0 ? (
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                        {matatagMatches.map((m) => {
                          const lcNum = m.best_learning_component_id
                            ? lcNumberById.get(m.best_learning_component_id)
                            : null;
                          return (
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
                                  flexWrap: 'wrap',
                                }}
                              >
                                <span style={{ fontFamily: 'monospace', fontWeight: 800, fontSize: 12.5, color: '#6ee7b7' }}>
                                  {m.lc_id}
                                </span>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                                  {lcNum != null && (
                                    <span
                                      style={{
                                        fontFamily: 'monospace',
                                        fontSize: 10,
                                        fontWeight: 700,
                                        padding: '1px 5px',
                                        borderRadius: 4,
                                        background: 'rgba(139, 92, 246, 0.2)',
                                        color: '#ddd6fe',
                                        border: '1px solid rgba(167, 139, 250, 0.45)',
                                      }}
                                    >
                                      LC #{lcNum}
                                    </span>
                                  )}
                                  <span style={{ fontSize: 10.5, color: '#a7f3d0', fontWeight: 600 }}>
                                    G{m.grade} Q{m.quarter} • {m.confidence}
                                  </span>
                                </div>
                              </div>
                              <div style={{ fontSize: 11, color: '#94a3b8', marginBottom: 4 }}>{m.domain_name}</div>
                              <div style={{ fontSize: 12.5, lineHeight: 1.45, color: '#f0fdf4' }}>{m.competency}</div>
                            </div>
                          );
                        })}
                      </div>
                    ) : (
                      <div style={{ fontSize: 12, color: '#94a3b8', fontStyle: 'italic' }}>
                        No direct MATATAG Math learning competency matched to this US node.
                      </div>
                    )}
                  </div>
                </>
              );
            })()}

            {/* part_of Hierarchy Links (Parent Standard or Sub-Standards) */}
            {(selectedNode.parent_standard_id || selectedNode.sub_standard_ids?.length > 0) && (
              <div>
                <div
                  style={{
                    fontSize: 11,
                    fontWeight: 700,
                    color: '#94a3b8',
                    letterSpacing: '0.05em',
                    marginBottom: 6,
                  }}
                >
                  {selectedNode.parent_standard_id
                    ? 'PART OF PARENT STANDARD'
                    : `SUB-STANDARDS (${selectedNode.sub_standard_ids.length})`}
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {selectedNode.parent_standard_id && (
                    <button
                      onClick={() => jumpToNode(selectedNode.parent_standard_id)}
                      style={{
                        fontFamily: 'monospace',
                        fontSize: 11.5,
                        padding: '3px 8px',
                        borderRadius: 6,
                        background: 'rgba(148, 163, 184, 0.14)',
                        border: '1px solid rgba(148, 163, 184, 0.4)',
                        color: '#e2e8f0',
                        cursor: 'pointer',
                      }}
                    >
                      ↑ {selectedNode.parent_standard_id}
                    </button>
                  )}
                  {(selectedNode.sub_standard_ids || []).map((sid) => (
                    <button
                      key={sid}
                      onClick={() => jumpToNode(sid)}
                      style={{
                        fontFamily: 'monospace',
                        fontSize: 11.5,
                        padding: '3px 8px',
                        borderRadius: 6,
                        background: 'rgba(148, 163, 184, 0.14)',
                        border: '1px solid rgba(148, 163, 184, 0.4)',
                        color: '#e2e8f0',
                        cursor: 'pointer',
                      }}
                    >
                      ↓ {sid}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Direct Upstream Prerequisites */}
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
                DIRECT PREREQUISITES ({(adjacency.incoming[selectedNode.id] || []).length})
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

              {/* Inherited Prerequisites via part_of */}
              {selectedNode.inherited_prerequisites?.length > 0 && (
                <div style={{ marginTop: 10 }}>
                  <div
                    style={{
                      fontSize: 10.5,
                      fontWeight: 700,
                      color: '#c4b5fd',
                      letterSpacing: '0.05em',
                      marginBottom: 5,
                    }}
                  >
                    INHERITED VIA part_of ({selectedNode.inherited_prerequisites.length})
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {selectedNode.inherited_prerequisites.map((pid) => (
                      <button
                        key={pid}
                        onClick={() => jumpToNode(pid)}
                        style={{
                          fontFamily: 'monospace',
                          fontSize: 11.5,
                          padding: '3px 8px',
                          borderRadius: 6,
                          background: 'rgba(139, 92, 246, 0.14)',
                          border: '1px dashed rgba(167, 139, 250, 0.55)',
                          color: '#ddd6fe',
                          cursor: 'pointer',
                        }}
                      >
                        {pid}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {/* Direct Downstream Builds Towards */}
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
                DIRECTLY BUILDS TOWARDS ({(adjacency.outgoing[selectedNode.id] || []).length})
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

              {/* Inherited Downstream via part_of */}
              {selectedNode.inherited_dependents?.length > 0 && (
                <div style={{ marginTop: 10 }}>
                  <div
                    style={{
                      fontSize: 10.5,
                      fontWeight: 700,
                      color: '#67e8f9',
                      letterSpacing: '0.05em',
                      marginBottom: 5,
                    }}
                  >
                    INHERITED DOWNSTREAM VIA part_of ({selectedNode.inherited_dependents.length})
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {selectedNode.inherited_dependents.map((tid) => (
                      <button
                        key={tid}
                        onClick={() => jumpToNode(tid)}
                        style={{
                          fontFamily: 'monospace',
                          fontSize: 11.5,
                          padding: '3px 8px',
                          borderRadius: 6,
                          background: 'rgba(6, 182, 212, 0.1)',
                          border: '1px dashed rgba(34, 211, 238, 0.5)',
                          color: '#a5f3fc',
                          cursor: 'pointer',
                        }}
                      >
                        {tid}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>

          </div>
        )}
      </div>
    </div>
  );
}
