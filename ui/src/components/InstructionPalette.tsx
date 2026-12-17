import { GitBranch, Plus } from 'lucide-react'
import { LADDER_PALETTE, LadderSymbolPreview, symbolKindOf } from '../openplc-ladder'
import type { DriverCapabilities, InstructionSpec } from '../types'

interface InstructionPaletteProps {
  capabilities: DriverCapabilities | undefined
  dark: boolean
  hasSelectedRung: boolean
  onInsertInstruction: (spec: InstructionSpec, asParallelBranch?: boolean) => void
}

export function InstructionPalette({
  capabilities,
  dark,
  hasSelectedRung,
  onInsertInstruction,
}: InstructionPaletteProps) {
  const palette = dark ? LADDER_PALETTE.dark : LADDER_PALETTE.light
  const instructions = capabilities?.instructions ?? []

  const contacts = instructions.filter((i) => i.kind === 'contact')
  const coils = instructions.filter((i) => i.kind === 'coil')
  const blocks = instructions.filter((i) => i.kind === 'block')

  const renderSection = (title: string, items: InstructionSpec[]) => {
    if (items.length === 0) return null
    return (
      <div className="space-y-1.5">
        <div
          className={`px-1 text-[10px] font-semibold tracking-wider uppercase ${
            dark ? 'text-zinc-400' : 'text-zinc-500'
          }`}
        >
          {title}
        </div>
        <div className="space-y-1">
          {items.map((spec, idx) => {
            const symKind = symbolKindOf(spec.kind, spec.variant)
            return (
              <div
                key={`${spec.mnemonic}-${spec.label}-${idx}`}
                className={`group flex items-center justify-between gap-1.5 rounded-lg border px-2 py-1.5 transition ${
                  dark
                    ? 'border-zinc-800 bg-zinc-900/80 hover:border-blue-500/50 hover:bg-zinc-800'
                    : 'border-zinc-200 bg-white hover:border-blue-400 hover:bg-blue-50/40'
                }`}
                title={spec.description}
              >
                <button
                  type="button"
                  disabled={!hasSelectedRung}
                  onClick={() => onInsertInstruction(spec, false)}
                  className="flex min-w-0 flex-1 items-center gap-2 text-left disabled:opacity-40"
                >
                  <div className="flex h-6 w-11 shrink-0 items-center justify-center">
                    {symKind ? (
                      <LadderSymbolPreview kind={symKind} stroke={palette.text} scale={1.0} />
                    ) : (
                      <span
                        className="rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold"
                        style={{
                          borderColor: palette.wire,
                          backgroundColor: palette.blockHeader,
                          color: palette.text,
                        }}
                      >
                        {spec.mnemonic}
                      </span>
                    )}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div
                      className={`truncate text-xs font-medium ${
                        dark ? 'text-zinc-200' : 'text-zinc-800'
                      }`}
                    >
                      {spec.label}
                    </div>
                    <div
                      className={`truncate font-mono text-[10px] ${
                        dark ? 'text-zinc-500' : 'text-zinc-500'
                      }`}
                    >
                      {spec.operands.map((o) => o.example || o.name).join(', ') || spec.mnemonic}
                    </div>
                  </div>
                </button>

                {spec.kind === 'contact' && (
                  <button
                    type="button"
                    disabled={!hasSelectedRung}
                    onClick={() => onInsertInstruction(spec, true)}
                    title="Add as parallel OR branch"
                    className={`rounded p-1 opacity-70 transition hover:opacity-100 disabled:opacity-30 ${
                      dark
                        ? 'text-zinc-400 hover:bg-zinc-700 hover:text-blue-300'
                        : 'text-zinc-500 hover:bg-zinc-200 hover:text-blue-600'
                    }`}
                  >
                    <GitBranch className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            )
          })}
        </div>
      </div>
    )
  }

  return (
    <aside
      className={`flex h-full w-64 shrink-0 flex-col border-r ${
        dark ? 'border-zinc-800 bg-zinc-950' : 'border-zinc-200 bg-zinc-50'
      }`}
    >
      <div
        className={`flex items-center justify-between border-b px-3 py-2.5 ${
          dark ? 'border-zinc-800' : 'border-zinc-200'
        }`}
      >
        <div>
          <h2
            className={`text-xs font-semibold tracking-wide uppercase ${
              dark ? 'text-zinc-200' : 'text-zinc-800'
            }`}
          >
            Instructions
          </h2>
          <p className={`text-[10px] ${dark ? 'text-zinc-500' : 'text-zinc-500'}`}>
            {capabilities?.display_name ?? 'Select driver'}
          </p>
        </div>
        <span
          className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-mono ${
            dark ? 'bg-zinc-800 text-zinc-400' : 'bg-zinc-200 text-zinc-600'
          }`}
        >
          <Plus className="h-3 w-3" />
          {instructions.length}
        </span>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-2.5">
        {!hasSelectedRung && (
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-2 text-[11px] text-amber-300">
            Add or select a rung in the canvas to insert elements.
          </div>
        )}
        {renderSection('Contacts', contacts)}
        {renderSection('Coils', coils)}
        {renderSection('Blocks & Compare', blocks)}
      </div>
    </aside>
  )
}
