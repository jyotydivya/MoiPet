import { useEffect, useState } from 'react'
import { call } from '../bridge/bridge'
import { Banner, Card } from '../components/ui'
import { CharacterView } from '../characters/CharacterView'
import { useApp } from '../stores/app'
import type { CharacterManifest, CharacterSummary } from '../bridge/types'

function Preview({ id }: { id: string }) {
  const [m, setM] = useState<CharacterManifest | null>(null)
  useEffect(() => { let alive = true; call<CharacterManifest>('get_character', id).then(x => alive && setM(x)).catch(() => {}); return () => { alive = false } }, [id])
  return <CharacterView manifest={m} animation="idle" size={100} />
}

export function CharacterLibrary() {
  const { snap, setCharacter } = useApp()
  const [selected, setSelected] = useState<string | null>(null)
  const [msg, setMsg] = useState<{ kind: 'good' | 'bad'; text: string } | null>(null)
  if (!snap) return null
  const active = snap.settings.pet.active_character
  const sel: CharacterSummary | undefined = snap.characters.find(c => c.id === (selected ?? active))
  const errors = Object.entries(snap.character_errors)

  const importPack = async () => {
    const r = await call<any>('import_character')
    if (r.ok) setMsg({ kind: 'good', text: `Imported “${r.character.name}”.` })
    else if (r.error !== 'cancelled') setMsg({ kind: 'bad', text: `Import rejected: ${r.error}` })
  }
  const remove = async (c: CharacterSummary) => {
    if (!window.confirm(`Remove “${c.name}”? This deletes its files from your user library.`)) return
    const r = await call<any>('remove_character', c.id)
    setMsg(r.ok ? { kind: 'good', text: 'Removed.' } : { kind: 'bad', text: r.error })
  }

  return (
    <>
      <Card title="Character library">
        <p className="muted">Switch characters any time. Your focus session, chat history, settings and camera/monitoring setup carry over. Packs are data only: scripts are never executed.</p>
        {msg && <Banner kind={msg.kind}>{msg.text}</Banner>}
        <div className="grid-chars">
          {snap.characters.map(c => (
            <div key={c.id} className={`char-card ${c.id === active ? 'active' : ''}`} data-testid={`char-${c.id}`} onClick={() => setSelected(c.id)}>
              <div className="preview"><Preview id={c.id} /></div>
              <b>{c.name}</b>
              <div><span className="tag">{c.rendering === 'model3d' ? '3D' : '2D'}</span><span className="tag">{c.character_type}</span>{c.builtin && <span className="tag">built-in</span>}</div>
              <div style={{ marginTop: 8 }}>
                {c.id === active ? <span className="tag" style={{ background: '#ffe7dc', color: '#c2502a' }}>Active</span>
                  : <button className="btn small primary" onClick={e => { e.stopPropagation(); setCharacter(c.id) }}>Switch to</button>}
              </div>
            </div>
          ))}
        </div>
        <div className="row" style={{ marginTop: 12 }}><button className="btn" onClick={importPack}>Import character pack…</button><span className="muted">.zip or folder containing character.json</span></div>
      </Card>
      {sel && (
        <Card title={`About ${sel.name}`}>
          <p style={{ margin: '0 0 8px' }}>{sel.description || 'No description.'}</p>
          <div className="muted">Type: {sel.character_type} · Rendering: {sel.rendering} · v{sel.version} · {sel.author || 'unknown author'} · {sel.license || 'no license stated'}</div>
          <div style={{ marginTop: 8 }}>{sel.animations.map(a => <span key={a} className="tag">{a}</span>)}</div>
          {!sel.builtin && <div style={{ marginTop: 10 }}><button className="btn danger small" onClick={() => remove(sel)}>Remove this pack</button></div>}
        </Card>
      )}
      {errors.length > 0 && <Card title="Packs that failed validation">{errors.map(([k, v]) => <Banner key={k} kind="warn"><b>{k}</b>: {v}</Banner>)}</Card>}
    </>
  )
}
