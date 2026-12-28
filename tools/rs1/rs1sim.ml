(* rs1sim: the RS-1 runner of W3-R (isa 8.16; docs/plans/2026-11-14-rs1-counts.md). README.txt has the overview.

   rs1sim classify HEX            one line per word of HEX: "ADDR WORD CLASS KIND" (hw/isa decode; CLASS ILLEGAL
                                  when no class matches)
   rs1sim run JOBS OUT            run every job of JOBS, write the results to OUT

   JOBS: one job per line ('#' comments, blank lines ignored):
     job ID SCRIPT [perturb=PAD:K1:K2:OP]... [vpad=PAD] [pads] [fullexport] [xcheck] [dump=PATH]
   SCRIPT is a tools/modelrun script (modelrun.ml has the format); a relative path is taken from the JOBS
   directory. The script's pad events are the FREE external inputs; every pad event must lie on an edge
   (t = k * period).

   THE LOOP (closed, both modes). Time convention of tools/modelrun: edge c at c*P ns; the first synchronizer
   stage samples at edge e the pad level just before e*P; V(c) is the sample of edge c-1. The pad level sampled
   at edge k+1, written padS(k), is the level of cycle k: for uio pad j it is uio_out[j] where uio_oe[j] = 1 in
   cycle k (push-pull drive, or the open-drain pull-down whose uio_out is 0, isa 9.6), else the free input just
   before (k+1)*P; for ui_in pads it is the free input. So V(c) = padS(c-2) for c >= 2, and V(0) = V(1) = the
   free inputs at time 0 (the chip drives nothing in the scrub). This is the wired-AND of an open-drain pad with
   its pull-up and the external device, which tools/modelrun (open loop) does not form. A SHADOW core drives
   nothing (F-PASSIVE (b)), so for a SHADOW run the loop gives V(c) = script pad level of cycle c-2: exactly
   what tools/modelrun gives (xcheck compares the two).

   PERTURB applies to the script's pad PAD (0-4 ui_in, 5-12 uio) in PAD-CYCLE terms: for k in K1..K2 the level
   of cycle k becomes 0 (OP set0), 1 (set1) or the inverse (inv). The caller converts a V-domain change on
   cycles a..b to K1 = a-2, K2 = b-2 (V is the pad two cycles later); vpad=PAD prints the V the model saw on
   that pad so that the caller can check the conversion.

   OUT, per job:
     @job ID
     runs A B ...           cycles in which core0 runs (processed cycles, isa 8.1.3), as inclusive intervals
     lat C OUT OE OD        core0's vpin latches out, oe and VPIN_OD as held in cycle C: at cycle 0 and at
                            every change (model events are computed from these, isa 8.4.1-8.4.2)
     div C KIND VPIN ERR CODE EXP OBS   every divergence event of cycle C (outputs.events, latch order)
     pad C BITS             (pads) padS(C) at cycle 0 and at every change, 13 bits, bit i = pad i
     v C L                  (vpad) V(C) of pad PAD at cycle 0 and at every change
     pc C PC                (pctrace=M) core0's PC at every change, the first M changes (diagnostics)
     cfgviol C WHAT         a dynamic violation of isa 8.16.2 item 2 (FOLLOW_EN or LEARN set; LISTEN active;
                            crossbar, VPIN_IN, VPIN_OD, LISTEN_CTL, SHADOW_A or SHADOW_EL changed while core0
                            runs)
     passive C OE           a cycle in which a SHADOW core0 has uio_oe set on a pad it selects (F-PASSIVE (b))
     warns N                number of model warnings
     x NAME VALUE           the state export (Model.export of the final state): LATCH.* and DIVCNT, or every
                            field with fullexport
     xcheck ok | xcheck mismatch WHAT   (xcheck) the same script through Modelrun.run: events and final export
     @end ID
   A job that fails (script error, Not_modelled, invalid outputs) prints "@error ID MESSAGE" instead. *)

open Modelrun_model
module M = Model
module R = Modelrun
module E = Protoemu_isa.Encoding

let sp = Printf.sprintf

(* ---------------------------------------------------------------- classify *)

let classify path =
  let ws = R.read_words 0 path in
  List.iteri
    (fun a w ->
       match E.decode ~tw:8 w with
       | None -> Printf.printf "%d 0x%04X ILLEGAL -\n" a w
       | Some (c, _) ->
         Printf.printf "%d 0x%04X %s %s\n" a w c.E.name (match c.E.kind with E.Used -> "used" | E.Reserved -> "reserved"))
    ws

(* ---------------------------------------------------------------- perturbation of a pad's events *)

exception Job_error of string

let perturb_pads (sc : R.script) (pad, k1, k2, op) =
  let p = sc.R.period_ns and n = sc.R.cycles in
  if pad < 0 || pad > 12 then raise (Job_error (sp "perturb: pad %d" pad));
  if k1 > k2 || k1 < 0 || k2 >= n then raise (Job_error (sp "perturb: cycles %d..%d outside 0..%d" k1 k2 (n - 1)));
  let mine, others = List.partition (fun (e : R.pad_event) -> e.R.pad = pad) sc.R.pads in
  let lv = Array.make n 0 in
  let cur = ref 0 and rest = ref mine in
  for k = 0 to n - 1 do
    let rec take () =
      match !rest with
      | (e : R.pad_event) :: tl when e.R.t_ns <= k * p ->
        if e.R.t_ns mod p <> 0 then raise (Job_error (sp "perturb: pad %d event at %d ns is not on an edge" pad e.R.t_ns));
        cur := e.R.level; rest := tl; take ()
      | _ -> ()
    in
    take ();
    lv.(k) <- !cur
  done;
  for k = k1 to k2 do
    lv.(k) <- (match op with "set0" -> 0 | "set1" -> 1 | "inv" -> 1 - lv.(k) | o -> raise (Job_error ("perturb: op " ^ o)))
  done;
  let evs = ref [ { R.t_ns = 0; pad; level = lv.(0) } ] in
  for k = 1 to n - 1 do if lv.(k) <> lv.(k - 1) then evs := { R.t_ns = k * p; pad; level = lv.(k) } :: !evs done;
  let pads = List.stable_sort (fun (a : R.pad_event) b -> compare (a.R.t_ns, a.R.pad) (b.R.t_ns, b.R.pad)) (List.rev_append !evs others) in
  { sc with R.pads }

(* the script text of a parsed script (for dump=PATH): ops by their parsed text, pads as events *)
let script_text (sc : R.script) =
  let b = Buffer.create 65536 in
  Buffer.add_string b (sp "period %d\nrun %d\n" sc.R.period_ns sc.R.cycles);
  List.iter (fun (o : R.timed_op) -> Buffer.add_string b (sp "op %d %s\n" o.R.cycle o.R.text)) sc.R.ops;
  List.iter (fun (e : R.pad_event) -> Buffer.add_string b (sp "pad %d %s %d\n" e.R.t_ns R.pad_names.(e.R.pad) e.R.level)) sc.R.pads;
  Buffer.contents b

(* ---------------------------------------------------------------- the loop *)

type ev = { c : int; kind : int; vpin : int; err : int; code : int; exp : int; obs : int }

let ev_of c (e : M.latch) = { c; kind = e.M.kind; vpin = e.M.lvpin; err = e.M.err; code = e.M.code; exp = e.M.expected; obs = e.M.observed }

let ev_line e = sp "div %d %d %d %d %d %d %d" e.c e.kind e.vpin e.err e.code e.exp e.obs

let bits_of arr = let acc = ref 0 in Array.iteri (fun i b -> acc := !acc lor (b lsl i)) arr; !acc

(* the observation-path registers of isa 8.12.1 R0 that must not change while core0 runs *)
let r0_regs (s : M.t) =
  let c0 = s.M.cores.(0) in
  [ "VPIN_IN", c0.M.cfg.(0x11); "VPIN_OD", c0.M.cfg.(0x12); "SHADOW_A", c0.M.cfg.(0x18); "SHADOW_EL", c0.M.cfg.(0x19);
    "OSEL_UIO", Array.fold_left (fun a x -> (a * 16) + x) 0 s.M.osel_uio;
    "OSEL_UO", Array.fold_left (fun a x -> (a * 32) + x) 0 s.M.osel_uo;
    "LISTEN_EN", (if s.M.listen_en then 1 else 0) ]

let sim ~out ~pads_out ~vpad ?(pctrace = 0) (sc : R.script) =
  let p = sc.R.period_ns and n = sc.R.cycles in
  let evs = Array.of_list sc.R.pads in
  let nev = Array.length evs in
  Array.iter (fun (e : R.pad_event) -> if e.R.t_ns mod p <> 0 then raise (Job_error (sp "pad %s event at %d ns is not on an edge" R.pad_names.(e.R.pad) e.R.t_ns))) evs;
  let lvl = Array.make R.n_pads 0 and se = ref 0 in
  let ext_before e =
    let limit = if e <= 0 then 1 else e * p in
    while !se < nev && evs.(!se).R.t_ns < limit do lvl.(evs.(!se).R.pad) <- evs.(!se).R.level; incr se done;
    bits_of lvl
  in
  let ops = Array.of_list sc.R.ops and opi = ref 0 in
  let s = M.create () in
  ignore (M.step s ~rst:true ());
  let v0 = ext_before 0 in
  let pads = Array.make n 0 in
  let runs = ref [] and run_start = ref (-1) in
  let last_lat = ref (-1, -1, -1) and last_pad = ref (-1) and last_v = ref (-1) in
  let divs = ref [] and nwarn = ref 0 in
  let r0_prev = ref None in
  let last_pc = ref (-1) and npc = ref 0 in
  let line l = Buffer.add_string out l; Buffer.add_char out '\n' in
  for c = 0 to n - 1 do
    let v = if c < 2 then v0 else pads.(c - 2) in
    let c0 = s.M.cores.(0) in
    let lat = (c0.M.out, c0.M.oe, c0.M.cfg.(0x12)) in
    let listen_c = s.M.listen_en && (v lsr 4) land 1 = 1 in
    if lat <> !last_lat then begin
      let o, e, d = lat in line (sp "lat %d %d %d %d" c o e d); last_lat := lat
    end;
    (match vpad with
     | Some j -> let b = (v lsr j) land 1 in if b <> !last_v then begin line (sp "v %d %d" c b); last_v := b end
     | None -> ());
    if !npc < pctrace && c0.M.pc <> !last_pc then begin line (sp "pc %d %d" c c0.M.pc); last_pc := c0.M.pc; incr npc end;
    let op = if !opi < Array.length ops && ops.(!opi).R.cycle = c then begin incr opi; Some ops.(!opi - 1).R.op end else None in
    let o = try M.step s ~v ?op () with M.Not_modelled m -> raise (Job_error (sp "cycle %d: Not_modelled (%s)" c m)) in
    if not o.M.valid then raise (Job_error (sp "cycle %d: model outputs invalid (%s)" c (Option.value s.M.stopped ~default:"")));
    nwarn := !nwarn + List.length o.M.warn;
    let running = not o.M.mons.(0).M.halted_c in
    if running && !run_start < 0 then run_start := c;
    if (not running) && !run_start >= 0 then begin runs := (!run_start, c - 1) :: !runs; run_start := -1 end;
    List.iter (fun e -> divs := ev_of c e :: !divs) o.M.events;
    (* dynamic checks of isa 8.16.2 item 2, on the state held in cycle c+1 *)
    let c0n = s.M.cores.(0) in
    if (c0n.M.cfg.(0x06) lsr 1) land 1 = 1 then line (sp "cfgviol %d FOLLOW_EN" c);
    if (c0n.M.cfg.(0x18) lsr 4) land 1 = 1 then line (sp "cfgviol %d LEARN" c);
    if listen_c then line (sp "cfgviol %d LISTEN_active" c);
    let r0 = r0_regs s in
    (if running then
       match !r0_prev with
       | Some prev -> List.iter2 (fun (nm, a) (_, b) -> if a <> b then line (sp "cfgviol %d %s_written_while_running" c nm)) prev r0
       | None -> ());
    r0_prev := Some r0;
    if c0.M.shadow then begin
      let mine = ref 0 in
      Array.iteri (fun j code -> if code >= 1 && code <= 4 then mine := !mine lor (1 lsl j)) s.M.osel_uio;
      if o.M.uio_oe land !mine <> 0 then line (sp "passive %d %d" c (o.M.uio_oe land !mine))
    end;
    let e1 = ext_before (c + 1) in
    let uio_ext = (e1 lsr 5) land 0xFF in
    let uio = (o.M.uio_oe land o.M.uio_out) lor (lnot o.M.uio_oe land uio_ext) land 0xFF in
    pads.(c) <- (e1 land 0x1F) lor (uio lsl 5);
    if pads_out && pads.(c) <> !last_pad then begin line (sp "pad %d %d" c pads.(c)); last_pad := pads.(c) end
  done;
  if !run_start >= 0 then runs := (!run_start, n - 1) :: !runs;
  (s, List.rev !runs, List.rev !divs, !nwarn)

let export_lines s ~full =
  List.filter_map
    (fun (name, f) ->
       if full || name = "DIVCNT" || (String.length name > 6 && String.sub name 0 6 = "LATCH.") then
         Some (match f with M.V x -> sp "x %s %d" name x | M.X -> sp "x %s X" name | M.NM -> sp "x %s NM" name)
       else None)
    (M.export s)

let xcheck (sc : R.script) (mine : ev list) (s : M.t) =
  let theirs = ref [] in
  match R.run ~on_cycle:(fun c _ o -> List.iter (fun e -> theirs := ev_of c e :: !theirs) o.M.events) sc with
  | exception R.Run_error m -> "xcheck mismatch modelrun_error " ^ m
  | r ->
    let theirs = List.rev !theirs in
    if theirs <> mine then sp "xcheck mismatch events (rs1sim %d, modelrun %d)" (List.length mine) (List.length theirs)
    else if M.export r.R.final <> M.export s then "xcheck mismatch export"
    else "xcheck ok"

(* ---------------------------------------------------------------- jobs *)

let run_job dir out toks =
  match toks with
  | "job" :: id :: script :: opts ->
    let path = if Filename.is_relative script then Filename.concat dir script else script in
    let b = Buffer.create 65536 in
    (try
       let sc = try R.parse_file path with R.Script_error m -> raise (Job_error ("script error: " ^ m)) in
       let pads_out = List.mem "pads" opts and full = List.mem "fullexport" opts and xc = List.mem "xcheck" opts in
       let vpad = ref None and dump = ref None and sc = ref sc and pctrace = ref 0 in
       List.iter
         (fun o ->
            match String.index_opt o '=' with
            | Some i ->
              let k = String.sub o 0 i and v = String.sub o (i + 1) (String.length o - i - 1) in
              (match k with
               | "perturb" ->
                 (match String.split_on_char ':' v with
                  | [ pd; k1; k2; op ] -> sc := perturb_pads !sc (int_of_string pd, int_of_string k1, int_of_string k2, op)
                  | _ -> raise (Job_error ("bad perturb " ^ v)))
               | "vpad" -> vpad := Some (int_of_string v)
               | "pctrace" -> pctrace := int_of_string v
               | "dump" -> dump := Some (if Filename.is_relative v then Filename.concat dir v else v)
               | _ -> raise (Job_error ("unknown option " ^ o)))
            | None -> if not (List.mem o [ "pads"; "fullexport"; "xcheck" ]) then raise (Job_error ("unknown option " ^ o)))
         opts;
       Option.iter (fun d -> Out_channel.with_open_bin d (fun oc -> Out_channel.output_string oc (script_text !sc))) !dump;
       let s, runs, divs, nwarn = sim ~out:b ~pads_out ~vpad:!vpad ~pctrace:!pctrace !sc in
       Buffer.add_string out (sp "@job %s\n" id);
       Buffer.add_string out ("runs" ^ String.concat "" (List.map (fun (a, z) -> sp " %d %d" a z) runs) ^ "\n");
       Buffer.add_buffer out b;
       List.iter (fun e -> Buffer.add_string out (ev_line e ^ "\n")) divs;
       Buffer.add_string out (sp "warns %d\n" nwarn);
       List.iter (fun l -> Buffer.add_string out (l ^ "\n")) (export_lines s ~full);
       if xc then Buffer.add_string out (xcheck !sc divs s ^ "\n");
       Buffer.add_string out (sp "@end %s\n" id)
     with
     | Job_error m -> Buffer.add_string out (sp "@error %s %s\n" id m)
     | Failure m -> Buffer.add_string out (sp "@error %s %s\n" id m))
  | _ -> failwith ("bad job line: " ^ String.concat " " toks)

let () =
  match List.tl (Array.to_list Sys.argv) with
  | [ "classify"; hex ] -> classify hex
  | [ "run"; jobs; outp ] ->
    let dir = Filename.dirname jobs in
    let text = In_channel.with_open_bin jobs In_channel.input_all in
    let out = Buffer.create (1 lsl 20) in
    List.iter
      (fun l ->
         let l = match String.index_opt l '#' with Some i -> String.sub l 0 i | None -> l in
         match String.split_on_char ' ' (String.trim l) |> List.filter (( <> ) "") with
         | [] -> ()
         | toks -> run_job dir out toks)
      (String.split_on_char '\n' text);
    Out_channel.with_open_bin outp (fun oc -> Out_channel.output_string oc (Buffer.contents out))
  | _ ->
    prerr_endline "usage: rs1sim classify HEX | rs1sim run JOBS OUT";
    exit 2
