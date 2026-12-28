(* Protocol tables shared by Contract P (Chip) and Contract F (Frames): command decode (A.5),
   header lengths (A.5 "Header" column), argument legality (A.5-A.7, A.10.3, RD-53, RD-61). *)

type cmd =
  | Nop
  | Read
  | Rdboot
  | Hifclr
  | Reccfg
  | Arm
  | Mark
  | Recclose
  | Wprog of int          (* core n *)
  | Wcfg of int           (* unit u *)
  | Ctrl of int           (* unit u *)
  | Wevt
  | Wreg of int           (* unit u *)
  | Xfer of { tt : int; rr : int }

(* A.5: every byte not listed is illegal, including 0x00, 0xFF, 0x09-0x0F, 0x13, and XFER forms
   with bits [1:0] <> 00 or tt = rr = 3. *)
let decode c =
  match c with
  | 0x01 -> Some Nop
  | 0x02 -> Some Read
  | 0x03 -> Some Rdboot
  | 0x04 -> Some Hifclr
  | 0x05 -> Some Reccfg
  | 0x06 -> Some Arm
  | 0x07 -> Some Mark
  | 0x08 -> Some Recclose
  | 0x10 | 0x11 | 0x12 -> Some (Wprog (c - 0x10))
  | 0x20 | 0x21 | 0x22 | 0x23 -> Some (Wcfg (c - 0x20))
  | 0x30 | 0x31 | 0x32 | 0x33 -> Some (Ctrl (c - 0x30))
  | 0x40 -> Some Wevt
  | 0x50 | 0x51 | 0x52 | 0x53 -> Some (Wreg (c - 0x50))
  | _ when c land 0xC3 = 0x80 ->
    let tt = (c lsr 4) land 3 and rr = (c lsr 2) land 3 in
    if tt = 3 && rr = 3 then None else Some (Xfer { tt; rr })
  | _ -> None

let header_len = function
  | Nop | Arm | Recclose -> 1
  | Read | Hifclr | Wprog _ | Wcfg _ | Ctrl _ | Xfer _ -> 2
  | Rdboot | Mark | Wevt -> 3
  | Wreg _ -> 4
  | Reccfg -> 5

(* OP-issuing commands (A.3.4); they and ARM are refused while BUSY (A.4, A.7). *)
let is_op_cmd = function Wprog _ | Wcfg _ | Ctrl _ | Wevt | Wreg _ | Xfer _ -> true | _ -> false

(* A.10.3: with PAIR_EN = 1, an index above 12 or PAIR_A = PAIR_B is illegal. *)
let pair_legal r1 =
  r1 land 1 = 0
  || (let a = (r1 lsr 1) land 0xF and b = (r1 lsr 5) land 0xF in a <= 12 && b <= 12 && a <> b)

(* Legality of header argument byte k (1 <= k < header_len), given header bytes hdr.(0..k). Each
   check is decided at the byte that completes the field (RD-53 for RECCFG). *)
let arg_legal ~prog_depth cmd (hdr : int array) k =
  let v = hdr.(k) in
  match cmd, k with
  | Wprog _, 1 -> v < prog_depth                       (* A.6.3 *)
  | Wcfg _, 1 -> v <= 0x3F                             (* A.6.4 *)
  | Ctrl u, 1 -> if u = 3 then v = 0x01 else v >= 0x01 && v <= 0x06   (* A.6.5, RD-61 *)
  | Wevt, 2 -> not (hdr.(1) = 0 && v = 0)              (* A.6.6 *)
  | Hifclr, 1 -> v <> 0 && v land 0x60 = 0             (* A.6.9 *)
  | Reccfg, 1 -> v land 0xF0 = 0                       (* R0[15:12] *)
  | Reccfg, 2 -> (v lsr 1) land 3 <> 3                 (* TRACE_W = 3 *)
  | Reccfg, 3 -> v land 0xFE = 0                       (* R1[15:9] *)
  | Reccfg, 4 -> pair_legal ((hdr.(3) lsl 8) lor v)    (* pair indices *)
  | _ -> true
