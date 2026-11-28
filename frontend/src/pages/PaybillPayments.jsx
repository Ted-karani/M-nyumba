// Import the React tools we need
import { useCallback, useEffect, useState } from 'react'
// Import the animation tool
import { motion } from 'framer-motion'
// Import the icons we use
import { AlertTriangle, Check, CheckCircle2, Copy, Inbox, Info, Loader2 } from 'lucide-react'
// Import our own files
import { assignPaybillPayment, getPaybillPayments, getPaybillStatus, ignorePaybillPayment } from '../api'
import { inputClass } from '../components/Field'
import { formatDate, money } from '../format'

// The page for payments that arrive on your Paybill
export default function PaybillPayments() {
  const [status, setStatus] = useState(null)
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  // The tenant chosen for each payment that needs a look
  const [choice, setChoice] = useState({})
  const [copied, setCopied] = useState(false)

  // Load everything
  const load = useCallback(async () => {
    setError('')
    try {
      const [summary, list] = await Promise.all([getPaybillStatus(), getPaybillPayments('all')])
      setStatus(summary)
      setData(list)
      setChoice((old) => {
        const next = { ...old }
        list.items.forEach((item) => {
          if (item.status === 'needs_look' && !next[item.id] && item.candidates.length === 1) next[item.id] = String(item.candidates[0])
        })
        return next
      })
    } catch (err) {
      setError(err.message)
    }
  }, [])
  useEffect(() => {
    load()
  }, [load])

  // Run an action and reload
  async function run(name, action) {
    setError('')
    setBusy(name)
    try {
      await action()
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy('')
    }
  }

  // The message to give your tenants
  const message = status?.paybill_number
    ? `When you pay your rent, use Paybill ${status.paybill_number}. For the account number, type your house number (for example A4). Your payment is then recorded for you straight away.`
    : ''
  async function copy() {
    try {
      await navigator.clipboard.writeText(message)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      window.prompt('Copy this message:', message)
    }
  }

  const waiting = data ? data.items.filter((item) => item.status === 'needs_look') : []
  const recorded = data ? data.items.filter((item) => item.status === 'recorded') : []

  return (
    <div className="mx-auto max-w-3xl">
      <div className="flex items-center gap-3">
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-gold/25 text-forest-900">
          <Inbox size={22} />
        </div>
        <div>
          <h1 className="text-3xl font-extrabold text-forest-900">Paybill payments</h1>
          <p className="text-muted">Payments that arrive on your Paybill, recorded for you.</p>
        </div>
      </div>

      {error && (
        <div role="alert" className="mt-5 flex items-start gap-2 rounded-xl bg-terracotta/10 px-4 py-3 text-sm font-medium text-terracotta">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" /> {error}
        </div>
      )}
      {!status && !error && <div className="mt-5 h-40 animate-pulse rounded-3xl bg-forest-100" />}

      {status && (
        <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
          <div className={`mt-5 rounded-3xl p-6 text-white shadow-xl ${status.enabled ? 'bg-forest-900' : 'bg-forest-700'}`}>
            <p className="text-sm font-semibold opacity-90">{status.enabled ? `On for Paybill ${status.paybill_number}` : 'Not switched on yet'}</p>
            {status.enabled ? (
              <>
                <p className="mt-1 font-display text-3xl font-extrabold">{status.recorded_30d} recorded by themselves</p>
                <p className="text-sm opacity-90">
                  {money(status.recorded_total_30d)} in the last 30 days · {status.needs_look} need a look
                </p>
              </>
            ) : (
              <p className="mt-2 text-sm opacity-90">
                {status.paybill_number ? 'Your Paybill number is saved, but this has not been switched on for your account yet.' : 'First save your Paybill number under Tenant portal, in the payment details.'} Ask your EstateLoom contact to switch it on after your Paybill is approved with Safaricom.
              </p>
            )}
          </div>

          <div className="mt-4 flex items-start gap-3 rounded-2xl bg-cream p-4 text-sm text-ink/80">
            <Info size={18} className="mt-0.5 shrink-0 text-forest-700" />
            <p>
              A payment is recorded by itself <span className="font-semibold">only when the account number your tenant typed is exactly one tenant’s house number</span>. Anything else waits below for you to decide. Compare the M-Pesa codes with your own M-Pesa messages, and use the statement check now and then.
            </p>
          </div>

          {status.paybill_number && (
            <div className="mt-4 rounded-3xl bg-paper p-6 shadow-sm">
              <h2 className="font-display text-lg font-bold text-forest-900">Tell your tenants</h2>
              <p className="mt-2 rounded-xl bg-cream p-3 text-sm text-ink/80">{message}</p>
              <button onClick={copy} className="mt-3 flex items-center gap-2 rounded-xl bg-forest-100 px-4 py-2.5 text-sm font-semibold text-forest-700 hover:bg-forest-200">
                {copied ? <Check size={16} /> : <Copy size={16} />} {copied ? 'Copied' : 'Copy the message'}
              </button>
            </div>
          )}

          {waiting.length > 0 && (
            <div className="mt-4 rounded-3xl bg-paper p-6 shadow-sm">
              <div className="flex items-center justify-between gap-3">
                <h2 className="font-display text-lg font-bold text-forest-900">Needs a look</h2>
                <span className="rounded-full bg-gold/30 px-3 py-1 text-xs font-bold text-forest-900">{waiting.length}</span>
              </div>
              <ul className="mt-2 divide-y divide-forest-100">
                {waiting.map((item) => (
                  <li key={item.id} className="py-4">
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="font-mono text-xs text-muted">
                        {item.receipt} · {formatDate(item.paid_on)}
                      </span>
                      <span className="text-sm font-bold text-forest-900">{money(item.amount)}</span>
                    </div>
                    <p className="mt-0.5 text-xs text-muted">
                      {item.payer_name || 'Name not shown'} · account typed: {item.account || 'nothing'}
                    </p>
                    <p className="mt-1 text-xs font-semibold text-terracotta">{item.reason_text}</p>
                    <div className="mt-2 flex gap-2">
                      <select className={`${inputClass} py-2 text-sm`} value={choice[item.id] || ''} onChange={(e) => setChoice({ ...choice, [item.id]: e.target.value })} aria-label={`Tenant for ${item.receipt}`}>
                        <option value="">Choose the tenant...</option>
                        {data.leases.map((lease) => (
                          <option key={lease.lease_id} value={lease.lease_id}>
                            {lease.label}
                            {item.candidates.includes(lease.lease_id) ? '  (could be)' : ''}
                          </option>
                        ))}
                      </select>
                      <button onClick={() => run(`a${item.id}`, () => assignPaybillPayment(item.id, Number(choice[item.id])))} disabled={!choice[item.id] || busy !== ''} className="flex shrink-0 items-center gap-1.5 rounded-xl bg-forest-900 px-4 py-2 text-sm font-semibold text-white hover:bg-forest-700 disabled:opacity-50">
                        {busy === `a${item.id}` && <Loader2 size={14} className="animate-spin" />} Record
                      </button>
                    </div>
                    <button onClick={() => window.confirm('Set this payment aside? It will not be added to any tenant.') && run(`i${item.id}`, () => ignorePaybillPayment(item.id))} disabled={busy !== ''} className="mt-2 text-xs font-semibold text-muted hover:text-terracotta">
                      Not rent: set aside
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="mt-4 rounded-3xl bg-paper p-6 shadow-sm">
            <h2 className="font-display text-lg font-bold text-forest-900">Recorded by themselves</h2>
            {recorded.length === 0 ? (
              <p className="mt-2 text-sm text-muted">Nothing yet. When a tenant pays your Paybill with their house number as the account, it appears here.</p>
            ) : (
              <ul className="mt-2 divide-y divide-forest-100">
                {recorded.map((item) => (
                  <li key={item.id} className="flex items-start justify-between gap-3 py-3">
                    <div className="min-w-0">
                      <p className="flex items-center gap-1.5 truncate text-sm font-semibold text-forest-900">
                        <CheckCircle2 size={15} className="shrink-0 text-forest-500" /> {item.lease_label || 'Recorded'}
                      </p>
                      <p className="font-mono text-xs text-muted">
                        {item.receipt} · {formatDate(item.paid_on)} · account {item.account || '-'}
                      </p>
                    </div>
                    <p className="shrink-0 text-sm font-bold text-forest-900">{money(item.amount)}</p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </motion.div>
      )}
    </div>
  )
}