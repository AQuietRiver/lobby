import { useCallback, useEffect, useRef } from 'react'
import * as THREE from 'three'

const NODE_COLORS = {
  representative: '#66b3ff',
  pac: '#ff9b52',
  lobbyist: '#ff7b7b',
  organization: '#ffd452',
  shell_corp: '#a7b4c6',
  bill: '#66dd95',
  report: '#b596ff',
  disclosure: '#51d7cb',
  donor: '#f7d78a',
}

const NODE_SIZE = {
  representative: 7.2,
  pac: 6.6,
  lobbyist: 6,
  organization: 5.8,
  shell_corp: 5.2,
  bill: 5.6,
  report: 5,
  disclosure: 5,
  donor: 4.8,
}

const NODE_PRIORITY = {
  representative: 10,
  pac: 9,
  organization: 8,
  shell_corp: 7,
  lobbyist: 6,
  donor: 5,
  bill: 4,
  report: 3,
  disclosure: 2,
}

const EDGE_PRIORITY = {
  DONATED_TO: 10,
  PAID_TO_LOBBY: 9,
  LOBBIED_FOR: 8,
  TARGETS: 7,
  OWNS: 6,
  AFFILIATED_WITH: 5,
  FILED_BY: 4,
  HAS_DISCLOSURE: 2,
  HAS_REPORT: 2,
  VOTED_FOR: 1,
  VOTED_AGAINST: 1,
  ABSTAINED: 1,
}

const SPHERE_RADIUS = 214
const CAMERA_Z = 520
const MAX_VISIBLE_LABELS = 10
const MAX_RENDERED_EDGES = 220
const LABEL_SPACING = 56

function fibonacciSphere(count, radius) {
  const pts = []
  const phi = Math.PI * (3 - Math.sqrt(5))
  for (let i = 0; i < count; i += 1) {
    const y = 1 - (i / Math.max(count - 1, 1)) * 2
    const r = Math.sqrt(Math.max(0, 1 - y * y))
    const theta = phi * i
    pts.push(new THREE.Vector3(
      Math.cos(theta) * r * radius,
      y * radius,
      Math.sin(theta) * r * radius,
    ))
  }
  return pts
}

function truncate(str, max) {
  if (!str) return ''
  return str.length > max ? `${str.slice(0, max - 1)}…` : str
}

function nodePriority(node) {
  return NODE_PRIORITY[node?.type] || 1
}

function edgePriority(edge) {
  return EDGE_PRIORITY[edge?.type] || 0
}

function chooseEdges(nodes, edges) {
  if (edges.length <= MAX_RENDERED_EDGES) return edges

  const nodeMap = new Map(nodes.map((node) => [node.id, node]))
  return [...edges]
    .sort((a, b) => {
      const aScore = edgePriority(a) * 100000 + Number(a.amount || 0) + nodePriority(nodeMap.get(a.source)) + nodePriority(nodeMap.get(a.target))
      const bScore = edgePriority(b) * 100000 + Number(b.amount || 0) + nodePriority(nodeMap.get(b.source)) + nodePriority(nodeMap.get(b.target))
      return bScore - aScore
    })
    .slice(0, MAX_RENDERED_EDGES)
}

function createLabelElement() {
  const el = document.createElement('div')
  el.className = 'globe-floating-label'
  el.innerHTML = '<span class="globe-floating-label__name"></span><span class="globe-floating-label__meta"></span>'
  return el
}

export default function Globe3D({ nodes = [], edges = [], onNodeClick, onNodeHover }) {
  const mountRef = useRef(null)
  const stateRef = useRef({
    scene: null,
    camera: null,
    renderer: null,
    nodeGroup: null,
    edgeGroup: null,
    meshes: [],
    instanceMap: {},
    selected: null,
    hovered: null,
    drag: false,
    dragStart: { x: 0, y: 0 },
    rotStart: { x: 0, y: 0 },
    autoRotate: true,
    frameId: null,
    dummy: new THREE.Object3D(),
    raycaster: new THREE.Raycaster(),
    labelLayer: null,
    labelPool: [],
    projectedVec: new THREE.Vector3(),
    worldVec: new THREE.Vector3(),
  })

  const syncLabels = useCallback(() => {
    const s = stateRef.current
    const mount = mountRef.current
    if (!mount || !s.camera || !s.nodeGroup || !s.labelLayer) return

    const width = mount.clientWidth
    const height = mount.clientHeight
    const candidates = []
    const forcedIds = new Set(
      [s.selected?.id, s.hovered?.id].filter(Boolean),
    )

    s.meshes.forEach((entry) => {
      s.worldVec.copy(entry.position).applyMatrix4(s.nodeGroup.matrixWorld)
      s.projectedVec.copy(s.worldVec).project(s.camera)

      if (s.projectedVec.z < -1 || s.projectedVec.z > 1) return
      if (Math.abs(s.projectedVec.x) > 1.05 || Math.abs(s.projectedVec.y) > 1.05) return

      const x = ((s.projectedVec.x + 1) * 0.5) * width
      const y = ((1 - s.projectedVec.y) * 0.5) * height
      const isPriority = forcedIds.has(entry.node.id)
      const score = (isPriority ? 1000 : 0) + nodePriority(entry.node) * 10 - s.projectedVec.z * 20

      candidates.push({ entry, x, y, score, forced: isPriority })
    })

    candidates.sort((a, b) => b.score - a.score)

    const visible = []
    for (const candidate of candidates) {
      const tooClose = visible.some((item) => {
        const dx = item.x - candidate.x
        const dy = item.y - candidate.y
        return Math.hypot(dx, dy) < LABEL_SPACING
      })
      if (tooClose && !candidate.forced) continue
      visible.push(candidate)
      if (visible.length >= MAX_VISIBLE_LABELS) break
    }

    while (s.labelPool.length < visible.length) {
      const el = createLabelElement()
      s.labelLayer.appendChild(el)
      s.labelPool.push(el)
    }

    s.labelPool.forEach((el, index) => {
      const item = visible[index]
      if (!item) {
        el.style.opacity = '0'
        el.style.transform = 'translate(-9999px, -9999px)'
        return
      }

      const label = item.entry.node.label || item.entry.node.name || item.entry.node.id
      const meta = String(item.entry.node.type || 'entity').replace('_', ' ')
      const tone = NODE_COLORS[item.entry.node.type] || '#9fb0c5'

      el.querySelector('.globe-floating-label__name').textContent = truncate(label, 24)
      el.querySelector('.globe-floating-label__meta').textContent = meta
      el.style.setProperty('--label-tone', tone)
      el.style.opacity = item.forced ? '1' : '0.92'
      el.style.transform = `translate(${Math.round(item.x)}px, ${Math.round(item.y)}px)`
    })
  }, [])

  const buildScene = useCallback(() => {
    const s = stateRef.current
    const mount = mountRef.current
    if (!mount || !nodes.length) return

    s.selected = null
    s.hovered = null
    s.drag = false
    s.autoRotate = true

    if (s.scene) {
      s.scene.traverse((obj) => {
        if (obj.geometry) obj.geometry.dispose()
        if (obj.material) {
          if (Array.isArray(obj.material)) obj.material.forEach((material) => material.dispose())
          else obj.material.dispose()
        }
      })
    }

    if (!s.renderer) {
      s.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' })
      s.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75))
      s.renderer.setClearColor(0x000000, 0)
      mount.appendChild(s.renderer.domElement)
    }

    if (!s.labelLayer) {
      s.labelLayer = document.createElement('div')
      s.labelLayer.className = 'globe-label-layer'
      mount.appendChild(s.labelLayer)
    }

    const width = mount.clientWidth
    const height = mount.clientHeight

    s.renderer.setSize(width, height)
    s.scene = new THREE.Scene()
    s.camera = new THREE.PerspectiveCamera(52, width / height, 0.1, 4000)
    s.camera.position.z = CAMERA_Z

    s.scene.add(new THREE.AmbientLight(0xf2f7ff, 0.72))
    const keyLight = new THREE.DirectionalLight(0x94c5ff, 1.2)
    keyLight.position.set(1.4, 1.2, 1.8)
    s.scene.add(keyLight)

    s.nodeGroup = new THREE.Group()
    s.edgeGroup = new THREE.Group()
    s.scene.add(s.edgeGroup)
    s.scene.add(s.nodeGroup)

    const globeShell = new THREE.Mesh(
      new THREE.SphereGeometry(SPHERE_RADIUS, 28, 28),
      new THREE.MeshBasicMaterial({
        color: 0x0d1d34,
        transparent: true,
        opacity: 0.3,
        side: THREE.BackSide,
      }),
    )
    s.nodeGroup.add(globeShell)

    const globeWire = new THREE.Mesh(
      new THREE.SphereGeometry(SPHERE_RADIUS * 1.01, 16, 16),
      new THREE.MeshBasicMaterial({
        color: 0x315884,
        wireframe: true,
        transparent: true,
        opacity: 0.08,
      }),
    )
    s.nodeGroup.add(globeWire)

    const positions = fibonacciSphere(nodes.length, SPHERE_RADIUS)
    const grouped = {}
    nodes.forEach((node, index) => {
      const type = node.type || 'organization'
      if (!grouped[type]) grouped[type] = []
      grouped[type].push({ node, position: positions[index] })
    })

    s.meshes = []
    s.instanceMap = {}

    Object.entries(grouped).forEach(([type, items]) => {
      const size = NODE_SIZE[type] || 5.2
      const color = new THREE.Color(NODE_COLORS[type] || '#8ea1b7')
      const geometry = new THREE.IcosahedronGeometry(size, 1)
      const material = new THREE.MeshPhongMaterial({
        color,
        flatShading: true,
        shininess: 20,
        emissive: color.clone().multiplyScalar(0.14),
      })

      const mesh = new THREE.InstancedMesh(geometry, material, items.length)
      mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage)

      items.forEach((item, localIndex) => {
        s.dummy.position.copy(item.position)
        s.dummy.scale.setScalar(1)
        s.dummy.updateMatrix()
        mesh.setMatrixAt(localIndex, s.dummy.matrix)
        s.meshes.push({ mesh, localIndex, node: item.node, position: item.position.clone() })
        s.instanceMap[item.node.id] = { mesh, localIndex }
      })

      mesh.instanceMatrix.needsUpdate = true
      s.nodeGroup.add(mesh)
    })

    const idToPos = Object.fromEntries(nodes.map((node, index) => [node.id, positions[index]]))
    const renderedEdges = chooseEdges(nodes, edges)
    const vertices = []

    renderedEdges.forEach((edge) => {
      const a = idToPos[edge.source]
      const b = idToPos[edge.target]
      if (!a || !b) return
      vertices.push(a.x, a.y, a.z, b.x, b.y, b.z)
    })

    if (vertices.length) {
      const geometry = new THREE.BufferGeometry()
      geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3))
      const material = new THREE.LineBasicMaterial({
        color: 0x4c84c8,
        transparent: true,
        opacity: 0.16,
      })
      s.edgeGroup.add(new THREE.LineSegments(geometry, material))
    }

    syncLabels()
  }, [edges, nodes, syncLabels])

  const pickNode = useCallback((clientX, clientY) => {
    const s = stateRef.current
    const mount = mountRef.current
    if (!mount || !s.camera) return null

    const rect = mount.getBoundingClientRect()
    const pointer = new THREE.Vector2(
      ((clientX - rect.left) / rect.width) * 2 - 1,
      -((clientY - rect.top) / rect.height) * 2 + 1,
    )

    s.raycaster.setFromCamera(pointer, s.camera)
    const uniqueMeshes = [...new Set(s.meshes.map((entry) => entry.mesh))]
    const hits = s.raycaster.intersectObjects(uniqueMeshes, false)
    if (!hits.length) return null

    const hit = hits[0]
    const match = s.meshes.find((entry) => entry.mesh === hit.object && entry.localIndex === hit.instanceId)
    return match?.node || null
  }, [])

  const setNodeScale = useCallback((nodeId, scale) => {
    const s = stateRef.current
    const mapped = s.instanceMap[nodeId]
    if (!mapped) return
    const entry = s.meshes.find((item) => item.mesh === mapped.mesh && item.localIndex === mapped.localIndex)
    if (!entry) return

    s.dummy.position.copy(entry.position)
    s.dummy.scale.setScalar(scale)
    s.dummy.updateMatrix()
    mapped.mesh.setMatrixAt(mapped.localIndex, s.dummy.matrix)
    mapped.mesh.instanceMatrix.needsUpdate = true
  }, [])

  const highlightEdges = useCallback((nodeId) => {
    const s = stateRef.current
    const existing = s.nodeGroup.getObjectByName('highlight-edges')
    if (existing) s.nodeGroup.remove(existing)
    if (!nodeId) return

    const idToPos = {}
    s.meshes.forEach((entry) => { idToPos[entry.node.id] = entry.position })

    const vertices = []
    edges.forEach((edge) => {
      if (edge.source !== nodeId && edge.target !== nodeId) return
      const a = idToPos[edge.source]
      const b = idToPos[edge.target]
      if (!a || !b) return
      vertices.push(a.x, a.y, a.z, b.x, b.y, b.z)
    })

    if (!vertices.length) return

    const geometry = new THREE.BufferGeometry()
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3))
    const material = new THREE.LineBasicMaterial({
      color: 0xf7c45f,
      transparent: true,
      opacity: 0.75,
    })
    const lines = new THREE.LineSegments(geometry, material)
    lines.name = 'highlight-edges'
    s.nodeGroup.add(lines)
  }, [edges])

  const startLoop = useCallback(() => {
    const s = stateRef.current

    const tick = () => {
      s.frameId = requestAnimationFrame(tick)

      if (s.autoRotate && !s.drag) {
        s.nodeGroup.rotation.y += 0.0009
        s.edgeGroup.rotation.y += 0.0009
      }

      s.renderer?.render(s.scene, s.camera)
      syncLabels()
    }

    tick()
  }, [syncLabels])

  const onMouseDown = useCallback((event) => {
    const s = stateRef.current
    s.drag = false
    s.dragStart = { x: event.clientX, y: event.clientY }
    s.rotStart = { x: s.nodeGroup.rotation.x, y: s.nodeGroup.rotation.y }
    s.autoRotate = false

    const onMove = (moveEvent) => {
      const dx = moveEvent.clientX - s.dragStart.x
      const dy = moveEvent.clientY - s.dragStart.y
      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) s.drag = true
      s.nodeGroup.rotation.y = s.rotStart.y + dx * 0.0045
      s.nodeGroup.rotation.x = s.rotStart.x + dy * 0.0038
      s.edgeGroup.rotation.y = s.nodeGroup.rotation.y
      s.edgeGroup.rotation.x = s.nodeGroup.rotation.x
    }

    const onUp = (upEvent) => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)

      if (!s.drag) {
        const hit = pickNode(upEvent.clientX, upEvent.clientY)
        if (hit) {
          if (s.selected && s.selected.id !== hit.id) setNodeScale(s.selected.id, 1)
          s.selected = hit
          setNodeScale(hit.id, 1.9)
          highlightEdges(hit.id)
          onNodeClick?.(hit)
        } else {
          if (s.selected) setNodeScale(s.selected.id, 1)
          s.selected = null
          highlightEdges(null)
          onNodeClick?.(null)
          setTimeout(() => { stateRef.current.autoRotate = true }, 1800)
        }
      } else {
        setTimeout(() => { stateRef.current.autoRotate = true }, 2600)
      }
    }

    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }, [highlightEdges, onNodeClick, pickNode, setNodeScale])

  const onMouseMove = useCallback((event) => {
    const s = stateRef.current
    const mount = mountRef.current
    if (s.drag) return

    const hit = pickNode(event.clientX, event.clientY)
    if (hit) {
      if (s.hovered && s.hovered.id !== hit.id && s.hovered.id !== s.selected?.id) {
        setNodeScale(s.hovered.id, 1)
      }
      if (hit.id !== s.selected?.id) setNodeScale(hit.id, 1.32)
      if (s.hovered?.id !== hit.id) onNodeHover?.(hit)
      s.hovered = hit
      if (mount) mount.style.cursor = 'pointer'
    } else {
      if (s.hovered && s.hovered.id !== s.selected?.id) setNodeScale(s.hovered.id, 1)
      if (s.hovered) onNodeHover?.(null)
      s.hovered = null
      if (mount) mount.style.cursor = 'default'
    }
  }, [onNodeHover, pickNode, setNodeScale])

  const onWheel = useCallback((event) => {
    const s = stateRef.current
    if (!s.camera) return
    s.camera.position.z = Math.max(240, Math.min(760, s.camera.position.z + event.deltaY * 0.28))
  }, [])

  useEffect(() => {
    const mount = mountRef.current
    if (!mount) return undefined

    const observer = new ResizeObserver(() => {
      const s = stateRef.current
      if (!s.renderer || !s.camera) return
      const width = mount.clientWidth
      const height = mount.clientHeight
      s.renderer.setSize(width, height)
      s.camera.aspect = width / height
      s.camera.updateProjectionMatrix()
      syncLabels()
    })

    observer.observe(mount)
    return () => observer.disconnect()
  }, [syncLabels])

  useEffect(() => {
    if (!nodes.length) return undefined
    buildScene()
    startLoop()

    return () => {
      const s = stateRef.current
      if (s.frameId) cancelAnimationFrame(s.frameId)
    }
  }, [buildScene, edges, nodes, startLoop])

  useEffect(() => () => {
    const s = stateRef.current
    if (s.frameId) cancelAnimationFrame(s.frameId)
    if (s.renderer) {
      s.renderer.dispose()
      s.renderer.domElement.remove()
      s.renderer = null
    }
    if (s.labelLayer) {
      s.labelLayer.remove()
      s.labelLayer = null
      s.labelPool = []
    }
  }, [])

  return (
    <div
      ref={mountRef}
      style={{ width: '100%', height: '100%', position: 'relative' }}
      onMouseDown={onMouseDown}
      onMouseMove={onMouseMove}
      onWheel={onWheel}
    />
  )
}
