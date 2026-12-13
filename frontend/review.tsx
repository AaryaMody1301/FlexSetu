import { useEffect, useRef, useState } from 'react'
import { Download, FileCheck2 } from 'lucide-react'

type FileData = {
  seal: string
  packet: {
    format: string
    plan_hash: string
    expires_at: string
    idempotency_key: string
    orders: {
      consent_id: string
      terms: {
        order_id: string
        customer_id: string
        original_quantity: number
        original_due_at: string
        unfulfilled_quantity: number
        deliveries: { quantity: number; arrival_at: string; sku: string }[]
      }
    }[]
  }
}

const hash = (s: string) => typeof s === 'string' && /^[0-9a-f]{64}$/.test(s)
const id = (s: string) => typeof s === 'string' && /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(s)
const count = (n: number) => Number.isSafeInteger(n) && n >= 0
const date = (s: string) => typeof s === 'string' && Number.isFinite(Date.parse(s))
function parse(raw: string): FileData {
  const data: FileData = JSON.parse(raw)
  const p = data.packet
  if (
    !hash(data.seal) ||
    !hash(p.plan_hash) ||
    p.format !== 'flexsetu-review-v1' ||
    !id(p.idempotency_key) ||
    !date(p.expires_at) ||
    !Array.isArray(p.orders) ||
    !p.orders.length ||
    p.orders.length > 30 ||
    !p.orders.every(
      ({ terms: t, consent_id }) =>
        id(consent_id) &&
        id(t.order_id) &&
        id(t.customer_id) &&
        count(t.original_quantity) &&
        date(t.original_due_at) &&
        count(t.unfulfilled_quantity) &&
        Array.isArray(t.deliveries) &&
        t.deliveries.every((d) => count(d.quantity) && date(d.arrival_at) && id(d.sku)),
    )
  )
    throw Error()
  return data
}

export function Review() {
  const [file, load] = useState<FileData>()
  const [bad, fail] = useState(false)
  const [checked, check] = useState(false)
  const [expired, expire] = useState(false)
  const [saved, save] = useState(false)
  const version = useRef(0)
  useEffect(() => {
    if (!file) return
    const timer = setInterval(() => expire(Date.parse(file.packet.expires_at) <= Date.now()), 1000)
    return () => clearInterval(timer)
  }, [file])
  async function read(input: File) {
    const v = ++version.current
    load(undefined)
    fail(false)
    check(false)
    save(false)
    try {
      if (input.size > 245760) throw Error()
      const data = parse(await input.text())
      if (v !== version.current) return
      expire(Date.parse(data.packet.expires_at) <= Date.now())
      load(data)
    } catch {
      if (v === version.current) fail(true)
    }
  }
  function download() {
    if (!file || !checked || Date.parse(file.packet.expires_at) <= Date.now()) return
    const a = document.createElement('a')
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify({ ...file, reviewed: true })], { type: 'application/json' }),
    )
    a.download = 'reviewed.json'
    a.click()
    save(true)
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  }
  return (
    <>
      <section className="card panel">
        <h2>
          <FileCheck2 /> Review a stored proposal
        </h2>
        <p>
          The overview is a simulation. For a stored proposal, first collect each customer’s authenticated
          consent and run <code>workflow-review</code> with the manager credential.
        </p>
        <label>
          Open review JSON on this device
          <input
            type="file"
            accept=".json"
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) void read(f)
              e.target.value = ''
            }}
          />
        </label>
        <p>
          Use a trusted export only. The file stays in this tab. Never select a credential file. The CLI
          verifies the seal and current permissions.
        </p>
        {bad && <p role="alert">Cannot read this file. Use a manager review export up to 240 KiB.</p>}
      </section>
      {file && (
        <section className="card panel">
          <h2>Proposed changes</h2>
          <p>
            Plan <code>{file.packet.plan_hash}</code>
          </p>
          <p>Review by {file.packet.expires_at}</p>
          {file.packet.orders.map(({ terms: t, consent_id }, i) => (
            <article className="order" key={i}>
              <h3>
                {t.customer_id} · Order {t.order_id}
              </h3>
              <p>
                Original request · {t.original_quantity} due {t.original_due_at}
              </p>
              {t.deliveries.map((d, j) => (
                <p key={j}>
                  {d.quantity} × {d.sku} arriving {d.arrival_at}
                </p>
              ))}
              <strong>{t.unfulfilled_quantity} unfilled</strong>
              <details>
                <summary>Exact terms and consent reference</summary>
                <code>{consent_id}</code>
                <pre>{JSON.stringify(t, null, 2)}</pre>
              </details>
            </article>
          ))}
          {expired ? (
            <p role="alert">Review expired. Obtain a fresh proposal and consent.</p>
          ) : (
            <>
              <label>
                <input type="checkbox" checked={checked} onChange={(e) => check(e.target.checked)} />I
                reviewed the exact quantities, dates, exceptions and consent references.
              </label>
              <button className="primary" disabled={!checked} onClick={download}>
                <Download />
                Download reviewed request
              </button>
              {saved && (
                <p role="status">
                  Request downloaded. No approval recorded. Verify the plan hash and run the authenticated
                  workflow-approve-reviewed command to approve.
                </p>
              )}
            </>
          )}
        </section>
      )}
    </>
  )
}
