import { ArrowDown, ArrowUp, Copy, GitBranch, Plus, Trash2 } from 'lucide-react'
import {
  LADDER_PALETTE,
  LADDER_TYPOGRAPHY,
  LadderSymbolGlyph,
  symbolKindOf,
  type LadderPalette,
} from '../openplc-ladder'
import type { LadderNode, LadderProgram, LadderRung } from '../types'

interface LadderCanvasProps {
  program: LadderProgram
  selectedRungId: string | null
  selectedNodeId: string | null
  dark: boolean
  liveStates: Record<string, boolean>
  onSelectRung: (rungId: string) => void
  onSelectNode: (rungId: string, nodeId: string) => void
  onAddRung: () => void
  onDuplicateRung: (rungId: string) => void
  onDeleteRung: (rungId: string) => void
  onMoveRung: (rungId: string, dir: -1 | 1) => void
  onUpdateRungComment: (rungId: string, comment: string) => void
  onDeleteNode: (rungId: string, nodeId: string) => void
  onAddBranchContact: (rungId: string) => void
}

function isNodeEnergized(node: LadderNode, liveStates: Record<string, boolean>): boolean {
  const op = node.operand.trim()
  if (!op || !(op in liveStates)) return false
  const raw = Boolean(liveStates[op])
  return node.variant === 'negated' ? !raw : raw
}

function RungElementChip({
  node,
  selected,
  energized,
  palette,
  onClick,
  onDelete,
}: {
  node: LadderNode
  selected: boolean
  energized: boolean
  palette: LadderPalette
  onClick: () => void
  onDelete: () => void
}) {
  const symKind = symbolKindOf(node.kind, node.variant)
  const stroke = energized ? palette.on : selected ? palette.brand : palette.text

  return (
    <div
      onClick={(e) => {
        e.stopPropagation()
        onClick()
      }}
      className="group relative flex cursor-pointer flex-col items-center select-none"
      style={{ fontFamily: LADDER_TYPOGRAPHY.family }}
    >
      {/* Top operand label */}
      <div
        className="mb-1 max-w-[116px] truncate rounded px-1.5 py-0.5 text-center font-semibold"
        style={{
          fontSize: `${LADDER_TYPOGRAPHY.nameSizePx}px`,
          color: energized ? palette.on : selected ? palette.brand : palette.loc,
          backgroundColor: selected ? palette.selectionBand : 'transparent',
          outline: selected ? `1px solid ${palette.brand}` : 'none',
        }}
        title={node.operand || node.mnemonic}
      >
        {node.kind === 'block' ? node.mnemonic : node.operand || '???'}
      </div>

      {/* Symbol or Block box */}
      {symKind ? (
        <div className="flex items-center">
          <div style={{ width: 10, height: energized ? 2 : 1.5, backgroundColor: energized ? palette.on : palette.wire }} />
          <LadderSymbolGlyph kind={symKind} stroke={stroke} energized={energized} />
          <div style={{ width: 10, height: energized ? 2 : 1.5, backgroundColor: energized ? palette.on : palette.wire }} />
        </div>
      ) : (
        <div
          className="flex min-w-[92px] flex-col rounded border text-left shadow-xs"
          style={{
            borderColor: selected ? palette.brand : palette.wire,
            backgroundColor: palette.blockFill,
          }}
        >
          <div
            className="border-b px-2 py-0.5 text-center text-[11px] font-semibold"
            style={{
              backgroundColor: palette.blockHeader,
              borderColor: palette.separator,
              color: palette.text,
            }}
          >
            {node.mnemonic}
          </div>
          <div className="px-2 py-1 text-[10px]" style={{ color: palette.literal }}>
            {(node.operands.length > 0 ? node.operands : [node.operand]).filter(Boolean).join(' ') || 'args'}
          </div>
        </div>
      )}

      {/* Subtle mnemonic caption under symbol */}
      <div
        className="mt-0.5 text-[10px]"
        style={{ color: palette.muted }}
      >
        {node.kind === 'block' ? '' : node.mnemonic}
      </div>

      {/* Hover delete pill */}
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation()
          onDelete()
        }}
        title="Delete element"
        className="absolute -top-2 -right-2 hidden rounded-full bg-red-600 p-0.5 text-white shadow group-hover:block hover:bg-red-500"
      >
        <Trash2 className="h-2.5 w-2.5" />
      </button>
    </div>
  )
}

function RungRow({
  rung,
  totalRungs,
  selected,
  selectedNodeId,
  palette,
  dark,
  liveStates,
  onSelectRung,
  onSelectNode,
  onDuplicateRung,
  onDeleteRung,
  onMoveRung,
  onUpdateRungComment,
  onDeleteNode,
  onAddBranchContact,
}: {
  rung: LadderRung
  totalRungs: number
  selected: boolean
  selectedNodeId: string | null
  palette: LadderPalette
  dark: boolean
  liveStates: Record<string, boolean>
  onSelectRung: () => void
  onSelectNode: (nodeId: string) => void
  onDuplicateRung: () => void
  onDeleteRung: () => void
  onMoveRung: (dir: -1 | 1) => void
  onUpdateRungComment: (comment: string) => void
  onDeleteNode: (nodeId: string) => void
  onAddBranchContact: () => void
}) {
  const seriesNodes = rung.nodes.filter((n) => n.kind !== 'coil' && n.branch === 0)
  const coils = rung.nodes.filter((n) => n.kind === 'coil')
  const branchGroups = new Map<number, LadderNode[]>()
  for (const node of rung.nodes) {
    if (node.kind !== 'coil' && node.branch > 0) {
      const list = branchGroups.get(node.branch) ?? []
      list.push(node)
      branchGroups.set(node.branch, list)
    }
  }
  const sortedBranches = Array.from(branchGroups.entries()).sort((a, b) => a[0] - b[0])

  return (
    <div
      onClick={onSelectRung}
      className="group relative flex border-b transition-colors"
      style={{
        backgroundColor: selected ? palette.selectionBand : palette.bg,
        borderColor: palette.separator,
      }}
    >
      {/* Left Rung Number Gutter */}
      <div
        className="flex w-14 shrink-0 flex-col items-center justify-between border-r py-2.5 select-none"
        style={{
          borderColor: palette.separator,
          color: selected ? palette.brand : palette.muted,
          fontFamily: LADDER_TYPOGRAPHY.family,
        }}
      >
        <span className="text-xs font-semibold">
          {String(rung.index).padStart(4, '0')}
        </span>
        <div className="flex flex-col gap-1 opacity-0 transition-opacity group-hover:opacity-100">
          <button
            type="button"
            disabled={rung.index === 0}
            onClick={(e) => {
              e.stopPropagation()
              onMoveRung(-1)
            }}
            title="Move rung up"
            className="rounded p-0.5 hover:bg-zinc-500/20 disabled:opacity-30"
          >
            <ArrowUp className="h-3 w-3" />
          </button>
          <button
            type="button"
            disabled={rung.index >= totalRungs - 1}
            onClick={(e) => {
              e.stopPropagation()
              onMoveRung(1)
            }}
            title="Move rung down"
            className="rounded p-0.5 hover:bg-zinc-500/20 disabled:opacity-30"
          >
            <ArrowDown className="h-3 w-3" />
          </button>
        </div>
      </div>

      {/* Main Rung Body */}
      <div className="flex min-w-0 flex-1 flex-col px-3 py-2.5">
        {/* Rung Comment + Actions */}
        <div className="mb-2 flex items-center justify-between gap-2">
          <input
            type="text"
            value={rung.comment}
            placeholder={`Rung ${rung.index + 1} comment...`}
            onClick={(e) => e.stopPropagation()}
            onChange={(e) => onUpdateRungComment(e.target.value)}
            className={`w-full max-w-xl rounded bg-transparent px-1.5 py-0.5 text-xs outline-none focus:ring-1 ${
              dark
                ? 'text-zinc-400 placeholder:text-zinc-600 focus:bg-zinc-900 focus:ring-blue-500'
                : 'text-zinc-600 placeholder:text-zinc-400 focus:bg-zinc-100 focus:ring-blue-500'
            }`}
            style={{ fontFamily: LADDER_TYPOGRAPHY.family }}
          />
          <div className="flex items-center gap-1 opacity-0 transition-opacity group-hover:opacity-100">
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation()
                onAddBranchContact()
              }}
              title="Add parallel OR branch"
              className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] ${
                dark
                  ? 'bg-zinc-800 text-zinc-300 hover:bg-zinc-700'
                  : 'bg-zinc-200 text-zinc-700 hover:bg-zinc-300'
              }`}
            >
              <GitBranch className="h-3 w-3" />
              OR
            </button>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation()
                onDuplicateRung()
              }}
              title="Duplicate rung"
              className={`rounded p-1 ${
                dark ? 'text-zinc-400 hover:bg-zinc-800' : 'text-zinc-500 hover:bg-zinc-200'
              }`}
            >
              <Copy className="h-3 w-3" />
            </button>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation()
                onDeleteRung()
              }}
              title="Delete rung"
              className="rounded p-1 text-red-400 hover:bg-red-500/20"
            >
              <Trash2 className="h-3 w-3" />
            </button>
          </div>
        </div>

        {/* Power Rails + Ladder Wires */}
        <div className="flex items-stretch">
          {/* Left Power Rail */}
          <div
            className="w-[3px] shrink-0 rounded-xs"
            style={{ backgroundColor: palette.rail }}
          />

          {/* Horizontal Rung Network */}
          <div className="flex min-w-0 flex-1 flex-col justify-center">
            {/* Main Series Line */}
            <div className="flex min-h-[54px] items-center">
              <div className="h-[1.5px] w-4 shrink-0" style={{ backgroundColor: palette.wire }} />
              {seriesNodes.length === 0 ? (
                <div
                  className="rounded border border-dashed px-3 py-1 font-mono text-[11px]"
                  style={{ borderColor: palette.wire, color: palette.muted }}
                >
                  Empty series branch (click an instruction on the left)
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-y-2">
                  {seriesNodes.map((node, idx) => (
                    <div key={node.id} className="flex items-center">
                      {idx > 0 && (
                        <div className="h-[1.5px] w-3" style={{ backgroundColor: palette.wire }} />
                      )}
                      <RungElementChip
                        node={node}
                        selected={selectedNodeId === node.id}
                        energized={isNodeEnergized(node, liveStates)}
                        palette={palette}
                        onClick={() => onSelectNode(node.id)}
                        onDelete={() => onDeleteNode(node.id)}
                      />
                    </div>
                  ))}
                </div>
              )}

              {/* Stretch wire to right-aligned coils */}
              <div className="h-[1.5px] min-w-[24px] flex-1" style={{ backgroundColor: palette.wire }} />

              {/* Coils */}
              {coils.length > 0 && (
                <div className="flex items-center gap-2">
                  {coils.map((coil, idx) => (
                    <div key={coil.id} className="flex items-center">
                      {idx > 0 && (
                        <div className="h-[1.5px] w-3" style={{ backgroundColor: palette.wire }} />
                      )}
                      <RungElementChip
                        node={coil}
                        selected={selectedNodeId === coil.id}
                        energized={isNodeEnergized(coil, liveStates)}
                        palette={palette}
                        onClick={() => onSelectNode(coil.id)}
                        onDelete={() => onDeleteNode(coil.id)}
                      />
                    </div>
                  ))}
                </div>
              )}

              <div className="h-[1.5px] w-4 shrink-0" style={{ backgroundColor: palette.wire }} />
            </div>

            {/* Parallel OR Branches */}
            {sortedBranches.map(([branchNum, branchNodes]) => (
              <div key={branchNum} className="ml-4 flex items-center pb-1">
                {/* Drop-down branch rail */}
                <div
                  className="mr-0 flex items-center self-stretch border-l-2 border-b-2 rounded-bl-sm pl-3 pt-1 pb-2"
                  style={{ borderColor: palette.wire }}
                >
                  <div className="flex items-center gap-2">
                    {branchNodes.map((bnode) => (
                      <RungElementChip
                        key={bnode.id}
                        node={bnode}
                        selected={selectedNodeId === bnode.id}
                        energized={isNodeEnergized(bnode, liveStates)}
                        palette={palette}
                        onClick={() => onSelectNode(bnode.id)}
                        onDelete={() => onDeleteNode(bnode.id)}
                      />
                    ))}
                  </div>
                </div>
                <div
                  className="h-6 w-6 self-start border-r-2 border-b-2 rounded-br-sm"
                  style={{ borderColor: palette.wire }}
                />
              </div>
            ))}
          </div>

          {/* Right Power Rail */}
          <div
            className="w-[3px] shrink-0 rounded-xs"
            style={{ backgroundColor: palette.rail }}
          />
        </div>
      </div>
    </div>
  )
}

export function LadderCanvas({
  program,
  selectedRungId,
  selectedNodeId,
  dark,
  liveStates,
  onSelectRung,
  onSelectNode,
  onAddRung,
  onDuplicateRung,
  onDeleteRung,
  onMoveRung,
  onUpdateRungComment,
  onDeleteNode,
  onAddBranchContact,
}: LadderCanvasProps) {
  const palette = dark ? LADDER_PALETTE.dark : LADDER_PALETTE.light

  return (
    <div
      className="flex flex-1 flex-col overflow-auto"
      style={{ backgroundColor: palette.bg, color: palette.text }}
    >
      {/* Canvas Toolbar */}
      <div
        className="flex items-center justify-between border-b px-4 py-2"
        style={{ borderColor: palette.separator, backgroundColor: palette.bg }}
      >
        <div className="flex items-center gap-3">
          <span className="font-mono text-xs font-semibold" style={{ color: palette.text }}>
            {program.program_name || 'main'}
          </span>
          <span className="text-[11px]" style={{ color: palette.muted }}>
            {program.rungs.length} rung{program.rungs.length === 1 ? '' : 's'}
          </span>
        </div>

        <button
          type="button"
          onClick={onAddRung}
          className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium text-white transition hover:opacity-90"
          style={{ backgroundColor: palette.brand }}
        >
          <Plus className="h-3.5 w-3.5" />
          Add Rung
        </button>
      </div>

      {/* Rungs */}
      <div className="flex-1 overflow-y-auto">
        {program.rungs.length === 0 ? (
          <div className="flex h-64 flex-col items-center justify-center gap-3 text-center">
            <p className="text-sm" style={{ color: palette.muted }}>
              No rungs in this ladder program yet.
            </p>
            <button
              type="button"
              onClick={onAddRung}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-white"
              style={{ backgroundColor: palette.brand }}
            >
              <Plus className="h-3.5 w-3.5" />
              Create First Rung
            </button>
          </div>
        ) : (
          program.rungs.map((rung) => (
            <RungRow
              key={rung.id}
              rung={rung}
              totalRungs={program.rungs.length}
              selected={selectedRungId === rung.id}
              selectedNodeId={selectedNodeId}
              palette={palette}
              dark={dark}
              liveStates={liveStates}
              onSelectRung={() => onSelectRung(rung.id)}
              onSelectNode={(nid) => onSelectNode(rung.id, nid)}
              onDuplicateRung={() => onDuplicateRung(rung.id)}
              onDeleteRung={() => onDeleteRung(rung.id)}
              onMoveRung={(dir) => onMoveRung(rung.id, dir)}
              onUpdateRungComment={(c) => onUpdateRungComment(rung.id, c)}
              onDeleteNode={(nid) => onDeleteNode(rung.id, nid)}
              onAddBranchContact={() => onAddBranchContact(rung.id)}
            />
          ))
        )}
      </div>
    </div>
  )
}
