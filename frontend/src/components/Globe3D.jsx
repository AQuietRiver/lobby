import { useEffect, useRef, useCallback } from 'react'
import * as THREE from 'three'

const NODE_COLORS = {
  representative: '#60a5fa',
  pac:            '#fb923c',
  lobbyist:       '#f87171',
  organization:   '#facc15',
  shell_corp:     '#94a3b8',
  bill:           '#4ade80',
  report:         '#a78bfa',
  disclosure:     '#2dd4bf',
}

const NODE_SIZE = {
  representative: 5,
  pac:            4.5,
  lobbyist:       4,
  organization:   4,
  shell_corp:     3,
  bill:           3.5,
  report:         3,
  disclosure:     3,
}

const SPHERE_RADIUS = 220
const CAMERA_Z = 540

function fibonacciSphere(count, radius) {
  const pts = []
  const phi = Math.PI * (3 - Math.sqrt(5))
  for (let i = 0; i < count; i++) {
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

export default function Globe3D({ nodes = [], edges = [], onNodeClick, onNodeHover }) {
  const mountRef   = useRef(null)
  const stateRef   = useRef({
    scene: null, camera: null, renderer: null,
    globe: null, nodeGroup: null, edgeGroup: null, labelGroup: null,
    meshes: [],          // { mesh, node, position, index }
    instanceMap: {},     // nodeId -> index in instancedMesh
    instancedMesh: null,
    selected: null,
    hovered: null,
    drag: false,
    dragStart: { x: 0, y: 0 },
    rotStart: { x: 0, y: 0 },
    autoRotate: true,
    frameId: null,
    dummy: new THREE.Object3D(),
  })

  // ── build / rebuild scene when data changes ──────────────────────────────
  const buildScene = useCallback(() => {
    const s = stateRef.current
    const mount = mountRef.current
    if (!mount || !nodes.length) return

    // Reset interaction state so stale references don't carry over
    s.selected   = null
    s.hovered    = null
    s.drag       = false
    s.autoRotate = true

    // Dispose previous scene's GPU resources
    if (s.scene) {
      s.scene.traverse(obj => {
        if (obj.geometry) obj.geometry.dispose()
        if (obj.material) {
          if (Array.isArray(obj.material)) obj.material.forEach(m => m.dispose())
          else obj.material.dispose()
        }
      })
    }

    const W = mount.clientWidth
    const H = mount.clientHeight

    // ── renderer ──────────────────────────────────────────────────────────
    if (!s.renderer) {
      s.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
      s.renderer.setPixelRatio(window.devicePixelRatio)
      s.renderer.setClearColor(0x000000, 0)
      mount.appendChild(s.renderer.domElement)
    }
    s.renderer.setSize(W, H)

    // ── scene ─────────────────────────────────────────────────────────────
    s.scene = new THREE.Scene()

    // ── camera ────────────────────────────────────────────────────────────
    s.camera = new THREE.PerspectiveCamera(55, W / H, 0.1, 5000)
    s.camera.position.z = CAMERA_Z

    // ── ambient light ─────────────────────────────────────────────────────
    s.scene.add(new THREE.AmbientLight(0xffffff, 0.6))
    const dl = new THREE.DirectionalLight(0x88aaff, 0.8)
    dl.position.set(1, 1, 1)
    s.scene.add(dl)

    // ── globe shell (transparent) ─────────────────────────────────────────
    s.nodeGroup = new THREE.Group()
    s.edgeGroup = new THREE.Group()
    s.labelGroup = new THREE.Group()
    s.scene.add(s.nodeGroup)
    s.scene.add(s.edgeGroup)

    const globeGeo  = new THREE.SphereGeometry(SPHERE_RADIUS, 48, 48)
    const globeMat  = new THREE.MeshPhongMaterial({
      color: 0x0a1628,
      emissive: 0x051020,
      transparent: true,
      opacity: 0.55,
      wireframe: false,
      side: THREE.BackSide,
    })
    s.nodeGroup.add(new THREE.Mesh(globeGeo, globeMat))

    // faint wireframe overlay
    const wireMat = new THREE.MeshBasicMaterial({
      color: 0x1e3a5f,
      wireframe: true,
      transparent: true,
      opacity: 0.07,
    })
    s.nodeGroup.add(new THREE.Mesh(new THREE.SphereGeometry(SPHERE_RADIUS, 24, 24), wireMat))

    // ── compute positions ─────────────────────────────────────────────────
    const positions = fibonacciSphere(nodes.length, SPHERE_RADIUS)

    // ── instanced mesh for all nodes ──────────────────────────────────────
    const nodeSizes = nodes.map(n => NODE_SIZE[n.type] || 3.5)
    const maxSize   = Math.max(...nodeSizes)
    const baseGeo   = new THREE.SphereGeometry(maxSize, 10, 10)
    const baseMat   = new THREE.MeshPhongMaterial({ vertexColors: true })

    // We can't vary size per-instance easily, so group by type
    const byType = {}
    nodes.forEach((n, i) => {
      const t = n.type || 'organization'
      if (!byType[t]) byType[t] = []
      byType[t].push({ node: n, pos: positions[i], idx: i })
    })

    s.meshes = []
    s.instanceMap = {}

    // One InstancedMesh per node type
    Object.entries(byType).forEach(([type, items]) => {
      const size  = NODE_SIZE[type] || 3.5
      const color = new THREE.Color(NODE_COLORS[type] || '#888')
      const geo   = new THREE.SphereGeometry(size, 10, 10)
      const mat   = new THREE.MeshPhongMaterial({ color, emissive: color.clone().multiplyScalar(0.2) })
      const mesh  = new THREE.InstancedMesh(geo, mat, items.length)
      mesh.userData.type = type

      items.forEach((item, localIdx) => {
        s.dummy.position.copy(item.pos)
        s.dummy.updateMatrix()
        mesh.setMatrixAt(localIdx, s.dummy.matrix)
        s.meshes.push({ mesh, localIdx, node: item.node, position: item.pos.clone(), globalIdx: item.idx })
        s.instanceMap[item.node.id] = { mesh, localIdx }
      })

      mesh.instanceMatrix.needsUpdate = true
      s.nodeGroup.add(mesh)
    })

    // ── edges ─────────────────────────────────────────────────────────────
    const idToPos = {}
    nodes.forEach((n, i) => { idToPos[n.id] = positions[i] })

    const edgeVerts = []
    edges.forEach(e => {
      const a = idToPos[e.source]
      const b = idToPos[e.target]
      if (!a || !b) return
      edgeVerts.push(a.x, a.y, a.z, b.x, b.y, b.z)
    })

    if (edgeVerts.length) {
      const edgeGeo = new THREE.BufferGeometry()
      edgeGeo.setAttribute('position', new THREE.Float32BufferAttribute(edgeVerts, 3))
      const edgeMat = new THREE.LineBasicMaterial({ color: 0x2563eb, transparent: true, opacity: 0.18 })
      s.edgeGroup.add(new THREE.LineSegments(edgeGeo, edgeMat))
    }
  }, [nodes, edges])

  // ── hit-test helper ───────────────────────────────────────────────────────
  const pickNode = useCallback((clientX, clientY) => {
    const s = stateRef.current
    const mount = mountRef.current
    if (!mount || !s.camera || !s.scene) return null

    const rect   = mount.getBoundingClientRect()
    const mouse  = new THREE.Vector2(
      ((clientX - rect.left) / rect.width) * 2 - 1,
      -((clientY - rect.top) / rect.height) * 2 + 1,
    )
    const ray = new THREE.Raycaster()
    ray.setFromCamera(mouse, s.camera)
    ray.params.Points = { threshold: 6 }

    const meshObjs = s.meshes.map(m => m.mesh)
    const unique   = [...new Set(meshObjs)]
    const hits     = ray.intersectObjects(unique, false)
    if (!hits.length) return null

    const hit      = hits[0]
    const iIdx     = hit.instanceId
    const hitMesh  = hit.object
    const entry    = s.meshes.find(m => m.mesh === hitMesh && m.localIdx === iIdx)
    return entry ? entry.node : null
  }, [])

  // ── pulse selected / hovered nodes ───────────────────────────────────────
  const setNodeScale = useCallback((nodeId, scale) => {
    const s   = stateRef.current
    const ref = s.instanceMap[nodeId]
    if (!ref) return
    const entry = s.meshes.find(m => m.mesh === ref.mesh && m.localIdx === ref.localIdx)
    if (!entry) return
    s.dummy.position.copy(entry.position)
    s.dummy.scale.setScalar(scale)
    s.dummy.updateMatrix()
    ref.mesh.setMatrixAt(ref.localIdx, s.dummy.matrix)
    ref.mesh.instanceMatrix.needsUpdate = true
  }, [])

  // ── highlight edges connected to selection ────────────────────────────────
  const highlightEdges = useCallback((selectedId) => {
    const s = stateRef.current
    // remove old highlight group
    const old = s.nodeGroup.getObjectByName('highlight-edges')
    if (old) s.nodeGroup.remove(old)
    if (!selectedId) return

    const idToPos = {}
    s.meshes.forEach(m => { idToPos[m.node.id] = m.position })

    const verts = []
    edges.forEach(e => {
      if (e.source !== selectedId && e.target !== selectedId) return
      const a = idToPos[e.source], b = idToPos[e.target]
      if (!a || !b) return
      verts.push(a.x, a.y, a.z, b.x, b.y, b.z)
    })
    if (!verts.length) return

    const geo = new THREE.BufferGeometry()
    geo.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3))
    const mat = new THREE.LineBasicMaterial({ color: 0xfbbf24, transparent: true, opacity: 0.85 })
    const lines = new THREE.LineSegments(geo, mat)
    lines.name = 'highlight-edges'
    s.nodeGroup.add(lines)
  }, [edges])

  // ── animation loop ────────────────────────────────────────────────────────
  const startLoop = useCallback(() => {
    const s = stateRef.current
    const tick = () => {
      s.frameId = requestAnimationFrame(tick)
      if (s.autoRotate && !s.drag) {
        s.nodeGroup.rotation.y += 0.0012
        s.edgeGroup.rotation.y += 0.0012
      }
      s.renderer?.render(s.scene, s.camera)
    }
    tick()
  }, [])

  // ── mouse events ──────────────────────────────────────────────────────────
  const onMouseDown = useCallback((e) => {
    const s = stateRef.current
    s.drag = false
    s.dragStart = { x: e.clientX, y: e.clientY }
    s.rotStart = { x: s.nodeGroup.rotation.x, y: s.nodeGroup.rotation.y }
    s.autoRotate = false

    const onMove = (mv) => {
      const dx = mv.clientX - s.dragStart.x
      const dy = mv.clientY - s.dragStart.y
      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) s.drag = true
      s.nodeGroup.rotation.y = s.rotStart.y + dx * 0.005
      s.nodeGroup.rotation.x = s.rotStart.x + dy * 0.005
      s.edgeGroup.rotation.y = s.nodeGroup.rotation.y
      s.edgeGroup.rotation.x = s.nodeGroup.rotation.x
    }
    const onUp = (mu) => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
      if (!s.drag) {
        // click
        const hit = pickNode(mu.clientX, mu.clientY)
        if (hit) {
          if (s.selected) setNodeScale(s.selected.id, 1)
          s.selected = hit
          setNodeScale(hit.id, 2.2)
          highlightEdges(hit.id)
          onNodeClick?.(hit)
        } else {
          if (s.selected) setNodeScale(s.selected.id, 1)
          s.selected = null
          highlightEdges(null)
          onNodeClick?.(null)
          // resume auto-rotate after 3 s idle
          setTimeout(() => { stateRef.current.autoRotate = true }, 3000)
        }
      } else {
        setTimeout(() => { stateRef.current.autoRotate = true }, 4000)
      }
    }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }, [pickNode, setNodeScale, highlightEdges, onNodeClick])

  // hover glow
  const onMouseMove = useCallback((e) => {
    const s = stateRef.current
    if (s.drag) return
    const hit = pickNode(e.clientX, e.clientY)
    const mount = mountRef.current
    if (hit) {
      if (s.hovered && s.hovered.id !== hit.id && s.hovered.id !== s.selected?.id)
        setNodeScale(s.hovered.id, 1)
      if (hit.id !== s.selected?.id) setNodeScale(hit.id, 1.6)
      if (s.hovered?.id !== hit.id) onNodeHover?.(hit)
      s.hovered = hit
      if (mount) mount.style.cursor = 'pointer'
    } else {
      if (s.hovered && s.hovered.id !== s.selected?.id) setNodeScale(s.hovered.id, 1)
      if (s.hovered) onNodeHover?.(null)
      s.hovered = null
      if (mount) mount.style.cursor = 'default'
    }
  }, [pickNode, setNodeScale, onNodeHover])

  // scroll to zoom
  const onWheel = useCallback((e) => {
    const s = stateRef.current
    if (!s.camera) return
    s.camera.position.z = Math.max(200, Math.min(900, s.camera.position.z + e.deltaY * 0.3))
  }, [])

  // ── resize ────────────────────────────────────────────────────────────────
  useEffect(() => {
    const mount = mountRef.current
    if (!mount) return
    const obs = new ResizeObserver(() => {
      const s = stateRef.current
      if (!s.renderer || !s.camera) return
      s.renderer.setSize(mount.clientWidth, mount.clientHeight)
      s.camera.aspect = mount.clientWidth / mount.clientHeight
      s.camera.updateProjectionMatrix()
    })
    obs.observe(mount)
    return () => obs.disconnect()
  }, [])

  // ── main setup / teardown ─────────────────────────────────────────────────
  useEffect(() => {
    if (!nodes.length) return
    buildScene()
    startLoop()
    return () => {
      const s = stateRef.current
      if (s.frameId) cancelAnimationFrame(s.frameId)
    }
  }, [buildScene, startLoop, nodes, edges])

  // cleanup renderer on unmount
  useEffect(() => {
    return () => {
      const s = stateRef.current
      if (s.frameId) cancelAnimationFrame(s.frameId)
      if (s.renderer) {
        s.renderer.dispose()
        s.renderer.domElement.remove()
        s.renderer = null
      }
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
