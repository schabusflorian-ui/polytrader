import { useEffect, useState } from 'react'
import './UMAIntelligence.css'

// Use environment variable for API URL, fallback to /api for local development
const API_BASE_URL = import.meta.env.VITE_API_URL || '/api'

interface Dispute {
  dispute_id: string
  market_id: string
  status: string
  disputed_at: string
  original_outcome: string
  disputed_outcome: string
  voting_ends_at: string | null
  total_votes_for: number
  total_votes_against: number
  current_vote_ratio: number
  votes_revealed: number
  votes_unrevealed: number
}

interface WhaleVoter {
  voter_address: string
  uma_token_balance: number
  voting_power: number
  total_votes_cast: number
  total_votes_won: number
  reveal_rate: number
  alignment_with_majority: number
  is_whale: boolean
  is_delegate: boolean
}

interface DisputeStats {
  active_disputes: number
  resolved_disputes: number
  total_disputes: number
  registered_voters: number
  whale_voters: number
}

export default function UMAIntelligence() {
  const [activeDisputes, setActiveDisputes] = useState<Dispute[]>([])
  const [whaleVoters, setWhaleVoters] = useState<WhaleVoter[]>([])
  const [stats, setStats] = useState<DisputeStats | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const fetchData = async () => {
      try {
        // Fetch active disputes
        const disputesRes = await fetch(`${API_BASE_URL}/uma/disputes/active`)
        if (disputesRes.ok) {
          const disputes = await disputesRes.json()
          setActiveDisputes(disputes)
        }

        // Fetch whale voters
        const whalesRes = await fetch(`${API_BASE_URL}/uma/voters/whales`)
        if (whalesRes.ok) {
          const whales = await whalesRes.json()
          setWhaleVoters(whales)
        }

        // Fetch stats
        const statsRes = await fetch(`${API_BASE_URL}/uma/disputes/stats`)
        if (statsRes.ok) {
          const statsData = await statsRes.json()
          setStats(statsData)
        }
      } catch (error) {
        console.error('Failed to fetch UMA data:', error)
      } finally {
        setLoading(false)
      }
    }

    fetchData()
    const interval = setInterval(fetchData, 30000) // Refresh every 30s

    return () => clearInterval(interval)
  }, [])

  if (loading) {
    return (
      <div className="uma-intelligence">
        <div className="loading">Loading UMA intelligence...</div>
      </div>
    )
  }

  return (
    <div className="uma-intelligence">
      <header className="page-header">
        <h1>UMA Resolution Intelligence</h1>
        <p className="page-description">
          Track UMA disputes, voter behavior, and resolution risk for Polymarket markets
        </p>
      </header>

      {/* Stats Overview */}
      {stats && (
        <div className="stats-grid">
          <div className="stat-card">
            <div className="stat-value">{stats.active_disputes}</div>
            <div className="stat-label">Active Disputes</div>
          </div>
          <div className="stat-card">
            <div className="stat-value">{stats.resolved_disputes}</div>
            <div className="stat-label">Resolved Disputes</div>
          </div>
          <div className="stat-card">
            <div className="stat-value">{stats.whale_voters}</div>
            <div className="stat-label">Whale Voters</div>
          </div>
          <div className="stat-card">
            <div className="stat-value">{stats.registered_voters}</div>
            <div className="stat-label">Total Voters</div>
          </div>
        </div>
      )}

      {/* Active Disputes */}
      <section className="disputes-section">
        <h2>Active Disputes</h2>
        {activeDisputes.length === 0 ? (
          <div className="empty-state">
            <p>No active disputes</p>
          </div>
        ) : (
          <div className="disputes-list">
            {activeDisputes.map((dispute) => (
              <div key={dispute.dispute_id} className="dispute-card">
                <div className="dispute-header">
                  <span className="dispute-status">{dispute.status.toUpperCase()}</span>
                  <span className="dispute-date">
                    {new Date(dispute.disputed_at).toLocaleDateString()}
                  </span>
                </div>
                
                <div className="dispute-outcomes">
                  <div className="outcome original">
                    <div className="outcome-label">Original</div>
                    <div className="outcome-value">{dispute.original_outcome}</div>
                  </div>
                  <div className="outcome-arrow">→</div>
                  <div className="outcome disputed">
                    <div className="outcome-label">Disputed</div>
                    <div className="outcome-value">{dispute.disputed_outcome}</div>
                  </div>
                </div>

                <div className="vote-progress">
                  <div className="vote-bar">
                    <div 
                      className="vote-bar-fill for"
                      style={{ width: `${dispute.current_vote_ratio * 100}%` }}
                    />
                  </div>
                  <div className="vote-stats">
                    <div className="vote-stat">
                      <span className="vote-label">For:</span>
                      <span className="vote-value">{dispute.total_votes_for.toFixed(0)}</span>
                    </div>
                    <div className="vote-stat">
                      <span className="vote-label">Against:</span>
                      <span className="vote-value">{dispute.total_votes_against.toFixed(0)}</span>
                    </div>
                  </div>
                </div>

                <div className="vote-info">
                  <div className="info-item">
                    <span className="info-label">Revealed:</span>
                    <span className="info-value">{dispute.votes_revealed}</span>
                  </div>
                  <div className="info-item">
                    <span className="info-label">Unrevealed:</span>
                    <span className="info-value">{dispute.votes_unrevealed}</span>
                  </div>
                  {dispute.voting_ends_at && (
                    <div className="info-item">
                      <span className="info-label">Ends:</span>
                      <span className="info-value">
                        {new Date(dispute.voting_ends_at).toLocaleDateString()}
                      </span>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Whale Voters */}
      <section className="whales-section">
        <h2>Top Whale Voters</h2>
        {whaleVoters.length === 0 ? (
          <div className="empty-state">
            <p>No whale voters tracked</p>
          </div>
        ) : (
          <div className="whales-table">
            <table>
              <thead>
                <tr>
                  <th>Address</th>
                  <th>Voting Power</th>
                  <th>Votes Cast</th>
                  <th>Win Rate</th>
                  <th>Reveal Rate</th>
                  <th>Alignment</th>
                  <th>Type</th>
                </tr>
              </thead>
              <tbody>
                {whaleVoters.map((whale) => (
                  <tr key={whale.voter_address}>
                    <td className="address-cell">
                      {whale.voter_address.slice(0, 6)}...{whale.voter_address.slice(-4)}
                    </td>
                    <td>{(whale.voting_power * 100).toFixed(2)}%</td>
                    <td>{whale.total_votes_cast}</td>
                    <td>
                      {whale.total_votes_cast > 0
                        ? ((whale.total_votes_won / whale.total_votes_cast) * 100).toFixed(0)
                        : '0'}
                      %
                    </td>
                    <td>{(whale.reveal_rate * 100).toFixed(0)}%</td>
                    <td>{(whale.alignment_with_majority * 100).toFixed(0)}%</td>
                    <td>
                      <div className="whale-badges">
                        {whale.is_delegate && <span className="badge delegate">Delegate</span>}
                        {whale.is_whale && <span className="badge whale">Whale</span>}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
