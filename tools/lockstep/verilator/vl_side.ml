(* The Verilator RTL side (tools/lockstep/README.md section H.11; docs/plans/w4-j/README.md 1, 4; W4-J, role 乙,
   2026-11-22). The design runs in the bench DIR/sim (tools/lockstep/verilator/bench/bench.cpp), a child process
   driven over a pipe with the line protocol described at the top of bench.cpp; this module presents it as a
   Lockstep.Rtl.t with the semantics of the cyclesim side (tools/lockstep/cyclesim/cs_side.ml): inputs bound by the
   mapping's input rows (a name that is no input port is not driven), names read by their Verilog names, power-up
   values of the SRAM arrays and DOUT registers from the cyclesim side's generator, an asynchronous reset before the
   first row of every reset block. Every name the mapping reads is registered with the bench when the side is
   created, so that its values come with the replies to apply and edge. *)
module L = Lockstep

let sp = Printf.sprintf

let macro_inst n = sp "prog_sram_%d.i_SRAM_1P_behavioral_bm_bist" n
let dout_name n = macro_inst n ^ ".dr_r"
let mem_name n = macro_inst n ^ ".memory"

let renames =
  List.concat_map
    (fun n -> [ (sp "prog_sram_%d_standin_dout" n, dout_name n); (sp "prog_sram_%d_standin_mem" n, mem_name n) ])
    [ 0; 1; 2 ]

let rn s = match List.assoc_opt s renames with Some x -> x | None -> s

let default_mapping =
  let m = L.Mapping.default in
  let src = function
    | L.Mapping.Node n -> L.Mapping.Node (rn n)
    | L.Mapping.Signed n -> L.Mapping.Signed (rn n)
    | L.Mapping.Cpl (n, i) -> L.Mapping.Cpl (rn n, i)
    | L.Mapping.Acc_as_r n -> L.Mapping.Acc_as_r (rn n)
    | L.Mapping.Fifo (a, b) -> L.Mapping.Fifo (rn a, rn b)
    | L.Mapping.Const0 -> L.Mapping.Const0
    | L.Mapping.Derive l -> L.Mapping.Derive l  (* W7-R4M: terms name items, not nodes *)
  in
  { m with
    L.Mapping.rows = List.map (fun (i, s) -> (i, src s)) m.L.Mapping.rows;
    internal = List.map (fun (n, r) -> (rn n, r)) m.L.Mapping.internal }

let words l =
  List.filter (fun s -> s <> "") (String.split_on_char ' ' (String.map (fun c -> if c = '\t' || c = '\r' then ' ' else c) l))

let read_lines f =
  match open_in f with
  | exception Sys_error _ -> []
  | ic ->
    let rec go acc = match input_line ic with l -> go (l :: acc) | exception End_of_file -> close_in ic; List.rev acc in
    go []

let design ~dir =
  List.filter_map
    (fun l -> match words l with k :: v -> Some (k, String.concat " " v) | [] -> None)
    (read_lines (Filename.concat dir "design.txt"))

let variant ~dir = match List.assoc_opt "variant" (design ~dir) with Some v -> v | None -> "good"
let label ~dir = match List.assoc_opt "label" (design ~dir) with Some v -> v | None -> Filename.basename dir

type slot = { idx : int; width : int; mem : bool; size : int }

let short l = if String.length l > 80 then String.sub l 0 80 ^ "..." else l

(* README H.11 "Reply bound and the end of the bench" (W4-J fix round, 2026-11-22; main-session ruling 61 (a), role
   丁's case VL18): the bound B of every reply and of the acceptance of every request, LOCKSTEP_VL_REPLY_S (a positive
   decimal number of seconds), default 60 *)
let reply_bound () =
  match Sys.getenv_opt "LOCKSTEP_VL_REPLY_S" with
  | None | Some "" -> 60.0
  | Some v ->
    let n = String.length v in
    let digits_dot = String.for_all (fun c -> (c >= '0' && c <= '9') || c = '.') v in
    let dots = List.length (String.split_on_char '.' v) - 1 in
    (match float_of_string_opt v with
     | Some x when digits_dot && dots <= 1 && v.[0] <> '.' && v.[n - 1] <> '.' && x > 0.0 && Float.is_finite x -> x
     | _ -> failwith (sp "LOCKSTEP_VL_REPLY_S=%s: not a positive decimal number of seconds (README H.11)" v))

(* the bench process: the leader of a new session (its process group is its pid), the request channel on its standard
   input, the reply channel on its standard output; [live]: not yet ended and reaped *)
type proc = {
  pid : int;
  req : Unix.file_descr;
  rep : Unix.file_descr;
  mutable live : bool;
  mutable req_open : bool;
  buf : Buffer.t;
}

let rec restart f = try f () with Unix.Unix_error (Unix.EINTR, _, _) -> restart f

let spawn exe args =
  let req_r, req_w = Unix.pipe ~cloexec:true () in
  let rep_r, rep_w = Unix.pipe ~cloexec:true () in
  match Unix.fork () with
  | 0 -> (
      try
        ignore (Unix.setsid ());
        Unix.dup2 ~cloexec:false req_r Unix.stdin;
        Unix.dup2 ~cloexec:false rep_w Unix.stdout;
        Unix.execv exe args
      with _ -> Unix._exit 127)
  | pid ->
    Unix.close req_r;
    Unix.close rep_w;
    Unix.set_nonblock req_w;
    { pid; req = req_w; rep = rep_r; live = true; req_open = true; buf = Buffer.create 65536 }

let close_req p = if p.req_open then begin p.req_open <- false; try Unix.close p.req with Unix.Unix_error _ -> () end

(* SIGKILL to the bench's process group (and to the bench, should it not lead one yet), then reap it *)
let kill_reap p =
  if p.live then begin
    p.live <- false;
    (try Unix.kill (- p.pid) Sys.sigkill with Unix.Unix_error _ -> ()); (* VL-KILL *)
    (try Unix.kill p.pid Sys.sigkill with Unix.Unix_error _ -> ()); (* VL-KILL *)
    (try ignore (restart (fun () -> Unix.waitpid [] p.pid)) with Unix.Unix_error _ -> ());
    close_req p;
    (try Unix.close p.rep with Unix.Unix_error _ -> ())
  end

(* the normal end: close the request channel (the bench ends on end of input), wait up to 5 s, else kill; reap *)
let finish p =
  if p.live then begin
    close_req p;
    let t_end = Unix.gettimeofday () +. 5.0 in
    let rec wait () =
      match Unix.waitpid [ Unix.WNOHANG ] p.pid with
      | 0, _ -> if Unix.gettimeofday () < t_end then (Unix.sleepf 0.01; wait ()) else false
      | _ -> true
      | exception Unix.Unix_error (Unix.EINTR, _, _) -> wait ()
      | exception Unix.Unix_error _ -> true
    in
    if wait () then begin
      p.live <- false;
      try Unix.close p.rep with Unix.Unix_error _ -> ()
    end
    else kill_reap p
  end

(* one reply line, complete before [deadline] (Unix time) *)
let read_line p ~deadline ~on_timeout ~on_eof =
  let chunk = Bytes.create 65536 in
  let rec go () =
    let s = Buffer.contents p.buf in
    match String.index_opt s '\n' with
    | Some i ->
      Buffer.clear p.buf;
      Buffer.add_string p.buf (String.sub s (i + 1) (String.length s - i - 1));
      String.sub s 0 i
    | None -> (
        let left = deadline -. Unix.gettimeofday () in
        if left <= 0.0 then on_timeout ()
        else
          match restart (fun () -> Unix.select [ p.rep ] [] [] left) with
          | [], _, _ -> go ()
          | _ -> (
              match restart (fun () -> Unix.read p.rep chunk 0 (Bytes.length chunk)) with
              | 0 -> on_eof ()
              | k -> Buffer.add_subbytes p.buf chunk 0 k; go ()
              | exception Unix.Unix_error _ -> on_eof ()))
  in
  go ()

(* the whole of [s] accepted by the request channel before [deadline] *)
let write_all p ~deadline ~on_timeout ~on_closed s =
  let b = Bytes.of_string s in
  let n = Bytes.length b in
  let off = ref 0 in
  while !off < n do
    let left = deadline -. Unix.gettimeofday () in
    if left <= 0.0 then on_timeout ()
    else
      match restart (fun () -> Unix.select [] [ p.req ] [] left) with
      | _, [], _ -> ()
      | _ -> (
          match Unix.single_write p.req b !off (n - !off) with
          | k -> off := !off + k
          | exception Unix.Unix_error ((Unix.EAGAIN | Unix.EWOULDBLOCK | Unix.EINTR), _, _) -> ()
          | exception Unix.Unix_error (e, _, _) -> on_closed (Unix.error_message e))
  done

let create ?(seed = 1) ?x_seed ?dout_preset ~dir ~(mapping : L.Mapping.t) () : L.Rtl.t =
  (* a bench that died must give an exception (RESULT ERROR), not a SIGPIPE that kills lockstep.exe silently *)
  Sys.set_signal Sys.sigpipe Sys.Signal_ignore;
  let exe = Filename.concat dir "sim" in
  if not (Sys.file_exists exe) then failwith (sp "no bench %s" exe);
  let bound = reply_bound () in
  let plus =
    match x_seed with
    | None -> [ "+verilator+rand+reset+0" ]
    | Some n -> [ "+verilator+rand+reset+2"; sp "+verilator+seed+%d" n ]
  in
  let p = spawn exe (Array.of_list (exe :: plus)) in
  let t_start = Unix.gettimeofday () in
  at_exit (fun () -> finish p);
  (* every failure of the bench: kill and reap it, then raise (README H.11) *)
  let fail fmt = Printf.ksprintf (fun m -> kill_reap p; failwith m) fmt in
  let record =
    match Sys.getenv_opt "LOCKSTEP_VL_RECORD" with
    | Some f when f <> "" ->
      let r = open_out f in
      at_exit (fun () -> close_out_noerr r);
      Some r
    | _ -> None
  in
  let send l =
    write_all p ~deadline:(Unix.gettimeofday () +. bound) (l ^ "\n")
      ~on_timeout:(fun () -> fail "the Verilator bench %s did not accept request %s within %g s (README H.11 reply bound)" exe (short l) bound)
      ~on_closed:(fun e -> fail "the Verilator bench %s: its request channel is closed (request %s: %s)" exe (short l) e);
    match record with
    | Some r when l <> "" && (l.[0] = 'A' || l.[0] = 'C') -> output_string r l; output_char r '\n'
    | _ -> ()
  in
  let recv l =
    read_line p ~deadline:(Unix.gettimeofday () +. bound)
      ~on_timeout:(fun () ->
          fail "the Verilator bench %s did not answer within %g s (request %s; README H.11 reply bound, LOCKSTEP_VL_REPLY_S)" exe bound (short l))
      ~on_eof:(fun () -> fail "the Verilator bench %s ended (request %s; its messages are on standard error)" exe (short l))
  in
  let ask l =
    send l;
    let r = recv l in
    if String.length r >= 1 && r.[0] = 'E' then fail "the Verilator bench: %s (request %s)" r (short l);
    r
  in
  (match
     read_line p ~deadline:(t_start +. bound)
       ~on_timeout:(fun () -> fail "the Verilator bench %s did not answer READY within %g s of its start (README H.11 reply bound)" exe bound)
       ~on_eof:(fun () -> fail "the Verilator bench %s ended before READY (its messages are on standard error)" exe)
   with
   | "READY" -> ()
   | r -> fail "the Verilator bench %s did not start: its first line is %S, not READY" exe (short r));
  let ports =
    List.filter_map
      (fun l -> match words l with [ k; n; w ] when k = "in" || k = "out" -> Some (k, n, int_of_string w) | _ -> None)
      (read_lines (Filename.concat dir "ports.txt"))
  in
  let in_ports = List.filter_map (fun (k, n, _) -> if k = "in" then Some n else None) ports in
  let port_width n = List.find_map (fun (_, m, w) -> if m = n then Some w else None) ports in
  let tbl : (string, slot option) Hashtbl.t = Hashtbl.create 1024 in
  let nslots = ref 0 in
  let lookup name =
    match Hashtbl.find_opt tbl name with
    | Some r -> r
    | None ->
      let r =
        if name = "" || String.contains name ' ' || String.contains name '\n' then None
        else
          let mem = String.ends_with ~suffix:".memory" name in
          match words (ask ((if mem then "Y " else "N ") ^ name)) with
          | [ "W"; "-" ] -> None
          | [ "W"; w ] when not mem ->
            let s = { idx = !nslots; width = int_of_string w; mem = false; size = 0 } in
            incr nslots; Some s
          | [ "W"; w; z ] when mem ->
            let s = { idx = !nslots; width = int_of_string w; mem = true; size = int_of_string z } in
            incr nslots; Some s
          | r -> fail "the Verilator bench: reply %S to the lookup of %s" (String.concat " " r) name
      in
      Hashtbl.replace tbl name r;
      r
  in
  let hex h = int_of_string_opt ("0x" ^ h) in
  let pre = ref [||] and post = ref [||] in
  let have_pre = ref false and have_post = ref false in
  let parse tag r =
    match words r with
    | t :: vs when t = tag -> Array.of_list vs
    | _ -> fail "the Verilator bench: reply %S, want %s ..." (short r) tag
  in
  let current s = match words (ask (sp "G %d" s.idx)) with [ "V"; h ] -> hex h | _ -> None in
  let value arr have name =
    match lookup name with
    | None -> None
    | Some s when s.mem -> None
    | Some s -> if have && s.idx < Array.length arr then hex arr.(s.idx) else current s
  in
  let read_pre name = value !pre !have_pre name in
  let read_post name = value !post !have_post name in
  let reg_array_regs m =
    let rec go s acc =
      let r = L.Mapping.reg_array_name m s in
      if lookup r <> None then go (s + 1) (r :: acc) else List.rev acc
    in
    go 0 []
  in
  (* every port and every name the mapping reads, registered now (in this order) *)
  List.iter (fun (_, n, _) -> ignore (lookup n)) ports;
  let mapping_names =
    List.concat_map
      (fun (_, src) ->
         List.concat_map (fun n -> if L.Mapping.reg_array n <> None then reg_array_regs n else [ n ]) (L.Mapping.nodes src))
      mapping.L.Mapping.rows
    @ List.map fst mapping.L.Mapping.internal
  in
  List.iter (fun n -> ignore (lookup n)) mapping_names;
  let macro_names = List.concat_map (fun n -> [ dout_name n; mem_name n ]) [ 0; 1; 2 ] in
  List.iter (fun n -> ignore (lookup n)) macro_names;
  (* registers (README H.11): the design's (DIR/regs.txt), one named by the mapping through an alias listed under
     the alias, plus the macro models' DOUT registers and arrays *)
  let regs =
    List.filter_map (fun l -> match words l with [ n; _ ] -> Some n | _ -> None) (read_lines (Filename.concat dir "regs.txt"))
  in
  let alias = Hashtbl.create 1024 in
  List.iter (fun l -> match words l with [ a; r ] -> Hashtbl.add alias r a | _ -> ()) (read_lines (Filename.concat dir "aliases.txt"));
  let mset = Hashtbl.create 1024 in
  List.iter (fun n -> Hashtbl.replace mset n ()) mapping_names;
  let registers =
    List.sort_uniq compare
      (List.map
         (fun r ->
            if Hashtbl.mem mset r then r
            else match List.find_opt (fun a -> Hashtbl.mem mset a) (Hashtbl.find_all alias r) with Some a -> a | None -> r)
         regs
       @ List.filter (fun n -> lookup n <> None) macro_names)
  in
  (* power-up (README H.11): the cyclesim side's generator and order *)
  let rng = Random.State.make [| seed |] in
  List.iter
    (fun n ->
       match lookup (mem_name n) with
       | Some s when s.mem ->
         for a = 0 to s.size - 1 do ignore (ask (sp "F %d %d %d" s.idx a (Random.State.int rng 0x10000))) done
       | _ -> ())
    [ 0; 1; 2 ];
  List.iter
    (fun n ->
       match lookup (dout_name n) with
       | Some s when not s.mem ->
         let v = match dout_preset with Some d -> d | None -> Random.State.int rng 0x10000 in
         ignore (ask (sp "S %d %d" s.idx v))
       | _ -> ())
    [ 0; 1; 2 ];
  ignore (ask "T");
  let inp = mapping.L.Mapping.inputs in
  let assigns = Buffer.create 256 in
  let set name v =
    if List.mem name in_ports then begin
      let v = match port_width name with Some w when w < 62 -> v land ((1 lsl w) - 1) | _ -> v in
      Buffer.add_string assigns (sp " %s=%d" name v)
    end
  in
  let apply ~row:_ ~rst ~first ~m ~op =
    Buffer.clear assigns;
    Option.iter (fun n -> set n (if rst = L.Stim.Run then 1 else 0)) inp.L.Mapping.rst_sync_n;
    Option.iter (fun n -> set n m) inp.L.Mapping.m;
    (match inp.L.Mapping.op with
     | Some (v, t, a, d) -> (
         match op with
         | Some (o : Modelrun_model.Model.op) ->
           set v 1; set t o.Modelrun_model.Model.typ; set a o.Modelrun_model.Model.addr; set d o.Modelrun_model.Model.data
         | None -> set v 0; set t 0; set a 0; set d 0)
     | None -> ());
    List.iter (fun n -> set n 0) inp.L.Mapping.zeros;
    pre := parse "P" (ask (sp "A %d%s" (if first then 1 else 0) (Buffer.contents assigns)));
    have_pre := true;
    have_post := false
  in
  let edge () =
    post := parse "Q" (ask "C");
    have_post := true
  in
  let read_mem n a =
    if L.Mapping.reg_array n <> None then (if a < 0 then None else read_post (L.Mapping.reg_array_name n a))
    else
      match lookup n with
      | Some s when s.mem && a >= 0 && a < s.size -> (match words (ask (sp "M %d %d" s.idx a)) with [ "V"; h ] -> hex h | _ -> None)
      | _ -> None
  in
  let mem_size n =
    if L.Mapping.reg_array n <> None then (match List.length (reg_array_regs n) with 0 -> None | k -> Some k)
    else match lookup n with Some s when s.mem -> Some s.size | _ -> None
  in
  { L.Rtl.side = "verilator";
    registers;
    input_ports = in_ports;
    resolves = (fun n -> lookup n <> None);
    width = (fun n -> match lookup n with Some s -> Some s.width | None -> None);
    apply;
    read_pre;
    edge;
    read_post;
    read_mem;
    mem_size }
