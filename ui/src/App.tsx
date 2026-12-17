import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  Moon,
  Play,
  Plug,
  PlugZap,
  Radar,
  Sun,
  Upload,
  UploadCloud,
  X,
  XCircle,
} from 'lucide-react'
import { api } from './api'
import { ConfirmModal } from './components/ConfirmModal'
import { InstructionPalette } from './components/InstructionPalette'
import { LadderCanvas } from './components/LadderCanvas'
import { RightPanel } from './components/RightPanel'
import type {
  DiscoveredDevice,
  DriverCapabilities,
  InstructionSpec,
  LadderCompileResult,
  LadderNode,
  LadderProgram,
  LadderRung,
  SessionState,
} from './types'

interface PendingConfirm {
  title: string
  summary: string
  details?: string
  confirmLabel: string
  action: () => Promise<void>
}

export function App() {
  const [dark, setDark] = useState(true)
  const [showDisclaimer, setShowDisclaimer] = useState(true)
  const [drivers, setDrivers] = useState<DriverCapabilities[]>([])
  const [selectedDriver, setSelectedDriver] = useState<string>('openplc')
  const [connParams, setConnParams] = useState<Record<string, string | number>>({})
  const [showConnMenu, setShowConnMenu] = useState(false)
  const [session, setSession] = useState<SessionState>({ connected: false, driver: null, params: {} })
  const [discovered, setDiscovered] = useState<DiscoveredDevice[]>([])

  const [program, setProgram] = useState<LadderProgram>({
    driver: 'openplc',
    program_name: 'main',
    rungs: [],
    mnemonics: [],
    editable: true,
    notes: [],
  })
  const [selectedRungId, setSelectedRungId] = useState<string | null>(null)
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null)

  const [compileResult, setCompileResult] = useState<LadderCompileResult | null>(null)
  const [drawerOpen, setDrawerOpen] = useState(true)
  const [liveMonitor, setLiveMonitor] = useState(false)
  const [liveStates, setLiveStates] = useState<Record<string, boolean>>({})
  const [toast, setToast] = useState<{ kind: 'ok' | 'err'; msg: string } | null>(null)
  const [confirmModal, setConfirmModal] = useState<PendingConfirm | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const activeCaps = useMemo(
    () => drivers.find((d) => d.driver_name === selectedDriver),
    [drivers, selectedDriver],
  )

  const notify = useCallback((kind: 'ok' | 'err', msg: string) => {
    setToast({ kind, msg })
  }, [])

  // Initialize defaults for connection fields when selected driver changes
  useEffect(() => {
    if (!activeCaps) return
    const defaults: Record<string, string | number> = {}
    for (const f of activeCaps.connection_fields) {
      defaults[f.name] = f.default
    }
    setConnParams(defaults)
  }, [activeCaps])

  // Load driver manifests, session state, and starter ladder on boot
  useEffect(() => {
    ;(async () => {
      try {
        const [driverList, sess] = await Promise.all([api.getDrivers(), api.getSession()])
        setDrivers(driverList)
        setSession(sess)
        const initialDriver =
          sess.driver ||
          (driverList.some((d) => d.driver_name === 'openplc')
            ? 'openplc'
            : driverList[0]?.driver_name || 'openplc')
        setSelectedDriver(initialDriver)
        const starter = await api.readLadder(initialDriver)
        setProgram(starter)
        setSelectedRungId(starter.rungs[0]?.id ?? null)
      } catch (err) {
        notify('err', err instanceof Error ? err.message : String(err))
      }
    })()
  }, [notify])

  // Live operand polling loop when Live Monitor is active and connected
  useEffect(() => {
    if (!liveMonitor || !session.connected) {
      setLiveStates({})
      return
    }
    const operands = Array.from(
      new Set(
        program.rungs.flatMap((r) =>
          r.nodes
            .filter((n) => n.kind !== 'block' && n.operand.trim())
            .map((n) => n.operand.trim()),
        ),
      ),
    )
    if (operands.length === 0) return

    let cancelled = false
    const tick = async () => {
      try {
        const res = await api.pollOperands(operands)
        if (!cancelled) setLiveStates(res.states)
      } catch {
        // Ignore transient poll errors
      }
    }
    tick()
    const timer = window.setInterval(tick, 750)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [liveMonitor, session.connected, program])

  const switchDriver = async (driverName: string) => {
    setSelectedDriver(driverName)
    setCompileResult(null)
    if (!session.connected) {
      const starter = await api.readLadder(driverName)
      setProgram(starter)
      setSelectedRungId(starter.rungs[0]?.id ?? null)
      setSelectedNodeId(null)
    }
  }

  const handleDiscover = async () => {
    try {
      const found = await api.discover()
      setDiscovered(found)
      notify('ok', `Discovery finished: found ${found.length} candidate target(s).`)
    } catch (err) {
      notify('err', err instanceof Error ? err.message : String(err))
    }
  }

  const handleConnect = async () => {
    try {
      const sess = await api.connect(selectedDriver, connParams)
      setSession(sess)
      setShowConnMenu(false)
      notify('ok', `Connected to ${selectedDriver}`)
    } catch (err) {
      notify('err', err instanceof Error ? err.message : String(err))
    }
  }

  const handleDisconnect = async () => {
    try {
      const sess = await api.disconnect()
      setSession(sess)
      setLiveMonitor(false)
      notify('ok', 'Disconnected from PLC.')
    } catch (err) {
      notify('err', err instanceof Error ? err.message : String(err))
    }
  }

  const handleReadFromPlc = async () => {
    try {
      const prog = await api.readLadder(selectedDriver)
      setProgram(prog)
      setSelectedRungId(prog.rungs[0]?.id ?? null)
      setSelectedNodeId(null)
      notify('ok', `Loaded ${prog.rungs.length} rung(s) from ${selectedDriver}.`)
    } catch (err) {
      notify('err', err instanceof Error ? err.message : String(err))
    }
  }

  const handleCompile = async () => {
    try {
      const res = await api.compileLadder(selectedDriver, { ...program, driver: selectedDriver })
      setCompileResult(res)
      setDrawerOpen(true)
      if (res.valid) {
        notify('ok', `Compiled cleanly (${res.size_bytes ?? 0} bytes).`)
      } else {
        notify('err', res.errors[0] || 'Compilation failed.')
      }
      return res
    } catch (err) {
      notify('err', err instanceof Error ? err.message : String(err))
      return null
    }
  }

  const handleRequestUpload = async () => {
    const compiled = await handleCompile()
    if (!compiled || !compiled.valid) return

    setConfirmModal({
      title: `Upload Ladder to ${activeCaps?.display_name ?? selectedDriver}`,
      summary: `This will write the compiled program (${compiled.size_bytes ?? 0} bytes) to the target.`,
      details: compiled.code,
      confirmLabel: 'Confirm Live Upload',
      action: async () => {
        const res = await api.uploadLadder(
          selectedDriver,
          { ...program, driver: selectedDriver },
          false,
          true,
        )
        notify('ok', `Upload complete: ${JSON.stringify(res)}`)
      },
    })
  }

  const handleExport = async () => {
    const compiled = await api.compileLadder(selectedDriver, { ...program, driver: selectedDriver })
    const ext = compiled.code_language.includes('st') ? 'st' : 'txt'
    const blobJson = new Blob([JSON.stringify(program, null, 2)], { type: 'application/json' })
    const urlJson = URL.createObjectURL(blobJson)
    const a = document.createElement('a')
    a.href = urlJson
    a.download = `${program.program_name || 'ladder'}.${selectedDriver}.ladder.json`
    a.click()
    URL.revokeObjectURL(urlJson)

    if (compiled.valid && compiled.code) {
      const blobCode = new Blob([compiled.code], { type: 'text/plain' })
      const urlCode = URL.createObjectURL(blobCode)
      const b = document.createElement('a')
      b.href = urlCode
      b.download = `${program.program_name || 'ladder'}.${ext}`
      b.click()
      URL.revokeObjectURL(urlCode)
    }
    notify('ok', 'Exported .ladder.json and compiled output.')
  }

  const handleImportFile = async (file: File) => {
    try {
      const text = await file.text()
      const parsed = JSON.parse(text) as LadderProgram
      if (!Array.isArray(parsed.rungs)) throw new Error('Invalid .ladder.json format')
      setProgram(parsed)
      if (parsed.driver && drivers.some((d) => d.driver_name === parsed.driver)) {
        setSelectedDriver(parsed.driver)
      }
      setSelectedRungId(parsed.rungs[0]?.id ?? null)
      notify('ok', `Imported ${parsed.rungs.length} rung(s) from ${file.name}.`)
    } catch (err) {
      notify('err', err instanceof Error ? err.message : String(err))
    }
  }

  // Ladder editing helpers
  const reindexRungs = (rungs: LadderRung[]): LadderRung[] =>
    rungs.map((r, idx) => ({ ...r, index: idx }))

  const addRung = () => {
    const newId = `rung-${Date.now()}`
    setProgram((prev) => {
      const next = reindexRungs([
        ...prev.rungs,
        { id: newId, index: prev.rungs.length, comment: '', nodes: [], raw_mnemonics: [] },
      ])
      return { ...prev, rungs: next }
    })
    setSelectedRungId(newId)
    setSelectedNodeId(null)
  }

  const duplicateRung = (rungId: string) => {
    setProgram((prev) => {
      const idx = prev.rungs.findIndex((r) => r.id === rungId)
      if (idx < 0) return prev
      const src = prev.rungs[idx]
      const copy: LadderRung = {
        ...src,
        id: `rung-${Date.now()}`,
        nodes: src.nodes.map((n, i) => ({ ...n, id: `node-${Date.now()}-${i}` })),
      }
      const next = [...prev.rungs]
      next.splice(idx + 1, 0, copy)
      return { ...prev, rungs: reindexRungs(next) }
    })
  }

  const deleteRung = (rungId: string) => {
    setProgram((prev) => {
      const next = reindexRungs(prev.rungs.filter((r) => r.id !== rungId))
      if (selectedRungId === rungId) {
        setSelectedRungId(next[0]?.id ?? null)
        setSelectedNodeId(null)
      }
      return { ...prev, rungs: next }
    })
  }

  const moveRung = (rungId: string, dir: -1 | 1) => {
    setProgram((prev) => {
      const idx = prev.rungs.findIndex((r) => r.id === rungId)
      const target = idx + dir
      if (idx < 0 || target < 0 || target >= prev.rungs.length) return prev
      const next = [...prev.rungs]
      const [item] = next.splice(idx, 1)
      next.splice(target, 0, item)
      return { ...prev, rungs: reindexRungs(next) }
    })
  }

  const insertInstruction = (spec: InstructionSpec, asParallelBranch = false) => {
    const targetRungId = selectedRungId ?? program.rungs[0]?.id
    if (!targetRungId) return
    const defaultOps = spec.operands.map((o) => o.example || o.name)
    const nodeId = `node-${Date.now()}-${Math.floor(Math.random() * 1000)}`

    setProgram((prev) => ({
      ...prev,
      rungs: prev.rungs.map((r) => {
        if (r.id !== targetRungId) return r
        const maxBranch = r.nodes.reduce((m, n) => Math.max(m, n.branch), 0)
        const newNode: LadderNode = {
          id: nodeId,
          kind: spec.kind === 'control' ? 'block' : spec.kind,
          variant: spec.variant,
          mnemonic: spec.mnemonic,
          operand: defaultOps[0] ?? '',
          operands: defaultOps,
          branch: asParallelBranch ? maxBranch + 1 : 0,
          comment: '',
        }
        return { ...r, nodes: [...r.nodes, newNode] }
      }),
    }))
    setSelectedRungId(targetRungId)
    setSelectedNodeId(nodeId)
  }

  const addBranchContactToRung = (rungId: string) => {
    const defaultContact = activeCaps?.instructions.find((i) => i.kind === 'contact')
    if (!defaultContact) return
    setSelectedRungId(rungId)
    const defaultOps = defaultContact.operands.map((o) => o.example || o.name)
    const nodeId = `node-${Date.now()}`
    setProgram((prev) => ({
      ...prev,
      rungs: prev.rungs.map((r) => {
        if (r.id !== rungId) return r
        const maxBranch = r.nodes.reduce((m, n) => Math.max(m, n.branch), 0)
        return {
          ...r,
          nodes: [
            ...r.nodes,
            {
              id: nodeId,
              kind: 'contact',
              variant: defaultContact.variant,
              mnemonic: defaultContact.mnemonic,
              operand: defaultOps[0] ?? '',
              operands: defaultOps,
              branch: maxBranch + 1,
              comment: '',
            },
          ],
        }
      }),
    }))
    setSelectedNodeId(nodeId)
  }

  const selectedNode = useMemo(() => {
    if (!selectedRungId || !selectedNodeId) return null
    return (
      program.rungs
        .find((r) => r.id === selectedRungId)
        ?.nodes.find((n) => n.id === selectedNodeId) ?? null
    )
  }, [program, selectedRungId, selectedNodeId])

  const updateSelectedNode = (patch: Partial<LadderNode>) => {
    if (!selectedRungId || !selectedNodeId) return
    setProgram((prev) => ({
      ...prev,
      rungs: prev.rungs.map((r) =>
        r.id !== selectedRungId
          ? r
          : {
              ...r,
              nodes: r.nodes.map((n) => (n.id === selectedNodeId ? { ...n, ...patch } : n)),
            },
      ),
    }))
  }

  const moveSelectedNode = (dir: -1 | 1) => {
    if (!selectedRungId || !selectedNodeId) return
    setProgram((prev) => ({
      ...prev,
      rungs: prev.rungs.map((r) => {
        if (r.id !== selectedRungId) return r
        const idx = r.nodes.findIndex((n) => n.id === selectedNodeId)
        const target = idx + dir
        if (idx < 0 || target < 0 || target >= r.nodes.length) return r
        const next = [...r.nodes]
        const [item] = next.splice(idx, 1)
        next.splice(target, 0, item)
        return { ...r, nodes: next }
      }),
    }))
  }

  const deleteNode = (rungId: string, nodeId: string) => {
    setProgram((prev) => ({
      ...prev,
      rungs: prev.rungs.map((r) =>
        r.id !== rungId ? r : { ...r, nodes: r.nodes.filter((n) => n.id !== nodeId) },
      ),
    }))
    if (selectedNodeId === nodeId) setSelectedNodeId(null)
  }

  return (
    <div
      className={`flex h-screen w-screen flex-col overflow-hidden ${
        dark ? 'bg-zinc-950 text-zinc-100' : 'bg-white text-zinc-900'
      }`}
    >
      {/* Educational & Warranty Warning Banner */}
      {showDisclaimer && (
        <div className="flex items-center justify-between gap-3 border-b border-amber-500/30 bg-amber-950/60 px-4 py-1.5 text-xs text-amber-200">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-400" />
            <span>
              <strong>Educational &amp; Research Use Only:</strong> Ladder reverse-engineers proprietary
              PLC protocols. Using this software on commercial PLCs will likely{' '}
              <strong>void manufacturer warranties</strong>. Always back up before writing.
            </span>
          </div>
          <button
            type="button"
            onClick={() => setShowDisclaimer(false)}
            className="rounded p-0.5 text-amber-300 hover:bg-amber-900/60"
            title="Dismiss banner"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Top Toolbar */}
      <header
        className={`relative flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2 ${
          dark ? 'border-zinc-800 bg-zinc-900/90' : 'border-zinc-200 bg-zinc-100'
        }`}
      >
        <div className="flex items-center gap-3">
          {/* Brand Wordmark */}
          <div className="flex items-center gap-2">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-blue-600 font-mono text-xs font-bold text-white shadow">
              |/|
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight">Ladder</div>
              <div className="text-[10px] text-zinc-400">Open PLC Visual IDE</div>
            </div>
          </div>

          {/* Driver Selector */}
          <select
            value={selectedDriver}
            disabled={session.connected}
            onChange={(e) => switchDriver(e.target.value)}
            className={`rounded-lg border px-2.5 py-1.5 text-xs font-medium outline-none disabled:opacity-60 ${
              dark
                ? 'border-zinc-700 bg-zinc-950 text-zinc-100'
                : 'border-zinc-300 bg-white text-zinc-900'
            }`}
          >
            {drivers.map((d) => (
              <option key={d.driver_name} value={d.driver_name}>
                {d.display_name}
              </option>
            ))}
          </select>

          {/* Connection Popover Trigger */}
          <div className="relative">
            {session.connected ? (
              <button
                type="button"
                onClick={handleDisconnect}
                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-400 hover:bg-emerald-500/25"
              >
                <PlugZap className="h-3.5 w-3.5" />
                Connected · Disconnect
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setShowConnMenu((s) => !s)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium ${
                  dark
                    ? 'border-zinc-700 bg-zinc-800 text-zinc-200 hover:bg-zinc-700'
                    : 'border-zinc-300 bg-white text-zinc-800 hover:bg-zinc-200'
                }`}
              >
                <Plug className="h-3.5 w-3.5" />
                Connect Target
              </button>
            )}

            {showConnMenu && !session.connected && activeCaps && (
              <div
                className={`absolute top-10 left-0 z-40 w-80 space-y-3 rounded-xl border p-3.5 shadow-2xl ${
                  dark ? 'border-zinc-700 bg-zinc-900' : 'border-zinc-300 bg-white'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold">{activeCaps.display_name}</span>
                  <button
                    type="button"
                    onClick={handleDiscover}
                    className="inline-flex items-center gap-1 rounded bg-zinc-800 px-2 py-0.5 text-[10px] text-blue-300 hover:bg-zinc-700"
                  >
                    <Radar className="h-3 w-3" />
                    Discover
                  </button>
                </div>

                {discovered.length > 0 && (
                  <div className="max-h-24 space-y-1 overflow-auto rounded border border-zinc-800 p-1.5 text-[10px]">
                    {discovered.map((d, i) => (
                      <div key={i} className="flex items-center justify-between gap-2">
                        <span className="truncate font-mono">{d.friendly_name}</span>
                        <span className={d.ready ? 'text-emerald-400' : 'text-amber-400'}>
                          {d.ready ? 'READY' : 'CHECK'}
                        </span>
                      </div>
                    ))}
                  </div>
                )}

                <div className="space-y-2">
                  {activeCaps.connection_fields.map((field) => (
                    <div key={field.name} className="space-y-0.5">
                      <label className="block text-[10px] font-medium text-zinc-400">
                        {field.label}
                      </label>
                      {field.field_type === 'select' ? (
                        <select
                          value={String(connParams[field.name] ?? field.default)}
                          onChange={(e) =>
                            setConnParams((p) => ({ ...p, [field.name]: e.target.value }))
                          }
                          className={`w-full rounded border px-2 py-1 font-mono text-xs ${
                            dark
                              ? 'border-zinc-700 bg-zinc-950 text-zinc-100'
                              : 'border-zinc-300 bg-white'
                          }`}
                        >
                          {field.options.map((opt) => (
                            <option key={opt} value={opt}>
                              {opt}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <input
                          type={field.field_type === 'number' ? 'number' : 'text'}
                          value={connParams[field.name] ?? field.default}
                          onChange={(e) =>
                            setConnParams((p) => ({
                              ...p,
                              [field.name]:
                                field.field_type === 'number'
                                  ? Number(e.target.value)
                                  : e.target.value,
                            }))
                          }
                          className={`w-full rounded border px-2 py-1 font-mono text-xs ${
                            dark
                              ? 'border-zinc-700 bg-zinc-950 text-zinc-100'
                              : 'border-zinc-300 bg-white'
                          }`}
                        />
                      )}
                    </div>
                  ))}
                </div>

                <button
                  type="button"
                  onClick={handleConnect}
                  className="w-full rounded-lg bg-blue-600 py-1.5 text-xs font-semibold text-white hover:bg-blue-500"
                >
                  Connect
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Action Buttons */}
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={handleReadFromPlc}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
              dark
                ? 'border-zinc-700 bg-zinc-800 hover:bg-zinc-700'
                : 'border-zinc-300 bg-white hover:bg-zinc-200'
            }`}
            title={session.connected ? 'Read ladder from connected PLC' : 'Load starter template'}
          >
            <Download className="h-3.5 w-3.5" />
            {session.connected ? 'Read PLC' : 'Starter'}
          </button>

          <button
            type="button"
            onClick={handleCompile}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
          >
            <Play className="h-3.5 w-3.5" />
            Compile
          </button>

          <button
            type="button"
            disabled={!session.connected}
            onClick={handleRequestUpload}
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-40"
          >
            <UploadCloud className="h-3.5 w-3.5" />
            Upload…
          </button>

          <button
            type="button"
            disabled={!session.connected}
            onClick={() => setLiveMonitor((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium disabled:opacity-40 ${
              liveMonitor
                ? 'border-emerald-500/50 bg-emerald-500/20 text-emerald-400'
                : dark
                  ? 'border-zinc-700 bg-zinc-800 text-zinc-300'
                  : 'border-zinc-300 bg-white text-zinc-700'
            }`}
          >
            <Activity className="h-3.5 w-3.5" />
            Live
          </button>

          <input
            ref={fileInputRef}
            type="file"
            accept=".json"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) handleImportFile(f)
              e.target.value = ''
            }}
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className={`rounded-lg border p-1.5 ${
              dark ? 'border-zinc-700 bg-zinc-800 hover:bg-zinc-700' : 'border-zinc-300 bg-white'
            }`}
            title="Import .ladder.json"
          >
            <Upload className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={handleExport}
            className={`rounded-lg border p-1.5 ${
              dark ? 'border-zinc-700 bg-zinc-800 hover:bg-zinc-700' : 'border-zinc-300 bg-white'
            }`}
            title="Export .ladder.json and compiled output"
          >
            <Download className="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            onClick={() => setDark((d) => !d)}
            className={`rounded-lg border p-1.5 ${
              dark ? 'border-zinc-700 bg-zinc-800 hover:bg-zinc-700' : 'border-zinc-300 bg-white'
            }`}
            title="Toggle Dark / Light theme"
          >
            {dark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
          </button>
        </div>
      </header>

      {/* Toast */}
      {toast && (
        <div
          className={`flex items-center justify-between border-b px-4 py-1.5 text-xs ${
            toast.kind === 'ok'
              ? 'border-emerald-500/30 bg-emerald-950/50 text-emerald-300'
              : 'border-red-500/30 bg-red-950/50 text-red-300'
          }`}
        >
          <div className="flex items-center gap-2">
            {toast.kind === 'ok' ? (
              <CheckCircle2 className="h-3.5 w-3.5" />
            ) : (
              <XCircle className="h-3.5 w-3.5" />
            )}
            <span className="font-mono">{toast.msg}</span>
          </div>
          <button type="button" onClick={() => setToast(null)}>
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Main 3-Pane Workspace */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <InstructionPalette
          capabilities={activeCaps}
          dark={dark}
          hasSelectedRung={Boolean(selectedRungId)}
          onInsertInstruction={insertInstruction}
        />

        <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
          <LadderCanvas
            program={program}
            selectedRungId={selectedRungId}
            selectedNodeId={selectedNodeId}
            dark={dark}
            liveStates={liveStates}
            onSelectRung={(rid) => {
              setSelectedRungId(rid)
              setSelectedNodeId(null)
            }}
            onSelectNode={(rid, nid) => {
              setSelectedRungId(rid)
              setSelectedNodeId(nid)
            }}
            onAddRung={addRung}
            onDuplicateRung={duplicateRung}
            onDeleteRung={deleteRung}
            onMoveRung={moveRung}
            onUpdateRungComment={(rid, comment) =>
              setProgram((p) => ({
                ...p,
                rungs: p.rungs.map((r) => (r.id === rid ? { ...r, comment } : r)),
              }))
            }
            onDeleteNode={deleteNode}
            onAddBranchContact={addBranchContactToRung}
          />

          {/* Bottom Compiled Output Drawer */}
          <div
            className={`border-t ${
              dark ? 'border-zinc-800 bg-zinc-900' : 'border-zinc-200 bg-zinc-100'
            }`}
          >
            <button
              type="button"
              onClick={() => setDrawerOpen((o) => !o)}
              className="flex w-full items-center justify-between px-4 py-1.5 text-xs font-semibold"
            >
              <span className="flex items-center gap-2">
                <span>Compiled Output</span>
                {compileResult && (
                  <span
                    className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${
                      compileResult.valid
                        ? 'bg-emerald-500/20 text-emerald-400'
                        : 'bg-red-500/20 text-red-400'
                    }`}
                  >
                    {compileResult.valid
                      ? `OK · ${compileResult.code_language} (${compileResult.size_bytes ?? 0} B)`
                      : 'ERRORS'}
                  </span>
                )}
              </span>
              {drawerOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronUp className="h-3.5 w-3.5" />}
            </button>

            {drawerOpen && (
              <div
                className={`max-h-40 overflow-auto border-t px-4 py-2 font-mono text-xs ${
                  dark ? 'border-zinc-800 bg-zinc-950 text-zinc-300' : 'border-zinc-200 bg-white text-zinc-800'
                }`}
              >
                {!compileResult ? (
                  <span className="text-zinc-500">
                    Click Compile to preview generated mnemonics / IEC 61131-3 ST / bytecode.
                  </span>
                ) : compileResult.errors.length > 0 ? (
                  <div className="space-y-1 text-red-400">
                    {compileResult.errors.map((e, idx) => (
                      <div key={idx}>{e}</div>
                    ))}
                  </div>
                ) : (
                  <div className="space-y-2">
                    <pre className="whitespace-pre-wrap">{compileResult.code}</pre>
                    {compileResult.bytecode_hex && (
                      <div className="text-[11px] text-amber-400">
                        HEX: {compileResult.bytecode_hex}
                      </div>
                    )}
                    {compileResult.warnings.map((w, idx) => (
                      <div key={idx} className="text-[11px] text-zinc-500">
                        Note: {w}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        <RightPanel
          capabilities={activeCaps}
          connected={session.connected}
          dark={dark}
          selectedNode={selectedNode}
          onUpdateNode={updateSelectedNode}
          onMoveNode={moveSelectedNode}
          onDeleteSelectedNode={() => {
            if (selectedRungId && selectedNodeId) deleteNode(selectedRungId, selectedNodeId)
          }}
          onReadMemory={api.readMemory}
          onRequestWriteMemory={(area, address, values) =>
            setConfirmModal({
              title: `Write ${area} Register`,
              summary: `Write ${values.join(', ')} to ${area}[${address}] on ${selectedDriver}?`,
              confirmLabel: 'Write Register',
              action: async () => {
                await api.writeMemory(area, address, values, false, true)
                notify('ok', `Wrote ${area}[${address}] = ${values.join(', ')}`)
              },
            })
          }
          onReadBit={async (area, word, bit) => (await api.readBit(area, word, bit)).value}
          onRequestWriteBit={(area, word, bit, value) =>
            setConfirmModal({
              title: `Write Bit ${area} ${word}.${bit}`,
              summary: `Set ${area} ${word}.${bit} to ${value ? 'ON (1)' : 'OFF (0)'}?`,
              confirmLabel: `Set ${value ? 'ON' : 'OFF'}`,
              action: async () => {
                await api.writeBit(area, word, bit, value, false, true)
                notify('ok', `Set ${area} ${word}.${bit} = ${value ? 'ON' : 'OFF'}`)
              },
            })
          }
        />
      </div>

      {/* Footer */}
      <footer
        className={`flex items-center justify-between border-t px-4 py-1 text-[11px] ${
          dark ? 'border-zinc-800 bg-zinc-900 text-zinc-400' : 'border-zinc-200 bg-zinc-100 text-zinc-600'
        }`}
      >
        <span>
          Educational &amp; Research Use Only · Warranty may be void if used on commercial hardware
        </span>
        <span>
          Ladder (AGPL-3.0) · Ladder renderer adapted from{' '}
          <a
            href="https://github.com/Autonomy-Logic/openplc-editor"
            target="_blank"
            rel="noreferrer"
            className="underline hover:text-blue-400"
          >
            OpenPLC Editor
          </a>{' '}
          (GPL-3.0)
        </span>
      </footer>

      {/* Explicit Confirmation Modal */}
      <ConfirmModal
        open={confirmModal !== null}
        title={confirmModal?.title ?? ''}
        summary={confirmModal?.summary ?? ''}
        details={confirmModal?.details}
        confirmLabel={confirmModal?.confirmLabel}
        onCancel={() => setConfirmModal(null)}
        onConfirm={async () => {
          const act = confirmModal?.action
          setConfirmModal(null)
          if (!act) return
          try {
            await act()
          } catch (err) {
            notify('err', err instanceof Error ? err.message : String(err))
          }
        }}
      />
    </div>
  )
}

export default App
