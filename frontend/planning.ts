export type Order = { id: string; customer_id: string; sku: string; warehouse: string; quantity: number }
type Lot = { id: string; quantity: number; available_bucket: number }
type Scenario = { orders: Order[]; buckets: string[]; supply: Lot[]; config: { fairness: string } }
type Allocation = { order_id: string; quantity: number; arrival_bucket: number }
type Plan = {
  validation: { valid: boolean }
  authorized_for_execution: boolean
  input_hash: string
  solver: { status: string }
  allocations: Allocation[]
  reasons: string[]
  risks: string[]
}
type Simulation = {
  valid: boolean
  scenario_hash: string
  authorized_for_execution: boolean
  outcome: string
  deliveries: Allocation[]
  timeline: { bucket: number; kind: string; reference: string; quantity: number }[]
  metrics: {
    customer_count: number
    original_on_time_units: number
    customer_minima_satisfied: number
    weighted_unmet_minimum: number
    remaining_unfulfilled_demand: number
    split_shipments: number
    average_delivery_delay_minutes: number
  }
}
export type Settings = {
  stock: number
  inbound: number
  disruption: 'normal' | 'delay' | 'cancel'
  minimum: Record<string, number>
  split: Record<string, boolean>
  fairness: boolean
}
// Published illustrative assumptions. Both policies receive identical inputs.
export const preset: Settings = {
  stock: 60,
  inbound: 40,
  disruption: 'normal',
  minimum: { A: 20, B: 10, C: 30 },
  split: { A: true, B: true, C: true },
  fairness: false,
}
export const strategies = ['optimizer', 'fcfs'] as const
export const names = { optimizer: 'FlexSetu', fcfs: 'First come, first served' }
export type Strategy = (typeof strategies)[number]
export type Result = { plan: Plan; sim: Simulation }
export type Study = { scenario: Scenario; settings: Settings; total: number } & Record<Strategy, Result>

async function api<T>(route: string, signal: AbortSignal, body?: unknown): Promise<T> {
  const response = await fetch('/v1/planning/' + route, {
    signal,
    method: body ? 'POST' : 'GET',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    redirect: 'error',
    credentials: 'omit',
  })
  if (!response.ok) throw Error('Planning unavailable')
  return response.json()
}

export async function run(settings: Settings, signal: AbortSignal): Promise<Study> {
  const source = await api<Scenario>('demo', signal)
  const scenario = {
    ...source,
    config: { ...source.config, fairness: settings.fairness ? 'minimax_customer_shortfall' : 'none' },
    supply: source.supply.map((lot) => ({
      ...lot,
      quantity: lot.available_bucket ? settings.inbound : settings.stock,
    })),
    hypothetical: Object.fromEntries(
      source.orders.map(({ id }) => [
        id,
        {
          minimum: settings.minimum[id],
          split_allowed: settings.split[id],
          max_delay: 1,
        },
      ]),
    ),
  }
  const config = {
    supply_overrides: scenario.supply
      .filter((lot) => lot.available_bucket > 0)
      .map((lot) => ({
        supply_id: lot.id,
        cancelled: settings.disruption === 'cancel',
        delay_buckets: settings.disruption === 'delay' ? 1 : 0,
      })),
  }
  async function calculate(strategy: Strategy) {
    const plan = await api<Plan>('plans', signal, { scenario, strategy })
    if (
      !plan.validation.valid ||
      plan.authorized_for_execution !== false ||
      !['FEASIBLE', 'OPTIMAL'].includes(plan.solver.status)
    )
      throw Error('Invalid plan')
    const sim = await api<Simulation>('simulations', signal, { plan, config })
    if (!sim.valid || sim.authorized_for_execution !== false || sim.scenario_hash !== plan.input_hash)
      throw Error('Invalid simulation')
    return { plan, sim }
  }
  // One outstanding request per tab. Publish both results atomically.
  const optimizer = await calculate('optimizer')
  const fcfs = await calculate('fcfs')
  if (optimizer.plan.input_hash !== fcfs.plan.input_hash) throw Error('Different scenarios')
  return { scenario, settings, optimizer, fcfs, total: scenario.orders.reduce((t, o) => t + o.quantity, 0) }
}

export function units(rows: Allocation[], id: string, bucket: number) {
  return rows
    .filter((a) => a.order_id === id && a.arrival_bucket === bucket)
    .reduce((s, a) => s + a.quantity, 0)
}
export function date(time: string) {
  return new Intl.DateTimeFormat('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(time))
}
