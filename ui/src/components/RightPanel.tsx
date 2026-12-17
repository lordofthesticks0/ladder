import { useEffect, useState } from 'react'
import { ArrowLeft, ArrowRight, Cpu, RefreshCw, Sliders, Trash2 } from 'lucide-react'
import type {
  DriverCapabilities,
  LadderNode,
  NodeVariant,
  ReadResult,
} from '../types'

interface RightPanelProps {
  capabilities: DriverCapabilities | undefined
  connected: boolean
  dark: boolean
  selectedNode: LadderNode | null
  onUpdateNode: (patch: Partial<LadderNode>) => void
  onMoveNode: (dir: -1 | 1) => void
  onDeleteSelectedNode: () => void
  onReadMemory: (area: string, address: number, count: number) => Promise<ReadResult>
  onRequestWriteMemory: (area: string, address: number, values: number[]) => void
  onReadBit: (area: string, word: number, bit: number) => Promise<boolean>
  onRequestWriteBit: (area: string, word: number, bit: number, value: boolean) => void
}

const CONTACT_VARIANTS: { value: NodeVariant; label: string }[] = [
  { value: 'default', label: 'Normally Open (NO)' },
  { value: 'negated', label: 'Normally Closed (NC)' },
  { value: 'risingEdge', label: 'Rising Edge (P)' },
  { value: 'fallingEdge', label: 'Falling Edge (N)' },
]

const COIL_VARIANTS: { value: NodeVariant; label: string }[] = [
  { value: 'default', label: 'Standard Coil' },
  { value: 'negated', label: 'Negated Coil' },
  { value: 'set', label: 'Set / Latch (S)' },
  { value: 'reset', label: 'Reset (R)' },
]

export function RightPanel({
  capabilities,
  connected,
  dark,
  selectedNode,
  onUpdateNode,
  onMoveNode,
  onDeleteSelectedNode,
  onReadMemory,
  onRequestWriteMemory,
  onReadBit,
  onRequestWriteBit,
}: RightPanelProps) {
  const [tab, setTab] = useState<'inspector' | 'registers'>('inspector')

  const areas = capabilities?.memory_areas ?? []
  const [area, setArea] = useState<string>(areas[0]?.name ?? 'MW')
  const [address, setAddress] = useState<number>(0)
  const [count, setCount] = useState<number>(8)
  const [readResult, setReadResult] = useState<ReadResult | null>(null)
  const [regError, setRegError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const [writeAddr, setWriteAddr] = useState<number>(0)
  const [writeValue, setWriteValue] = useState<string>('0')
  const [bitWord, setBitWord] = useState<number>(0)
  const [bitIdx, setBitIdx] = useState<number>(0)
  const [bitState, setBitState] = useState<boolean | null>(null)

  useEffect(() => {
    if (areas.length > 0 && !areas.some((a) => a.name === area)) {
      setArea(areas[0].name)
      setAddress(areas[0].min_address)
      setWriteAddr(areas[0].min_address)
    }
  }, [areas, area])

  const selectedAreaSpec = areas.find((a) => a.name === area)

  const handleRead = async () => {
    setRegError(null)
    setLoading(true)
    try {
      const res = await onReadMemory(area, address, count)
      setReadResult(res)
    } catch (err) {
      setRegError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }

  const handleReadBit = async () => {
    setRegError(null)
    try {
      const val = await onReadBit(area, bitWord, bitIdx)
      setBitState(val)
    } catch (err) {
      setRegError(err instanceof Error ? err.message : String(err))
    }
  }

  const inputClass = `w-full rounded-md border px-2.5 py-1.5 font-mono text-xs outline-none focus:ring-1 ${
    dark
      ? 'border-zinc-700 bg-zinc-900 text-zinc-100 focus:border-blue-500 focus:ring-blue-500'
      : 'border-zinc-300 bg-white text-zinc-900 focus:border-blue-500 focus:ring-blue-500'
  }`

  const exampleOperands = Array.from(
    new Set(
      (capabilities?.instructions ?? []).flatMap((i) =>
        i.operands.map((o) => o.example).filter(Boolean),
      ),
    ),
  )

  return (
    <aside
      className={`flex h-full w-80 shrink-0 flex-col border-l ${
        dark ? 'border-zinc-800 bg-zinc-950 text-zinc-200' : 'border-zinc-200 bg-zinc-50 text-zinc-800'
      }`}
    >
      {/* Tabs */}
      <div className={`grid grid-cols-2 border-b ${dark ? 'border-zinc-800' : 'border-zinc-200'}`}>
        <button
          type="button"
          onClick={() => setTab('inspector')}
          className={`flex items-center justify-center gap-1.5 py-2.5 text-xs font-semibold transition ${
            tab === 'inspector'
              ? dark
                ? 'border-b-2 border-blue-500 bg-zinc-900 text-blue-400'
                : 'border-b-2 border-blue-600 bg-white text-blue-600'
              : dark
                ? 'text-zinc-400 hover:text-zinc-200'
                : 'text-zinc-500 hover:text-zinc-800'
          }`}
        >
          <Sliders className="h-3.5 w-3.5" />
          Inspector
        </button>
        <button
          type="button"
          onClick={() => setTab('registers')}
          className={`flex items-center justify-center gap-1.5 py-2.5 text-xs font-semibold transition ${
            tab === 'registers'
              ? dark
                ? 'border-b-2 border-blue-500 bg-zinc-900 text-blue-400'
                : 'border-b-2 border-blue-600 bg-white text-blue-600'
              : dark
                ? 'text-zinc-400 hover:text-zinc-200'
                : 'text-zinc-500 hover:text-zinc-800'
          }`}
        >
          <Cpu className="h-3.5 w-3.5" />
          Registers &amp; I/O
        </button>
      </div>

      {tab === 'inspector' ? (
        <div className="flex-1 space-y-4 overflow-y-auto p-3.5">
          {!selectedNode ? (
            <div
              className={`rounded-lg border border-dashed p-4 text-center text-xs ${
                dark ? 'border-zinc-800 text-zinc-500' : 'border-zinc-300 text-zinc-500'
              }`}
            >
              Click any contact, coil, or block in the ladder canvas to inspect and edit its operand.
            </div>
          ) : (
            <>
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs font-semibold uppercase tracking-wide text-blue-400">
                  {selectedNode.kind} · {selectedNode.mnemonic}
                </span>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => onMoveNode(-1)}
                    title="Move element left"
                    className={`rounded p-1 ${dark ? 'hover:bg-zinc-800' : 'hover:bg-zinc-200'}`}
                  >
                    <ArrowLeft className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onMoveNode(1)}
                    title="Move element right"
                    className={`rounded p-1 ${dark ? 'hover:bg-zinc-800' : 'hover:bg-zinc-200'}`}
                  >
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={onDeleteSelectedNode}
                    title="Delete element"
                    className="rounded p-1 text-red-400 hover:bg-red-500/20"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              {selectedNode.kind !== 'block' ? (
                <>
                  <div className="space-y-1">
                    <label className="block text-[11px] font-medium text-zinc-400">
                      Operand / Address
                    </label>
                    <input
                      type="text"
                      list="operand-suggestions"
                      value={selectedNode.operand}
                      onChange={(e) =>
                        onUpdateNode({
                          operand: e.target.value,
                          operands: e.target.value ? [e.target.value] : [],
                        })
                      }
                      className={inputClass}
                      placeholder="e.g. %IX0.0 or X000 or CIO 0.00"
                    />
                    <datalist id="operand-suggestions">
                      {exampleOperands.map((ex) => (
                        <option key={ex} value={ex} />
                      ))}
                    </datalist>
                  </div>

                  <div className="space-y-1">
                    <label className="block text-[11px] font-medium text-zinc-400">Variant</label>
                    <select
                      value={selectedNode.variant}
                      onChange={(e) => onUpdateNode({ variant: e.target.value as NodeVariant })}
                      className={inputClass}
                    >
                      {(selectedNode.kind === 'contact' ? CONTACT_VARIANTS : COIL_VARIANTS).map(
                        (v) => (
                          <option key={v.value} value={v.value}>
                            {v.label}
                          </option>
                        ),
                      )}
                    </select>
                  </div>

                  {selectedNode.kind === 'contact' && (
                    <div className="space-y-1">
                      <label className="block text-[11px] font-medium text-zinc-400">
                        Branch (0 = Series, 1+ = Parallel OR)
                      </label>
                      <input
                        type="number"
                        min={0}
                        max={16}
                        value={selectedNode.branch}
                        onChange={(e) =>
                          onUpdateNode({ branch: Math.max(0, Number(e.target.value) || 0) })
                        }
                        className={inputClass}
                      />
                    </div>
                  )}
                </>
              ) : (
                <>
                  <div className="space-y-1">
                    <label className="block text-[11px] font-medium text-zinc-400">Mnemonic</label>
                    <input
                      type="text"
                      value={selectedNode.mnemonic}
                      onChange={(e) => onUpdateNode({ mnemonic: e.target.value })}
                      className={inputClass}
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="block text-[11px] font-medium text-zinc-400">
                      Operands (space-separated)
                    </label>
                    <input
                      type="text"
                      value={(selectedNode.operands.length > 0
                        ? selectedNode.operands
                        : [selectedNode.operand]
                      )
                        .filter(Boolean)
                        .join(' ')}
                      onChange={(e) => {
                        const raw = e.target.value
                        const tokens = raw.trim().split(/\s+/).filter(Boolean)
                        onUpdateNode({ operand: raw, operands: tokens })
                      }}
                      className={inputClass}
                      placeholder="e.g. T20 K100 or %MW0 1 %MW1"
                    />
                  </div>
                </>
              )}

              <div className="space-y-1">
                <label className="block text-[11px] font-medium text-zinc-400">Element Note</label>
                <input
                  type="text"
                  value={selectedNode.comment}
                  onChange={(e) => onUpdateNode({ comment: e.target.value })}
                  className={inputClass}
                  placeholder="Optional label / note"
                />
              </div>
            </>
          )}
        </div>
      ) : (
        <div className="flex-1 space-y-4 overflow-y-auto p-3.5">
          {!connected && (
            <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-2.5 text-[11px] text-amber-300">
              Connect to a PLC in the header bar to read/write live registers and bits.
            </div>
          )}

          {/* Area Read */}
          <div className="space-y-2">
            <div className="space-y-1">
              <label className="block text-[11px] font-medium text-zinc-400">Memory Area</label>
              <select
                value={area}
                onChange={(e) => setArea(e.target.value)}
                className={inputClass}
              >
                {areas.map((a) => (
                  <option key={a.name} value={a.name}>
                    {a.name} ({a.data_type}
                    {a.writable ? '' : ', RO'})
                  </option>
                ))}
              </select>
              {selectedAreaSpec && (
                <p className="text-[10px] text-zinc-500">{selectedAreaSpec.description}</p>
              )}
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-[10px] text-zinc-400">Start</label>
                <input
                  type="number"
                  value={address}
                  onChange={(e) => setAddress(Number(e.target.value) || 0)}
                  className={inputClass}
                />
              </div>
              <div>
                <label className="block text-[10px] text-zinc-400">Count</label>
                <input
                  type="number"
                  min={1}
                  max={64}
                  value={count}
                  onChange={(e) => setCount(Math.max(1, Number(e.target.value) || 1))}
                  className={inputClass}
                />
              </div>
            </div>

            <button
              type="button"
              disabled={!connected || loading}
              onClick={handleRead}
              className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-500 disabled:opacity-40"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Read {area}
            </button>
          </div>

          {regError && (
            <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-2 font-mono text-[11px] text-red-400">
              {regError}
            </div>
          )}

          {readResult && (
            <div
              className={`max-h-52 overflow-auto rounded-lg border ${
                dark ? 'border-zinc-800 bg-zinc-900' : 'border-zinc-200 bg-white'
              }`}
            >
              <table className="w-full text-left font-mono text-[11px]">
                <thead className={dark ? 'bg-zinc-800/80 text-zinc-400' : 'bg-zinc-100 text-zinc-600'}>
                  <tr>
                    <th className="px-2 py-1">Addr</th>
                    <th className="px-2 py-1">Dec</th>
                    <th className="px-2 py-1">Hex</th>
                    <th className="px-2 py-1">Bin</th>
                  </tr>
                </thead>
                <tbody>
                  {readResult.values.map((val, idx) => (
                    <tr
                      key={idx}
                      className={`border-t ${dark ? 'border-zinc-800' : 'border-zinc-200'}`}
                    >
                      <td className="px-2 py-1 text-blue-400">
                        {readResult.area} {readResult.address + idx}
                      </td>
                      <td className="px-2 py-1">{val}</td>
                      <td className="px-2 py-1 text-amber-400">{readResult.hex_values[idx]}</td>
                      <td className="px-2 py-1 text-[10px] text-zinc-400">
                        {(val >>> 0).toString(2).padStart(16, '0').slice(-16)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {/* Write Word */}
          {selectedAreaSpec?.writable && (
            <div
              className={`space-y-2 rounded-lg border p-2.5 ${
                dark ? 'border-zinc-800 bg-zinc-900/60' : 'border-zinc-200 bg-white'
              }`}
            >
              <div className="text-[11px] font-semibold uppercase tracking-wide text-zinc-400">
                Write Word ({area})
              </div>
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="number"
                  value={writeAddr}
                  onChange={(e) => setWriteAddr(Number(e.target.value) || 0)}
                  placeholder="Addr"
                  className={inputClass}
                />
                <input
                  type="text"
                  value={writeValue}
                  onChange={(e) => setWriteValue(e.target.value)}
                  placeholder="Val (dec or 0x)"
                  className={inputClass}
                />
              </div>
              <button
                type="button"
                disabled={!connected}
                onClick={() => {
                  const parsed = Number.parseInt(writeValue, 0)
                  if (Number.isNaN(parsed)) {
                    setRegError(`Invalid integer: ${writeValue}`)
                    return
                  }
                  onRequestWriteMemory(area, writeAddr, [parsed])
                }}
                className="w-full rounded-md border border-amber-500/40 bg-amber-500/15 py-1 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-40"
              >
                Write {area}[{writeAddr}]…
              </button>
            </div>
          )}

          {/* Bit R/W */}
          {selectedAreaSpec?.bit_addressable && (
            <div
              className={`space-y-2 rounded-lg border p-2.5 ${
                dark ? 'border-zinc-800 bg-zinc-900/60' : 'border-zinc-200 bg-white'
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wide text-zinc-400">
                  Bit Access ({area})
                </span>
                {bitState !== null && (
                  <span
                    className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                      bitState ? 'bg-emerald-500/20 text-emerald-400' : 'bg-zinc-700 text-zinc-300'
                    }`}
                  >
                    {bitState ? 'ON (1)' : 'OFF (0)'}
                  </span>
                )}
              </div>
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="number"
                  min={0}
                  value={bitWord}
                  onChange={(e) => setBitWord(Math.max(0, Number(e.target.value) || 0))}
                  placeholder="Word/Byte"
                  className={inputClass}
                />
                <input
                  type="number"
                  min={0}
                  max={15}
                  value={bitIdx}
                  onChange={(e) => setBitIdx(Math.max(0, Math.min(15, Number(e.target.value) || 0)))}
                  placeholder="Bit"
                  className={inputClass}
                />
              </div>
              <div className="grid grid-cols-3 gap-1.5">
                <button
                  type="button"
                  disabled={!connected}
                  onClick={handleReadBit}
                  className={`rounded py-1 text-[11px] font-medium ${
                    dark ? 'bg-zinc-800 hover:bg-zinc-700' : 'bg-zinc-200 hover:bg-zinc-300'
                  } disabled:opacity-40`}
                >
                  Read
                </button>
                <button
                  type="button"
                  disabled={!connected || !selectedAreaSpec.writable}
                  onClick={() => onRequestWriteBit(area, bitWord, bitIdx, true)}
                  className="rounded bg-emerald-600/20 py-1 text-[11px] font-medium text-emerald-400 hover:bg-emerald-600/30 disabled:opacity-40"
                >
                  Set ON
                </button>
                <button
                  type="button"
                  disabled={!connected || !selectedAreaSpec.writable}
                  onClick={() => onRequestWriteBit(area, bitWord, bitIdx, false)}
                  className="rounded bg-rose-600/20 py-1 text-[11px] font-medium text-rose-400 hover:bg-rose-600/30 disabled:opacity-40"
                >
                  Set OFF
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </aside>
  )
}
