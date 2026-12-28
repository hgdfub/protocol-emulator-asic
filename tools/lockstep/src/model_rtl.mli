(** The model-as-RTL adapter (README H.6): a second model instance presented under the RTL names of a mapping
    (each row's inverse). Don't-care port fields, DOUT in its window and FIFO storage outside the count hold
    garbage from [seed]. *)
open Modelrun_model

val create : ?seed:int -> build:Model.build -> mapping:Mapping.t -> unit -> Rtl.t
