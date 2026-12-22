namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Rolling a primary-career column result: age, faction variant, event.
/// (Port of career_rolling.py.)
///
/// CareerRoller builds the decision result JsonObject for a rolled/picked
/// career row. All random parts (age dice, sub-career rolls, the 2d20 event,
/// Mishima persecution, the Heretic parity check) are rolled here and stored
/// in the result so replay stays deterministic.
///
/// Convention: eventFor/rollEvent RETURN the event fields as a fresh JsonObject
/// for the caller to merge into its result builder (Python's
/// `resolved.update(CareerRoller.event_for(...))`); the only side effect on the
/// passed `resolved` is the age accumulation of EventMech.resolveMechRandom,
/// which is why `resolved` is threaded through. withEvents and pickCareerEvent
/// take a result builder, work on a fresh copy of it (Python's dict(resolved))
/// and return the finished result.
///
/// The Heretic parity check reaches heretic.py through the CareerHooks
/// late-bound hook (CareerRules.fs), which Heretic.fs registers — so this
/// module never references Heretic.fs directly and the import cycle the Python
/// package has is broken. The faction sub-career resolution is
/// CareerVariants.resolve (CareerVariants.fs, compiled before this file).
/// </summary>
module CareerRolling =

    // ------------------------------------------------------------------
    // JSON helpers
    // ------------------------------------------------------------------

    /// Merge the fields of one fresh JsonObject into a result builder.
    let private mergeInto (resolved: JsonObject) (fields: JsonObject) : unit =
        for kvp in fields do
            resolved.[kvp.Key] <- if isNull kvp.Value then null else kvp.Value.DeepClone()

    // ------------------------------------------------------------------
    // CareerRoller
    // ------------------------------------------------------------------

    /// The career event for an already-rolled 2d20, pre-resolving random mech
    /// parts against `resolved` (age dice). Shared by the primary-career roll,
    /// its event re-roll and the iconic career's post-test event. Returns the
    /// event fields as a fresh JsonObject for the caller to merge.
    /// `withHeretic` is false for a career's later events: the Heretic parity
    /// check belongs to the career phase, not to each year.
    let eventFor (rng: Random) (c: Character) (resolved: JsonObject) (evRoll: int) (withHeretic: bool) : JsonObject =
        let ev = Tables.careerEventFor evRoll (Character.eventFaction c)
        let out = JsonObject()
        out.["event_roll"] <- JsonBuild.intNode evRoll
        out.["event"] <- JsonBuild.strNode (Tables.getString "event" ev)
        out.["event_effects"] <- JsonBuild.strNode (Tables.getString "effects" ev)
        match ev.["mech"] with
        | :? JsonObject as mech when mech.Count > 0 ->
            // resolveMechRandom accumulates age dice into `resolved` and
            // returns the resolved mech stored in the result
            out.["event_mech"] <- EventMech.resolveMechRandom rng mech resolved
        | _ -> ()
        if c.faction = Some "Mishima" then
            out.["persecution_roll"] <- JsonBuild.intNode (Dice.d20 rng)
        // the Heretic parity check of the phase (heretic.career_events, via the hook)
        if withHeretic then
            mergeInto out (CareerHooks.hereticCareerEvents rng c)
        out

    /// Roll the 2d20 faction career event for a career phase. Returns the
    /// event fields as a fresh JsonObject for the caller to merge.
    ///
    /// A career event never happens twice in one lifepath: a roll whose
    /// event the character already had is rerolled until a fresh event
    /// comes up. Events are compared by their text, so the same number on
    /// a different faction's table stays allowed. The loop is bounded at
    /// 100 tries — loaded dice that keep repeating old events get their
    /// last roll accepted.
    ///
    /// `used` overrides the character's own event history (the per-year
    /// rule shares one set across a career's events); `withHeretic` is
    /// false for a career's later events (the Heretic parity check belongs
    /// to the career phase).
    let rollEvent (rng: Random) (c: Character) (resolved: JsonObject)
            (used: Set<string> option) (withHeretic: bool) : JsonObject =
        let used = used |> Option.defaultValue (Set.ofList c.usedCareerEvents)
        let mutable evRoll = Dice.d20 rng + Dice.d20 rng
        let mutable attempt = 0
        let mutable found = false
        while not found && attempt < 100 do
            let ev = Tables.careerEventFor evRoll (Character.eventFaction c)
            let eventText = Tables.getString "event" ev
            if not (Set.contains eventText used) then
                found <- true
            else
                attempt <- attempt + 1
                evRoll <- Dice.d20 rng + Dice.d20 rng
        eventFor rng c resolved evRoll withHeretic

    /// Roll `count` career events (the per-year rule: one full event per
    /// year spent in the career). The first event takes the flat result
    /// keys, as before; the rest go to "additional_events". The events of
    /// one career never repeat each other (one shared used set), and the
    /// Heretic parity check rolls once per career, with the first event.
    let rollEvents (rng: Random) (c: Character) (resolved: JsonObject) (count: int) : JsonObject =
        let used = Set.ofList c.usedCareerEvents
        let out = JsonObject()
        let additional = JsonArray()
        let mutable usedMutable = used
        for index in 0 .. (max 1 count) - 1 do
            let ev = rollEvent rng c resolved (Some usedMutable) (index = 0)
            let eventText = Tables.getString "event" ev
            usedMutable <- Set.add eventText usedMutable
            if index = 0 then
                mergeInto out ev
            else
                additional.Add(ev.DeepClone())
        if additional.Count > 0 then
            out.["additional_events"] <- additional
        out

    /// All of a result's career events as flat-key dicts: the result
    /// itself when it carries an event, plus each entry of
    /// "additional_events" (the per-year rule's later events). Order is
    /// roll order — the first entry is the career event proper.
    let eventViews (result: JsonObject) : JsonObject list =
        let first =
            match result.["event_roll"] with
            | null -> []
            | _ -> [ result ]
        let rest =
            match result.["additional_events"] with
            | :? JsonArray as arr ->
                arr
                |> Seq.choose (fun item ->
                    match item with
                    | :? JsonObject as o -> Some o
                    | _ -> None)
                |> Seq.toList
            | _ -> []
        first @ rest

    /// The choice key for one event of a result: "base" for the first,
    /// "base_2", "base_3", ... for the later ones.
    let eventChoiceName (baseName: string) (index: int) : string =
        if index = 0 then baseName else $"{baseName}_{index + 1}"

    /// Remove a result's picked event fields so a re-pick starts clean.
    /// Also clears the Heretic event flag (the Heretic's event is picked
    /// together with the career event).
    let clearPickedEvents (result: JsonObject) : unit =
        for key in [ "event_roll"; "event"; "event_effects"; "event_mech"
                     "persecution_roll"; "additional_events" ] do
            result.Remove(key) |> ignore
        CareerHooks.hereticClearEvent result

    /// Build the decision result for a rolled/picked career row: age, faction
    /// variant, event. All random parts are rolled here and stored in the
    /// result so replay stays deterministic. Works on a fresh copy of the
    /// builder and returns the finished result.
    ///
    /// Under the per-year rule (character.eventPerYear) a career rolls one
    /// full event per year spent in it: the first event keeps the flat
    /// result keys, the further events go to "additional_events". The count
    /// is snapshotted before the events' own age effects mutate it.
    let withEvents (rng: Random) (resolved: JsonObject) (c: Character) : JsonObject =
        let result = resolved.DeepClone() :?> JsonObject
        result.["age_years"] <- JsonBuild.intNode (Dice.d6 rng + 1)
        CareerVariants.resolve rng c result
        if c.free then
            // the free method: the career event is picked from its table as a
            // pending pick; age and sub-career dice roll here as usual.
            // Under the per-year rule one event is picked per year spent.
            result.["stage"] <- JsonBuild.strNode "event"
            if c.eventPerYear then
                result.["event_count"] <-
                    match result.["age_years"] with
                    | :? JsonValue as v ->
                        match v.TryGetValue<int>() with
                        | true, n -> JsonBuild.intNode n
                        | false, _ -> JsonBuild.intNode 1
                    | _ -> JsonBuild.intNode 1
            result
        elif c.eventPerYear then
            // one full event per year spent in the career; the count is
            // snapshotted before the events' own age effects mutate it
            let count =
                match result.["age_years"] with
                | :? JsonValue as v ->
                    match v.TryGetValue<int>() with
                    | true, n -> n
                    | false, _ -> 1
                | _ -> 1
            mergeInto result (rollEvents rng c result count)
            result
        else
            mergeInto result (rollEvent rng c result None true)
            result

    // ------------------------------------------------------------------
    // The free method: a career event picked from its full table
    // ------------------------------------------------------------------

    /// The career event table of the character's event faction as options.
    let careerEventOptions (c: Character) : OptionItem list =
        Decision.eventTableOptions (Tables.careerEventTable (Character.eventFaction c)) "event"

    /// Resolve a picked career event option into a decision result. The random
    /// parts (mech dice, persecution) roll here and are stored in the result,
    /// so replay stays exact. Under the per-year rule the career has
    /// result["event_count"] events, picked one at a time: the first takes
    /// the flat keys, the rest append to result["additional_events"], and the
    /// stage marker clears once all are chosen. The Heretic parity check rolls
    /// once per career, with the first pick. Works on a fresh copy of the
    /// result and returns it.
    let pickCareerEvent (rng: Random) (result: JsonObject) (c: Character) (optionId: string) : JsonObject =
        let sep = optionId.IndexOf('|')
        let kind = if sep < 0 then optionId else optionId.Substring(0, sep)
        let raw = if sep < 0 then "" else optionId.Substring(sep + 1)
        let isDigits = not (String.IsNullOrEmpty raw) && (raw |> Seq.forall Char.IsDigit)
        if kind <> "event" || not isDigits then
            decisionError $"Unknown career event: {optionId}"
        let roll = int raw
        let updated = result.DeepClone() :?> JsonObject
        let count =
            match updated.["event_count"] with
            | :? JsonValue as v ->
                match v.TryGetValue<int>() with
                | true, n -> n
                | false, _ -> 1
            | _ -> 1
        let picked = List.length (eventViews updated)
        let ev = eventFor rng c updated roll (picked = 0)
        if picked = 0 then
            clearPickedEvents updated
            mergeInto updated ev
        else
            let additional =
                match updated.["additional_events"] with
                | :? JsonArray as arr -> arr
                | _ ->
                    let arr = JsonArray()
                    updated.["additional_events"] <- arr
                    arr
            additional.Add(ev.DeepClone())
        if picked + 1 >= count then
            updated.Remove("stage") |> ignore
            updated.Remove("event_count") |> ignore
        updated
