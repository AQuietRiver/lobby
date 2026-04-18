import axios from 'axios'
import { useEffect, useState } from 'react'
import {
  MOCK_ANOMALIES,
  MOCK_DONATION_TIMELINE,
  MOCK_INFLUENCE_SCORES,
} from '../data/mockData.js'
import { AnomalySeverityChart, DonationTimeline, InfluenceScoreChart } from './TrendCharts.jsx'

const USE_MOCK = import.meta.env.VITE_USE_MOCK !== 'false'

/**
 * Full-screen dashboard view (shown when the user clicks "Dashboard" in the nav).
 * Displays trend charts, influence scores, anomaly alerts, and voting correlations.
 */
export default function Dashboard() {
  const [influenceScores, setInfluenceScores] = useState(MOCK_INFLUENCE_SCORES)
  const [anomalies, setAnomalies]             = useState(MOCK_ANOMALIES)
  const [correlations, setCorrelations]       = useState([])
  const [loading, setLoading]                 = useState(!USE_MOCK)

  useEffect(() => {
    if (USE_MOCK) return
    setLoading(true)
    Promise.all([
      axios.get('/api/analysis/influence-scores'),
      axios.get('/api/analysis/anomalies'),
      axios.get('/api/analysis/voting-correlations'),
    ])
      .then(([scores, anom, corr]) => {
        setInfluenceScores(scores.data)
        setAnomalies(anom.data)
        setCorrelations(corr.data)
      })
      .finally(() => setLoading(false))
  }, [])

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%',
        color: 'var(--text-muted)', fontSize: 14 }}>
        Loading analysis…
      </div>
    )
  }

  return (
    <div className="dashboard-grid">
      {/* Donation Timeline */}
      <div className="dashboard-card">
        <h3>Energy Sector Donations Over Time</h3>
        <DonationTimeline data={MOCK_DONATION_TIMELINE} />
        <p style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 8 }}>
          Quarterly totals for Energy sector contributions to all tracked representatives.
        </p>
      </div>

      {/* Influence Scores */}
      <div className="dashboard-card">
        <h3>Top Influence Scores</h3>
        <InfluenceScoreChart scores={influenceScores} />
        <p style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 8 }}>
          Weighted composite of donation volume, voting alignment %, and lobbying spend (0–100).
        </p>
      </div>

      {/* Anomaly Alerts */}
      <div className="dashboard-card" style={{ gridColumn: '1 / -1' }}>
        <h3>Anomaly Alerts</h3>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 280px', gap: 16 }}>
          <div className="anomaly-list">
            {anomalies.map((a, i) => (
              <div
                key={i}
                className={`anomaly-item ${a.severity >= 0.8 ? 'high' : ''}`}
              >
                <div style={{ fontSize: 20, lineHeight: 1 }}>
                  {a.severity >= 0.8 ? '🚨' : '⚠️'}
                </div>
                <div className="anomaly-body">
                  <div className="anomaly-title">
                    {a.entity_name}
                    <span style={{ fontSize: 10, marginLeft: 8, color: 'var(--text-muted)',
                      fontFamily: 'var(--font-mono)' }}>
                      {a.anomaly_type}
                    </span>
                  </div>
                  <div className="anomaly-desc">{a.description}</div>
                  {a.detected_date && (
                    <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 4 }}>
                      Detected {a.detected_date}
                    </div>
                  )}
                </div>
                <div style={{ fontSize: 12, fontFamily: 'var(--font-mono)',
                  color: a.severity >= 0.8 ? 'var(--danger)' : 'var(--warning)',
                  whiteSpace: 'nowrap', alignSelf: 'flex-start', paddingTop: 2 }}>
                  {Math.round(a.severity * 100)}%
                </div>
              </div>
            ))}
          </div>
          <div>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 8 }}>
              Severity Distribution
            </div>
            <AnomalySeverityChart anomalies={anomalies} />
          </div>
        </div>
      </div>

      {/* Voting Correlations */}
      <div className="dashboard-card" style={{ gridColumn: '1 / -1' }}>
        <h3>Donation–Vote Correlations</h3>
        <p style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
          Representatives whose voting record changes correlate (r ≥ 0.50, p &lt; 0.10) with
          donation spikes from a specific industry.
        </p>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 12 }}>
          {(correlations.length ? correlations : MOCK_CORRELATIONS).map((c, i) => (
            <div key={i} className="card">
              <div style={{ fontSize: 13, fontWeight: 600 }}>{c.representative_name}</div>
              <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
                {c.industry} sector
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 10 }}>
                <div style={{
                  flex: 1, height: 6, background: 'var(--bg-base)', borderRadius: 3, overflow: 'hidden',
                }}>
                  <div style={{
                    width: `${Math.abs(c.correlation_score) * 100}%`,
                    height: '100%',
                    background: c.correlation_score >= 0.8 ? '#ef4444' : '#f97316',
                    borderRadius: 3,
                  }} />
                </div>
                <span style={{ fontSize: 13, fontFamily: 'var(--font-mono)', color: 'var(--accent)', whiteSpace: 'nowrap' }}>
                  r = {c.correlation_score.toFixed(2)}
                </span>
              </div>
              <div style={{ fontSize: 11, color: 'var(--text-secondary)', marginTop: 8, lineHeight: 1.5 }}>
                {c.description}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

const MOCK_CORRELATIONS = [
  {
    representative_id: 'r2',
    representative_name: 'Rep. Linda Morrison',
    industry: 'Energy',
    correlation_score: 0.94,
    description: '94% correlation between Energy sector donations and favorable votes (4 quarters, p=0.06).',
  },
  {
    representative_id: 'r3',
    representative_name: 'Sen. William Chen',
    industry: 'Defense',
    correlation_score: 0.87,
    description: "87% correlation between Defense contractor contributions and pro-defense legislation (p=0.05).",
  },
  {
    representative_id: 'r1',
    representative_name: 'Sen. Robert Hayes',
    industry: 'Pharmaceutical',
    correlation_score: 0.72,
    description: '72% correlation between PharmaCorp donations and votes against pricing reform (p=0.08).',
  },
]
