import { Canvas, useThree } from '@react-three/fiber'
import { useEffect, useMemo, useState } from 'react'
import { GreaterDepth, LineBasicMaterial, LineDashedMaterial, LineSegments, Mesh, ShaderMaterial, type Object3D } from 'three'
import { api, codeOf, type Body, type ErrorCode } from '../../api/client'
import type { ItemOf } from '../../state/space'
import { readBody, throwAway } from './loadBody'
import type { Shape } from './shapes'
import { DISTANCE, FOV, makeSolid } from './solids'

/** Like glass: clear where one looks through it, brighter towards the edge. */
const GLASS = {
  vertexShader: `
    varying vec3 vNormal; varying vec3 vView;
    void main() {
      vec4 seen = modelViewMatrix * vec4(position, 1.0);
      vNormal = normalize(normalMatrix * normal); vView = normalize(-seen.xyz);
      gl_Position = projectionMatrix * seen;
    }`,
  fragmentShader: `
    varying vec3 vNormal; varying vec3 vView;
    void main() {
      float rim = pow(1.0 - abs(dot(normalize(vNormal), normalize(vView))), 2.2);
      float lit = max(0.0, dot(normalize(vNormal), normalize(vec3(-0.45, 0.8, 0.5))));
      gl_FragColor = vec4(mix(vec3(0.36, 0.42, 0.56), vec3(0.86, 0.91, 1.0), rim), 0.13 + 0.16 * lit + 0.5 * rim);
    }`,
}

/** A solid as a drawing shows it: its glass, the edges in front, and dashed those behind. */
function drawn(shape: Shape): { object: Object3D; end: () => void } {
  const { faces, lines } = makeSolid(shape)
  const glass = new ShaderMaterial({ ...GLASS, transparent: true, polygonOffset: true, polygonOffsetFactor: 1.5, polygonOffsetUnits: 1.5 })
  // Only what counts as transparent is drawn in the order given below. The edges in front need the glass to be there.
  const near = new LineBasicMaterial({ color: '#e9eefc', transparent: true })
  const far = new LineDashedMaterial({ color: '#8b96b4', dashSize: 0.075, gapSize: 0.06, depthFunc: GreaterDepth, transparent: true, opacity: 0.75 })
  const object = new Mesh(faces, glass)
  const behind = new LineSegments(lines, far).computeLineDistances()
  const front = new LineSegments(lines, near)
  object.renderOrder = 1
  behind.renderOrder = 2
  front.renderOrder = 3
  object.add(behind, front)
  return { object, end: () => [faces, lines, glass, near, far].forEach((one) => one.dispose()) }
}

function Turned({ object, item }: { object: Object3D; item: ItemOf<'body'> }) {
  const invalidate = useThree((s) => s.invalidate)
  const { yaw, pitch, roll, zoom } = item
  useEffect(() => invalidate(), [invalidate, object, yaw, pitch, roll, zoom])
  return (
    // Around its own axis first, then towards the viewer, then as the hands turn it.
    <group rotation={[pitch, yaw, roll, 'ZXY']} scale={zoom}>
      <primitive object={object} />
    </group>
  )
}

function Solid({ item }: { item: ItemOf<'body'> }) {
  const made = useMemo(() => drawn(item.shape), [item.shape])
  useEffect(() => made.end, [made])
  return <Turned object={made.object} item={item} />
}

function OwnBody({ item, body, onFailed }: { item: ItemOf<'body'>; body: Body; onFailed: (code: ErrorCode) => void }) {
  const [object, setObject] = useState<Object3D | null>(null)
  const { id, kind } = body
  useEffect(() => {
    const leaving = new AbortController()
    let read: Object3D | null = null
    const show = async () => {
      const data = await api.bodyFile(id, leaving.signal)
      const one = await readBody(kind, data).catch(() => null)
      if (leaving.signal.aborted) {
        if (one) throwAway(one)
        return
      }
      if (!one) onFailed('file_damaged')
      read = one
      setObject(one)
    }
    show().catch((error: unknown) => {
      if (!leaving.signal.aborted) onFailed(codeOf(error))
    })
    return () => {
      leaving.abort()
      if (read) throwAway(read)
    }
  }, [id, kind, onFailed])
  return object && <Turned object={object} item={item} />
}

/** Draws only when something has changed, so that several of them cost nothing while nobody touches them. */
export default function BodyCanvas({ item, body, onFailed }: { item: ItemOf<'body'>; body: Body | null; onFailed: (code: ErrorCode) => void }) {
  return (
    <Canvas frameloop="demand" dpr={[1, 1.75]} gl={{ antialias: true, alpha: true }} camera={{ fov: FOV, position: [0, 0, DISTANCE], near: 0.1, far: 60 }}>
      <hemisphereLight args={['#dfe8ff', '#1a1f2b', 1.5]} />
      <directionalLight position={[-3, 5, 4]} intensity={2.4} />
      <directionalLight position={[4, -1, -3]} intensity={0.9} color="#8fa8ff" />
      {body ? <OwnBody key={body.id} item={item} body={body} onFailed={onFailed} /> : <Solid item={item} />}
    </Canvas>
  )
}
