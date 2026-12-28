(* Converters to "lockstep stimulus 1" (README H.3). *)
open Modelrun_model
module R = Modelrun

let sp = Printf.sprintf

let prefix ~low = List.init low (fun _ -> { Stim.rst = Stim.Low; v = 0; op = None }) @ [ { Stim.rst = Stim.Sync; v = 0; op = None }; { Stim.rst = Stim.Sync; v = 0; op = None } ]

let md5 path = Digest.to_hex (Digest.file path)

let check_low low = if low < 1 then raise (Stim.Bad (sp "--low %d: at least one L row" low))


(* the external level of every pad sampled at edge e (modelrun's rule, tools/modelrun/modelrun.ml header):
   events before e*P; for e <= 0 the level at time 0 *)
let sampler (sc : R.script) =
  let evs = List.stable_sort (fun (a : R.pad_event) b -> compare a.R.t_ns b.R.t_ns) sc.R.pads |> Array.of_list in
  let level = ref 0 and next = ref 0 in
  let apply_until t_excl =
    while !next < Array.length evs && evs.(!next).R.t_ns < t_excl do
      let e = evs.(!next) in
      level := if e.R.level = 1 then !level lor (1 lsl e.R.pad) else !level land lnot (1 lsl e.R.pad);
      incr next
    done
  in
  (* edges are asked for in increasing order *)
  fun e ->
    if e <= 0 then apply_until 1 (* the events at time 0 *) else apply_until (e * sc.R.period_ns);
    !level

let of_modelrun ?(build = Stim.w4w5_build) ?(low = 1) path =
  check_low low;
  let sc = R.parse_file path in
  let n = sc.R.cycles in
  let ops = Array.make n None in
  List.iter (fun (o : R.timed_op) -> ops.(o.R.cycle) <- Some o.R.op) sc.R.ops;
  let sample = sampler sc in
  let od = List.fold_left (fun m j -> m lor (1 lsl j)) 0 sc.R.od in
  (* the model of the stimulus's build closes the open-drain loop: pull(k) from the outputs of cycle k *)
  let s = Model.create ~build () in
  ignore (Model.step s ~rst:true ());
  let pull = Array.make (max n 1) 0 in
  let rows = Array.make n { Stim.rst = Stim.Run; v = 0; op = None } in
  for c = 0 to n - 1 do
    let ext = sample (c - 1) in
    let v = if c < 2 then 0 else ext land lnot (pull.(c - 2) land od) in
    let o = Model.step s ~v ?op:ops.(c) () in
    (* pull_j(c) = uio_oe[j] AND NOT uio_out[j]; uio pad j is V bit 5 + j *)
    pull.(c) <- ((o.Model.uio_oe land lnot o.Model.uio_out) land 0xFF) lsl 5;
    rows.(c) <- { Stim.rst = Stim.Run; v; op = ops.(c) }
  done;
  let rows = Array.to_list rows in
  let t =
    { Stim.sources =
        [ sp "lockstep convert modelrun %s md5 %s" path (md5 path); sp "V(c) by modelrun's pad rule, V(0) = V(1) = 0 (RD-74)%s" (if od <> 0 then ", open-drain loop closed over the stimulus build" else "") ];
      period = sc.R.period_ns;
      build;
      rows = Array.of_list (prefix ~low @ rows);
      dout_preset = None }
  in
  Stim.check t;
  t

let modelrun_v path =
  let sc = R.parse_file path in
  let v = Array.make sc.R.cycles 0 in
  ignore (R.run ~on_cycle:(fun c x _ -> if c >= 0 && c < Array.length v then v.(c) <- x) sc);
  v

let of_ditto ?(build = Stim.w4w5_build) ?(low = 1) ?(check_q = true) path =
  check_low low;
  let tr = Ditto.Trace.read path in
  let rows = tr.Ditto.Trace.rows in
  let n = Array.length rows in
  if n >= 1 && rows.(0).Ditto.Trace.v <> 0 then raise (Stim.Bad "ditto trace: V(0) must be 0 (cycle R, RD-74)");
  if n >= 2 && rows.(1).Ditto.Trace.v <> 0 then raise (Stim.Bad "ditto trace: V(1) must be 0 (cycle R+1, RD-74)");
  if check_q then begin
    let s = Model.create ~build () in
    ignore (Model.step s ~rst:true ());
    Array.iteri
      (fun c (r : Ditto.Trace.row) ->
         let osel = Array.copy s.Model.osel_uo in
         let o = Model.step s ~v:r.Ditto.Trace.v ?op:r.Ditto.Trace.op () in
         let q = Ditto.Q.form ~osel_uo:osel o in
         if q <> r.Ditto.Trace.q then
           raise (Stim.Bad (sp "ditto trace cycle %d: Q of the model (build %s) is 0x%X, the trace has 0x%X" c (Stim.build_to_string build) q r.Ditto.Trace.q)))
      rows
  end;
  let t =
    { Stim.sources =
        [ sp "lockstep convert ditto %s md5 %s" path (md5 path); (if check_q then "Q of every cycle checked against the model" else "Q not checked (--no-check-q)") ];
      period = tr.Ditto.Trace.period_ns;
      build;
      rows = Array.of_list (prefix ~low @ Array.to_list (Array.map (fun (r : Ditto.Trace.row) -> { Stim.rst = Stim.Run; v = r.Ditto.Trace.v; op = r.Ditto.Trace.op }) rows));
      dout_preset = None }
  in
  Stim.check t;
  t

module Builder = struct
  type b = {
    period : int;
    build : Model.build;
    sources : string list;
    dout_preset : int option;
    mutable rows : Stim.row list;
    mutable counter : int option;
  }

  let create ?(period = 20) ?(build = Stim.w4w5_build) ?(sources = []) ?dout_preset () = { period; build; sources; dout_preset; rows = []; counter = None }
  let push b r = b.rows <- r :: b.rows

  let reset ?(low = 1) b =
    if low < 1 then invalid_arg "Builder.reset: low >= 1";
    List.iter (push b) (prefix ~low);
    b.counter <- Some 0

  let cycle ?(v = 0) ?op b =
    push b { Stim.rst = Stim.Run; v; op };
    b.counter <- Option.map succ b.counter

  let idle b n = for _ = 1 to n do cycle b done
  let counter b = b.counter

  let goto b c =
    match b.counter with
    | None -> invalid_arg "Builder.goto before the first reset"
    | Some k when k > c -> invalid_arg (sp "Builder.goto %d: the counter is already %d" c k)
    | Some k -> idle b (c - k)

  let wprog core pc w = { Model.typ = 0; addr = (core lsl 8) lor pc; data = w }
  let wcfg u a d = { Model.typ = 1; addr = (u lsl 8) lor a; data = d }
  let ctrl u sub = { Model.typ = 2; addr = (u lsl 8) lor sub; data = 0 }
  let push_op u w = { Model.typ = 3; addr = u lsl 8; data = w }
  let pop u = { Model.typ = 4; addr = u lsl 8; data = 0 }
  let wevt ~set ~clr = { Model.typ = 5; addr = 0; data = (clr lsl 8) lor set }
  let wreg u i d = { Model.typ = 6; addr = (u lsl 8) lor i; data = d }
  let clear_latch = { Model.typ = 2; addr = 0x301; data = 0 }

  let to_stim b =
    let t = { Stim.sources = (if b.sources = [] then [ "Lockstep.Conv.Builder" ] else b.sources); period = b.period; build = b.build; rows = Array.of_list (List.rev b.rows);
              dout_preset = b.dout_preset } in
    Stim.check t;
    t

  let push = push_op
end
