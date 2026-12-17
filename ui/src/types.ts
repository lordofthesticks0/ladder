export type NodeKind = 'contact' | 'coil' | 'block'
export type NodeVariant = 'default' | 'negated' | 'risingEdge' | 'fallingEdge' | 'set' | 'reset'

export interface OperandSpec {
  name: string
  kind: string
  example: string
  required: boolean
}

export interface InstructionSpec {
  mnemonic: string
  kind: 'contact' | 'coil' | 'block' | 'control'
  variant: NodeVariant
  label: string
  description: string
  operands: OperandSpec[]
}

export interface MemoryAreaSpec {
  name: string
  aliases: string[]
  data_type: 'bit' | 'word' | 'dword'
  writable: boolean
  bit_addressable: boolean
  min_address: number
  max_address: number
  description: string
}

export interface ConnectionFieldSpec {
  name: string
  label: string
  field_type: 'text' | 'number' | 'select'
  default: string | number
  options: string[]
  description: string
}

export interface DriverCapabilities {
  driver_name: string
  vendor: string
  display_name: string
  supported_models: string[]
  transports: string[]
  supports_ladder_read: boolean
  supports_ladder_write: boolean
  supports_memory_read: boolean
  supports_memory_write: boolean
  supports_bit_read: boolean
  supports_bit_write: boolean
  memory_areas: MemoryAreaSpec[]
  instructions: InstructionSpec[]
  connection_fields: ConnectionFieldSpec[]
}

export interface LadderNode {
  id: string
  kind: NodeKind
  variant: NodeVariant
  mnemonic: string
  operand: string
  operands: string[]
  branch: number
  comment: string
}

export interface LadderRung {
  id: string
  index: number
  comment: string
  nodes: LadderNode[]
  raw_mnemonics: string[]
}

export interface LadderProgram {
  driver: string
  program_name: string
  rungs: LadderRung[]
  mnemonics: string[]
  editable: boolean
  notes: string[]
}

export interface LadderCompileResult {
  driver: string
  valid: boolean
  mnemonics: string[]
  code: string
  code_language: string
  bytecode_hex: string | null
  size_bytes: number | null
  errors: string[]
  warnings: string[]
}

export interface ReadResult {
  area: string
  address: number
  count: number
  values: number[]
  hex_values: string[]
  bit: number | null
}

export interface WriteResult {
  area: string
  address: number
  values: number[]
  bit: number | null
  dry_run: boolean
  acknowledged: boolean
}

export interface DiscoveredDevice {
  vendor: string
  model_hint: string
  driver_name: string
  transport: string
  identifier: string
  friendly_name: string
  ready: boolean
  diagnostics: string | null
}

export interface SessionState {
  connected: boolean
  driver: string | null
  params: Record<string, string | number>
}
