namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

// FS0040: `decision` builds a recursive record so the capability functions can
// dispatch through `self` (the Python virtual methods). `self` is only read
// inside the deferred closures (pick/apply), which run after construction, so
// the delayed-reference initialization check never triggers.
#nowarn "40"

/// <summary>
/// D6Career: the primary-career decision (orchestration only).
/// (Port of d6_career.py.)
///
/// The responsibilities live in sibling modules: CareerRules (Bauhaus
/// employment), CareerVariants (faction sub-careers), CareerRolling
/// (column/event rolls), CareerOptions, CareerChoices and CareerApply.
///
/// One Decision value per career phase: `decision phase`. The Python class
/// overrides (_options, _pick, apply, ...) dispatch through `self`; here the
/// implementations take the decision as an explicit `self` parameter so the
/// faction variants (CareerWhitestar, D6CybertronicCareer, D6ImperialCareer)
/// reuse the base logic with their own overrides — the F# equivalent of the
/// Python virtual methods.
/// </summary>
module D6Career =

    let PROMPT =
        "Roll 1d6 on Column A. One Life point picks from Column A or B or " +
        "rolls on Column C or D; two Life points pick from Column C or D. " +
        "You may be Unemployed (the first two times regain one Life point). " +
        "Attribute bonuses apply to your first career only."

    // ------------------------------------------------------------------
    // Capability queries
    // ------------------------------------------------------------------

    /// The step's own options, before the free-method rewrite (Python _options).
    let optionsImpl (phase: int) (ctx: DecisionContext) : OptionItem list =
        CareerOptions.forCharacter phase ctx.character

    /// The choice specs for the current result (Python choices).
    let choicesImpl (phase: int) (ctx: DecisionContext) : ChoiceSpec list =
        CareerChoices.forCharacter ctx.state.result phase ctx.character

    let rerollsImpl (ctx: DecisionContext) : RerollItem list =
        if ctx.state.result.IsSome then
            if ctx.character.free then
                [{ id = "event"; label = "Choose a different career event"; lp = 0 }]
            else
                [{ id = "event"; label = "Re-roll career event"; lp = 1 }]
        else
            []

    let extraActionsImpl (ctx: DecisionContext) : ExtraActionItem list =
        CareerHooks.hereticExtraActions ctx.character "career" ctx.state.result

    // ------------------------------------------------------------------
    // Capability commands: produce a new result
    // ------------------------------------------------------------------

    let rollImpl (phase: int) (ctx: DecisionContext) : JsonObject =
        let character = ctx.character
        CareerRules.BauhausEmployment.rejectIfLocked character
        let mutable resolved = CareerTables.rollColumn ctx.rng "A" character.faction
        if character.faction = Some "Bauhaus"
           && CareerRules.BauhausEmployment.hadUnemployment character
           && Tables.getString "career" resolved = "Unemployed" then
            // never more than one career phase unemployed: the roll shifts
            let mutable i = 0
            while i < 100 && Tables.getString "career" resolved = "Unemployed" do
                resolved <- CareerTables.rollColumn ctx.rng "A" character.faction
                i <- i + 1
        CareerRolling.withEvents ctx.rng resolved character

    let rollTargetImpl (phase: int) (ctx: DecisionContext) (target: string) : JsonObject =
        CareerRules.BauhausEmployment.rejectIfLocked ctx.character
        let resolved = CareerTables.rollColumn ctx.rng target ctx.character.faction
        CareerRolling.withEvents ctx.rng resolved ctx.character

    /// Pick a career by name (Python _pick_named): look the row up and build
    /// the result, with extra flags merged in.
    let pickNamedImpl (phase: int) (ctx: DecisionContext) (name: string) (flags: JsonObject) : JsonObject =
        let column, row = CareerTables.careerRow name ctx.character.faction
        let resolved = JsonObject()
        resolved.["column"] <- JsonBuild.strNode column
        resolved.["roll"] <-
            row.["roll"] |> Option.ofObj |> Option.map (fun n -> n.DeepClone()) |> Option.toObj
        resolved.["career"] <- JsonBuild.strNode (Tables.getString "career" row)
        resolved.["data"] <- row.DeepClone()
        for kvp in flags do
            resolved.[kvp.Key] <- if isNull kvp.Value then null else kvp.Value.DeepClone()
        CareerRolling.withEvents ctx.rng resolved ctx.character

    /// Pick an option (Python _pick). `self` is the decision being played, so
    /// the option validation dispatches to the faction variant's options.
    let pickImpl (self: Decision) (phase: int) (ctx: DecisionContext) (optionId: string) : JsonObject =
        let character = ctx.character
        let valid =
            Decision.getOptions self ctx |> List.map (fun o -> o.id) |> Set.ofList
        if not (Set.contains optionId valid) then
            decisionError "That choice is not available now"
        match CareerCartel.continuation character optionId with
        | Some cartel -> CareerRolling.withEvents ctx.rng cartel character
        | None ->
            match CareerLuna.continuation character optionId with
            | Some luna -> CareerRolling.withEvents ctx.rng luna character
            | None ->
                if optionId.StartsWith("continue|") then
                    let flags = JsonObject()
                    flags.["continue"] <- JsonBuild.boolNode true
                    pickNamedImpl phase ctx (optionId.Substring("continue|".Length)) flags
                elif optionId.StartsWith("free|") then
                    let flags = JsonObject()
                    flags.["free"] <- JsonBuild.boolNode true
                    pickNamedImpl phase ctx (optionId.Substring("free|".Length)) flags
                elif optionId.StartsWith("heretic|") then
                    let resolved =
                        CareerHooks.hereticCareerResult (optionId.Substring("heretic|".Length))
                    CareerRolling.withEvents ctx.rng resolved character
                else
                    let parts = optionId.Split([| '|' |], 2)
                    let col = parts.[0]
                    let name = if parts.Length > 1 then parts.[1] else ""
                    let row =
                        CareerTables.careerRows col character.faction
                        |> Seq.tryPick (fun item ->
                            match item with
                            | :? JsonObject as r when Tables.getString "career" r = name -> Some r
                            | _ -> None)
                        |> Option.defaultWith (fun () -> decisionError $"Unknown career: {name}")
                    let resolved = JsonObject()
                    resolved.["column"] <- JsonBuild.strNode col
                    resolved.["roll"] <-
                        row.["roll"] |> Option.ofObj |> Option.map (fun n -> n.DeepClone()) |> Option.toObj
                    resolved.["career"] <- JsonBuild.strNode (Tables.getString "career" row)
                    resolved.["data"] <- row.DeepClone()
                    CareerRolling.withEvents ctx.rng resolved character

    let rerollImpl (phase: int) (ctx: DecisionContext) (rerollId: string) : JsonObject =
        match ctx.state.result with
        | None -> decisionError "Nothing to re-roll"
        | Some existing ->
            if rerollId <> "event" then
                decisionError "Nothing to re-roll"
            if ctx.character.free then
                // re-open the event pick instead of rolling a new event
                let updated = existing.DeepClone() :?> JsonObject
                updated.["stage"] <- JsonBuild.strNode "event"
                updated
            else
                let updated = existing.DeepClone() :?> JsonObject
                let eventPart = CareerRolling.rollEvent ctx.rng ctx.character updated None true
                for kvp in eventPart do
                    updated.[kvp.Key] <- if isNull kvp.Value then null else kvp.Value.DeepClone()
                updated

    let runExtraImpl (ctx: DecisionContext) (extraId: string) : JsonObject option =
        CareerHooks.hereticRunExtra ctx extraId

    // -- the free method: the career event is picked from its table --

    let pendingPickImpl (ctx: DecisionContext) : bool =
        ctx.character.free
        && (match ctx.state.result with
            | Some res -> (CareerTables.tryGetString "stage" res) = Some "event"
            | None -> false)

    let pendingOptionsImpl (ctx: DecisionContext) : OptionItem list =
        CareerRolling.careerEventOptions ctx.character

    let pickPendingImpl (phase: int) (ctx: DecisionContext) (optionId: string) : JsonObject =
        match ctx.state.result with
        | None -> decisionError "Roll or pick a result first."
        | Some existing -> CareerRolling.pickCareerEvent ctx.rng existing ctx.character optionId

    // ------------------------------------------------------------------
    // Applying: a pure function of the recorded input
    // ------------------------------------------------------------------

    /// Applying the step. `self` is the decision being played, so the choice
    /// specs dispatch to the faction variant's choices (Python's
    /// self.choices(character)).
    let applyImpl (self: Decision) (phase: int) (c: Character) (input: DecisionInput) : Character =
        let c1 = Character.spendLp input.lpSpent self.title c
        // specs as rendered to the player (before the sub-career swap below).
        // Choice specs are deterministic reads of the character and result;
        // they never roll, so the context's rng is unused here.
        let ctx = {
            character = c1
            state = { result = input.result; pendingLp = input.lpSpent; applied = false }
            rng = Random.Shared
            initialLp = 0
        }
        let specs =
            self.choices
            |> Option.map (fun f -> f ctx)
            |> Option.defaultValue []
            |> List.map (fun s -> s.name, s)
            |> Map.ofList
        let choices = CareerChoices.choiceMapOf input.choices
        let result =
            input.result |> Option.defaultWith (fun () -> decisionError "Roll or pick a result first.")
        let c2 = CareerApply.apply c1 result choices specs
        let c3 = CareerHooks.applyAspectChoice c2 choices (Map.tryFind "art_aspect" specs)
        let c4 = CareerHooks.afterCareerPhase c3
        CareerHooks.hereticApplyOverlay c4 result choices

    // ------------------------------------------------------------------
    // The Decision value for one career phase
    // ------------------------------------------------------------------

    let decision (phase: int) : Decision =
        let rec self = {
            Decision.baseDecision "career" $"Primary Career (phase {phase})" PROMPT with
                canRoll = true
                pendingPrompt = "Choose a career event"
                options = Some (optionsImpl phase)
                choices = Some (choicesImpl phase)
                roll = Some (rollImpl phase)
                rollTarget = Some (rollTargetImpl phase)
                pick = Some (fun ctx optionId -> pickImpl self phase ctx optionId)
                rerolls = Some rerollsImpl
                reroll = Some (rerollImpl phase)
                extraActions = Some extraActionsImpl
                runExtra = Some runExtraImpl
                pendingPick = Some pendingPickImpl
                pendingOptions = Some pendingOptionsImpl
                pickPending = Some (fun ctx optionId -> pickPendingImpl phase ctx optionId)
                apply = (fun c input -> applyImpl self phase c input)
        }
        self
