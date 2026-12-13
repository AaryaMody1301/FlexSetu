import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowRight,
  ArrowUpRight,
  Box,
  Boxes,
  Check,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  CircleAlert,
  ClipboardCheck,
  Clock3,
  GitCompareArrows,
  History,
  LayoutDashboard,
  Mic,
  Package,
  RefreshCcw,
  SlidersHorizontal,
  Sparkles,
  TriangleAlert,
  Truck,
  Users,
  Warehouse,
  X,
} from 'lucide-react'
import {
  date,
  names,
  preset,
  run,
  strategies,
  units,
  type Settings,
  type Strategy,
  type Study,
} from './planning'
import { Review } from './review'

const pages = [
  ['overview', 'Overview', LayoutDashboard],
  ['compare', 'Compare plans', GitCompareArrows],
  ['timeline', 'Timeline', History],
  ['review', 'Approval review', ClipboardCheck],
  ['customer', 'Customer view', Users],
] as const
const current = () => pages.find((p) => p[0] === location.hash.slice(1)) ?? pages[0]
const percent = (n: number, total: number) => Math.round((n / total) * 100) + '%'

function Header({ page }: { page: string }) {
  return (
    <header>
      <a
        className="skip"
        href="#content"
        onClick={(e) => {
          e.preventDefault()
          document.getElementById('content')?.focus()
        }}
      >
        Skip to content
      </a>
      <div className="bar wrap">
        <a className="brand" href="#overview" aria-label="FlexSetu home">
          <svg width="36" height="36" viewBox="0 0 36 36" aria-hidden="true">
            <path fill="#513be4" d="M2 10 18 1l16 9-16 9zM2 18l6-3.4 10 5.7 10-5.7 6 3.4-16 9z" />
            <path fill="#9182ff" d="m2 26 6-3.4 10 5.7 10-5.7 6 3.4-16 9z" />
          </svg>
          FlexSetu
        </a>
        <nav aria-label="Workspace">
          {pages.slice(0, 4).map(([key, label, Icon]) => (
            <a key={key} href={'#' + key} aria-current={page === key ? 'page' : undefined}>
              <Icon />
              {label}
            </a>
          ))}
        </nav>
        <label className="switch">
          <Users />
          <select
            aria-label="Demo view"
            value={page === 'customer' ? 'customer' : 'overview'}
            onChange={(e) => (location.hash = e.target.value)}
          >
            <option value="overview">Manager view</option>
            <option value="customer">Customer view</option>
          </select>
          <ChevronDown />
        </label>
      </div>
    </header>
  )
}

function Stats({ study: s }: { study: Study }) {
  const gap = Math.max(0, s.total - s.settings.stock)
  return (
    <section className="stats" aria-label="Inventory summary">
      {(
        [
          ['Total demand', s.total, Boxes, 'blue'],
          ['On hand', s.settings.stock, Warehouse, 'green'],
          ['Planned inbound', s.settings.inbound, Truck, 'violet'],
          ['Today’s shortfall', gap, TriangleAlert, 'amber'],
        ] as const
      ).map(([label, value, Icon, color]) => (
        <div className="card metric" key={label}>
          <span className={'icon ' + color}>
            <Icon />
          </span>
          <div>
            <span>{label}</span>
            <div className="num">
              {value} <small>units</small>
            </div>
          </div>
        </div>
      ))}
    </section>
  )
}

function Allocations({
  study: s,
  policy,
  compact = false,
}: {
  study: Study
  policy: Strategy
  compact?: boolean
}) {
  const result = s[policy],
    rows = result.sim.deliveries
  return (
    <section className="card panel allocations">
      <div className="line">
        <h2>{compact ? names[policy] : 'Customer allocation'}</h2>
        <span className="tag green">
          <CircleCheck />
          Validated
        </span>
      </div>
      <div className="legend">
        <span>
          <i />
          Today
        </span>
        <span>
          <i />
          Tomorrow
        </span>
        {!!result.sim.metrics.remaining_unfulfilled_demand && (
          <span>
            <i className="missing" />
            Unfilled
          </span>
        )}
      </div>
      {s.scenario.orders.map(({ id, quantity }) => {
        const today = units(rows, id, 0),
          tomorrow = units(rows, id, 1),
          missing = quantity - today - tomorrow
        const planned = units(result.plan.allocations, id, 1)
        const min = s.settings.minimum[id],
          met = today >= min
        return (
          <div className="order" key={id}>
            <div className="line">
              <strong>Customer {id}</strong>
              <span className={met ? 'met' : 'warn'}>
                {met ? <Check /> : <CircleAlert />}Min. {min} {met ? 'met' : 'missed'}
              </span>
            </div>
            <div className="allocation">
              <svg
                viewBox={'0 0 ' + quantity + ' 1'}
                preserveAspectRatio="none"
                role="img"
                aria-label={today + ' today, ' + tomorrow + ' tomorrow, ' + missing + ' unfilled'}
              >
                <rect width={quantity} height="1" fill="#ffcf9c" />
                <rect width={today + tomorrow} height="1" fill="#c2baff" />
                <rect width={today} height="1" fill="#604bea" />
              </svg>
              <strong>{quantity} units</strong>
            </div>
            <div className="caption">
              {today} today · {tomorrow} tomorrow{missing > 0 ? ' · ' + missing + ' unfilled' : ''}
            </div>
            {planned !== tomorrow && (
              <span className="warn">Planned for tomorrow: {planned}. Inbound disruption.</span>
            )}
          </div>
        )
      })}
    </section>
  )
}

function Fill({ study: s }: { study: Study }) {
  const { original_on_time_units: n, remaining_unfulfilled_demand: u } = s.optimizer.sim.metrics
  const next = s.total - n - u
  return (
    <section className="card panel fill">
      <h2>On-time fill</h2>
      <div className="ring">
        <svg viewBox="0 0 160 160" aria-hidden="true">
          <circle cx="80" cy="80" r="68" stroke="#ffcf9c" />
          <circle
            cx="80"
            cy="80"
            r="68"
            stroke="#c2baff"
            pathLength={s.total}
            strokeDasharray={n + next + ' ' + s.total}
          />
          <circle
            cx="80"
            cy="80"
            r="68"
            stroke="#604bea"
            pathLength={s.total}
            strokeDasharray={n + ' ' + s.total}
          />
        </svg>
        <div>
          <b>{percent(n, s.total)}</b>
          <span>by original due date</span>
        </div>
      </div>
      <div className="legend vertical">
        <span>
          <i />
          Today<strong>{n} units</strong>
        </span>
        <span>
          <i />
          Tomorrow<strong>{next} units</strong>
        </span>
        <span>
          <i className="missing" />
          Unfilled<strong>{u} units</strong>
        </span>
      </div>
    </section>
  )
}

function Insight({ study: s }: { study: Study }) {
  const m = s.optimizer.sim.metrics,
    b = s.fcfs.sim.metrics
  const short = m.remaining_unfulfilled_demand
  return (
    <section className={'insight ' + (short ? 'risk' : '')}>
      <span className="icon">{short ? <TriangleAlert /> : <Sparkles />}</span>
      <div>
        <h2>
          {short
            ? short + ' units remain unfilled'
            : m.customer_minima_satisfied + ' of ' + m.customer_count + ' customer minimums met'}
        </h2>
        <p>
          {short ? 'Escalate the shortage before promising a delivery. ' : ''}
          First come, first served meets {b.customer_minima_satisfied} of {b.customer_count} modeled
          minimums.
          {m.original_on_time_units === b.original_on_time_units
            ? ' Both plans fill ' + percent(m.original_on_time_units, s.total) + ' on time.'
            : ''}
        </p>
      </div>
      <a href="#compare">
        Compare plans <ArrowRight />
      </a>
    </section>
  )
}

function Comparison({ study: s }: { study: Study }) {
  const a = s.optimizer.sim.metrics,
    b = s.fcfs.sim.metrics
  return (
    <>
      <div className="pair">
        {strategies.map((k) => (
          <Allocations key={k} study={s} policy={k} compact />
        ))}
      </div>
      <section className="card panel">
        <h2>Simulated impact</h2>
        <p>
          Both use the same stock, transport, hypothetical requirements and disruption. Arrival counts
          toward delivery.
        </p>
        <table>
          <thead>
            <tr>
              <th scope="col">Measure</th>
              <th scope="col">FlexSetu</th>
              <th scope="col">FCFS</th>
            </tr>
          </thead>
          <tbody>
            {(
              [
                ['Minimums met', a.customer_minima_satisfied, b.customer_minima_satisfied],
                [
                  'Original on-time fill',
                  percent(a.original_on_time_units, s.total),
                  percent(b.original_on_time_units, s.total),
                ],
                ['Weighted unmet minimum', a.weighted_unmet_minimum, b.weighted_unmet_minimum],
                ['Unfilled units', a.remaining_unfulfilled_demand, b.remaining_unfulfilled_demand],
                ['Split shipments', a.split_shipments, b.split_shipments],
                [
                  'Mean delay (hours)',
                  (a.average_delivery_delay_minutes / 60).toFixed(1),
                  (b.average_delivery_delay_minutes / 60).toFixed(1),
                ],
              ] as const
            ).map(([label, x, y]) => (
              <tr key={label}>
                <th scope="row">{label}</th>
                <td>{x}</td>
                <td>{y}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <details>
          <summary>Solver evidence</summary>
          <p>
            CP-SAT · {s.optimizer.plan.solver.status} · First come, first served (FCFS) ·{' '}
            {s.fcfs.plan.solver.status}
          </p>
          <p>
            Shared scenario hash <code>{s.optimizer.plan.input_hash}</code>
          </p>
          {[...s.optimizer.plan.reasons, ...s.optimizer.plan.risks].map((reason, i) => (
            <p key={i}>{reason}</p>
          ))}
        </details>
      </section>
    </>
  )
}

function Timeline({ study: s }: { study: Study }) {
  const [policy, set] = useState<Strategy>('optimizer')
  return (
    <section className="card panel">
      <div className="line">
        <h2>Simulated events</h2>
        <select
          value={policy}
          aria-label="Timeline strategy"
          onChange={(e) => set(e.target.value as Strategy)}
        >
          {strategies.map((k) => (
            <option key={k} value={k}>
              {names[k]}
            </option>
          ))}
        </select>
      </div>
      <p>Scenario clock in UTC. An event represents a simulation step, never an actual shipment.</p>
      <ol>
        {s[policy].sim.timeline.map((event, i) => (
          <li key={i}>
            <time>{date(s.scenario.buckets[event.bucket])} · 18:00</time>
            <div>
              <strong>{event.kind.toLowerCase().replaceAll('_', ' ')}</strong> · {event.reference}
            </div>
            <b>{event.quantity > 0 ? event.quantity + ' units' : ''}</b>
          </li>
        ))}
      </ol>
    </section>
  )
}

function ScenarioDialog({
  study: s,
  close,
  apply,
}: {
  study: Study
  close: () => void
  apply: (settings: Settings) => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [d, set] = useState(s.settings)
  useLayoutEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog ref={ref} onCancel={close} aria-labelledby="scenario-title">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          apply(d)
        }}
      >
        <div className="line">
          <h2 id="scenario-title">What-if scenario</h2>
          <button className="plain" type="button" onClick={close} aria-label="Close">
            <X />
          </button>
        </div>
        <p>Recalculate both plans with synthetic inputs. Original records stay unchanged.</p>
        <div className="pair">
          {(['stock', 'inbound'] as const).map((k) => (
            <label key={k}>
              {k === 'stock' ? 'On hand today' : 'Expected tomorrow'}
              <input
                type="number"
                required
                min="0"
                max="100"
                value={Number.isNaN(d[k]) ? '' : d[k]}
                onChange={(e) => set({ ...d, [k]: e.target.valueAsNumber })}
              />
            </label>
          ))}
        </div>
        <label>
          After planning, the inbound truck
          <select
            value={d.disruption}
            onChange={(e) => set({ ...d, disruption: e.target.value as Settings['disruption'] })}
          >
            <option value="normal">Arrives on schedule</option>
            <option value="delay">Arrives one day late</option>
            <option value="cancel">Is cancelled</option>
          </select>
        </label>
        <fieldset>
          <legend>Hypothetical minimum today</legend>
          {s.scenario.orders.map((o) => (
            <div className="inputrow" key={o.id}>
              <label htmlFor={'min' + o.id}>Customer {o.id}</label>
              <input
                id={'min' + o.id}
                type="number"
                min="0"
                max={o.quantity}
                required
                value={Number.isNaN(d.minimum[o.id]) ? '' : d.minimum[o.id]}
                onChange={(e) => set({ ...d, minimum: { ...d.minimum, [o.id]: e.target.valueAsNumber } })}
              />
              <label>
                <input
                  type="checkbox"
                  aria-label={'Allow split for ' + o.id}
                  checked={d.split[o.id]}
                  onChange={(e) => set({ ...d, split: { ...d.split, [o.id]: e.target.checked } })}
                />
                Allow split
              </label>
            </div>
          ))}
        </fieldset>
        <label>
          <input
            type="checkbox"
            checked={d.fairness}
            onChange={(e) => set({ ...d, fairness: e.target.checked })}
          />
          Minimize the worst customer shortfall
        </label>
        <div className="line actions">
          <button type="button" onClick={() => set(preset)}>
            <RefreshCcw />
            Reset
          </button>
          <button className="primary">
            Run simulation <ArrowRight />
          </button>
        </div>
      </form>
    </dialog>
  )
}

function Customer({
  study: s,
  apply,
  id,
  choose,
}: {
  study: Study
  apply: (settings: Settings) => void
  id: string
  choose: (id: string) => void
}) {
  const order = s.scenario.orders.find((o) => o.id === id)!
  const [minimum, change] = useState(s.settings.minimum[id])
  const [split, toggle] = useState(s.settings.split[id])
  const [readback, show] = useState(false)
  const arrivals = s.optimizer.sim.deliveries
  const first = units(arrivals, id, 0),
    next = units(arrivals, id, 1)
  return (
    <div className="pair">
      <section className="card panel">
        <label>
          Demo participant
          <select
            value={id}
            onChange={(e) => {
              const k = e.target.value
              choose(k)
              change(s.settings.minimum[k])
              toggle(s.settings.split[k])
              show(false)
            }}
          >
            {s.scenario.orders.map((o) => (
              <option key={o.id} value={o.id}>
                Customer {o.id}
              </option>
            ))}
          </select>
        </label>
        <h2>
          Order {id} · {order.quantity} units
        </h2>
        <p>
          {order.sku} · All units originally due {date(s.scenario.buckets[0])}, 18:00 UTC.
        </p>
        <h3>Simulated arrivals</h3>
        <p>
          {first} today · {next} tomorrow · {order.quantity - first - next} unfilled
        </p>
        <a className="button" href={'/voice?customer=' + encodeURIComponent(order.customer_id)}>
          <Mic />
          Voice or text session <ArrowUpRight />
        </a>
        <p>Opens the original voice demo separately. Custom scenario changes stay here.</p>
      </section>
      <section className="card panel">
        <h2>Delivery preferences</h2>
        <p>Try a different minimum for this synthetic order. No consent or order changes are recorded.</p>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            show(true)
          }}
        >
          <label>
            Units needed today
            <input
              type="number"
              required
              min={0}
              max={order.quantity}
              value={Number.isNaN(minimum) ? '' : minimum}
              onChange={(e) => {
                change(e.target.valueAsNumber)
                show(false)
              }}
            />
          </label>
          <label>
            <input
              type="checkbox"
              checked={split}
              onChange={(e) => {
                toggle(e.target.checked)
                show(false)
              }}
            />
            Allow split shipments
          </label>
          {!readback && <button className="primary">Review preferences</button>}
        </form>
        {readback && (
          <div role="status">
            <p>
              Customer {id} · At least {minimum} of {order.quantity} today.{' '}
              {split ? 'Split shipments allowed.' : 'One shipment only.'}
            </p>
            <button
              className="primary"
              onClick={() =>
                apply({
                  ...s.settings,
                  minimum: { ...s.settings.minimum, [id]: minimum },
                  split: { ...s.settings.split, [id]: split },
                })
              }
            >
              Apply to simulation
            </button>
          </div>
        )}
      </section>
    </div>
  )
}

function App() {
  const [id, choose] = useState('A')
  const [[page, title], navigate] = useState(current)
  const [study, set] = useState<Study>()
  const [settings, update] = useState(preset)
  const [error, fail] = useState(false)
  const [open, edit] = useState(false)
  useEffect(() => {
    const change = () => {
      navigate(current())
      edit(false)
      window.scrollTo(0, 0)
      document.getElementById('content')?.focus()
    }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), 15000)
    let active = true
    run(settings, controller.signal)
      .then((r) => {
        if (active) set(r)
      })
      .catch(() => {
        if (active) fail(true)
      })
      .finally(() => clearTimeout(timer))
    return () => {
      active = false
      controller.abort()
      clearTimeout(timer)
    }
  }, [settings])
  function apply(next: Settings) {
    edit(false)
    fail(false)
    set(undefined)
    update({ ...next })
  }
  const customer = page === 'customer',
    overview = page === 'overview',
    review = page === 'review'
  const changed = JSON.stringify(settings) !== JSON.stringify(preset)
  const shortage = study && study.settings.stock < study.total
  return (
    <>
      <Header page={page} />
      <main className="wrap" id="content" tabIndex={-1}>
        <div className="meta">
          <span>
            <Box />
            Synthetic demo
          </span>
          <ChevronRight />
          {review ? 'Local workflow' : 'INC-SHORTAGE-001'}
        </div>
        <div className="heading">
          <div>
            <div className="line">
              <h1>{overview ? 'Shortage recovery' : title}</h1>
              {overview && study && (
                <span className={'tag ' + (shortage ? 'amber' : 'green')}>
                  <i />
                  {shortage ? 'Active shortage' : 'Stock sufficient'}
                </span>
              )}
            </div>
            {!review && study && (
              <div className="subtitle">
                <span>
                  <Package />
                  Industrial bearing
                </span>
                <span>
                  <Warehouse />
                  {study.scenario.orders[0].warehouse}
                </span>
                <span>
                  <Clock3 />
                  {date(study.scenario.buckets[0])} · 18:00 UTC
                </span>
              </div>
            )}
          </div>
          {!review && !customer && study && (
            <div className="actions">
              <button onClick={() => edit(true)}>
                <SlidersHorizontal />
                What-if scenario
              </button>
              {overview && (
                <a href="#review" className="primary button">
                  Review plan <ArrowRight />
                </a>
              )}
            </div>
          )}
        </div>
        {review ? (
          <Review />
        ) : error ? (
          <section role="alert" className="card panel">
            <h2>Calculation unavailable</h2>
            <p>Both plans must pass validation. Check the local service or retry.</p>
            <button onClick={() => apply(settings)}>Retry</button>
          </section>
        ) : !study ? (
          <p role="status">Calculating and validating both recovery plans…</p>
        ) : (
          <>
            {changed && (
              <div className="notice">
                <span role="status">
                  Custom simulation · {settings.stock} on hand · {settings.inbound} inbound ·{' '}
                  {
                    { normal: 'On schedule', delay: 'One day late', cancel: 'Cancelled' }[
                      settings.disruption
                    ]
                  }
                </span>
                <button onClick={() => apply(preset)}>
                  <RefreshCcw />
                  Reset demo
                </button>
              </div>
            )}
            {overview && (
              <>
                <Stats study={study} />
                <div className="grid">
                  <Allocations study={study} policy="optimizer" />
                  <Fill study={study} />
                </div>
                <Insight study={study} />
              </>
            )}
            {page === 'compare' && <Comparison study={study} />}
            {page === 'timeline' && <Timeline study={study} />}
            {customer && <Customer study={study} apply={apply} id={id} choose={choose} />}
            {open && <ScenarioDialog study={study} close={() => edit(false)} apply={apply} />}
          </>
        )}
      </main>
      <footer className="wrap">
        Local simulation · Proposals only · No actual shipments or approvals
        <a href="/workspace/licenses.txt">Licenses</a>
      </footer>
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
