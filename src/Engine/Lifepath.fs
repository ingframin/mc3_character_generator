namespace MC3.Engine

open System
open System.Reflection
open System.Runtime.CompilerServices
open System.Text.Json.Nodes
open MC3.Engine.Decisions

/// <summary>
/// The state of a lifepath play-through.
///
/// Port of lifepath.py. Unlike the Python original (a mutable class whose
/// Decision objects carry result/pending_lp/applied), this is a pure
/// functional controller: every command takes a LifepathState and returns a
/// new one. The pending step state (result, pending Life points, applied)
/// lives in <see cref="DecisionState"/>, threaded through currentState — the
/// Decision values themselves are immutable.
///
/// The controller owns the Character and the list of applied decision records.
/// Each record stores the full input (roll result + player choices + Life
/// points spent); replaying the records onto a fresh Character reproduces the
/// state exactly, which is what undo, rebuild and serialization rely on.
///
/// Randomness flows through rng (a shared System.Random, which is mutable);
/// the Character and history transformations are pure. Replay determinism
/// comes from the recorded results, not from re-rolling.
/// </summary>
type LifepathState = {
    initialLp: int
    pointBuy: bool
    free: bool
    /// The optional one-career-event-per-year rule (chosen on the home page).
    eventPerYear: bool
    character: Character
    history: HistoryRecord list
    currentDecision: Decision option
    currentState: DecisionState
    /// Whether the lifepath is finished (serialized as the JSON key "done").
    /// Named isDone because "done" is an F# reserved keyword.
    isDone: bool
    notice: string option
    rng: Random
}

/// <summary>
/// The lifepath command surface: rolling, buying a pick with Life points,
/// re-rolling, extra actions, entry tests and applying a step all happen here,
/// so every entry point behaves and charges Life points identically.
/// </summary>
module Lifepath =

    // ------------------------------------------------------------------
    // Module initialisation
    // ------------------------------------------------------------------

    /// Force the static constructors of the hook-registering modules to run,
    /// so their top-level 'do' bindings register the Brotherhood/Heretic hooks
    /// into CareerHooks, D5Education and EventMech before any decision uses
    /// them.
    ///
    /// F# compiles top-level 'do' bindings into startup classes named
    /// &#60;StartupCode$Assembly&#62;.$ModuleName (a single top-level type name,
    /// not a nested class). Their static constructors are NOT triggered by
    /// calling module functions, so we run them explicitly via
    /// RuntimeHelpers.RunClassConstructor.
    let private forceHookModules (c: Character) : unit =
        let assembly = typeof<Character>.Assembly
        for typeName in [ "<StartupCode$Engine>.$Heretic"
                          "<StartupCode$Engine>.$Brotherhood" ] do
            let startupType = assembly.GetType(typeName)
            if not (isNull startupType) then
                RuntimeHelpers.RunClassConstructor(startupType.TypeHandle)
        // Belt and suspenders: also call module functions
        Brotherhood.mayJoin c |> ignore
        Heretic.isHeretic c |> ignore

    // ------------------------------------------------------------------
    // Internal helpers
    // ------------------------------------------------------------------

    /// The decision context for the current step.
    let private ctxOf (s: LifepathState) : DecisionContext =
        { character = s.character
          state = s.currentState
          rng = s.rng
          initialLp = s.initialLp }

    /// The current decision, or a rule error when the lifepath is finished.
    let private currentDecision (s: LifepathState) : Decision =
        match s.currentDecision with
        | Some d -> d
        | None -> decisionError "The lifepath is finished"

    /// Read a boolean from a JsonObject (false when absent or not a boolean).
    let private getBool (key: string) (row: JsonObject) : bool =
        match row.[key] with
        | :? JsonValue as v ->
            match v.TryGetValue<bool>() with
            | true, b -> b
            | false, _ -> false
        | _ -> false

    /// Run a Life-point-costing action. The charge is committed only in the
    /// returned state; if the action raises, no new state is produced and the
    /// caller's pendingLp is unchanged — the immutable equivalent of the
    /// Python _lp_rollback context manager (Life points roll back on error).
    let private charge (s: LifepathState) (decision: Decision) (cost: int)
            (action: DecisionContext -> JsonObject) : LifepathState =
        let available = s.character.lifePoints - s.currentState.pendingLp
        if cost > available then
            notEnoughLifePoints available decision.title
        let result = action (ctxOf s)
        { s with currentState =
                    { s.currentState with
                        pendingLp = s.currentState.pendingLp + cost
                        result = Some result } }

    /// Advance to the step that follows the last applied record (or the first
    /// step when the history is empty), resetting the pending step state.
    let private advance (s: LifepathState) : LifepathState =
        let nextDecision =
            if List.isEmpty s.history then
                Some (Registry.build Registry.firstStep s.character s.initialLp)
            else
                let lastRecord = s.history |> List.last
                match Registry.nextKey lastRecord s.character with
                | Some key -> Some (Registry.build key s.character s.initialLp)
                | None -> None
        { s with
            currentDecision = nextDecision
            currentState = DecisionState.initial
            isDone = nextDecision.IsNone }

    // ------------------------------------------------------------------
    // Construction
    // ------------------------------------------------------------------

    /// A fresh lifepath: a new Character and the first step built for it.
    let create (lifePoints: int) (pointBuy: bool) (free: bool) (eventPerYear: bool) : LifepathState =
        let character = Character.init lifePoints pointBuy free eventPerYear
        forceHookModules character
        let first = Registry.build Registry.firstStep character lifePoints
        { initialLp = lifePoints
          pointBuy = pointBuy
          free = free
          eventPerYear = eventPerYear
          character = character
          history = []
          currentDecision = Some first
          currentState = DecisionState.initial
          isDone = false
          notice = None
          rng = Random() }

    // ------------------------------------------------------------------
    // Life point view
    // ------------------------------------------------------------------

    /// Life points not yet committed in the current step.
    let lpAvailable (s: LifepathState) : int =
        match s.currentDecision with
        | None -> s.character.lifePoints
        | Some _ -> s.character.lifePoints - s.currentState.pendingLp

    // ------------------------------------------------------------------
    // Committing decisions
    // ------------------------------------------------------------------

    /// Apply the current decision with the given input and advance. The Life
    /// points are spent inside each decision's apply (which reads
    /// DecisionInput.lpSpent); the controller never charges separately —
    /// Decision 8 computes its own spend, so a controller-level charge would
    /// double-book it.
    let commit (s: LifepathState) (input: DecisionInput) : LifepathState =
        let decision = currentDecision s
        let ctx = ctxOf s
        if Decision.isPendingPick decision ctx then
            decisionError $"{decision.pendingPrompt} first."
        let result =
            match input.result with
            | Some r -> Some r
            | None -> s.currentState.result
        let input' = { input with result = result }
        let character' = decision.apply s.character input'
        let record = { key = decision.key; input = input' }
        advance { s with character = character'; history = s.history @ [ record ] }

    /// Record Life points lost on a failed iconic entry test as its own
    /// history entry, then advance.
    let commitIconicFail (s: LifepathState) (result: JsonObject option) : LifepathState =
        let failResult =
            match result with
            | Some r -> r
            | None ->
                let obj = JsonObject()
                obj.["lp_spent"] <- JsonBuild.intNode s.currentState.pendingLp
                obj
        let input =
            { result = Some failResult
              choices = Map.empty
              lpSpent = 0
              values = None }
        let character' = D7IconicFail.apply s.character input
        let record = { key = "iconic_fail"; input = input }
        advance { s with character = character'; history = s.history @ [ record ] }

    // ------------------------------------------------------------------
    // Rewind
    // ------------------------------------------------------------------

    /// Replay the history onto a fresh Character (deterministic): each record's
    /// decision is built for the character as it stands and applied.
    let rebuild (s: LifepathState) : LifepathState =
        let fresh = Character.init s.initialLp s.pointBuy s.free s.eventPerYear
        let character' =
            (fresh, s.history)
            ||> List.fold (fun c record ->
                let decision = Registry.build record.key c s.initialLp
                decision.apply c record.input)
        advance { s with character = character' }

    /// Drop the last applied record and replay. Returns the state unchanged
    /// when there is nothing to undo.
    let undo (s: LifepathState) : LifepathState =
        if List.isEmpty s.history then
            s
        else
            let history' = s.history |> List.rev |> List.tail |> List.rev
            rebuild { s with history = history' }

    // ------------------------------------------------------------------
    // Commands
    // ------------------------------------------------------------------

    /// Roll the current step; rolling twice is refused.
    /// The point-buy method charges one Life point for the roll (every
    /// choice costs at least one point there); the standard method rolls free.
    let rollCurrent (s: LifepathState) : LifepathState =
        let decision = currentDecision s
        if s.free then
            decisionError "The free method picks every result; rolling is disabled."
        if s.currentState.result.IsSome then
            decisionError "Already rolled; pick or apply instead."
        let cost = if s.pointBuy then 1 else 0
        charge s decision cost (fun ctx -> Decision.doRoll decision ctx)

    /// The Life point cost of the basic roll (1 in point buy, else 0).
    let rollCost (s: LifepathState) : int =
        if s.pointBuy then 1 else 0

    /// Pick or roll an option, charging its Life points.
    let claimOption (s: LifepathState) (optionId: string) : LifepathState =
        let decision = currentDecision s
        let ctx = ctxOf s
        if s.currentState.result.IsSome && not (Decision.isPendingPick decision ctx) then
            decisionError "Already resolved; you cannot spend Life points after seeing the roll."
        let options = Decision.getOptions decision ctx
        match options |> List.tryFind (fun o -> o.id = optionId) with
        | None -> decisionError "Unknown option."
        | Some option ->
            if s.free && option.action = "roll" then
                decisionError "The free method picks every result; rolling is disabled."
            charge s decision option.lp (fun c ->
                if option.action = "pick" then
                    Decision.resolvePick decision c option.id
                else
                    Decision.doRollTarget decision c option.id)

    /// Re-roll a part of the existing result, charging its Life points.
    let rerollResult (s: LifepathState) (rerollId: string) : LifepathState =
        let decision = currentDecision s
        let ctx = ctxOf s
        let rerolls =
            decision.rerolls |> Option.map (fun f -> f ctx) |> Option.defaultValue []
        match rerolls |> List.tryFind (fun r -> r.id = rerollId) with
        | None -> decisionError "Unknown re-roll."
        | Some r -> charge s decision r.lp (fun c -> Decision.doReroll decision c rerollId)

    /// Run a decision-specific action (they cost no Life points).
    let runExtraAction (s: LifepathState) (extraId: string) : LifepathState =
        let decision = currentDecision s
        let ctx = ctxOf s
        let extras =
            decision.extraActions |> Option.map (fun f -> f ctx) |> Option.defaultValue []
        match extras |> List.tryFind (fun e -> e.id = extraId) with
        | None -> decisionError "Unknown action."
        | Some _ ->
            match Decision.doRunExtra decision ctx extraId with
            | Some result -> { s with currentState = { s.currentState with result = Some result } }
            | None -> s

    /// Take the current step's entry test. A failure is recorded as its own
    /// iconic_fail history entry so the character keeps the Life points spent.
    /// Returns the test result and the new state.
    let runEntryTest (s: LifepathState) (choices: Map<string, JsonNode>)
            : TestResult * LifepathState =
        let decision = currentDecision s
        let ctx = ctxOf s
        // Pure: if the test raises, no state is produced and pendingLp is
        // unchanged (the immutable equivalent of the Python _lp_rollback).
        let test = Decision.doRunTest decision ctx choices
        let detail = test.detail
        // runTest embeds the new total pending Life points as "lp_spent".
        let newPendingLp = Tables.getInt "lp_spent" detail
        if test.passed then
            // The tested result (passed test + any career event) becomes the
            // pending result; the player still has to apply the step.
            let s' =
                { s with currentState =
                            { s.currentState with
                                result = Some detail
                                pendingLp = newPendingLp } }
            test, s'
        else
            // Build the iconic_fail result from the tested detail.
            let failResult = JsonObject()
            failResult.["lp_spent"] <- JsonBuild.intNode newPendingLp
            match detail.["test"] with
            | null -> ()
            | t -> failResult.["test"] <- t.DeepClone()
            match detail.["career"] with
            | null -> ()
            | c -> failResult.["career"] <- c.DeepClone()
            let s' = commitIconicFail s (Some failResult)
            let notice = D7IconicFail.failNotice failResult
            test, { s' with notice = Some notice }

    /// The pending player-facing notice (e.g. a failed entry test), cleared by
    /// reading it. Returns the notice and the new state.
    let popNotice (s: LifepathState) : string option * LifepathState =
        s.notice, { s with notice = None }

    /// Confirm the current step with the player's answers and advance.
    let applyCurrent (s: LifepathState) (choices: Map<string, JsonNode>)
            (values: Map<string, int> option) : LifepathState =
        let decision = currentDecision s
        let input = Decision.record decision s.currentState choices values
        commit s input

    // ------------------------------------------------------------------
    // Serialization
    // ------------------------------------------------------------------

    /// A recorded decision input as a JsonObject (snake_case keys, matching the
    /// Python record shape). Nodes are deep-copied (JsonNode single-parent).
    let private inputToNode (input: DecisionInput) : JsonObject =
        let obj = JsonObject()
        match input.result with
        | Some r -> obj.["result"] <- r.DeepClone()
        | None -> obj.["result"] <- null
        let choicesObj = JsonObject()
        input.choices
        |> Map.iter (fun k v ->
            choicesObj.[k] <- if isNull v then null else v.DeepClone())
        obj.["choices"] <- choicesObj
        obj.["lp_spent"] <- JsonBuild.intNode input.lpSpent
        match input.values with
        | Some vals -> obj.["values"] <- JsonBuild.intMapNode vals
        | None -> ()
        obj

    /// Rebuild a recorded decision input from its JsonObject form. Nodes are
    /// deep-copied so the result never aliases the parsed document.
    let private inputOfNode (obj: JsonObject) : DecisionInput =
        let result =
            match obj.["result"] with
            | :? JsonObject as r -> Some (r.DeepClone() :?> JsonObject)
            | _ -> None
        let choices =
            match obj.["choices"] with
            | :? JsonObject as c ->
                c
                |> Seq.map (fun kvp ->
                    let v = if isNull kvp.Value then null else kvp.Value.DeepClone()
                    kvp.Key, v)
                |> Map.ofSeq
            | _ -> Map.empty
        let lpSpent = Tables.getInt "lp_spent" obj
        let values =
            match obj.["values"] with
            | :? JsonObject as v ->
                v
                |> Seq.choose (fun kvp ->
                    match kvp.Value with
                    | :? JsonValue as jv ->
                        match jv.TryGetValue<int>() with
                        | true, i -> Some (kvp.Key, i)
                        | false, _ -> None
                    | _ -> None)
                |> Map.ofSeq
                |> Some
            | _ -> None
        { result = result
          choices = choices
          lpSpent = lpSpent
          values = values }

    /// The lifepath as flat JSON: the setup, the history and the character.
    /// The current step is rebuilt from the history on fromDict, so it (and the
    /// rng and notice) are not serialized.
    let toDict (s: LifepathState) : JsonObject =
        let obj = JsonObject()
        obj.["initial_lp"] <- JsonBuild.intNode s.initialLp
        obj.["point_buy"] <- JsonBuild.boolNode s.pointBuy
        obj.["free"] <- JsonBuild.boolNode s.free
        obj.["event_per_year"] <- JsonBuild.boolNode s.eventPerYear
        obj.["done"] <- JsonBuild.boolNode s.isDone
        let histArr = JsonArray()
        s.history
        |> List.iter (fun record ->
            let robj = JsonObject()
            robj.["key"] <- JsonBuild.strNode record.key
            robj.["input"] <- inputToNode record.input
            histArr.Add(robj))
        obj.["history"] <- histArr
        obj.["character"] <- Character.toDict s.character
        obj

    /// Rebuild a lifepath from its JsonObject form: create fresh, load the
    /// history, then replay it (which also rebuilds the current step).
    let fromDict (data: JsonObject) : LifepathState =
        let initialLp = Tables.getInt "initial_lp" data
        let pointBuy = getBool "point_buy" data
        let free = getBool "free" data
        let eventPerYear = getBool "event_per_year" data
        let s = create initialLp pointBuy free eventPerYear
        let history =
            match data.["history"] with
            | :? JsonArray as arr ->
                arr
                |> Seq.choose (fun item ->
                    match item with
                    | :? JsonObject as robj ->
                        let key = Tables.getString "key" robj
                        let input =
                            match robj.["input"] with
                            | :? JsonObject as iobj -> inputOfNode iobj
                            | _ ->
                                { result = None
                                  choices = Map.empty
                                  lpSpent = 0
                                  values = None }
                        Some { key = key; input = input }
                    | _ -> None)
                |> Seq.toList
            | _ -> []
        rebuild { s with history = history }
