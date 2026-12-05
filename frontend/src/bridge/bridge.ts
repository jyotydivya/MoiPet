import { parseEvent, type BackendEvent } from './schema'

type Listener = (e: BackendEvent) => void
interface QtBridge { invoke(name: string, argsJson: string, cb: (r: string) => void): void; eventEmitted: { connect(f: (s: string) => void): void } }

const listeners = new Set<Listener>()
let channel: Promise<QtBridge | null> | null = null

export function onEvent(fn: Listener): () => void { listeners.add(fn); return () => { listeners.delete(fn) } }
export function dispatchEvent(raw: unknown) { const e = parseEvent(raw); if (e) listeners.forEach(l => l(e)) }

function loadScript(src: string): Promise<void> {
  return new Promise((res, rej) => { const s = document.createElement('script'); s.src = src; s.onload = () => res(); s.onerror = () => rej(new Error('qwebchannel.js failed')); document.head.appendChild(s) })
}

/** Connects to Python through Qt WebChannel. Returns null in a plain browser (dev/test) so the mock can take over. */
export function connect(): Promise<QtBridge | null> {
  if (channel) return channel
  channel = (async () => {
    const w = window as any
    if (!w.qt?.webChannelTransport) return null
    if (!w.QWebChannel) await loadScript('moipet://app/qwebchannel.js')
    return await new Promise<QtBridge>(resolve => {
      new w.QWebChannel(w.qt.webChannelTransport, (ch: any) => {
        const b = ch.objects.bridge as QtBridge
        b.eventEmitted.connect((s: string) => dispatchEvent(s))
        resolve(b)
      })
    })
  })()
  return channel
}

export class BridgeError extends Error {}

/** Typed RPC to the Python allow-list. Unknown names are rejected on the Python side. */
export async function call<T = any>(name: string, ...args: unknown[]): Promise<T> {
  const b = await connect()
  if (!b) return (await import('./mock')).mockCall(name, args) as T
  return new Promise<T>((resolve, reject) => {
    b.invoke(name, JSON.stringify(args), (raw: string) => {
      try {
        const r = JSON.parse(raw)
        r.ok ? resolve(r.result as T) : reject(new BridgeError(r.error ?? 'call failed'))
      } catch (e) { reject(e as Error) }
    })
  })
}

export const inQt = () => !!(window as any).qt?.webChannelTransport
