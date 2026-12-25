import { Box3, BufferGeometry, Group, Mesh, MeshStandardMaterial, TextureLoader, Vector3, type Material, type Object3D, type Texture } from 'three'
import type { Body } from '../../api/client'

/** How far the furthest point of an object is from its middle, whatever its file calls a metre. */
const REACH = 1.55

const plain = () => new MeshStandardMaterial({ color: '#9aa3b5', metalness: 0.32, roughness: 0.42 })

/** Reads an object of the user's. The parts that can do it are only fetched when somebody opens one. */
export async function readBody(kind: Body['kind'], data: ArrayBuffer): Promise<Object3D> {
  if (kind === 'stl') {
    const { STLLoader } = await import('three/examples/jsm/loaders/STLLoader.js')
    return centred(new Mesh(new STLLoader().parse(data), plain()))
  }
  if (kind === 'obj') {
    const { OBJLoader } = await import('three/examples/jsm/loaders/OBJLoader.js')
    const read = new OBJLoader().parse(new TextDecoder().decode(data))
    // It names colours that are in another file, which is not here.
    read.traverse((part) => {
      if (part instanceof Mesh) part.material = plain()
    })
    return centred(read)
  }
  const { GLTFLoader } = await import('three/examples/jsm/loaders/GLTFLoader.js')
  const loader = new GLTFLoader()
  // Pictures inside the file are shown as pictures. The other way would ask the network for them, which is not allowed.
  loader.register((parser) => {
    parser.textureLoader = new TextureLoader(parser.options.manager)
    return { name: 'pictures' }
  })
  return centred((await loader.parseAsync(data, '')).scene)
}

/** In the middle, and as large as every other object. */
function centred(read: Object3D): Object3D {
  read.updateMatrixWorld(true)
  const box = new Box3().setFromObject(read)
  const size = box.getSize(new Vector3()).length()
  if (!Number.isFinite(size) || size === 0) throw new Error('there is nothing in it')
  read.traverse((part) => {
    if (part instanceof Mesh && part.geometry instanceof BufferGeometry && !part.geometry.getAttribute('normal')) part.geometry.computeVertexNormals()
  })
  const holder = new Group()
  read.position.sub(box.getCenter(new Vector3()))
  holder.add(read)
  holder.scale.setScalar((2 * REACH) / size)
  return new Group().add(holder)
}

export function throwAway(body: Object3D): void {
  body.traverse((part) => {
    if (!(part instanceof Mesh)) return
    ;(part.geometry as BufferGeometry).dispose()
    for (const material of [part.material].flat() as Material[]) {
      for (const value of Object.values(material)) if ((value as Texture | null)?.isTexture) (value as Texture).dispose()
      material.dispose()
    }
  })
}
