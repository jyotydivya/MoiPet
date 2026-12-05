import { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { useAnimations, useGLTF } from '@react-three/drei'
import * as THREE from 'three'
import type { CharacterManifest } from '../bridge/types'
import { loadAssetBlobUrl } from './assets'

function Model({ manifest, url, clip, loop, speed, expression }: { manifest: CharacterManifest; url: string; clip: string; loop: boolean; speed: number; expression?: string }) {
  const gltf = useGLTF(url)
  const group = useRef<THREE.Group>(null)
  const scene = useMemo(() => gltf.scene.clone(true), [gltf.scene])
  const { actions, names } = useAnimations(gltf.animations, group)
  const current = useRef<THREE.AnimationAction | null>(null)

  useEffect(() => {
    const name = names.includes(clip) ? clip : (names.find(n => n.toLowerCase() === 'idle') ?? names[0])
    const next = name ? actions[name] : null
    if (!next) return
    next.reset().setLoop(loop ? THREE.LoopRepeat : THREE.LoopOnce, loop ? Infinity : 1)
    next.clampWhenFinished = !loop
    next.timeScale = speed
    next.fadeIn(0.25).play()
    const prev = current.current
    if (prev && prev !== next) prev.fadeOut(0.25)
    current.current = next
    return () => { next.fadeOut(0.2) }
  }, [clip, loop, speed, actions, names])

  // Facial expressions: morph-target weights declared in the pack manifest (only applied to meshes that actually have those targets)
  useEffect(() => {
    const weights = (expression && manifest.expressions[expression]?.morph) || {}
    scene.traverse(o => {
      const m = o as THREE.Mesh
      if (!m.morphTargetDictionary || !m.morphTargetInfluences) return
      for (const [name, idx] of Object.entries(m.morphTargetDictionary)) m.morphTargetInfluences[idx as number] = weights[name] ?? 0
    })
  }, [scene, manifest, expression])

  return <group ref={group} scale={manifest.rendering.model_scale}><primitive object={scene} /></group>
}

/** Renders on demand at ~24 fps instead of every display refresh: half the GPU/CPU cost, still smooth for a desktop pet. */
function FrameLimiter({ fps = 24 }: { fps?: number }) {
  const invalidate = useThree(s => s.invalidate)
  useEffect(() => { const t = setInterval(() => invalidate(), 1000 / fps); return () => clearInterval(t) }, [invalidate, fps])
  return null
}

/** Transparent R3F canvas. DPR is capped for integrated GPUs; the canvas is unmounted with the character. */
export default function ModelCharacter({ manifest, clip, loop, size, speed, expression }: { manifest: CharacterManifest; clip: string; loop: boolean; size: number; speed: number; expression?: string }) {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    let alive = true, made = ''
    setUrl(null)
    loadAssetBlobUrl(manifest.id, manifest.rendering.model ?? '').then(u => { made = u; if (alive) setUrl(u) }).catch(() => {})
    return () => { alive = false; if (made) URL.revokeObjectURL(made) }
  }, [manifest.id, manifest.rendering.model])
  if (!url) return <div style={{ width: size, height: size }} />
  return (
    <Canvas style={{ width: size, height: size, background: 'transparent' }} gl={{ alpha: true, antialias: true, powerPreference: 'low-power' }}
      frameloop="demand" dpr={[1, 1.25]} camera={{ position: [0, 0.9, manifest.rendering.camera_distance], fov: 40 }}>
      <FrameLimiter />
      <ambientLight intensity={0.9} />
      <directionalLight position={[2, 4, 3]} intensity={1.3} />
      <Suspense fallback={null}><Model manifest={manifest} url={url} expression={expression} clip={clip} loop={loop} speed={speed} /></Suspense>
    </Canvas>
  )
}
