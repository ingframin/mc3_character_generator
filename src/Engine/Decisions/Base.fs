namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// The decision contract and its optional capabilities.
///
/// One lifepath step is one Decision: a static definition (record of
/// optional functions) describing what the step IS. The pending state
/// (result, pending Life points) lives in DecisionState, threaded through
/// the Lifepath controller — Decisions themselves are immutable values.
///
/// Because apply is a pure function of the recorded input, the Lifepath
/// controller replays history deterministically.
///
/// Capabilities (the Python mixins) are option fields: None means
/// "not supported", replacing the Python "not supported" default methods.
/// </summary>

/// An option the player can pick or roll (bought with Life points).
type OptionItem = {
    id: string
    label: string
    lp: int
    action: string  // "pick" | "roll"
    note: string option
}

/// A re-roll of an existing result.
type RerollItem = {
    id: string
    label: string
    lp: int
}

/// A decision-specific pre-apply action.
type ExtraActionItem = {
    id: string
    label: string
    lp: int
}

/// The pending state of a step being played: the result produced so far
/// (by rolling or picking) and the Life points charged into this step.
type DecisionState = {
    result: JsonObject option
    pendingLp: int
    applied: bool
}

module DecisionState =
    let initial = { result = None; pendingLp = 0; applied = false }

/// The context passed to decision capability functions: everything a
/// step needs to answer queries or produce results.
type DecisionContext = {
    character: Character
    state: DecisionState
    rng: Random
    initialLp: int
}

/// The recorded input for a committed step (the history record payload).
type DecisionInput = {
    result: JsonObject option
    choices: Map<string, JsonNode>
    lpSpent: int
    values: Map<string, int> option  // Decision 1 starting attributes
}

/// The result of an entry test.
type TestResult = {
    passed: bool
    detail: JsonObject
}

/// A single step of the lifepath: a static definition with optional
/// capability functions. None = capability not supported.
type Decision = {
    // -- static metadata --
    key: string
    title: string
    prompt: string
    needsResult: bool
    answersAttributes: bool
    pendingPrompt: string

    // -- capability queries (None = not supported) --
    canRoll: bool
    options: (DecisionContext -> OptionItem list) option
    rerolls: (DecisionContext -> RerollItem list) option
    extraActions: (DecisionContext -> ExtraActionItem list) option
    choices: (DecisionContext -> ChoiceSpec list) option
    pendingPick: (DecisionContext -> bool) option
    pendingOptions: (DecisionContext -> OptionItem list) option

    // -- capability commands: produce a new result (None = not supported) --
    roll: (DecisionContext -> JsonObject) option
    rollTarget: (DecisionContext -> string -> JsonObject) option
    pick: (DecisionContext -> string -> JsonObject) option
    pickPending: (DecisionContext -> string -> JsonObject) option
    reroll: (DecisionContext -> string -> JsonObject) option
    runExtra: (DecisionContext -> string -> JsonObject option) option
    runTest: (DecisionContext -> Map<string, JsonNode> -> TestResult) option

    // -- applying: pure function of the recorded input --
    apply: Character -> DecisionInput -> Character
}

module Decision =

    /// Base decision with all capabilities unsupported and only metadata set.
    let baseDecision key title prompt = {
        key = key
        title = title
        prompt = prompt
        needsResult = true
        answersAttributes = false
        pendingPrompt = "Choose one"
        canRoll = false
        options = None
        rerolls = None
        extraActions = None
        choices = None
        pendingPick = None
        pendingOptions = None
        roll = None
        rollTarget = None
        pick = None
        pickPending = None
        reroll = None
        runExtra = None
        runTest = None
        apply = fun c _ -> c
    }

    /// Whether a result exists but still awaits a pick (free method).
    let isPendingPick (decision: Decision) (ctx: DecisionContext) : bool =
        decision.pendingPick
        |> Option.map (fun f -> f ctx)
        |> Option.defaultValue false

    /// The options for the step, applying the free-method rewrite:
    /// a pending pick is offered instead, every pick costs no LP,
    /// and roll options are not offered.
    let getOptions (decision: Decision) (ctx: DecisionContext) : OptionItem list =
        if isPendingPick decision ctx then
            decision.pendingOptions
            |> Option.map (fun f -> f ctx)
            |> Option.defaultValue []
        else
            let raw =
                decision.options
                |> Option.map (fun f -> f ctx)
                |> Option.defaultValue []
            if not ctx.character.free then
                raw
            else
                raw
                |> List.filter (fun o -> o.action <> "roll")
                |> List.map (fun o -> { o with lp = 0 })

    /// Resolve an option; a pending pick goes to pickPending.
    let resolvePick (decision: Decision) (ctx: DecisionContext) (optionId: string) : JsonObject =
        if isPendingPick decision ctx then
            match decision.pickPending with
            | Some f -> f ctx optionId
            | None -> decisionError $"{decision.key} has no pending pick"
        else
            match decision.pick with
            | Some f -> f ctx optionId
            | None -> decisionError $"{decision.key} has no options"

    /// The result lines for display: scalar key/value pairs from the result,
    /// plus one line per additional career event (the per-year rule's later
    /// events, which the scalar filter hides as a list of dicts).
    let resultLines (state: DecisionState) : (string * string) list =
        match state.result with
        | None -> []
        | Some obj ->
            let scalarLines =
                obj
                |> Seq.choose (fun kvp ->
                    match kvp.Value with
                    | :? JsonValue as v ->
                        match v.TryGetValue<string>() with
                        | true, s -> Some (kvp.Key, s)
                        | false, _ ->
                            match v.TryGetValue<int>() with
                            | true, i -> Some (kvp.Key, string i)
                            | false, _ ->
                                match v.TryGetValue<bool>() with
                                | true, b -> Some (kvp.Key, if b then "true" else "false")
                                | false, _ -> None
                    | _ -> None)
                |> Seq.toList
            let additionalLines =
                match obj.["additional_events"] with
                | :? JsonArray as arr ->
                    arr
                    |> Seq.mapi (fun index item ->
                        match item with
                        | :? JsonObject as ev ->
                            let roll = Tables.getString "event_roll" ev
                            let eventText = Tables.getString "event" ev
                            let effects = Tables.getString "event_effects" ev
                            Some ($"event {index + 2} (roll {roll})", $"{eventText} {effects}")
                        | _ -> None)
                    |> Seq.choose id
                    |> Seq.toList
                | _ -> []
            scalarLines @ additionalLines

    /// The result to apply, or a DecisionError if one is still needed.
    let requireResult (decision: Decision) (state: DecisionState) : JsonObject option =
        if decision.needsResult && state.result.IsNone then
            decisionError "Roll or pick a result first."
        state.result

    /// The history record for the player's answer to this step.
    let record (decision: Decision) (state: DecisionState)
               (choices: Map<string, JsonNode>) (values: Map<string, int> option) : DecisionInput =
        requireResult decision state |> ignore
        { result = state.result
          choices = choices
          lpSpent = state.pendingLp
          values = values }

    /// Roll the step. Raises if rolling is not supported.
    let doRoll (decision: Decision) (ctx: DecisionContext) : JsonObject =
        match decision.roll with
        | Some f -> f ctx
        | None -> decisionError $"{decision.key} is not rolled"

    /// Roll a specific target. Raises if not supported.
    let doRollTarget (decision: Decision) (ctx: DecisionContext) (target: string) : JsonObject =
        match decision.rollTarget with
        | Some f -> f ctx target
        | None -> decisionError $"{decision.key} has no roll targets"

    /// Re-roll part of the result. Raises if not supported.
    let doReroll (decision: Decision) (ctx: DecisionContext) (rerollId: string) : JsonObject =
        match decision.reroll with
        | Some f -> f ctx rerollId
        | None -> decisionError $"{decision.key} cannot re-roll"

    /// Run a decision-specific extra action.
    let doRunExtra (decision: Decision) (ctx: DecisionContext) (extraId: string) : JsonObject option =
        match decision.runExtra with
        | Some f -> f ctx extraId
        | None -> decisionError $"{decision.key} has no extra actions"

    /// Run the entry test. Raises if not supported.
    let doRunTest (decision: Decision) (ctx: DecisionContext)
                  (choices: Map<string, JsonNode>) : TestResult =
        match decision.runTest with
        | Some f -> f ctx choices
        | None -> decisionError "This step has no entry test."

    /// Event table rows as free-method pick options.
    /// A row covering several rolls (a list) yields one option per roll;
    /// rows without a roll (not reachable by a die) are not offered.
    let eventTableOptions (rows: JsonArray) (labelKey: string) : OptionItem list =
        rows
        |> Seq.choose (fun item ->
            match item with
            | :? JsonObject as row ->
                match row.["roll"] with
                | null -> None
                | :? JsonValue as v ->
                    match v.TryGetValue<int>() with
                    | true, roll ->
                        Some [{ id = $"event|{roll}"
                                label = Tables.getString labelKey row
                                lp = 0
                                action = "pick"
                                note = None }]
                    | false, _ -> None
                | :? JsonArray as arr ->
                    arr
                    |> Seq.choose (fun rollItem ->
                        match rollItem with
                        | :? JsonValue as rv ->
                            match rv.TryGetValue<int>() with
                            | true, roll ->
                                Some { id = $"event|{roll}"
                                       label = Tables.getString labelKey row
                                       lp = 0
                                       action = "pick"
                                       note = None }
                            | false, _ -> None
                        | _ -> None)
                    |> Seq.toList
                    |> Some
                | _ -> None
            | _ -> None)
        |> Seq.collect id
        |> Seq.toList
