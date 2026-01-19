"""
Systemic risk analysis using network-based market interconnectedness.

Identifies systemically important markets, contagion pathways, and
vulnerability clusters to prevent portfolio-wide failures.
"""

from __future__ import annotations

from typing import Optional
from collections import defaultdict

import numpy as np
import networkx as nx

from polytrader.core.logging import get_logger

logger = get_logger(__name__)


class SystemicRiskAnalyzer:
    """
    Analyzes market correlation network to identify systemic risks.
    
    Treats markets as nodes and correlations as weighted edges.
    Identifies:
    - Systemically important markets (high centrality)
    - Contagion pathways (network connectivity)
    - Vulnerability clusters (tightly connected communities)
    
    Key concepts:
    - **Systemic importance**: Markets whose failure affects many others
    - **Contagion**: How losses spread through correlated markets
    - **Clusters**: Groups of markets that move together
    """
    
    def __init__(
        self,
        correlation_threshold: float = 0.5,
        importance_threshold: float = 0.15,
        contagion_threshold: float = 0.5,
    ):
        """Initialize analyzer.
        
        Args:
            correlation_threshold: Minimum correlation to create network edge.
            importance_threshold: Threshold for flagging systemically important markets.
            contagion_threshold: Threshold for flagging high contagion risk.
        """
        self.correlation_threshold = correlation_threshold
        self.importance_threshold = importance_threshold
        self.contagion_threshold = contagion_threshold
    
    def build_correlation_network(
        self,
        markets: list[str],
        correlation_matrix: np.ndarray,
        threshold: Optional[float] = None,
    ) -> nx.Graph:
        """
        Build undirected graph where edges represent high correlation.
        
        Args:
            markets: List of market IDs.
            correlation_matrix: Correlation matrix (n x n).
            threshold: Minimum |correlation| to create edge (uses default if None).
        
        Returns:
            NetworkX graph with markets as nodes and correlations as edge weights.
        """
        if threshold is None:
            threshold = self.correlation_threshold
        
        G = nx.Graph()
        
        # Add nodes
        G.add_nodes_from(markets)
        
        # Add edges for high correlations
        n = len(markets)
        edges_added = 0
        
        for i in range(n):
            for j in range(i + 1, n):
                corr = correlation_matrix[i, j]
                
                if abs(corr) >= threshold:
                    # Edge weight = absolute correlation strength
                    G.add_edge(
                        markets[i],
                        markets[j],
                        weight=abs(corr),
                        correlation=float(corr),  # Keep sign for reference
                    )
                    edges_added += 1
        
        logger.info(
            "correlation_network_built",
            num_nodes=len(markets),
            num_edges=edges_added,
            threshold=threshold,
            density=nx.density(G) if len(markets) > 1 else 0.0,
        )
        
        return G
    
    def calculate_systemic_importance(
        self,
        G: nx.Graph,
    ) -> dict[str, float]:
        """
        Calculate systemic importance score for each market.
        
        Uses PageRank algorithm: Markets with many highly-correlated
        connections get high scores.
        
        Interpretation:
        - Score > 0.15: Highly systemically important (top 15%)
        - Score 0.10-0.15: Moderately important
        - Score < 0.10: Low systemic importance
        
        Args:
            G: Correlation network graph.
        
        Returns:
            Dictionary mapping market_id -> importance_score.
        """
        if len(G.nodes()) == 0:
            return {}
        
        try:
            # PageRank with correlation-weighted edges
            # Higher weight = stronger importance transmission
            importance = nx.pagerank(
                G,
                weight='weight',
                alpha=0.85,  # Standard damping factor
            )
            
            # Normalize to sum to 1
            total = sum(importance.values())
            if total > 0:
                importance = {k: v / total for k, v in importance.items()}
            
            # Log top important markets
            top_markets = sorted(importance.items(), key=lambda x: x[1], reverse=True)[:5]
            logger.info(
                "systemic_importance_calculated",
                top_5_markets=top_markets,
            )
            
            return importance
            
        except Exception as e:
            logger.warning(
                "systemic_importance_calculation_failed",
                error=str(e),
            )
            # Return uniform importance if calculation fails
            return {market: 1.0 / len(G.nodes()) for market in G.nodes()}
    
    def calculate_centrality_measures(
        self,
        G: nx.Graph,
    ) -> dict[str, dict[str, float]]:
        """
        Calculate multiple centrality measures for robustness.
        
        Measures:
        - **Degree centrality**: Number of high-correlation connections
        - **Betweenness centrality**: How often market is on shortest path
        - **Closeness centrality**: Average distance to all other markets
        - **Eigenvector centrality**: Connected to other important markets
        
        Args:
            G: Correlation network graph.
        
        Returns:
            Dictionary mapping market_id -> {measure: score}.
        """
        if len(G.nodes()) == 0:
            return {}
        
        centrality_dict = defaultdict(dict)
        
        try:
            # Degree centrality
            degree_cent = nx.degree_centrality(G)
            
            # Betweenness centrality (weighted by correlation)
            betweenness_cent = nx.betweenness_centrality(
                G,
                weight='weight',
                normalized=True,
            )
            
            # Closeness centrality
            if nx.is_connected(G):
                closeness_cent = nx.closeness_centrality(G, distance='weight')
            else:
                # For disconnected graph, use largest component
                largest_cc = max(nx.connected_components(G), key=len)
                subgraph = G.subgraph(largest_cc)
                closeness_cent = nx.closeness_centrality(subgraph, distance='weight')
                # Set 0 for nodes not in largest component
                for node in G.nodes():
                    if node not in closeness_cent:
                        closeness_cent[node] = 0.0
            
            # Eigenvector centrality (weighted)
            try:
                eigenvector_cent = nx.eigenvector_centrality(
                    G,
                    weight='weight',
                    max_iter=1000,
                )
            except nx.PowerIterationFailedConvergence:
                logger.warning("eigenvector_centrality_failed_convergence")
                eigenvector_cent = {node: 0.0 for node in G.nodes()}
            
            # Combine all measures
            for node in G.nodes():
                centrality_dict[node] = {
                    'degree': degree_cent.get(node, 0.0),
                    'betweenness': betweenness_cent.get(node, 0.0),
                    'closeness': closeness_cent.get(node, 0.0),
                    'eigenvector': eigenvector_cent.get(node, 0.0),
                }
            
            logger.debug(
                "centrality_measures_calculated",
                num_markets=len(centrality_dict),
            )
            
        except Exception as e:
            logger.error(
                "centrality_calculation_failed",
                error=str(e),
            )
        
        return dict(centrality_dict)
    
    def detect_contagion_risk(
        self,
        G: nx.Graph,
        source_market: str,
        max_hops: int = 2,
    ) -> dict:
        """
        Identify markets at risk of contagion from source market.
        
        Contagion: If source_market moves against you, what other
        markets are likely to follow due to correlation?
        
        Args:
            G: Correlation network graph.
            source_market: Market ID to analyze contagion from.
            max_hops: Maximum network distance to consider (default 2).
        
        Returns:
            Dictionary with:
                - direct_contagion: Markets directly correlated (1 hop)
                - indirect_contagion: Markets indirectly correlated (2 hops)
                - contagion_score: Fraction of portfolio at risk [0, 1]
                - contagion_paths: Paths from source to affected markets
        """
        if source_market not in G:
            logger.warning(
                "source_market_not_in_network",
                source_market=source_market,
            )
            return {
                'direct_contagion': [],
                'indirect_contagion': [],
                'contagion_score': 0.0,
                'contagion_paths': {},
            }
        
        # Direct contagion: Direct neighbors (1 hop)
        direct = list(G.neighbors(source_market))
        
        # Indirect contagion: 2-hop neighbors (excluding direct and source)
        indirect = set()
        for node in direct:
            for neighbor in G.neighbors(node):
                if neighbor != source_market and neighbor not in direct:
                    indirect.add(neighbor)
        
        indirect = list(indirect)
        
        # Calculate contagion score
        affected = len(direct) + len(indirect)
        total = len(G.nodes())
        contagion_score = affected / total if total > 0 else 0.0
        
        # Calculate shortest paths to affected markets (for visualization)
        contagion_paths = {}
        for target in direct + indirect:
            try:
                path = nx.shortest_path(
                    G,
                    source=source_market,
                    target=target,
                    weight='weight',  # Prefer high-correlation paths
                )
                # Calculate path strength (product of correlations)
                path_strength = 1.0
                for i in range(len(path) - 1):
                    edge_data = G.get_edge_data(path[i], path[i + 1])
                    if edge_data:
                        path_strength *= edge_data.get('weight', 0.5)
                
                contagion_paths[target] = {
                    'path': path,
                    'hops': len(path) - 1,
                    'strength': float(path_strength),
                }
            except nx.NetworkXNoPath:
                continue
        
        result = {
            'direct_contagion': direct,
            'indirect_contagion': indirect,
            'contagion_score': float(contagion_score),
            'contagion_paths': contagion_paths,
        }
        
        if contagion_score > self.contagion_threshold:
            logger.warning(
                "high_contagion_risk_detected",
                source_market=source_market,
                contagion_score=contagion_score,
                direct_count=len(direct),
                indirect_count=len(indirect),
            )
        
        return result
    
    def identify_vulnerability_clusters(
        self,
        G: nx.Graph,
        min_cluster_size: int = 2,
    ) -> list[dict]:
        """
        Identify tightly connected market clusters (communities).
        
        Clusters represent groups of markets that move together.
        If one market in a cluster fails, all are at risk.
        
        Uses Louvain algorithm for community detection.
        
        Args:
            G: Correlation network graph.
            min_cluster_size: Minimum markets per cluster to report.
        
        Returns:
            List of clusters, each with:
                - markets: List of market IDs in cluster
                - size: Number of markets
                - density: Internal connectivity [0, 1]
                - avg_correlation: Average correlation within cluster
        """
        if len(G.nodes()) < 2:
            return []
        
        try:
            # Community detection using greedy modularity
            from networkx.algorithms import community
            
            communities = community.greedy_modularity_communities(
                G,
                weight='weight',
            )
            
            clusters = []
            
            for i, comm in enumerate(communities):
                comm_list = list(comm)
                
                if len(comm_list) < min_cluster_size:
                    continue
                
                # Calculate cluster statistics
                subgraph = G.subgraph(comm_list)
                
                # Density: fraction of possible edges that exist
                density = nx.density(subgraph)
                
                # Average correlation within cluster
                correlations = [
                    G[u][v].get('weight', 0.0)
                    for u, v in subgraph.edges()
                ]
                avg_correlation = float(np.mean(correlations)) if correlations else 0.0
                
                cluster_info = {
                    'cluster_id': i,
                    'markets': comm_list,
                    'size': len(comm_list),
                    'density': float(density),
                    'avg_correlation': avg_correlation,
                }
                
                clusters.append(cluster_info)
            
            # Sort by size (largest first)
            clusters.sort(key=lambda x: x['size'], reverse=True)
            
            logger.info(
                "vulnerability_clusters_identified",
                num_clusters=len(clusters),
                largest_cluster_size=clusters[0]['size'] if clusters else 0,
            )
            
            return clusters
            
        except Exception as e:
            logger.error(
                "cluster_identification_failed",
                error=str(e),
            )
            return []
    
    def calculate_network_fragility(
        self,
        G: nx.Graph,
    ) -> dict:
        """
        Calculate overall network fragility metrics.
        
        Measures how vulnerable the portfolio is to systemic shocks.
        
        Returns:
            Dictionary with:
                - density: How interconnected the network is [0, 1]
                - clustering_coefficient: Local interconnectedness [0, 1]
                - average_path_length: Avg distance between markets
                - largest_component_fraction: Fraction in main cluster [0, 1]
                - fragility_score: Overall fragility [0, 1] (higher = more fragile)
        """
        if len(G.nodes()) == 0:
            return {
                'density': 0.0,
                'clustering_coefficient': 0.0,
                'average_path_length': 0.0,
                'largest_component_fraction': 0.0,
                'fragility_score': 0.0,
            }
        
        # Density: How many possible edges exist
        density = nx.density(G)
        
        # Clustering coefficient: How much markets cluster together
        clustering = nx.average_clustering(G, weight='weight')
        
        # Average path length (only for connected graphs)
        if nx.is_connected(G):
            avg_path_length = nx.average_shortest_path_length(G, weight='weight')
        else:
            # Use largest connected component
            largest_cc = max(nx.connected_components(G), key=len)
            subgraph = G.subgraph(largest_cc)
            if len(subgraph) > 1:
                avg_path_length = nx.average_shortest_path_length(subgraph, weight='weight')
            else:
                avg_path_length = 0.0
        
        # Largest component fraction
        if len(G.nodes()) > 0:
            largest_cc_size = len(max(nx.connected_components(G), key=len))
            largest_component_fraction = largest_cc_size / len(G.nodes())
        else:
            largest_component_fraction = 0.0
        
        # Fragility score: High density + high clustering + large main component = fragile
        # Weighted average of key metrics
        fragility_score = (
            0.4 * density +
            0.3 * clustering +
            0.3 * largest_component_fraction
        )
        
        result = {
            'density': float(density),
            'clustering_coefficient': float(clustering),
            'average_path_length': float(avg_path_length),
            'largest_component_fraction': float(largest_component_fraction),
            'fragility_score': float(fragility_score),
        }
        
        logger.info(
            "network_fragility_calculated",
            **result,
        )
        
        return result
    
    def identify_critical_markets(
        self,
        G: nx.Graph,
        top_n: int = 5,
    ) -> list[dict]:
        """
        Identify the most critical markets for portfolio stability.
        
        Critical markets are those whose removal would most disrupt the network.
        
        Args:
            G: Correlation network graph.
            top_n: Number of top critical markets to return.
        
        Returns:
            List of critical markets with scores.
        """
        if len(G.nodes()) == 0:
            return []
        
        # Calculate systemic importance
        importance = self.calculate_systemic_importance(G)
        
        # Calculate centrality measures
        centrality = self.calculate_centrality_measures(G)
        
        # Combine scores (weighted average)
        critical_scores = {}
        
        for market in G.nodes():
            # Combine PageRank + betweenness (key for critical nodes)
            pagerank_score = importance.get(market, 0.0)
            betweenness_score = centrality.get(market, {}).get('betweenness', 0.0)
            degree_score = centrality.get(market, {}).get('degree', 0.0)
            
            # Weighted combination
            critical_score = (
                0.5 * pagerank_score +
                0.3 * betweenness_score +
                0.2 * degree_score
            )
            
            critical_scores[market] = {
                'market_id': market,
                'critical_score': float(critical_score),
                'pagerank': float(pagerank_score),
                'betweenness': float(betweenness_score),
                'degree': float(degree_score),
            }
        
        # Sort by critical score
        critical_markets = sorted(
            critical_scores.values(),
            key=lambda x: x['critical_score'],
            reverse=True,
        )
        
        return critical_markets[:top_n]
    
    def simulate_contagion_cascade(
        self,
        G: nx.Graph,
        failed_markets: list[str],
        contagion_probability: float = 0.7,
        max_iterations: int = 10,
    ) -> dict:
        """
        Simulate cascading failures through the network.
        
        Models how failures spread through correlated markets.
        
        Args:
            G: Correlation network graph.
            failed_markets: Initial set of failed markets.
            contagion_probability: Probability of spreading to neighbor.
            max_iterations: Maximum cascade iterations.
        
        Returns:
            Dictionary with cascade results:
                - failed_markets_final: All markets that eventually failed
                - cascade_iterations: Number of iterations until stabilization
                - cascade_size: Fraction of portfolio that failed
        """
        failed = set(failed_markets)
        
        for iteration in range(max_iterations):
            new_failures = set()
            
            for failed_market in list(failed):
                if failed_market not in G:
                    continue
                
                # Check neighbors
                for neighbor in G.neighbors(failed_market):
                    if neighbor not in failed:
                        # Contagion probability scaled by correlation strength
                        edge_weight = G[failed_market][neighbor].get('weight', 0.5)
                        contagion_prob = contagion_probability * edge_weight
                        
                        # Simple probabilistic contagion
                        if np.random.random() < contagion_prob:
                            new_failures.add(neighbor)
            
            if not new_failures:
                # Cascade stabilized
                break
            
            failed.update(new_failures)
        
        cascade_size = len(failed) / len(G.nodes()) if len(G.nodes()) > 0 else 0.0
        
        result = {
            'failed_markets_initial': failed_markets,
            'failed_markets_final': list(failed),
            'cascade_iterations': iteration + 1,
            'cascade_size': float(cascade_size),
        }
        
        if cascade_size > 0.3:
            logger.warning(
                "large_contagion_cascade_detected",
                cascade_size=cascade_size,
                initial_failures=len(failed_markets),
                final_failures=len(failed),
            )
        
        return result
