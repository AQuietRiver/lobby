import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { MOCK_DONATION_TIMELINE } from '../data/mockData.js'

const CHART_TOOLTIP_STYLE = {
  background: '#1f2937',
  border: '1px solid #2d4a6f',
  borderRadius: 6,
  fontSize: 12,
  color: '#e2e8f0',
}

/**
 * Renders the donation timeline and anomaly severity bar chart
 * for the Dashboard view.
 */
export function DonationTimeline({ data = MOCK_DONATION_TIMELINE }) {
  const formatted = data.map((d) => ({
    ...d,
    shortLabel: d.quarter?.replace('20', "'"),
  }))

  return (
    <ResponsiveContainer width="100%" height={180}>
      <AreaChart data={formatted} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
        <defs>
          <linearGradient id="donationGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="5%"  stopColor="#3b82f6" stopOpacity={0.4} />
            <stop offset="95%" stopColor="#3b82f6" stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" vertical={false} />
        <XAxis
          dataKey="shortLabel"
          tick={{ fontSize: 10, fill: '#4b5563' }}
          axisLine={false}
          tickLine={false}
        />
        <YAxis
          tickFormatter={(v) => `$${(v / 1000).toFixed(0)}K`}
          tick={{ fontSize: 10, fill: '#4b5563' }}
          axisLine={false}
          tickLine={false}
          width={48}
        />
        <Tooltip
          contentStyle={CHART_TOOLTIP_STYLE}
          formatter={(v) => [`$${v.toLocaleString()}`, 'Donations']}
        />
        <Area
          type="monotone"
          dataKey="amount"
          stroke="#3b82f6"
          strokeWidth={2}
          fill="url(#donationGrad)"
          dot={false}
          activeDot={{ r: 4, strokeWidth: 0 }}
        />
      </AreaChart>
    </ResponsiveContainer>
  )
}

export function AnomalySeverityChart({ anomalies = [] }) {
  const data = anomalies.map((a) => ({
    name: a.entity_name.split(' ').slice(-1)[0], // last word for brevity
    severity: Math.round(a.severity * 100),
    type: a.anomaly_type,
  }))

  const severityColor = (v) => {
    if (v >= 80) return '#ef4444'
    if (v >= 60) return '#f59e0b'
    return '#22c55e'
  }

  return (
    <ResponsiveContainer width="100%" height={180}>
      <BarChart data={data} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
        <CartesianGrid strokeDasharray="3 3" stroke="#1e3a5f" vertical={false} />
        <XAxis
          dataKey="name"
          tick={{ fontSize: 10, fill: '#4b5563' }}
          axisLine={false}
          tickLine={false}
        />
        <YAxis
          domain={[0, 100]}
          tickFormatter={(v) => `${v}%`}
          tick={{ fontSize: 10, fill: '#4b5563' }}
          axisLine={false}
          tickLine={false}
          width={36}
        />
        <Tooltip
          contentStyle={CHART_TOOLTIP_STYLE}
          formatter={(v, _, props) => [`${v}% severity`, props.payload.type]}
        />
        <Bar dataKey="severity" radius={[3, 3, 0, 0]}>
          {data.map((entry, i) => (
            <Cell key={i} fill={severityColor(entry.severity)} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

export function InfluenceScoreChart({ scores = [] }) {
  const data = [...scores].sort((a, b) => b.score - a.score).slice(0, 8)

  return (
    <div className="score-bar-list">
      {data.map((s) => (
        <div key={s.entity_id} className="score-bar-item">
          <div className="score-bar-label">
            <span style={{ maxWidth: '70%', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {s.entity_name}
            </span>
            <span style={{ fontFamily: 'var(--font-mono)', color: 'var(--accent)' }}>
              {s.score.toFixed(1)}
            </span>
          </div>
          <div className="score-bar-track">
            <div
              className="score-bar-fill"
              style={{
                width: `${s.score}%`,
                background: s.score >= 70 ? '#ef4444' : s.score >= 50 ? '#f97316' : '#3b82f6',
              }}
            />
          </div>
        </div>
      ))}
    </div>
  )
}
