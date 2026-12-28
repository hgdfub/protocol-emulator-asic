(** The protoemu assembler: isa.md §5.10 (draft: docs/plans/2026-09-29-isa-draft/03-instructions-encoding.md,
    syntax of every class in chapter 4).

    parse -> expand macros -> resolve labels and expressions -> encode. Every instruction word is built by
    {!Protoemu_isa.Encoding.encode} from named fields; no bit position of the instruction word is repeated
    here (design v1 §4 item 13: the encoding is defined once, in hw/isa). *)

(** A source position. For a word produced by a macro expansion it is the line in the macro body; the
    invocation chain is kept separately. *)
type loc =
  { file : string
  ; line : int
  }

(** Diagnostic classes. [E_*] are errors (§5.10.6: no output is produced), [W_*] the warnings of §5.10.6. *)
type kind =
  | E_syntax  (** malformed statement; unknown mnemonic, register, condition or keyword *)
  | E_symbol  (** undefined or duplicate symbol; unknown configuration register in CFGW *)
  | E_range  (** a field or value out of range, including a jump target >= PROG_DEPTH *)
  | E_illegal  (** the statement would encode an illegal word ({!Protoemu_isa.Encoding.encode} refused it) *)
  | E_reserved  (** the word lies in a reserved row (§4.20) that this build does not enable *)
  | E_cfgw  (** CFGW to an address that is not firmware-writable (Programmer model §2.15.3) *)
  | E_too_long  (** the program is longer than PROG_DEPTH words *)
  | E_macro  (** malformed macro definition or invocation *)
  | E_recursion  (** a macro invokes itself, directly or through other macros *)
  | E_directive  (** malformed or misplaced directive *)
  | W_outb_overwrite
  (** a second OUTB to the engine's transmit vpin can execute before the first bit is emitted *)
  | W_inbc  (** every INBC (it consumes a pending tick) *)
  | W_sideset_outb  (** a side-set on the same vpin and kind as the instruction's own direct OUTB bit *)
  | W_outcrc_packet  (** OUTCRC in a program whose configuration records set packet mode *)
  | W_outcrc_width  (** an OUTCRC width that differs from the configured CRC width *)
  | W_toggle  (** the same direct pin written by two consecutive instructions (toggle limit) *)
  | W_wait_form  (** WAIT on inverted TICK, EDGE or CHG; WAIT ALWAYS without timeout or anchor *)
  | W_assert_always  (** ASSERT ALWAYS (can never fail) *)
  | W_jmp_slot  (** a JMP in a timeout slot (informational: it costs the timeout path 1 cycle) *)

val kind_name : kind -> string
val is_error : kind -> bool

type diag =
  { where : loc
  ; kind : kind
  ; msg : string
  }

(** ["file:line: error: [kind] message"], or [warning] for a warning. *)
val format_diag : diag -> string

type options =
  { tw : int  (** jump-target width TW: 8 or 7 *)
  ; prog_depth : int  (** PROG_DEPTH, program words per core: 1 .. 2^tw *)
  ; r : float  (** USB count ratio r of §5.10.9, for the headroom column *)
  ; enabled_reserved : string list  (** reserved rows (hw/isa class names) this build enables *)
  }

(** TW 8, PROG_DEPTH 256, r 0.8, no reserved row enabled. *)
val default_options : options

type word =
  { addr : int
  ; value : int
  ; cls : string  (** the hw/isa class the word decodes to *)
  ; src : loc
  ; chain : (string * loc) list  (** macro invocations, innermost first: (macro name, invocation site) *)
  ; text : string  (** the source line *)
  }

(** Host configuration records (§5.10.5 item 2), in source order. *)
type record =
  | Rec_wrap_target of int  (** WRAP_START *)
  | Rec_wrap of int  (** WRAP_END *)
  | Rec_config of
      { name : string
      ; addr : int
      ; value : int
      }

(** The source structure the instruction counter walks (§5.10.7). *)
type node =
  | Instr of
      { mnemonic : string
      ; alias : bool
      }  (** a statement that emits one word; [alias] for the rows of the §5.10.3 table *)
  | Label of string
  | Define of string
  | Wrap_target
  | Wrap
  | Config of string
  | Macro_def of string
  | Expansion of
      { name : string
      ; body : node list
      }  (** one macro invocation and what it expanded to *)

type program =
  { name : string  (** file basename without extension *)
  ; opts : options
  ; words : word list  (** in address order from 0 *)
  ; records : record list
  ; nodes : node list
  ; warnings : diag list
  }

(** [assemble ~file src] assembles the source text [src]; [file] names it in positions and gives the
    program name. [Error] carries the first error and no program. Raises [Invalid_argument] on bad
    [opts]. *)
val assemble : ?opts:options -> file:string -> string -> (program, diag list) result

(** A counter gives the word count of one node; its first argument is the counter itself, used for the
    nodes inside a macro expansion (open recursion), so that a test can plant a miscount for one node
    kind. *)
type counter = (node -> int) -> node -> int

(** §5.10.7: an instruction or alias counts 1, a macro invocation the words of its expansion; labels,
    [.define], [.wrap_target], [.wrap], [.config] and macro definitions count 0. *)
val standard_counter : counter

(** The instruction count of a program under [counter] (default {!standard_counter}). *)
val count : ?counter:counter -> program -> int

(** One row of the instruction-count table (§5.10.7). *)
type count_row =
  { program : string
  ; total : int
  ; per_class : (string * int) list  (** emitted words per hw/isa class, classes with 0 omitted *)
  ; macro_expansions : int
  ; reserved_used : int  (** words in reserved rows (0 unless the build enables them) *)
  ; budget : int  (** floor(PROG_DEPTH x r) *)
  ; headroom : int  (** budget - total *)
  ; row_opts : options
  }

val count_row : ?counter:counter -> program -> count_row

(** The row as one line of JSON. *)
val count_row_json : count_row -> string

(** §5.10.8: a program of known size passes when the count equals both the known size and the number of
    words actually emitted. *)
type calibration =
  { cal_program : string
  ; expected : int
  ; counted : int
  ; emitted : int
  ; cal_ok : bool
  }

val calibrate : ?counter:counter -> (program * int) list -> calibration list

(** FILE.hex: one 4-hex-digit word per line, address order. *)
val hex_text : program -> string

(** FILE.lst: address, word, source file:line, macro chain, source line. *)
val lst_text : program -> string

(** FILE.cfg: the host configuration records in source order. *)
val cfg_text : program -> string

(** The pasm command line: [pasm [--tw 8|7] [--prog-depth N] [--r R] [--enable-reserved CLASS]... FILE.s].
    Writes FILE.hex, FILE.lst and FILE.cfg, prints the count row as JSON on stdout and the warnings on
    stderr, and returns 0. On an error it prints the error with file:line, writes no output (removing
    stale ones) and returns 1; on a usage error it returns 2. *)
val main : string array -> int
