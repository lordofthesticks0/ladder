"""Self-contained driver capability and Ladder IR models shared across drivers, CLI, MCP, and UI."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class OperandSpec(BaseModel):
    """Schema for a single operand accepted by a driver instruction."""

    name: str
    kind: Literal["bit", "word", "dword", "const", "timer", "counter", "any"] = "any"
    example: str = ""
    required: bool = True


class InstructionSpec(BaseModel):
    """Self-contained description of an instruction supported by a PLC driver."""

    mnemonic: str
    kind: Literal["contact", "coil", "block", "control"]
    variant: Literal["default", "negated", "risingEdge", "fallingEdge", "set", "reset"] = "default"
    label: str
    description: str = ""
    operands: list[OperandSpec] = Field(default_factory=list)


class MemoryAreaSpec(BaseModel):
    """Normalized description of a driver's memory area for UI inspection and autocomplete."""

    name: str
    aliases: list[str] = Field(default_factory=list)
    data_type: Literal["bit", "word", "dword"] = "word"
    writable: bool = True
    bit_addressable: bool = False
    min_address: int = 0
    max_address: int = 65535
    description: str = ""


class ConnectionFieldSpec(BaseModel):
    """Schema describing a connection input field exposed by a driver to the UI."""

    name: str
    label: str
    field_type: Literal["text", "number", "select"] = "text"
    default: str | int = ""
    options: list[str] = Field(default_factory=list)
    description: str = ""


class DriverCapabilities(BaseModel):
    """Complete self-contained capability manifest published by a PLC driver."""

    driver_name: str
    vendor: str
    display_name: str
    supported_models: list[str] = Field(default_factory=list)
    transports: list[str] = Field(default_factory=list)
    supports_ladder_read: bool = False
    supports_ladder_write: bool = False
    supports_memory_read: bool = True
    supports_memory_write: bool = True
    supports_bit_read: bool = True
    supports_bit_write: bool = True
    memory_areas: list[MemoryAreaSpec] = Field(default_factory=list)
    instructions: list[InstructionSpec] = Field(default_factory=list)
    connection_fields: list[ConnectionFieldSpec] = Field(default_factory=list)


class LadderNode(BaseModel):
    """A single visual & logical element inside a Ladder rung."""

    id: str
    kind: Literal["contact", "coil", "block"]
    variant: Literal["default", "negated", "risingEdge", "fallingEdge", "set", "reset"] = "default"
    mnemonic: str
    operand: str = ""
    operands: list[str] = Field(default_factory=list)
    branch: int = 0
    comment: str = ""


class LadderRung(BaseModel):
    """A single Ladder rung with optional parallel branches (`branch >= 1`)."""

    id: str
    index: int
    comment: str = ""
    nodes: list[LadderNode] = Field(default_factory=list)
    raw_mnemonics: list[str] = Field(default_factory=list)


class LadderProgram(BaseModel):
    """Driver-agnostic visual Ladder Diagram intermediate representation."""

    driver: str
    program_name: str = "main"
    rungs: list[LadderRung] = Field(default_factory=list)
    mnemonics: list[str] = Field(default_factory=list)
    editable: bool = True
    notes: list[str] = Field(default_factory=list)


class LadderCompileResult(BaseModel):
    """Result of compiling or validating a LadderProgram for a specific driver."""

    driver: str
    valid: bool
    mnemonics: list[str] = Field(default_factory=list)
    code: str = ""
    code_language: str = "mnemonics"
    bytecode_hex: str | None = None
    size_bytes: int | None = None
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
