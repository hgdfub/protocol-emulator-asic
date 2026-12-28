(* The replay driver (tape.md 13.1-13.3) on the reference model: a fresh model, one rst_sync cycle (as
   model/test/h.ml fresh; the model has no asynchronous reset, so 13.2's Cyclesim.reset convention has no
   counterpart here), then in each cycle c of the tape M(c) and OP(c) are applied, Q(c) is formed from the
   outputs of cycle c (Q.form) and folded into the tool's MISR (Q.misr_step); at each scheduled checkpoint of
   cycle c the tape's MISR is compared with m(c+1), at the end the forced checkpoint with m(e) (m(c_o) after an
   overflow). The first checkpoint mismatch stops the replay and is reported with its window (last matching
   checkpoint cycle, mismatching checkpoint cycle]; with [vcd] the Q bits of that window are written as a VCD.
   With a reference trace (the recorded run), Q is also compared in every cycle and the first differing cycle
   and bit are reported (13.3 second bullet; here the reference is the model run that was recorded, not RTL).
   The design ID must be in the registry (tape.md 7; a registry with a duplicate ID is refused). *)
open Modelrun_model
module M = Model

exception Refused of string

type cp_bad = { last_ok : int option; at : int; forced : bool; want : int; got : int; widx : int }
type cyc_bad = { cycle : int; bit : int; want_q : int; got_q : int }

type report = {
  covered : int;                (* cycles replayed: [0, covered) *)
  n_cp : int;                   (* checkpoints in the tape *)
  n_cp_ok : int;                (* checkpoints compared and matching *)
  cp_bad : cp_bad option;       (* the first mismatch; the replay stops there *)
  ref_checked : int;            (* cycles compared with the reference trace *)
  ref_bad : int;                (* cycles whose Q differs from the reference *)
  first_ref_bad : cyc_bad option;
  stop : string option;         (* the model stopped (invalid outputs, Not_modelled) *)
  ending_text : string;
}

let sp = Printf.sprintf

let read_registry path =
  let ids =
    In_channel.with_open_bin path In_channel.input_all
    |> String.split_on_char '\n'
    |> List.filter_map (fun l ->
        let l = String.trim (match String.index_opt l '#' with Some i -> String.sub l 0 i | None -> l) in
        if l = "" then None
        else
          match String.split_on_char ' ' l with
          | id :: _ -> (match int_of_string_opt id with Some x -> Some x | None -> raise (Refused (sp "registry line %S" l)))
          | [] -> None)
  in
  List.iter
    (fun id -> if List.length (List.filter (( = ) id) ids) > 1 then raise (Refused (sp "registry: duplicate ID 0x%08X" id)))
    ids;
  ids

let ending_text (t : Tape.tape) =
  match t.Tape.ending with
  | Tape.Closed e -> sp "tape closed (RECCLOSE): replay covers cycles [origin, %d)" e
  | Tape.Overflow co -> sp "replay covers cycles [origin, %d); stopped at overflow cycle %d" co co
  | Tape.Truncated x -> sp "truncated after cycle %d" x

let covered_of (t : Tape.tape) =
  match t.Tape.ending with Tape.Closed e -> e | Tape.Overflow co -> co | Tape.Truncated x -> x + 1

let write_vcd path period_ns (qs : (int * int) list) =
  let b = Buffer.create 4096 in
  let id k = "q" ^ string_of_int k in
  Buffer.add_string b "$version protoemu tools/ditto replay: mismatch window $end\n$timescale 1ns $end\n";
  Buffer.add_string b "$scope module boundary $end\n";
  for k = 0 to Q.n_q - 1 do
    Buffer.add_string b (sp "$var wire 1 %s %s $end\n" (id k) (String.map (fun c -> if c = '[' || c = ']' then '_' else c) (Q.bit_name k)))
  done;
  Buffer.add_string b "$upscope $end\n$enddefinitions $end\n";
  let last = ref (-1) in
  List.iter
    (fun (c, q) ->
       Buffer.add_string b (sp "#%d\n" (c * period_ns));
       for k = 0 to Q.n_q - 1 do
         let v = (q lsr k) land 1 in
         if !last < 0 || (!last lsr k) land 1 <> v then Buffer.add_string b (sp "%d%s\n" v (id k))
       done;
       last := q)
    qs;
  (match List.rev qs with (c, _) :: _ -> Buffer.add_string b (sp "#%d\n" ((c + 1) * period_ns)) | [] -> ());
  Out_channel.with_open_bin path (fun oc -> Buffer.output_buffer oc b)

let replay ?reference ?vcd ?(period_ns = 20) ~(registry : int list) (t : Tape.tape) : report =
  if not (List.mem t.Tape.design_id registry) then
    raise (Refused (sp "design ID 0x%08X is not in the registry" t.Tape.design_id));
  let n = covered_of t in
  let ms = Tape.m_per_cycle t n and ops = Tape.op_per_cycle t n in
  let sched = Hashtbl.create 64 in
  List.iter (fun (cp : Tape.cp) -> if not cp.Tape.forced then Hashtbl.replace sched cp.Tape.cyc cp) t.Tape.cps;
  let forced = List.find_opt (fun (cp : Tape.cp) -> cp.Tape.forced) t.Tape.cps in
  let s = M.create () in
  ignore (M.step s ~rst:true ());
  let misr = ref 0 and n_ok = ref 0 and last_ok = ref None and cp_bad = ref None and stop = ref None in
  let ref_checked = ref 0 and ref_bad = ref 0 and first_ref = ref None in
  let window = ref [] and covered = ref 0 in
  let mismatch (cp : Tape.cp) at got =
    cp_bad := Some { last_ok = !last_ok; at; forced = cp.Tape.forced; want = cp.Tape.misr; got; widx = cp.Tape.widx };
    match vcd with Some p -> write_vcd p period_ns (List.rev !window) | None -> ()
  in
  let c = ref 0 in
  while !c < n && !cp_bad = None && !stop = None do
    let cy = !c in
    let osel = Array.copy s.M.osel_uo in
    (match M.step s ~v:ms.(cy) ?op:ops.(cy) () with
     | exception M.Not_modelled m -> stop := Some (sp "cycle %d: the model raised Not_modelled (%s)" cy m)
     | o when not o.M.valid ->
       stop := Some (sp "cycle %d: model outputs invalid (%s)" cy (Option.value s.M.stopped ~default:"host error"))
     | o ->
       let q = Q.form ~osel_uo:osel o in
       covered := cy + 1;
       window := (cy, q) :: !window;
       (match reference with
        | Some (r : Trace.t) when cy < Array.length r.Trace.rows ->
          incr ref_checked;
          let want = r.Trace.rows.(cy).Trace.q in
          if want <> q then begin
            incr ref_bad;
            if !first_ref = None then
              first_ref := Some { cycle = cy; bit = Option.value (Q.first_diff want q) ~default:(-1); want_q = want; got_q = q }
          end
        | _ -> ());
       misr := Q.misr_step !misr q;
       match Hashtbl.find_opt sched cy with
       | Some cp ->
         if cp.Tape.misr = !misr then begin incr n_ok; last_ok := Some cy; window := [] end
         else mismatch cp cy !misr
       | None -> ());
    incr c
  done;
  (match forced with
   | Some cp when !cp_bad = None && !stop = None ->
     if cp.Tape.misr = !misr then incr n_ok else mismatch cp cp.Tape.cyc !misr
   | _ -> ());
  { covered = !covered; n_cp = List.length t.Tape.cps; n_cp_ok = !n_ok; cp_bad = !cp_bad; ref_checked = !ref_checked;
    ref_bad = !ref_bad; first_ref_bad = !first_ref; stop = !stop; ending_text = ending_text t }

let report_lines (r : report) =
  let l = ref [] in
  let add s = l := s :: !l in
  add (sp "replay: %s" r.ending_text);
  add (sp "replay: cycles replayed: %d" r.covered);
  add (sp "replay: checkpoints in the tape: %d; compared and matching: %d" r.n_cp r.n_cp_ok);
  (match r.cp_bad with
   | Some b ->
     add (sp "replay: FIRST MISMATCH: %s checkpoint of cycle %d (word %d): tape MISR 0x%08X, replay MISR 0x%08X; window (%s, %d]"
            (if b.forced then "forced" else "scheduled") b.at b.widx b.want b.got
            (match b.last_ok with Some c -> string_of_int c | None -> "origin") b.at)
   | None -> ());
  if r.ref_checked > 0 then begin
    add (sp "replay: per-cycle compare with the reference trace: %d cycles, %d mismatches" r.ref_checked r.ref_bad);
    match r.first_ref_bad with
    | Some b ->
      add (sp "replay: first differing cycle %d, %s: reference Q 0x%012X, replay Q 0x%012X" b.cycle
             (if b.bit >= 0 then Q.bit_name b.bit else "?") b.want_q b.got_q)
    | None -> ()
  end;
  (match r.stop with Some m -> add ("replay: STOPPED: " ^ m) | None -> ());
  let clean = r.cp_bad = None && r.ref_bad = 0 && r.stop = None && r.n_cp_ok = r.n_cp in
  add (if clean then sp "replay: RESULT 0 mismatches (%d checkpoints, %d cycles compared)" r.n_cp r.ref_checked
       else "replay: RESULT MISMATCH");
  List.rev !l
