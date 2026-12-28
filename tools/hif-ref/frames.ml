(* Contract F: write log -> ordered OPs and local actions (brief 06 §2.4; isa A.13.1 L10855-10859;
   tape.md §13.1 L1614-1621). Decisions come only from the logged bytes: S (BUSY, RECSTOP), MISO
   byte 1 (ACK = NOT C, 0x00 refused, 0xFF illegal; CNT for XFER) and the MOSI bytes. *)

open Types

type frame_log = { mosi : int list; miso : int list; partial_bits : int }
type basis = Logged | Unconfirmed | Unknown
type entry = { frame : int; pos : int; action : action; basis : basis }
type result = { entries : entry list; warnings : (int * string) list }

let string_of_entry e =
  Printf.sprintf "f=%d pos=%d %s%s" e.frame e.pos (string_of_action e.action)
    (match e.basis with Logged -> "" | Unconfirmed -> " [unconfirmed]" | Unknown -> " [unknown]")

let convert (b : build) (logs : frame_log list) =
  let entries = ref [] and warnings = ref [] in
  List.iteri
    (fun i (l : frame_log) ->
      let add ?(basis = Logged) pos action = entries := { frame = i; pos; action; basis } :: !entries in
      let warn fmt = Printf.ksprintf (fun s -> warnings := (i, s) :: !warnings) fmt in
      if l.partial_bits < 0 || l.partial_bits > 7 then warn "partial_bits %d out of 0-7" l.partial_bits;
      let m = Array.of_list l.mosi in
      let n = Array.length m in
      let s = List.nth_opt l.miso 0 and b1 = List.nth_opt l.miso 1 in
      (match s with
       | Some s when s land 0x80 = 0 || s = 0xFF -> warn "status byte 0x%02x (bit 7 must be 1, never 0xFF)" s
       | None when n >= 1 -> warn "MISO byte 0 missing"
       | _ -> ());
      if n >= 2 && b1 = None then warn "MISO byte 1 missing";
      let busy = match s with Some s -> s land 0x40 <> 0 | None -> false in
      let recstop = match s with Some s -> s land 0x08 <> 0 | None -> false in
      if n >= 1 then begin
        let c = m.(0) in
        match Proto.decode c with
        | None -> (match b1 with Some x when x <> 0xFF -> warn "illegal C 0x%02x but MISO byte 1 0x%02x" c x | _ -> ())
        | Some cmd ->
          let hl = Proto.header_len cmd in
          let hdr = Array.make 5 0 in
          (* first illegal header byte, if clocked *)
          let illegal = ref false in
          for k = 0 to min (hl - 1) (n - 1) do
            hdr.(k) <- m.(k);
            if k >= 1 && (not !illegal) && not (Proto.arg_legal ~prog_depth:(prog_depth b) cmd hdr k) then
              illegal := true
          done;
          let ack = lnot c land 0xFF in
          (* MISO byte 1 consistency and acceptance *)
          let refusable = match cmd with
            | Proto.Nop | Read | Hifclr | Reccfg -> false
            | Wcfg _ | Ctrl _ | Wevt | Wreg _ -> busy
            | _ -> true in
          let accepted =
            match cmd, b1 with
            | Proto.Xfer { tt; rr }, Some cnt ->
              let ra = cnt lsr 4 and tf = cnt land 0xF in
              if ra > b.fifo_depth || tf > b.fifo_depth then warn "CNT 0x%02x above FIFO_DEPTH" cnt;
              if busy && cnt <> 0 then warn "BUSY frame with CNT 0x%02x" cnt;
              if (tt = 3 && tf <> 0) || (rr = 3 && ra <> 0) then warn "CNT 0x%02x for an absent core" cnt;
              Some (not busy)
            | Xfer _, None -> None
            | _, Some x when x = ack ->
              if busy && (Proto.is_op_cmd cmd || cmd = Proto.Arm) then warn "ACK in a BUSY frame";
              Some true
            | _, Some 0 -> if not refusable then warn "refusal 0x00 for a command that cannot be refused now"; Some false
            | _, Some x -> warn "MISO byte 1 0x%02x is neither ACK 0x%02x nor 0x00" x ack; Some false
            | _, None -> None
          in
          if not !illegal then begin
            let word j first = (m.(first + (2 * j)) lsl 8) lor m.(first + (2 * j) + 1) in
            match cmd, accepted with
            | (Nop | Read | Rdboot), _ -> ()
            | Hifclr, _ -> if n >= 2 then add 1 (Local (Hifclr m.(1)))
            | Reccfg, _ ->
              if n >= 5 then add 4 (Local (Reccfg ((m.(1) lsl 8) lor m.(2), (m.(3) lsl 8) lor m.(4))))
            | Arm, Some true -> add 0 (Local Arm)
            | Arm, None -> if not busy then add ~basis:Unknown 0 (Local Arm)
            | Recclose, Some true -> add 0 (Local Recclose)
            | Recclose, None -> if not recstop then add ~basis:Unknown 0 (Local Recclose)
            | Mark, Some true -> if n >= 3 then add ~basis:Unconfirmed 2 (Local (Mark ((m.(1) lsl 8) lor m.(2))))
            | Ctrl u, Some true -> add 1 (Op { typ = t_ctrl; addr = (u lsl 8) lor m.(1); data = 0 })
            | Wevt, Some true -> if n >= 3 then add 2 (Op { typ = t_wevt; addr = 0; data = (m.(2) lsl 8) lor m.(1) })
            | Wreg u, Some true ->
              if n >= 4 then add 3 (Op { typ = t_wreg; addr = (u lsl 8) lor m.(1); data = (m.(2) lsl 8) lor m.(3) })
            | Wprog core, Some true ->
              let j = ref 0 in
              while 3 + (2 * !j) < n do
                let pc = (m.(1) + !j) mod prog_depth b in
                add (3 + (2 * !j)) (Op { typ = t_wprog; addr = (core lsl 8) lor pc; data = word !j 2 });
                incr j
              done
            | Wcfg u, Some true ->
              let j = ref 0 in
              while 3 + (2 * !j) < n do
                add (3 + (2 * !j)) (Op { typ = t_wcfg; addr = (u lsl 8) lor ((m.(1) + !j) land 63); data = word !j 2 });
                incr j
              done
            | Xfer { tt; rr }, Some true ->
              let cnt = Option.value b1 ~default:0 in
              let eff_rx = min (m.(1) lsr 4) (cnt lsr 4) and eff_tx = min (m.(1) land 0xF) (cnt land 0xF) in
              for p = 1 to n - 1 do
                (* push of word j completes at byte 3+2j; the pop of word j+1 follows (A.6.8 ordering) *)
                if p >= 3 && (p - 3) land 1 = 0 && (p - 3) / 2 < eff_tx then
                  add p (Op { typ = t_push; addr = tt lsl 8; data = word ((p - 3) / 2) 2 });
                if (p - 1) land 1 = 0 && (p - 1) / 2 < eff_rx then add p (Op { typ = t_pop; addr = rr lsl 8; data = 0 })
              done
            | _ -> ()
          end
      end)
    logs;
  { entries = List.rev !entries; warnings = List.rev !warnings }
