import React, { useEffect, useRef, useState } from 'react';
import * as d3 from 'd3';
import { api } from '../services/api';

interface NetworkNode {
  id: string;
  importance: number;
  label?: string;
}

interface NetworkLink {
  source: string;
  target: string;
  correlation: number;
  weight: number;
}

interface SystemicRiskData {
  nodes: NetworkNode[];
  links: NetworkLink[];
  critical_markets: Array<{
    market_id: string;
    critical_score: number;
    pagerank: number;
  }>;
  fragility: {
    density: number;
    fragility_score: number;
    clustering_coefficient: number;
  };
}

export const SystemicRiskNetwork: React.FC = () => {
  const svgRef = useRef<SVGSVGElement>(null);
  const [data, setData] = useState<SystemicRiskData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedNode, setSelectedNode] = useState<string | null>(null);

  useEffect(() => {
    fetchSystemicRiskData();
    // Refresh every 5 minutes
    const interval = setInterval(fetchSystemicRiskData, 5 * 60 * 1000);
    return () => clearInterval(interval);
  }, []);

  const fetchSystemicRiskData = async () => {
    try {
      setLoading(true);
      // API endpoint would be added to backend
      const response = await api.getSystemicRiskNetwork();
      setData(response);
      setError(null);
    } catch (err) {
      setError('Failed to load systemic risk data');
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!data || !svgRef.current) return;

    // Clear previous visualization
    d3.select(svgRef.current).selectAll('*').remove();

    const width = 800;
    const height = 600;

    const svg = d3.select(svgRef.current)
      .attr('width', width)
      .attr('height', height)
      .attr('viewBox', [0, 0, width, height]);

    // Create force simulation
    const simulation = d3.forceSimulation(data.nodes as any)
      .force('link', d3.forceLink(data.links)
        .id((d: any) => d.id)
        .distance(100)
        .strength((d: any) => d.weight))
      .force('charge', d3.forceManyBody().strength(-300))
      .force('center', d3.forceCenter(width / 2, height / 2))
      .force('collision', d3.forceCollide().radius(30));

    // Create arrow markers for directed edges
    svg.append('defs').selectAll('marker')
      .data(['end'])
      .enter().append('marker')
      .attr('id', 'arrow')
      .attr('viewBox', '0 -5 10 10')
      .attr('refX', 20)
      .attr('refY', 0)
      .attr('markerWidth', 6)
      .attr('markerHeight', 6)
      .attr('orient', 'auto')
      .append('path')
      .attr('d', 'M0,-5L10,0L0,5')
      .attr('fill', '#999');

    // Create links
    const link = svg.append('g')
      .selectAll('line')
      .data(data.links)
      .enter().append('line')
      .attr('stroke', (d) => {
        // Color by correlation strength
        const absCorr = Math.abs(d.correlation);
        if (absCorr > 0.7) return '#ef4444'; // red - high correlation
        if (absCorr > 0.5) return '#f59e0b'; // orange - medium
        return '#94a3b8'; // gray - low
      })
      .attr('stroke-width', (d) => Math.abs(d.correlation) * 4)
      .attr('stroke-opacity', 0.6);

    // Create nodes
    const node = svg.append('g')
      .selectAll('circle')
      .data(data.nodes)
      .enter().append('circle')
      .attr('r', (d) => 10 + d.importance * 40) // Size by importance
      .attr('fill', (d) => {
        // Color by importance
        if (d.importance > 0.15) return '#dc2626'; // High systemic importance
        if (d.importance > 0.10) return '#f59e0b'; // Medium
        return '#3b82f6'; // Low
      })
      .attr('stroke', '#fff')
      .attr('stroke-width', 2)
      .style('cursor', 'pointer')
      .on('click', (event, d: any) => {
        setSelectedNode(d.id);
      })
      .call(d3.drag<any, any>()
        .on('start', dragstarted)
        .on('drag', dragged)
        .on('end', dragended) as any);

    // Add labels
    const label = svg.append('g')
      .selectAll('text')
      .data(data.nodes)
      .enter().append('text')
      .text((d) => d.label || d.id.substring(0, 8))
      .attr('font-size', 10)
      .attr('dx', 15)
      .attr('dy', 4);

    // Update positions on tick
    simulation.on('tick', () => {
      link
        .attr('x1', (d: any) => d.source.x)
        .attr('y1', (d: any) => d.source.y)
        .attr('x2', (d: any) => d.target.x)
        .attr('y2', (d: any) => d.target.y);

      node
        .attr('cx', (d: any) => d.x)
        .attr('cy', (d: any) => d.y);

      label
        .attr('x', (d: any) => d.x)
        .attr('y', (d: any) => d.y);
    });

    function dragstarted(event: any) {
      if (!event.active) simulation.alphaTarget(0.3).restart();
      event.subject.fx = event.subject.x;
      event.subject.fy = event.subject.y;
    }

    function dragged(event: any) {
      event.subject.fx = event.x;
      event.subject.fy = event.y;
    }

    function dragended(event: any) {
      if (!event.active) simulation.alphaTarget(0);
      event.subject.fx = null;
      event.subject.fy = null;
    }

  }, [data]);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-96">
        <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-500"></div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="bg-red-50 border border-red-200 rounded-lg p-4">
        <p className="text-red-800">{error}</p>
        <button
          onClick={fetchSystemicRiskData}
          className="mt-2 text-sm text-red-600 hover:text-red-800 underline"
        >
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="bg-white rounded-lg shadow-lg p-6">
      <div className="mb-6">
        <h2 className="text-2xl font-bold text-gray-900 mb-2">
          Systemic Risk Network
        </h2>
        <p className="text-sm text-gray-600">
          Visualization of market interconnectedness. Node size = systemic importance, 
          Edge thickness = correlation strength.
        </p>
      </div>

      {/* Network Stats */}
      {data && (
        <div className="grid grid-cols-3 gap-4 mb-6">
          <div className="bg-gray-50 rounded-lg p-4">
            <div className="text-sm text-gray-600">Network Density</div>
            <div className="text-2xl font-bold text-gray-900">
              {(data.fragility.density * 100).toFixed(1)}%
            </div>
          </div>
          <div className="bg-gray-50 rounded-lg p-4">
            <div className="text-sm text-gray-600">Fragility Score</div>
            <div className="text-2xl font-bold text-gray-900">
              {(data.fragility.fragility_score * 100).toFixed(1)}%
            </div>
          </div>
          <div className="bg-gray-50 rounded-lg p-4">
            <div className="text-sm text-gray-600">Clustering</div>
            <div className="text-2xl font-bold text-gray-900">
              {(data.fragility.clustering_coefficient * 100).toFixed(1)}%
            </div>
          </div>
        </div>
      )}

      {/* Network Visualization */}
      <div className="border border-gray-200 rounded-lg overflow-hidden mb-6">
        <svg ref={svgRef}></svg>
      </div>

      {/* Legend */}
      <div className="grid grid-cols-2 gap-6 mb-6">
        <div>
          <h3 className="text-sm font-semibold text-gray-700 mb-2">Node Colors</h3>
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 rounded-full bg-red-600"></div>
              <span className="text-sm text-gray-600">High Systemic Importance (&gt;15%)</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 rounded-full bg-orange-500"></div>
              <span className="text-sm text-gray-600">Medium Importance (10-15%)</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-4 h-4 rounded-full bg-blue-500"></div>
              <span className="text-sm text-gray-600">Low Importance (&lt;10%)</span>
            </div>
          </div>
        </div>
        <div>
          <h3 className="text-sm font-semibold text-gray-700 mb-2">Edge Colors</h3>
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <div className="w-8 h-1 bg-red-500"></div>
              <span className="text-sm text-gray-600">High Correlation (&gt;0.7)</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-8 h-1 bg-orange-500"></div>
              <span className="text-sm text-gray-600">Medium Correlation (0.5-0.7)</span>
            </div>
            <div className="flex items-center gap-2">
              <div className="w-8 h-1 bg-gray-400"></div>
              <span className="text-sm text-gray-600">Low Correlation (&lt;0.5)</span>
            </div>
          </div>
        </div>
      </div>

      {/* Critical Markets List */}
      {data && data.critical_markets && data.critical_markets.length > 0 && (
        <div>
          <h3 className="text-lg font-semibold text-gray-900 mb-3">
            Top Critical Markets
          </h3>
          <div className="space-y-2">
            {data.critical_markets.slice(0, 5).map((market, index) => (
              <div
                key={market.market_id}
                className={`flex items-center justify-between p-3 rounded-lg ${
                  selectedNode === market.market_id
                    ? 'bg-blue-50 border border-blue-200'
                    : 'bg-gray-50'
                }`}
              >
                <div className="flex items-center gap-3">
                  <span className="text-lg font-bold text-gray-400">
                    #{index + 1}
                  </span>
                  <div>
                    <div className="text-sm font-medium text-gray-900">
                      {market.market_id.substring(0, 16)}...
                    </div>
                    <div className="text-xs text-gray-500">
                      PageRank: {market.pagerank.toFixed(3)}
                    </div>
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-sm font-semibold text-gray-900">
                    {(market.critical_score * 100).toFixed(1)}%
                  </div>
                  <div className="text-xs text-gray-500">Critical Score</div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Refresh Button */}
      <div className="mt-6 flex justify-end">
        <button
          onClick={fetchSystemicRiskData}
          className="px-4 py-2 bg-blue-500 text-white rounded-lg hover:bg-blue-600 transition-colors"
        >
          Refresh Network
        </button>
      </div>
    </div>
  );
};
