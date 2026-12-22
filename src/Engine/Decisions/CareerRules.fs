namespace MC3.Engine.Decisions

open System
open System.Text.Json.Nodes
open MC3.Engine

/// <summary>
/// Career history and the Bauhaus lifelong-employment rules.
/// (Port of career_rules.py.)
/// </summary>
module CareerRules =

    let LIFELONG_EMPLOYMENT_ERROR =
        "Lifelong employment: on later career phases you may only continue " +
        "your current career, take the Unemployment Table, or (as a " +
        "Reservist) Military (basic)"

    /// The character's most recent career that still counts.
    ///
    /// Skips the iconic career and any name in `skipped`, so a career phase
    /// that only recorded unemployment or a Pilgrim year reads as the career
    /// before it. Each faction passes the names its own source book records
    /// as non-careers.
    let lastPrimary (character: Character) (skipped: string list) : string option =
        let skip =
            match character.iconicCareer with
            | Some iconic -> Set.ofList (iconic :: skipped)
            | None -> Set.ofList skipped
        character.careers
        |> List.rev
        |> List.tryFind (fun name -> not (Set.contains name skip))

    /// State rules for a Bauhauser's later career phases: from the 2nd phase
    /// on, only continuing the current Primary Career (or unemployment / free
    /// Military) is allowed, unless fired or returning from Pilgrim/Student
    /// unemployment.
    module BauhausEmployment =

        /// The Bauhaus Unemployment Table's variant names.
        let private unemploymentVariants () : string list =
            match Tables.unemploymentBauhaus().["variants"] with
            | :? JsonObject as variants -> CareerTables.variantKeys variants
            | _ -> []

        /// The Primary Career a Bauhauser must continue on later phases: the
        /// last primary career, skipping unemployment/Pilgrim phases.
        let prevCareer (character: Character) : string option =
            let unemp = unemploymentVariants ()
            lastPrimary character ("Pilgrim" :: "Unemployed" :: unemp)

        let hadUnemployment (character: Character) : bool =
            let unemp = unemploymentVariants () |> Set.ofList
            character.careers
            |> List.exists (fun c -> c = "Unemployed" || Set.contains c unemp)

        let locked (character: Character) : bool =
            if character.faction <> Some "Bauhaus" || List.isEmpty character.careers then
                false
            else
                match prevCareer character with
                | Some prev -> not (List.contains prev character.bauhaus.firedCareers)
                | None -> false

        let rejectIfLocked (character: Character) : unit =
            if locked character then
                decisionError LIFELONG_EMPLOYMENT_ERROR

/// <summary>
/// Late-bound hooks into the Heretic and Brotherhood modules, which are
/// ported separately and compiled after the career modules (Heretic.fs,
/// Brotherhood.fs). This breaks the import cycle the Python package has
/// (career_options/career_choices/career_rolling/d6_career/career_hub import
/// heretic and brotherhood, which import the career modules back).
///
/// The pattern mirrors EventMech.fs's registerHereticPromote: each hook is a
/// mutable cell whose default matches the Python behavior for a character the
/// hook does not apply to (a non-Heretic, a non-Brother). Heretic.fs and
/// Brotherhood.fs register the real implementations from top-level 'do'
/// bindings, which run when those modules are first used — before any Heretic
/// or Brotherhood rule is applied.
/// </summary>
module CareerHooks =

    // ------------------------------------------------------------------
    // Heretic (heretic.py)
    // ------------------------------------------------------------------

    let mutable private hereticCareerOptionsF : (Character -> OptionItem list -> OptionItem list) option = None
    let registerHereticCareerOptions (f: Character -> OptionItem list -> OptionItem list) : unit =
        hereticCareerOptionsF <- Some f
    /// heretic.career_options: the Heretic's career options. Default: unchanged.
    let hereticCareerOptions (c: Character) (options: OptionItem list) : OptionItem list =
        match hereticCareerOptionsF with
        | Some f -> f c options
        | None -> options

    let mutable private hereticChoiceSpecsF : (Character -> JsonObject option -> ChoiceSpec list -> ChoiceSpec list) option = None
    let registerHereticChoiceSpecs (f: Character -> JsonObject option -> ChoiceSpec list -> ChoiceSpec list) : unit =
        hereticChoiceSpecsF <- Some f
    /// heretic.choice_specs: adjust a step's choice specs for a Heretic phase.
    let hereticChoiceSpecs (c: Character) (result: JsonObject option) (specs: ChoiceSpec list) : ChoiceSpec list =
        match hereticChoiceSpecsF with
        | Some f -> f c result specs
        | None -> specs

    let mutable private hereticCareerEventsF : (Random -> Character -> JsonObject) option = None
    let registerHereticCareerEvents (f: Random -> Character -> JsonObject) : unit =
        hereticCareerEventsF <- Some f
    /// heretic.career_events: the Heretic parity check's extra result keys.
    /// Default: no keys (a non-Heretic).
    let hereticCareerEvents (rng: Random) (c: Character) : JsonObject =
        match hereticCareerEventsF with
        | Some f -> f rng c
        | None -> JsonObject()

    let mutable private hereticClearEventF : (JsonObject -> unit) option = None
    let registerHereticClearEvent (f: JsonObject -> unit) : unit =
        hereticClearEventF <- Some f
    /// heretic.clear_event: strip the Heretic phase-event keys from a result.
    /// Default: no-op (a non-Heretic).
    let hereticClearEvent (result: JsonObject) : unit =
        match hereticClearEventF with
        | Some f -> f result
        | None -> ()

    let mutable private hereticExtraActionsF : (Character -> string -> JsonObject option -> ExtraActionItem list) option = None
    let registerHereticExtraActions (f: Character -> string -> JsonObject option -> ExtraActionItem list) : unit =
        hereticExtraActionsF <- Some f
    /// heretic.extra_actions: the Heretic actions of a resolved step.
    let hereticExtraActions (c: Character) (phase: string) (result: JsonObject option) : ExtraActionItem list =
        match hereticExtraActionsF with
        | Some f -> f c phase result
        | None -> []

    let mutable private hereticRunExtraF : (DecisionContext -> string -> JsonObject option) option = None
    let registerHereticRunExtra (f: DecisionContext -> string -> JsonObject option) : unit =
        hereticRunExtraF <- Some f
    /// heretic.run_extra: run one Heretic action. Default: no Heretic actions
    /// exist, so any action is unknown.
    let hereticRunExtra (ctx: DecisionContext) (extraId: string) : JsonObject option =
        match hereticRunExtraF with
        | Some f -> f ctx extraId
        | None -> decisionError $"Unknown action: {extraId}"

    let mutable private hereticCareerResultF : (string -> JsonObject) option = None
    let registerHereticCareerResult (f: string -> JsonObject) : unit =
        hereticCareerResultF <- Some f
    /// heretic.career_result: a Heretic profession shaped like a rolled row.
    let hereticCareerResult (name: string) : JsonObject =
        match hereticCareerResultF with
        | Some f -> f name
        | None -> decisionError $"Unknown career: {name}"

    let mutable private hereticApplyOverlayF : (Character -> JsonObject -> ChoiceMap -> Character) option = None
    let registerHereticApplyOverlay (f: Character -> JsonObject -> ChoiceMap -> Character) : unit =
        hereticApplyOverlayF <- Some f
    /// heretic.apply_overlay: replay a phase's Heretic effects. Pure.
    let hereticApplyOverlay (c: Character) (result: JsonObject) (choices: ChoiceMap) : Character =
        match hereticApplyOverlayF with
        | Some f -> f c result choices
        | None -> c

    // ------------------------------------------------------------------
    // Brotherhood (brotherhood.py)
    // ------------------------------------------------------------------

    let mutable private aspectChoiceSpecF : (Character -> ChoiceSpec option) option = None
    let registerAspectChoiceSpec (f: Character -> ChoiceSpec option) : unit =
        aspectChoiceSpecF <- Some f
    /// brotherhood.aspect_choice_spec: the Aspect of the Art pick, when owed.
    let aspectChoiceSpec (c: Character) : ChoiceSpec option =
        match aspectChoiceSpecF with
        | Some f -> f c
        | None -> None

    let mutable private applyAspectChoiceF : (Character -> ChoiceMap -> ChoiceSpec option -> Character) option = None
    let registerApplyAspectChoice (f: Character -> ChoiceMap -> ChoiceSpec option -> Character) : unit =
        applyAspectChoiceF <- Some f
    /// brotherhood.apply_aspect_choice: record the chosen Aspect. Pure.
    let applyAspectChoice (c: Character) (choices: ChoiceMap) (spec: ChoiceSpec option) : Character =
        match applyAspectChoiceF with
        | Some f -> f c choices spec
        | None -> c

    let mutable private afterCareerPhaseF : (Character -> Character) option = None
    let registerAfterCareerPhase (f: Character -> Character) : unit =
        afterCareerPhaseF <- Some f
    /// brotherhood.after_career_phase: the vow of poverty outlives the career.
    let afterCareerPhase (c: Character) : Character =
        match afterCareerPhaseF with
        | Some f -> f c
        | None -> c

    let mutable private careerJoinOptionF : (Character -> OptionItem list) option = None
    let registerCareerJoinOption (f: Character -> OptionItem list) : unit =
        careerJoinOptionF <- Some f
    /// brotherhood.career_join_option: the CareerHub option that joins.
    let careerJoinOption (c: Character) : OptionItem list =
        match careerJoinOptionF with
        | Some f -> f c
        | None -> []

    let mutable private careerJoinResultF : (string -> JsonObject option) option = None
    let registerCareerJoinResult (f: string -> JsonObject option) : unit =
        careerJoinResultF <- Some f
    /// brotherhood.career_join_result: the hub result of the joining option.
    let careerJoinResult (optionId: string) : JsonObject option =
        match careerJoinResultF with
        | Some f -> f optionId
        | None -> None

    let mutable private applyCareerJoinF : (Character -> JsonObject -> Character) option = None
    let registerApplyCareerJoin (f: Character -> JsonObject -> Character) : unit =
        applyCareerJoinF <- Some f
    /// brotherhood.apply_career_join: apply a joining made at the hub. Pure.
    let applyCareerJoin (c: Character) (result: JsonObject) : Character =
        match applyCareerJoinF with
        | Some f -> f c result
        | None -> c
